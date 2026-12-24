from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, Response, status

from .config import settings
from .db import db_session, log_audit

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1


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
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session") from exc


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,  # local HTTP dev; set True behind HTTPS in production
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
    if not row:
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
