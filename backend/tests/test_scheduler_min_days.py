"""Tests for minimizing distinct campus days per week in scheduler.py and bidi/RTL code cleaning in data_loader.py."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.data_loader import load_catalog_csv_bytes, load_timetable_csv_bytes
from app.scheduler import generate_schedules


def test_scheduler_minimizes_distinct_campus_days():
    """When two conflict-free schedules hit the same target credits, the 2-day schedule MUST rank above the 4/5-day schedule."""
    courses = [
        {"code": "1910011100", "name": "Course A", "credits": 3, "category": "required", "difficulty": 2, "prerequisites": "", "corequisites": ""},
        {"code": "1910011110", "name": "Course B", "credits": 3, "category": "required", "difficulty": 2, "prerequisites": "", "corequisites": ""},
        {"code": "1910011120", "name": "Course C", "credits": 3, "category": "required", "difficulty": 2, "prerequisites": "", "corequisites": ""},
    ]
    # Each course has an earlier Mon/Wed/Thu (3-day) or Sun/Tue/Thu (3-day) section AND a compact Mon/Wed (2-day) section!
    eligibility = [
        {
            "code": "1910011100",
            "status": "allowed",
            "category": "required",
            "sections": [
                {"code": "1910011100", "name": "Course A", "section": "1", "days": "Sun Tue Thu", "start_time": "08:00", "end_time": "09:00", "start_min": 480, "end_min": 540, "seats_known": 0, "term": "2026-2"},
                {"code": "1910011100", "name": "Course A", "section": "2", "days": "Mon Wed", "start_time": "09:00", "end_time": "10:30", "start_min": 540, "end_min": 630, "seats_known": 0, "term": "2026-2"},
            ],
        },
        {
            "code": "1910011110",
            "status": "allowed",
            "category": "required",
            "sections": [
                {"code": "1910011110", "name": "Course B", "section": "1", "days": "Sun Tue", "start_time": "10:00", "end_time": "11:30", "start_min": 600, "end_min": 690, "seats_known": 0, "term": "2026-2"},
                {"code": "1910011110", "name": "Course B", "section": "2", "days": "Mon Wed", "start_time": "11:00", "end_time": "12:30", "start_min": 660, "end_min": 750, "seats_known": 0, "term": "2026-2"},
            ],
        },
        {
            "code": "1910011120",
            "status": "allowed",
            "category": "required",
            "sections": [
                {"code": "1910011120", "name": "Course C", "section": "1", "days": "Sun Thu", "start_time": "12:00", "end_time": "13:30", "start_min": 720, "end_min": 810, "seats_known": 0, "term": "2026-2"},
                {"code": "1910011120", "name": "Course C", "section": "2", "days": "Mon Wed", "start_time": "13:00", "end_time": "14:30", "start_min": 780, "end_min": 870, "seats_known": 0, "term": "2026-2"},
            ],
        },
    ]
    standing = {"gpa": 3.4, "on_probation": False, "passed_grades": {}, "in_progress_codes": [], "completed_hours": 30}
    intent = {"conditions": {"target_credits": 9}, "preferences": {}}

    res = generate_schedules(
        eligibility=eligibility,
        courses=courses,
        standing=standing,
        intent=intent,
        articles_by_num={},
        semester_type="second",
    )
    assert res["schedules"], "Expected valid schedules"
    top = res["schedules"][0]
    assert top["total_credits"] == 9
    assert top["campus_days_count"] == 2
    assert set(top["campus_days"]) == {"Mon", "Wed"}


def test_data_loader_strips_rtl_bidi_marks_and_normalizes_arabic_digits_in_codes():
    catalog_csv = (
        "code,name,credits,prerequisites,corequisites,category\n"
        "\u200f١٩١٠٠١١١٠٠\u200e,مقدمة في البرمجة,٣,\u202b١١٠١٠٨١٠١\u202c,,required\n"
    ).encode("utf-8")
    rows, _ = load_catalog_csv_bytes(catalog_csv)
    assert len(rows) == 1
    assert rows[0]["code"] == "1910011100"
    assert rows[0]["prerequisites"] == "110108101"
    assert rows[0]["credits"] == 3

    tt_csv = (
        "code,section,days,start,end,term\n"
        "\u200f١٩١٠٠١١١٠٠\u200e,\u200f١,Mon Wed,\u200e٠٩:٠٠,\u200e١٠:٣٠,٢٠٢٦-٢\n"
    ).encode("utf-8")
    tt_rows, _, _ = load_timetable_csv_bytes(tt_csv)
    assert len(tt_rows) == 1
    assert tt_rows[0]["code"] == "1910011100"
    assert tt_rows[0]["section"] == "1"
    assert tt_rows[0]["start_min"] == 540
    assert tt_rows[0]["end_min"] == 630
    assert tt_rows[0]["term"] == "2026-2"
