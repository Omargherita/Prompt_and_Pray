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
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    university_id TEXT DEFAULT '',
    role TEXT NOT NULL CHECK(role IN ('admin', 'student', 'advisor')),
    preferred_lang TEXT NOT NULL DEFAULT 'ar',
    active_dataset_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    label_en TEXT NOT NULL,
    label_ar TEXT NOT NULL,
    term TEXT NOT NULL DEFAULT '2026-2',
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
