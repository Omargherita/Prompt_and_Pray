from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.arabic import normalize_grade
from app.rules import compute_academic_standing, evaluate_course_eligibility, is_summer_term, validate_schedule_rules
from app.scheduler import generate_schedules


def test_policy_2_data_structures_requires_both_oop1_lecture_and_lab():
    courses = [
        {"code": "1910011250", "name": "تراكيب البيانات", "credits": 3, "prerequisites": "1910011110", "corequisites": "", "difficulty": 4, "category": "required"},
    ]
    sections = [
        {"code": "1910011250", "name": "تراكيب البيانات", "credits": 3, "section": "1", "days": "Sun|Tue", "start_time": "10:00", "end_time": "11:30", "start_min": 600, "end_min": 690, "term": "2026-2", "seats": 10, "seats_known": 1},
    ]
    # Lecture only -> BLOCKED
    st_lec_only = {"passed_grades": {"1910011110": "B"}, "in_progress_codes": [], "completed_hours": 30, "completed_hours_without_remedial": 30, "passed_plan_hours": 30, "on_probation": False, "gpa": 3.0, "max_hard_courses": 2}
    res1 = evaluate_course_eligibility(courses=courses, sections=sections, standing=st_lec_only, articles_by_num={})
    assert res1[0]["status"] == "blocked"
    assert "R1" in res1[0]["rule_codes"]
    assert any("1910011111" in msg for msg in res1[0]["reasons_en"])

    # Both lecture AND lab -> ALLOWED
    st_both = {**st_lec_only, "passed_grades": {"1910011110": "B", "1910011111": "A"}}
    res2 = evaluate_course_eligibility(courses=courses, sections=sections, standing=st_both, articles_by_num={})
    assert res2[0]["status"] == "allowed"


def test_policy_3_regular_min_9_and_summer_max_9_min_0():
    assert is_summer_term("2026-S") is True
    assert is_summer_term("2026-3") is True
    assert is_summer_term("2026-2") is False

    courses = {
        f"C{i}": {"code": f"C{i}", "name": f"Course {i}", "credits": 3, "difficulty": 2, "prerequisites": "", "corequisites": ""}
        for i in range(1, 5)
    }
    standing = {"passed_grades": {}, "in_progress_codes": [], "completed_hours": 0, "completed_hours_without_remedial": 0, "passed_plan_hours": 0, "on_probation": False, "gpa": 3.2}

    def mk_sec(code, term, smin):
        return {"code": code, "name": code, "section": "1", "days": "Sun", "start_min": smin, "end_min": smin + 50, "term": term, "seats": 10, "seats_known": 1}

    # Regular term: 6 cr fails (< 9), 9 cr passes!
    v_reg_6 = validate_schedule_rules(chosen_sections=[mk_sec("C1", "2026-2", 540), mk_sec("C2", "2026-2", 600)], courses_by_code=courses, standing=standing)
    assert any(v["rule"] == "R4" and "9 credits" in v["message"] for v in v_reg_6)
    v_reg_9 = validate_schedule_rules(chosen_sections=[mk_sec("C1", "2026-2", 540), mk_sec("C2", "2026-2", 600), mk_sec("C3", "2026-2", 660)], courses_by_code=courses, standing=standing)
    assert not any(v["rule"] == "R4" for v in v_reg_9)

    # Summer term (-S): 3 cr passes (min 0), 12 cr fails (max 9)!
    v_sum_3 = validate_schedule_rules(chosen_sections=[mk_sec("C1", "2026-S", 540)], courses_by_code=courses, standing=standing)
    assert not any(v["rule"] == "R4" for v in v_sum_3)
    v_sum_12 = validate_schedule_rules(chosen_sections=[mk_sec("C1", "2026-S", 540), mk_sec("C2", "2026-S", 600), mk_sec("C3", "2026-S", 660), mk_sec("C4", "2026-S", 720)], courses_by_code=courses, standing=standing)
    assert any(v["rule"] == "R4" and "Summer" in v["message"] for v in v_sum_12)

    # Scheduler enforces summer max 9 & min 0
    elig = [{"code": c, "name": c, "credits": 3, "difficulty": 2, "category": "required", "status": "allowed", "sections": [mk_sec(c, "2026-S", 540 + i * 60)]} for i, c in enumerate(courses)]
    res = generate_schedules(eligibility=elig, courses=list(courses.values()), standing={**standing, "max_hard_courses": 2}, intent={"conditions": {"target_credits": 15}}, articles_by_num={})
    assert res["rule_max_credits"] == 9
    assert res["rule_min_credits"] == 0
    assert all(s["total_credits"] <= 9 for s in res["schedules"])


def test_policy_5_credit_gates_exclude_remedial_and_exempt_hours():
    courses = [{"code": "1910011490", "name": "مشروع تخرج 1", "credits": 1, "prerequisites": "80CH", "corequisites": "", "difficulty": 2, "category": "required"}]
    sections = [{"code": "1910011490", "name": "مشروع تخرج 1", "credits": 1, "section": "1", "days": "", "start_time": "", "end_time": "", "start_min": None, "end_min": None, "term": "2026-2", "seats": 10, "seats_known": 1}]
    # Total completed_hours = 83 (77 plan + 6 exempt remedial) -> MUST BE BLOCKED!
    st = {
        "passed_grades": {}, "in_progress_codes": [],
        "completed_hours": 83,
        "completed_hours_without_remedial": 77,
        "passed_plan_hours": 77,
        "on_probation": False, "gpa": 3.0, "max_hard_courses": 2,
    }
    res = evaluate_course_eligibility(courses=courses, sections=sections, standing=st, articles_by_num={})
    assert res[0]["status"] == "blocked"
    assert "R1" in res[0]["rule_codes"]


def test_policy_7_english_transfer_grade_tokens_T_and_TR():
    assert normalize_grade("T") == ("P", "passed")
    assert normalize_grade("TR") == ("P", "passed")
    assert normalize_grade("tr") == ("P", "passed")
    st = compute_academic_standing([
        {"raw_code": "CS101", "catalog_code": "CS101", "name": "Intro", "credits": 3, "grade": "P", "status": "passed", "term": "2024-1"},
        {"raw_code": "CS102", "catalog_code": "CS102", "name": "OOP", "credits": 3, "grade": "A", "status": "passed", "term": "2024-1"},
    ])
    # P (from T/TR) counts toward passed hours (6) but NOT GPA (only CS102 = 3.75 under default jordan_4_0)
    assert st["passed_plan_hours"] == 6
    assert st["gpa_credits"] == 3
    assert st["gpa"] == 3.75
