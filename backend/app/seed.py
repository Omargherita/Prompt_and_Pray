from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import settings
from .data_loader import (
    BUNDLED_HU_GUIDE_PATH,
    load_catalog_csv_bytes,
    load_timetable_csv_bytes,
    parse_guide_markdown,
    replace_dataset_courses,
    replace_dataset_sections,
)
from .db import db_session, init_db, utc_now
from .plan_parser import parse_study_plan_file, save_redacted_preview
from .rag import index_guide_articles
from .rules import compute_academic_standing
from .security import hash_password, safe_sha256


def _ensure_user(
    conn,
    *,
    email: str,
    password: str,
    full_name: str,
    university_id: str,
    role: str,
    preferred_lang: str,
    active_dataset_id: int | None,
    username: str = "",
) -> int:
    row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if row:
        return int(row["id"])
    uname = (username or (email.split("@", 1)[0] if "@" in email else email)).strip().lower()
    cur = conn.execute(
        """
        INSERT INTO users (email, username, password_hash, full_name, university_id, role, preferred_lang, active_dataset_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (email, uname, hash_password(password), full_name, university_id, role, preferred_lang, active_dataset_id, utc_now()),
    )
    return int(cur.lastrowid)


def _ensure_dataset(
    conn,
    *,
    slug: str,
    label_en: str,
    label_ar: str,
    is_default: bool,
    catalog_path: Path,
    timetable_path: Path,
    guide_path: Path,
    created_by: int,
) -> int:
    row = conn.execute("SELECT id FROM datasets WHERE slug = ?", (slug,)).fetchone()
    if row:
        return int(row["id"])

    cur = conn.execute(
        """
        INSERT INTO datasets (slug, label_en, label_ar, term, is_default, is_active, has_seats, catalog_filename, timetable_filename, guide_filename, created_by, created_at)
        VALUES (?, ?, ?, '2026-2', ?, 1, 0, ?, ?, ?, ?, ?)
        """,
        (slug, label_en, label_ar, 1 if is_default else 0, catalog_path.name, timetable_path.name, guide_path.name, created_by, utc_now()),
    )
    ds_id = int(cur.lastrowid)

    cat_rows, _ = load_catalog_csv_bytes(catalog_path.read_bytes())
    tt_rows, has_seats, _ = load_timetable_csv_bytes(timetable_path.read_bytes())
    articles = parse_guide_markdown(guide_path.read_bytes())

    replace_dataset_courses(conn, ds_id, cat_rows)
    replace_dataset_sections(conn, ds_id, tt_rows, has_seats)
    index_guide_articles(conn, ds_id, articles)
    return ds_id


def _seed_student_plan_from_pdf(conn, student_id: int, dataset_id: int, pdf_path: Path) -> None:
    existing = conn.execute(
        "SELECT id FROM study_plans WHERE student_id = ? AND status != 'deleted'",
        (student_id,),
    ).fetchone()
    if existing or not pdf_path.exists():
        return

    raw = pdf_path.read_bytes()
    cat_rows = [dict(r) for r in conn.execute("SELECT * FROM courses WHERE dataset_id = ?", (dataset_id,)).fetchall()]
    parsed = parse_study_plan_file(file_bytes=raw, detected_type="pdf", courses_catalog=cat_rows)
    standing = compute_academic_standing(parsed["courses"])

    masked_name = f"seed_redacted_s{student_id}.png"
    save_redacted_preview(parsed["masked_bgr"], settings.UPLOAD_DIR / masked_name)

    cur = conn.execute(
        """
        INSERT INTO study_plans (
            student_id, dataset_id, original_filename, stored_filename, file_mime, file_sha256,
            status, header_redacted_image, parser_method, printed_gpa, printed_hours, plan_total_hours,
            computed_gpa, computed_completed_hours, computed_passed_plan_hours, computed_exempt_hours,
            computed_in_progress_hours, standing, questions_json, warnings_json, bucket_summary_json,
            injection_flags_json, created_at, confirmed_at
        ) VALUES (?, ?, ?, '', 'application/pdf', ?, 'confirmed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            student_id, dataset_id, pdf_path.name, safe_sha256(raw), masked_name,
            parsed["parser_method"], parsed["printed_gpa"], parsed["printed_hours"], parsed["plan_total_hours"],
            standing["gpa"], standing["completed_hours"], standing["passed_plan_hours"], standing["exempt_hours"],
            standing["in_progress_hours"], standing["standing"],
            json.dumps(parsed["questions"], ensure_ascii=False),
            json.dumps(parsed["warnings"], ensure_ascii=False),
            json.dumps(parsed["bucket_summary"], ensure_ascii=False),
            json.dumps(parsed["injection_flags"], ensure_ascii=False),
            utc_now(), utc_now(),
        ),
    )
    plan_id = int(cur.lastrowid)
    conn.executemany(
        """
        INSERT INTO plan_courses (plan_id, raw_code, catalog_code, equivalent_code, name, credits, grade, status, term, bucket, confidence, needs_confirmation, note, include_in_kb)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                plan_id, c["raw_code"], c["catalog_code"], c["equivalent_code"], c["name"],
                c["credits"], c["grade"], c["status"], c["term"], c["bucket"],
                c["confidence"], 1 if c["needs_confirmation"] else 0, c["note"], 1,
            )
            for c in parsed["courses"]
        ],
    )


def _seed_jude_plan(conn, student_id: int, dataset_id: int) -> None:
    """Seed Jude Rami (s1003-plan.png — probation benchmark: GPA 1.45, 29 hrs)."""
    existing = conn.execute(
        "SELECT id FROM study_plans WHERE student_id = ? AND status != 'deleted'",
        (student_id,),
    ).fetchone()
    if existing:
        return
    jude_rows = [
        ("1910011100", "مقدمة في البرمجة", 3, "C", "passed", "2024-2"),
        ("1910011101", "مختبر مقدمة في البرمجة", 1, "B-", "passed", "2024-2"),
        ("121601101", "اللغة العربية", 3, "C", "passed", "2024-2"),
        ("121602101", "اللغة الإنجليزية", 3, "C-", "passed", "2024-2"),
        ("110101152", "الرياضيات المتقطعة", 3, "D+", "passed", "2024-2"),
        ("1910011110", "برمجة كينونية 1", 3, "D", "passed", "2025-1"),
        ("1910011111", "مختبر برمجة كينونية 1", 1, "C+", "passed", "2025-1"),
        ("110108101", "التفاضل والتكامل 1", 3, "F", "failed", "2025-1"),
        ("1714041118", "التربية الوطنية", 3, "B", "passed", "2025-1"),
        ("1910011123", "التصميم المنطقي", 3, "D+", "passed", "2025-2"),
        ("110108103", "مبادئ إحصاء", 3, "F", "failed", "2025-2"),
        ("1714041117", "العلوم العسكرية", 3, "B-", "passed", "2025-2"),
        ("1910011250", "تراكيب البيانات", 3, "F", "failed", "2026-1"),
        ("151003260", "مبادئ هندسة البرمجيات", 3, "C-", "passed", "2026-1"),
    ]
    pc = [
        {
            "raw_code": code, "catalog_code": code, "equivalent_code": "",
            "name": name, "credits": cr, "grade": g, "status": st, "term": term,
            "bucket": "required", "confidence": 1.0, "needs_confirmation": False,
            "note": "Seeded from s1003-plan.png (probation benchmark).", "include_in_kb": 1,
        }
        for code, name, cr, g, st, term in jude_rows
    ]
    standing = compute_academic_standing(pc)
    cur = conn.execute(
        """
        INSERT INTO study_plans (
            student_id, dataset_id, original_filename, stored_filename, file_mime, file_sha256,
            status, header_redacted_image, parser_method, printed_gpa, printed_hours, plan_total_hours,
            computed_gpa, computed_completed_hours, computed_passed_plan_hours, computed_exempt_hours,
            computed_in_progress_hours, standing, questions_json, warnings_json, bucket_summary_json,
            injection_flags_json, created_at, confirmed_at
        ) VALUES (?, ?, 's1003-plan.png', '', 'image/png', '', 'confirmed', '', 'seeded_s1003_benchmark', 1.45, 29, 132, ?, ?, ?, 0, 0, ?, '[]', '[]', '{}', '[]', ?, ?)
        """,
        (student_id, dataset_id, standing["gpa"], standing["completed_hours"], standing["passed_plan_hours"], standing["standing"], utc_now(), utc_now()),
    )
    plan_id = int(cur.lastrowid)
    conn.executemany(
        """
        INSERT INTO plan_courses (plan_id, raw_code, catalog_code, equivalent_code, name, credits, grade, status, term, bucket, confidence, needs_confirmation, note, include_in_kb)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (plan_id, c["raw_code"], c["catalog_code"], "", c["name"], c["credits"], c["grade"], c["status"], c["term"], c["bucket"], 1.0, 0, c["note"], 1)
            for c in pc
        ],
    )


