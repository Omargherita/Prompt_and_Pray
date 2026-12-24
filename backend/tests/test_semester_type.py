from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def test_db_datasets_semester_type_column_and_enforcement(monkeypatch):
    from app import config, db
    from app.rules import evaluate_course_eligibility, validate_schedule_rules
    from app.scheduler import generate_schedules

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        monkeypatch.setattr(config.settings, "DB_PATH", tmp / "sem_test.db")
        db.init_db()
        with db.db_session() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(datasets)").fetchall()}
            assert "semester_type" in cols
            assert db.ALLOWED_SEMESTER_TYPES == {"first", "second", "summer"}

    courses = [
        {"code": f"C{i}", "name": f"Course {i}", "credits": 3, "prerequisites": "", "corequisites": "", "difficulty": 2, "category": "required"}
        for i in range(1, 8)
    ]
    sections = [
        {"term": "2026-2", "code": f"C{i}", "name": f"Course {i}", "credits": 3, "section": "1",
         "days": "Sun|Tue" if i % 2 == 0 else "Mon|Wed", "start_min": 540 + (i // 2) * 90, "end_min": 600 + (i // 2) * 90,
         "seats": 10, "seats_known": 1}
        for i in range(1, 8)
    ]
    cmap = {c["code"]: c for c in courses}
    standing = {
        "gpa": 2.8, "completed_hours": 30, "completed_hours_without_remedial": 30,
        "on_probation": False, "passed_grades": {}, "in_progress_codes": [],
        "retaking_failed_codes": [], "max_credits": 18, "max_hard_courses": 2,
    }
    elig = evaluate_course_eligibility(courses=courses, sections=sections, standing=standing, articles_by_num={})

    # Summer semester_type overrides term string -> min 0, max 9!
    v_sum_ok = validate_schedule_rules(chosen_sections=sections[:2], courses_by_code=cmap, standing=standing, semester_type="summer")
    assert v_sum_ok == []
    v_sum_over = validate_schedule_rules(chosen_sections=sections[:4], courses_by_code=cmap, standing=standing, semester_type="summer")
    assert any(v["rule"] == "R4" for v in v_sum_over)

    sch_sum = generate_schedules(
        eligibility=elig, courses=courses, standing=standing,
        intent={"conditions": {"target_credits": 15}, "preferences": {}},
        articles_by_num={}, semester_type="summer",
    )
    assert sch_sum["rule_min_credits"] == 0 and sch_sum["rule_max_credits"] == 9
    assert all(s["total_credits"] <= 9 for s in sch_sum["schedules"])

    # First & Second semester_type -> min 9, max 18!
    for sem in ("first", "second"):
        v_under = validate_schedule_rules(chosen_sections=sections[:2], courses_by_code=cmap, standing=standing, semester_type=sem)
        assert any(v["rule"] == "R4" for v in v_under)
        v_ok = validate_schedule_rules(chosen_sections=sections[:6], courses_by_code=cmap, standing=standing, semester_type=sem)
        assert v_ok == []
        v_over = validate_schedule_rules(chosen_sections=sections[:7], courses_by_code=cmap, standing=standing, semester_type=sem)
        assert any(v["rule"] == "R4" for v in v_over)
