from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from ..config import settings
from ..db import db_session, log_audit, utc_now
from ..security import (
    check_login_rate_limit,
    clear_login_failures,
    clear_session_cookie,
    create_access_token,
    extract_token,
    get_current_user,
    hash_password,
    record_login_failure,
    revoke_token,
    set_session_cookie,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2)
    university_id: str = ""
    preferred_lang: str = "ar"


class LangUpdateRequest(BaseModel):
    preferred_lang: str


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response):
    email = body.email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{email}"
    check_login_rate_limit(rate_key)
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE lower(email) = ?", (email,)).fetchone()
        demo_disabled = email in settings.DEMO_ACCOUNT_EMAILS and not settings.ENABLE_DEMO_ACCOUNTS
        if demo_disabled or not row or not verify_password(body.password, row["password_hash"]):
            record_login_failure(rate_key)
            log_audit(conn, actor_id=None, actor_role="", action="login_failed", status="denied")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
        clear_login_failures(rate_key)
        token = create_access_token(int(row["id"]), row["role"], row["email"])
        log_audit(conn, actor_id=int(row["id"]), actor_role=row["role"], action="login_ok")
    set_session_cookie(response, token)
    return {
        "access_token": token,
        "user": {
            "id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "university_id": row["university_id"],
            "role": row["role"],
            "preferred_lang": row["preferred_lang"],
            "active_dataset_id": row["active_dataset_id"],
        },
    }


@router.post("/register", status_code=201)
def register(body: RegisterRequest, response: Response):
    email = body.email.strip().lower()
    if email in settings.DEMO_ACCOUNT_EMAILS:
        raise HTTPException(status_code=409, detail="Email reserved for demo accounts")
    with db_session() as conn:
        exists = conn.execute("SELECT id FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="Email already registered")
        default_ds = conn.execute("SELECT id FROM datasets WHERE is_default = 1 LIMIT 1").fetchone()
        ds_id = int(default_ds["id"]) if default_ds else None
        # Self-registration is strictly 'student' role (never admin/advisor!)
        cur = conn.execute(
            """
            INSERT INTO users (email, password_hash, full_name, university_id, role, preferred_lang, active_dataset_id, created_at)
            VALUES (?, ?, ?, ?, 'student', ?, ?, ?)
            """,
            (email, hash_password(body.password), body.full_name.strip(), body.university_id.strip(), body.preferred_lang if body.preferred_lang in {"ar", "en"} else "ar", ds_id, utc_now()),
        )
        uid = int(cur.lastrowid)
        log_audit(conn, actor_id=uid, actor_role="student", action="register_student")
    token = create_access_token(uid, "student", email)
    set_session_cookie(response, token)
    return {
        "access_token": token,
        "user": {
            "id": uid,
            "email": email,
            "full_name": body.full_name.strip(),
            "university_id": body.university_id.strip(),
            "role": "student",
            "preferred_lang": body.preferred_lang if body.preferred_lang in {"ar", "en"} else "ar",
            "active_dataset_id": ds_id,
        },
    }


@router.post("/logout")
def logout(request: Request, response: Response):
    tok = extract_token(request)
    if tok:
        revoke_token(tok)
    clear_session_cookie(response)
    return {"ok": True, "revoked": bool(tok)}


@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    return {"user": user}


@router.patch("/language")
def update_language(body: LangUpdateRequest, user: dict = Depends(get_current_user)):
    lang = body.preferred_lang if body.preferred_lang in {"ar", "en"} else "ar"
    with db_session() as conn:
        conn.execute("UPDATE users SET preferred_lang = ? WHERE id = ?", (lang, user["id"]))
    return {"preferred_lang": lang}
