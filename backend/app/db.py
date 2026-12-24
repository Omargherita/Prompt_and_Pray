from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import settings


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    username TEXT DEFAULT '',
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    university_id TEXT DEFAULT '',
    role TEXT NOT NULL CHECK(role IN ('admin', 'student', 'advisor')),
    preferred_lang TEXT NOT NULL DEFAULT 'ar',
    active_dataset_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mode TEXT NOT NULL DEFAULT 'local_binary',
    cli_binary TEXT NOT NULL DEFAULT 'codex',
    model TEXT NOT NULL DEFAULT '',
    base_url TEXT NOT NULL DEFAULT '',
    api_key_encrypted TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    label_en TEXT NOT NULL,
    label_ar TEXT NOT NULL,
    term TEXT NOT NULL DEFAULT '2026-2',
    semester_type TEXT NOT NULL DEFAULT 'second' CHECK(semester_type IN ('first', 'second', 'summer')),
    is_default INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    has_seats INTEGER NOT NULL DEFAULT 0,
    catalog_filename TEXT DEFAULT '',
    timetable_filename TEXT DEFAULT '',
    guide_filename TEXT DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    name_norm TEXT NOT NULL,
    credits INTEGER NOT NULL,
    prerequisites TEXT DEFAULT '',
    corequisites TEXT DEFAULT '',
    year INTEGER DEFAULT 0,
    difficulty INTEGER NOT NULL DEFAULT 2,
    category TEXT DEFAULT 'required',
    notes TEXT DEFAULT '',
    UNIQUE(dataset_id, code)
);

CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    term TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    name_norm TEXT NOT NULL,
    credits INTEGER NOT NULL DEFAULT 0,
    section TEXT NOT NULL,
    days TEXT DEFAULT '',
    start_time TEXT DEFAULT '',
    end_time TEXT DEFAULT '',
    start_min INTEGER,
    end_min INTEGER,
    room TEXT DEFAULT '',
    instructor TEXT DEFAULT '',
    department TEXT DEFAULT '',
    seats INTEGER,
    seats_known INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_sections_dataset_code ON sections(dataset_id, code);
CREATE INDEX IF NOT EXISTS idx_courses_dataset_code ON courses(dataset_id, code);

CREATE TABLE IF NOT EXISTS guide_articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    article_number INTEGER NOT NULL,
    page_number INTEGER NOT NULL,
    chapter TEXT DEFAULT '',
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    body_norm TEXT NOT NULL,
    UNIQUE(dataset_id, article_number)
);

CREATE VIRTUAL TABLE IF NOT EXISTS guide_fts USING fts5(
    dataset_id UNINDEXED,
    article_number UNINDEXED,
    page_number UNINDEXED,
    title_norm,
    body_norm,
    tokenize = 'unicode61'
);

CREATE TABLE IF NOT EXISTS guide_vectors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    article_number INTEGER NOT NULL,
    page_number INTEGER NOT NULL,
    vector_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id),
    original_filename TEXT NOT NULL,
    stored_filename TEXT DEFAULT '',
    file_mime TEXT DEFAULT '',
    file_sha256 TEXT DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('pending_confirmation', 'confirmed', 'deleted')),
    header_redacted_image TEXT DEFAULT '',
    parser_method TEXT DEFAULT '',
    printed_gpa REAL,
    printed_hours INTEGER,
    plan_total_hours INTEGER DEFAULT 132,
    computed_gpa REAL,
    computed_completed_hours INTEGER,
    computed_passed_plan_hours INTEGER,
    computed_exempt_hours INTEGER DEFAULT 0,
    computed_in_progress_hours INTEGER DEFAULT 0,
    standing TEXT DEFAULT 'good',
    questions_json TEXT DEFAULT '[]',
    warnings_json TEXT DEFAULT '[]',
    bucket_summary_json TEXT DEFAULT '{}',
    injection_flags_json TEXT DEFAULT '[]',
    created_at TEXT NOT NULL,
    confirmed_at TEXT
);

