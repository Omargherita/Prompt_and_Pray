"""Synthetic HU rule checks, independent of the private document bundle."""
import pytest

from app.rules import compute_academic_standing, evaluate_course_eligibility, validate_schedule_rules


@pytest.mark.parametrize("grade,points", [
    ("A+", 4), ("A", 3.75), ("A-", 3.5), ("B+", 3.25), ("B", 3), ("B-", 2.75),
    ("C+", 2.5), ("C", 2.25), ("C-", 2), ("D+", 1.75), ("D", 1.5), ("F", 0),
])
def test_jordan_scale_with_remedial_repeat(grade, points):
    rows = [
        dict(raw_code="1910011250", credits=3, grade=grade,
             status="failed" if grade == "F" else "passed"),
        dict(raw_code="121601099", credits=3, grade="F", status="failed", term="2022-1"),
        dict(raw_code="121601099", credits=3, grade="A+", status="passed", term="2022-2"),
    ]
    st = compute_academic_standing(rows, "jordan_4_0")
    assert (st["gpa"], st["gpa_credits"], st["remedial_99_hours"]) == (points, 3, 3)
    assert st["passed_plan_hours"] == (0 if grade == "F" else 3)


@pytest.mark.parametrize("status,grade,cleared", [
    ("passed", "P", True), ("exempt", "", True), ("failed", "F", False),
    ("in_progress", "", False),
])
def test_placement_requirement_in_eligibility_and_final_validation(status, grade, cleared):
    st = compute_academic_standing([
        dict(raw_code="121601099", credits=3, grade=grade, status=status)
    ], "jordan_4_0")
    assert st["gpa_credits"] == st["passed_plan_hours"] == 0
    course = dict(code="NEXT", name="Language", credits=3, prerequisites="121601099")
    section = dict(code="NEXT", term="2026-2", section="1")
    result, = evaluate_course_eligibility(courses=[course], sections=[section], standing=st,
                                          articles_by_num={})
    assert (result["status"] == "allowed") == cleared
    errors = validate_schedule_rules(chosen_sections=[section], courses_by_code={"NEXT": course},
                                      standing=st, allow_under_12_graduating=True)
    assert any(e["rule"] == "R1" for e in errors) == (not cleared)


def test_same_code_uses_selected_catalog_requirements_and_bucket():
    st = compute_academic_standing([])
    section = dict(code="1910011250", term="2026-2", section="1")
    course = dict(code=section["code"], name="Data Structures", credits=3, category="elective")

    def check(**requirements):
        result, = evaluate_course_eligibility(
            courses=[dict(course, **requirements)], sections=[section], standing=st,
            articles_by_num={}, bucket_summary={"elective": {"required": 9, "completed": 9}},
        )
        return result["rule_codes"]

    assert "BUCKET" in check()
    assert "R1" in check(prerequisites="1910011110")
    assert "R2" in check(category="required", corequisites="LAB")
    assert not check(category="required")


def test_report_preserves_fifteen_credit_university_target(monkeypatch):
    from app import plan_parser
    from app.config import settings

    report = settings.DATA_DIR / "report-sample" / "plan-report.pdf"
    if not report.exists():
        pytest.skip("Local report sample unavailable")
    original = plan_parser.pymupdf.Page.get_text

    def with_bit_target(page, *args, **kwargs):
        result = original(page, *args, **kwargs)
        if args == ("words",) and page.number == 0:
            # This layout stores the Arabic target 15 in reverse reading order.
            heading_y = next(w[1] for w in result if plan_parser.unfold_presentation_forms(w[4]) == "اختيارية")
            return [(*w[:4], "٥١", *w[5:]) if abs(w[1] - heading_y) < 2
                    and plan_parser.normalize_digits(w[4]) == "9" else w for w in result]
        return result

    monkeypatch.setattr(plan_parser.pymupdf.Page, "get_text", with_bit_target)
    parsed = plan_parser._extract_report_sample_pdf(report.read_bytes(), {})
    assert parsed["bucket_summary"]["university_elective"] == {"required": 15, "completed": 9}
