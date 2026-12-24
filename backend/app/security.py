from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, Response, status

from .config import settings
from .db import db_session, log_audit, utc_now

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1

# A07: Sliding-window login rate limiter (max 8 failed attempts / 60s per key)
_FAILED_LOGINS: dict[str, list[float]] = defaultdict(list)
RATE_LIMIT_MAX_FAILS = 8
RATE_LIMIT_WINDOW_SEC = 60.0

# A09: Keys that must NEVER be written into audit logs
_SENSITIVE_LOG_KEYS = {
    "password", "password_hash", "token", "access_token", "api_key",
    "secret", "jwt_secret", "full_name", "university_id", "email", "student_name",
}


def sanitize_log_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    """A09: Strip PII / secrets from security audit log payloads."""
    if not detail:
        return {}
    clean: dict[str, Any] = {}
    for k, v in detail.items():
        if k.lower() in _SENSITIVE_LOG_KEYS:
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = sanitize_log_detail(v)
        else:
            clean[k] = v
    return clean


def check_login_rate_limit(key: str) -> None:
    """A07: Block brute-force login attempts with 429 Too Many Requests."""
    now = time.time()
    recent = [ts for ts in _FAILED_LOGINS.get(key, []) if now - ts < RATE_LIMIT_WINDOW_SEC]
    _FAILED_LOGINS[key] = recent
    if len(recent) >= RATE_LIMIT_MAX_FAILS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait 60 seconds and try again.",
        )


def record_login_failure(key: str) -> None:
    _FAILED_LOGINS[key].append(time.time())


def clear_login_failures(key: str) -> None:
    _FAILED_LOGINS.pop(key, None)


# A04: Fernet (AES-128-CBC + HMAC-SHA256 authenticated encryption) for sensitive values at rest
def _get_fernet() -> Fernet:
    env_key = os.getenv("APP_ENCRYPTION_KEY", "").strip()
    if env_key:
        return Fernet(env_key.encode("utf-8"))
    key_file = settings.DB_PATH.parent / ".enc_key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        return Fernet(key_file.read_bytes().strip())
    key = Fernet.generate_key()
    key_file.write_bytes(key)
    return Fernet(key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=32,
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def create_access_token(user_id: int, role: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "email": email,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.JWT_ALGORITHM)


def revoke_token(token: str) -> None:
    """A07: Revoke JWT immediately on logout."""
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.JWT_ALGORITHM], options={"verify_exp": False}
        )
        jti = payload.get("jti")
        exp = int(payload.get("exp") or (time.time() + 3600))
        if jti:
            with db_session() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO revoked_tokens (jti, expires_at, created_at) VALUES (?, ?, ?)",
                    (jti, exp, utc_now()),
                )
    except Exception:
        pass


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session") from exc
    jti = payload.get("jti")
    if jti:
        with db_session() as conn:
            rev = conn.execute("SELECT jti FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
        if rev:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked (logged out)")
    return payload


def set_session_cookie(response: Response, token: str) -> None:
    secure_flag = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"
    response.set_cookie(
        key=settings.COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=secure_flag,
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=settings.COOKIE_NAME, path="/")


def extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    cookie_tok = request.cookies.get(settings.COOKIE_NAME)
    if cookie_tok:
        return cookie_tok
    return None


def get_user_from_token(token: str) -> dict[str, Any]:
    payload = decode_access_token(token)
    user_id = int(payload["sub"])
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, email, full_name, university_id, role, preferred_lang, active_dataset_id, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    if not row or (not settings.ENABLE_DEMO_ACCOUNTS and row["email"].lower() in settings.DEMO_ACCOUNT_EMAILS):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return dict(row)


def get_current_user(request: Request) -> dict[str, Any]:
    token = extract_token(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return get_user_from_token(token)


def require_role(*roles: str):
    def _dep(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in roles:
            with db_session() as conn:
                log_audit(
                    conn,
                    actor_id=user["id"],
                    actor_role=user["role"],
                    action="rbac_denied",
                    status="denied",
                    detail={"required_roles": list(roles)},
                )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: requires role {', '.join(roles)}",
            )
        return user

    return _dep


require_admin = require_role("admin")
require_student = require_role("student")
require_advisor = require_role("advisor")


def enforce_student_ownership(user: dict[str, Any], target_student_id: int, resource_type: str, resource_id: Any = "") -> None:
    """Strictly forbid any student from reading or mutating another student's data."""
    if user["role"] == "admin":
        return
    if user["role"] == "student" and int(user["id"]) == int(target_student_id):
        return
    with db_session() as conn:
        log_audit(
            conn,
            actor_id=user["id"],
            actor_role=user["role"],
            action="ownership_denied",
            resource_type=resource_type,
            resource_id=str(resource_id),
            status="denied",
            detail={"target_student_id": target_student_id},
        )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Forbidden: you may only access your own academic records",
    )


def safe_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