CREATE TABLE IF NOT EXISTS plan_courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
    raw_code TEXT DEFAULT '',
    catalog_code TEXT DEFAULT '',
    equivalent_code TEXT DEFAULT '',
    name TEXT DEFAULT '',
    credits INTEGER NOT NULL DEFAULT 0,
    grade TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unknown',
    term TEXT DEFAULT '',
    bucket TEXT DEFAULT '',
    confidence REAL NOT NULL DEFAULT 1.0,
    needs_confirmation INTEGER NOT NULL DEFAULT 0,
    note TEXT DEFAULT '',
    include_in_kb INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS student_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id),
    request_text TEXT NOT NULL,
    parsed_intent_json TEXT NOT NULL,
    schedules_json TEXT NOT NULL,
    explanations_json TEXT NOT NULL,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS advisor_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    schedule_id INTEGER REFERENCES student_schedules(id) ON DELETE SET NULL,
    requested_credits INTEGER NOT NULL DEFAULT 0,
    reason TEXT DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected')) DEFAULT 'pending',
    advisor_id INTEGER REFERENCES users(id),
    advisor_note TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    advisor_id INTEGER REFERENCES users(id),
    status TEXT NOT NULL CHECK(status IN ('waiting', 'active', 'completed')) DEFAULT 'waiting',
    share_name_consent INTEGER NOT NULL DEFAULT 0,
    share_grades_consent INTEGER NOT NULL DEFAULT 0,
    topic TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    accepted_at TEXT,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    sender_id INTEGER NOT NULL REFERENCES users(id),
    sender_role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER UNIQUE NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES users(id),
    advisor_id INTEGER REFERENCES users(id),
    rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER,
    actor_role TEXT DEFAULT '',
    action TEXT NOT NULL,
    resource_type TEXT DEFAULT '',
    resource_id TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok',
    detail_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti TEXT PRIMARY KEY,
    expires_at INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outbound_ai_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER,
    purpose TEXT NOT NULL,
    provider TEXT NOT NULL,
    pii_fields_stripped_json TEXT NOT NULL,
    redacted_payload_preview TEXT NOT NULL,
    leak_check_passed INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(settings.DB_PATH), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    settings.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db_session() as conn:
        conn.executescript(SCHEMA_SQL)
        # Idempotent migration for existing SQLite databases missing users.username
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "username" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN username TEXT DEFAULT ''")
        conn.execute(
            """
            UPDATE users
            SET username = lower(substr(email, 1, instr(email, '@') - 1))
            WHERE (username IS NULL OR trim(username) = '') AND instr(email, '@') > 1
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_users_username_lower ON users(lower(username))")
        ds_cols = {r["name"] for r in conn.execute("PRAGMA table_info(datasets)").fetchall()}
        if "semester_type" not in ds_cols:
            conn.execute("ALTER TABLE datasets ADD COLUMN semester_type TEXT NOT NULL DEFAULT 'second'")
        conn.execute(
            """
            UPDATE datasets
            SET semester_type = CASE
                WHEN lower(term) LIKE '%-s' OR lower(term) LIKE '%/s' OR term LIKE '%-3' OR term LIKE '%صيفي%' THEN 'summer'
                WHEN term LIKE '%-1' OR term LIKE '%الأول%' OR term LIKE '%الاول%' THEN 'first'
                ELSE 'second'
            END
            WHERE semester_type IS NULL OR trim(semester_type) = ''
            """
        )


ALLOWED_SEMESTER_TYPES = {"first", "second", "summer"}


ALLOWED_AI_MODES = {"local_binary", "cli_agent", "gemini", "claude", "codex"}
ALLOWED_CLI_BINARIES = {"codex", "gemini", "claude", "t3", "t3-code", "agy", "opencode", "aider"}
CLI_BINARY_ORDER = ("t3", "agy", "codex", "gemini", "claude", "opencode", "t3-code", "aider")


def detect_installed_cli_binaries() -> list[dict[str, Any]]:
    """Probe PATH (plus ~/.local/bin and /usr/local/bin) for supported local CLI agents."""
    import os
    import shutil
    from pathlib import Path

    extra_dirs = [
        str(Path.home() / ".local" / "bin"),
        "/usr/local/bin",
        "/usr/bin",
    ]
    current_path = os.environ.get("PATH", "")
    search_path = os.pathsep.join([p for p in [current_path, *extra_dirs] if p])

    detected: list[dict[str, Any]] = []
    for name in CLI_BINARY_ORDER:
        resolved = shutil.which(name, path=search_path)
        detected.append({
            "name": name,
            "installed": bool(resolved),
            "path": resolved or "",
        })
    return detected


def get_ai_settings(conn: sqlite3.Connection, *, include_secret: bool = False) -> dict[str, Any]:
    """Read Admin-configured AI provider/CLI agent settings (decrypting key only when requested internally)."""
    from .security import decrypt_secret

    detected = detect_installed_cli_binaries()
    first_installed = next((d["name"] for d in detected if d["installed"]), "codex")

    row = conn.execute("SELECT * FROM ai_settings WHERE id = 1").fetchone()
    if not row:
        base = {
            "mode": settings.AI_MODE if settings.AI_MODE in ALLOWED_AI_MODES else "local_binary",
            "cli_binary": first_installed,
            "detected_cli_binaries": detected,
            "model": settings.GEMINI_MODEL if settings.AI_MODE == "gemini" else settings.OPENAI_COMPAT_MODEL,
            "base_url": settings.OPENAI_COMPAT_BASE_URL,
            "has_api_key": bool(settings.GEMINI_API_KEY or settings.OPENAI_COMPAT_API_KEY),
            "api_key_masked": "",
            "updated_at": "",
        }
        if include_secret:
            base["api_key"] = settings.GEMINI_API_KEY if base["mode"] == "gemini" else settings.OPENAI_COMPAT_API_KEY
        return base

    enc = str(row["api_key_encrypted"] or "")
    plain = decrypt_secret(enc) if enc else ""
    masked = (f"••••{plain[-4:]}" if len(plain) >= 4 else ("••••" if plain else ""))
    out: dict[str, Any] = {
        "mode": row["mode"],
        "cli_binary": row["cli_binary"],
        "detected_cli_binaries": detected,
        "model": row["model"] or "",
        "base_url": row["base_url"] or "",
        "has_api_key": bool(plain),
        "api_key_masked": masked,
        "updated_at": row["updated_at"] or "",
    }
    if include_secret:
        out["api_key"] = plain
    return out


def save_ai_settings(
    conn: sqlite3.Connection,
    *,
    mode: str,
    cli_binary: str = "codex",
    model: str = "",
    base_url: str = "",
    api_key: str | None = None,
    clear_api_key: bool = False,
) -> dict[str, Any]:
    """Persist Admin-configured AI provider/CLI agent settings with Fernet-encrypted API key."""
    from .security import encrypt_secret

    mode_clean = (mode or "local_binary").strip().lower()
    if mode_clean not in ALLOWED_AI_MODES:
        raise ValueError(f"Invalid AI mode '{mode_clean}'. Allowed: {sorted(ALLOWED_AI_MODES)}")
    cli_clean = (cli_binary or "codex").strip().lower()
    if cli_clean not in ALLOWED_CLI_BINARIES:
        raise ValueError(f"Invalid CLI binary '{cli_clean}'. Allowed: {sorted(ALLOWED_CLI_BINARIES)}")

    existing = conn.execute("SELECT api_key_encrypted FROM ai_settings WHERE id = 1").fetchone()
    enc_key = str(existing["api_key_encrypted"] or "") if existing else ""
    if clear_api_key:
        enc_key = ""
    elif api_key is not None and api_key.strip():
        enc_key = encrypt_secret(api_key.strip())

    conn.execute(
        """
        INSERT INTO ai_settings (id, mode, cli_binary, model, base_url, api_key_encrypted, updated_at)
        VALUES (1, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            mode = excluded.mode,
            cli_binary = excluded.cli_binary,
            model = excluded.model,
            base_url = excluded.base_url,
            api_key_encrypted = excluded.api_key_encrypted,
            updated_at = excluded.updated_at
        """,
        (mode_clean, cli_clean, (model or "").strip(), (base_url or "").strip(), enc_key, utc_now()),
    )
    return get_ai_settings(conn, include_secret=False)


_AUDIT_REDACT_KEYS = {
    "password", "password_hash", "token", "access_token", "api_key",
    "secret", "jwt_secret", "full_name", "university_id", "email", "student_name",
}


def _redact_audit(val: Any) -> Any:
    if isinstance(val, dict):
        return {
            k: ("[REDACTED]" if k.lower() in _AUDIT_REDACT_KEYS else _redact_audit(v))
            for k, v in val.items()
        }
    if isinstance(val, list):
        return [_redact_audit(x) for x in val]
    return val


def log_audit(
    conn: sqlite3.Connection,
    *,
    actor_id: int | None,
    actor_role: str,
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    status: str = "ok",
    detail: dict[str, Any] | None = None,
) -> None:
    safe_detail = _redact_audit(detail or {})
    conn.execute(
        """
        INSERT INTO audit_logs (actor_id, actor_role, action, resource_type, resource_id, status, detail_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_id,
            actor_role,
            action,
            resource_type,
            str(resource_id),
            status,
            json.dumps(safe_detail, ensure_ascii=False),
            utc_now(),
        ),
    )