def seed_all() -> None:
    init_db()
    data_dir = settings.DATA_DIR
    guide_path = BUNDLED_HU_GUIDE_PATH
    if not guide_path.exists() or not (data_dir / "catalog.csv").exists():
        return

    with db_session() as conn:
        admin_id: int | None = None
        if settings.ENABLE_DEMO_ACCOUNTS:
            admin_id = _ensure_user(
                conn,
                email="admin@northfield.edu",
                password="Admin123!",
                full_name="Registration Admin",
                university_id="ADM-0001",
                role="admin",
                preferred_lang="ar",
                active_dataset_id=None,
            )
            _ensure_user(
                conn,
                email="advisor@northfield.edu",
                password="Advisor123!",
                full_name="Union Academic Advisor",
                university_id="ADV-0001",
                role="advisor",
                preferred_lang="ar",
                active_dataset_id=None,
            )

        main_ds = _ensure_dataset(
            conn,
            slug="northfield-2026-2",
            label_en="Northfield CS 2026-2 (Main)",
            label_ar="جامعة نورثفيلد 2026-2 (الأساسي)",
            is_default=True,
            catalog_path=data_dir / "catalog.csv",
            timetable_path=data_dir / "timetable_2026-2.csv",
            guide_path=guide_path,
            created_by=admin_id,
        )
        rs_ds = _ensure_dataset(
            conn,
            slug="report-sample-2026-2",
            label_en="Report Sample Layout 2026-2 (Seats + Arabic Grades)",
            label_ar="نموذج التقرير البديل 2026-2 (المقاعد + علامات عربية)",
            is_default=False,
            catalog_path=data_dir / "report-sample" / "catalog.csv",
            timetable_path=data_dir / "report-sample" / "timetable.csv",
            guide_path=guide_path,
            created_by=admin_id,
        )

        if settings.ENABLE_DEMO_ACCOUNTS:
            sara_id = _ensure_user(
                conn, email="sara@northfield.edu", password="Student123!",
                full_name="سارة محمود", university_id="2024-0457",
                role="student", preferred_lang="ar", active_dataset_id=main_ds,
            )
            laith_id = _ensure_user(
                conn, email="laith@northfield.edu", password="Student123!",
                full_name="ليث عمران", university_id="2023-0311",
                role="student", preferred_lang="ar", active_dataset_id=main_ds,
            )
            jude_id = _ensure_user(
                conn, email="jude@northfield.edu", password="Student123!",
                full_name="جود رامي", university_id="2024-0189",
                role="student", preferred_lang="ar", active_dataset_id=main_ds,
            )
            reem_id = _ensure_user(
                conn, email="reem@northfield.edu", password="Student123!",
                full_name="ريم خالد المثال", university_id="8800215",
                role="student", preferred_lang="ar", active_dataset_id=rs_ds,
            )

            _seed_student_plan_from_pdf(conn, sara_id, main_ds, data_dir / "plans" / "s1001-plan.pdf")
            _seed_student_plan_from_pdf(conn, laith_id, main_ds, data_dir / "plans" / "s1002-plan.pdf")
            _seed_jude_plan(conn, jude_id, main_ds)
            _seed_student_plan_from_pdf(conn, reem_id, rs_ds, data_dir / "report-sample" / "plan-report.pdf")
