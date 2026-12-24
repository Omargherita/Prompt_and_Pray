from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from ..arabic import normalize_digits
from ..config import settings
from ..db import db_session, log_audit, utc_now
from .errors import raise_bilingual_error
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
    identifier: str = ""
    email: str = ""
    username: str = ""
    password: str = ""


class RegisterRequest(BaseModel):
    email: str = ""
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2)
    username: str = ""
    university_id: str = ""
    preferred_lang: str = "ar"


class LangUpdateRequest(BaseModel):
    preferred_lang: str


_SIMPLE_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
_UNI_ID_RE = re.compile(r"^[a-zA-Z0-9-]{4,20}$")
_BIDI_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def _clean_uni_id(val: str | None) -> str:
    if not val:
        return ""
    return normalize_digits(_BIDI_RE.sub("", val)).strip()


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response):
    raw_identifier = _clean_uni_id(body.identifier or body.email or body.username or "").lower()
    if not raw_identifier or not body.password:
        raise_bilingual_error(
            status.HTTP_400_BAD_REQUEST,
            "Please enter your email, username, or university ID along with your password.",
            "يرجى إدخال البريد الإلكتروني أو اسم المستخدم أو الرقم الجامعي مع كلمة المرور.",
            code="missing_credentials",
        )
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{raw_identifier}"
    check_login_rate_limit(rate_key)
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT * FROM users
            WHERE lower(email) = ?
               OR lower(username) = ?
               OR (university_id != '' AND lower(university_id) = ?)
               OR (instr(email, '@') > 1 AND lower(substr(email, 1, instr(email, '@') - 1)) = ?)
            LIMIT 1
            """,
            (raw_identifier, raw_identifier, raw_identifier, raw_identifier),
        ).fetchone()
        row_email = row["email"].strip().lower() if row else raw_identifier
        demo_disabled = (
            (raw_identifier in settings.DEMO_ACCOUNT_EMAILS or row_email in settings.DEMO_ACCOUNT_EMAILS)
            and not settings.ENABLE_DEMO_ACCOUNTS
        )
        if demo_disabled or not row or not verify_password(body.password, row["password_hash"]):
            record_login_failure(rate_key)
            log_audit(conn, actor_id=None, actor_role="", action="login_failed", status="denied")
            raise_bilingual_error(
                status.HTTP_401_UNAUTHORIZED,
                "Invalid email/username/university ID or password. Please check your credentials and try again.",
                "البريد الإلكتروني أو اسم المستخدم أو الرقم الجامعي أو كلمة المرور غير صحيحة. يرجى التحقق والمحاولة مرة أخرى.",
                code="invalid_credentials",
            )
        clear_login_failures(rate_key)
        token = create_access_token(int(row["id"]), row["role"], row["email"])
        log_audit(conn, actor_id=int(row["id"]), actor_role=row["role"], action="login_ok")
    set_session_cookie(response, token)
    return {
        "access_token": token,
        "user": {
            "id": row["id"],
            "email": row["email"],
            "username": row["username"] if "username" in row.keys() else "",
            "full_name": row["full_name"],
            "university_id": row["university_id"],
            "role": row["role"],
            "preferred_lang": row["preferred_lang"],
            "active_dataset_id": row["active_dataset_id"],
        },
    }


@router.post("/register", status_code=201)
def register(body: RegisterRequest, response: Response):
    email = (body.email or "").strip().lower()
    uni_id = _clean_uni_id(body.university_id)
    full_name = body.full_name.strip()
    requested_username = body.username.strip().lower()

    if len(full_name) < 2:
        raise_bilingual_error(
            status.HTTP_400_BAD_REQUEST,
            "Please enter your full name (at least 2 characters).",
            "يرجى إدخال الاسم الكامل (حرفان على الأقل).",
            code="invalid_full_name",
        )

    # Strict XOR: register with EITHER university ID only OR email only — not both, not neither
    if bool(email) and bool(uni_id):
        raise_bilingual_error(
            status.HTTP_400_BAD_REQUEST,
            "Please register using either your University ID OR your Email address — not both.",
            "يرجى إنشاء الحساب باستخدام الرقم الجامعي فقط أو البريد الإلكتروني فقط، وليس كليهما معاً.",
            code="register_xor_both",
        )
    if not email and not uni_id:
        raise_bilingual_error(
            status.HTTP_400_BAD_REQUEST,
            "Please provide either your University ID or your Email address to create an account.",
            "يرجى إدخال الرقم الجامعي أو البريد الإلكتروني لإنشاء الحساب.",
            code="register_xor_neither",
        )

    if email:
        if not _SIMPLE_EMAIL_RE.match(email):
            raise_bilingual_error(
                status.HTTP_400_BAD_REQUEST,
                "Please enter a valid email address (for example, student@hu.edu.jo).",
                "يرجى إدخال بريد إلكتروني صالح (مثال: student@hu.edu.jo).",
                code="invalid_email",
            )
        if email in settings.DEMO_ACCOUNT_EMAILS:
            raise_bilingual_error(
                status.HTTP_409_CONFLICT,
                "This email address is reserved and cannot be used for self-registration. Please use your own university email.",
                "هذا البريد الإلكتروني محجوز ولا يمكن استخدامه لإنشاء حساب جديد. يرجى استخدام بريدك الجامعي الخاص.",
                code="email_reserved",
            )
        stored_email = email
    else:
        if not _UNI_ID_RE.match(uni_id):
            raise_bilingual_error(
                status.HTTP_400_BAD_REQUEST,
                "Please enter a valid University ID (4–20 digits/letters/hyphens, e.g. 2231456).",
                "يرجى إدخال رقم جامعي صالح (4 إلى 20 رقماً أو حرفاً مثل 2231456).",
                code="invalid_university_id",
            )
        stored_email = f"{uni_id.lower()}@id.hu.local"

    if requested_username and not _USERNAME_RE.match(requested_username):
        raise_bilingual_error(
            status.HTTP_400_BAD_REQUEST,
            "Username must be 3–32 characters using lowercase letters, numbers, dots, underscores, or hyphens.",
            "يجب أن يتكون اسم المستخدم من 3 إلى 32 حرفاً (أحرف إنجليزية صغيرة أو أرقام أو . أو _ أو -).",
            code="invalid_username",
        )

    with db_session() as conn:
        if email:
            exists = conn.execute("SELECT id FROM users WHERE lower(email) = ?", (stored_email,)).fetchone()
            if exists:
                raise_bilingual_error(
                    status.HTTP_409_CONFLICT,
                    "This email address is already registered. Please sign in instead.",
                    "هذا البريد الإلكتروني مسجّل مسبقاً. يرجى تسجيل الدخول بدلاً من ذلك.",
                    code="email_already_registered",
                )
        else:
            uni_exists = conn.execute(
                "SELECT id FROM users WHERE lower(university_id) = ? OR lower(email) = ?",
                (uni_id.lower(), stored_email),
            ).fetchone()
            if uni_exists:
                raise_bilingual_error(
                    status.HTTP_409_CONFLICT,
                    "This University ID is already registered. Please sign in instead.",
                    "هذا الرقم الجامعي مسجّل مسبقاً. يرجى تسجيل الدخول بدلاً من ذلك.",
                    code="university_id_already_registered",
                )

        if requested_username:
            u_exists = conn.execute("SELECT id FROM users WHERE lower(username) = ?", (requested_username,)).fetchone()
            if u_exists:
                raise_bilingual_error(
                    status.HTTP_409_CONFLICT,
                    "This username is already taken. Please choose another username.",
                    "اسم المستخدم هذا مستخدم بالفعل. يرجى اختيار اسم مستخدم آخر.",
                    code="username_already_taken",
                )
            final_username = requested_username
        else:
            seed_u = uni_id.lower() if uni_id else stored_email.split("@", 1)[0]
            base_u = re.sub(r"[^a-z0-9._-]+", "", seed_u) or "student"
            final_username = base_u
            suffix = 1
            while conn.execute("SELECT id FROM users WHERE lower(username) = ?", (final_username,)).fetchone():
                suffix += 1
                final_username = f"{base_u}{suffix}"

        default_ds = conn.execute("SELECT id FROM datasets WHERE is_default = 1 LIMIT 1").fetchone()
        ds_id = int(default_ds["id"]) if default_ds else None
        # Self-registration is strictly 'student' role (never admin/advisor!)
        cur = conn.execute(
            """
            INSERT INTO users (email, username, password_hash, full_name, university_id, role, preferred_lang, active_dataset_id, created_at)
            VALUES (?, ?, ?, ?, ?, 'student', ?, ?, ?)
            """,
            (
                stored_email,
                final_username,
                hash_password(body.password),
                full_name,
                uni_id,
                body.preferred_lang if body.preferred_lang in {"ar", "en"} else "ar",
                ds_id,
                utc_now(),
            ),
        )
        uid = int(cur.lastrowid)
        log_audit(conn, actor_id=uid, actor_role="student", action="register_student")
    token = create_access_token(uid, "student", stored_email)
    set_session_cookie(response, token)
    return {
        "access_token": token,
        "user": {
            "id": uid,
            "email": stored_email,
            "username": final_username,
            "full_name": full_name,
            "university_id": uni_id,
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
