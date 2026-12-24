from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import pytest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def _has_arabic(text: str) -> bool:
    return bool(_ARABIC_RE.search(text or ""))


def test_validator_errors_are_clear_and_bilingual_ar_en():
    from app.validator import validate_upload

    tiny_buf = io.BytesIO()
    Image.new("RGB", (40, 40), color=(255, 255, 255)).save(tiny_buf, format="PNG")

    cases = [
        ("empty.pdf", b"", "study_plan", "empty"),
        ("evil.pdf", b"MZ\x90\x00PE", "study_plan", "executable_pe"),
        ("wrong_slot.pdf", b"%PDF-1.4\nbody", "catalog", "pdf"),
        ("wrong_study.txt", b"code,name,credits\n1,A,3\n", "study_plan", "text"),
        ("swap.csv", b"code,name,credits,prerequisites\n101,Intro,3,\n", "timetable", "text"),
        ("corrupt.pdf", b"%PDF-1.4\nBROKEN%%EOF", "study_plan", "pdf_corrupt"),
        ("corrupt.png", b"\x89PNG\r\n\x1a\nBROKEN", "study_plan", "image_corrupt"),
        ("tiny.png", tiny_buf.getvalue(), "study_plan", "png"),
    ]
    for fname, data, slot, exp_type in cases:
        res = validate_upload(filename=fname, data=data, target_slot=slot)
        assert res["ok"] is False, fname
        assert res["detected_type"] == exp_type, fname
        assert res["error"] == res["error_en"] and len(res["error_en"]) > 10
        assert _has_arabic(res["error_ar"]), f"Missing Arabic error for {fname}: {res}"
        # No raw Python exception class jargon in user-facing error
        assert "Traceback" not in res["error_en"] and "Exception" not in res["error_en"]


def test_data_loader_value_errors_are_bilingual():
    from app.data_loader import load_catalog_csv_bytes, load_timetable_csv_bytes, parse_guide_markdown

    catalog_csv = b"code,name,credits,prerequisites\n101,Intro,3,\n"
    timetable_csv = b"code,name,credits,section,days,start,end\n101,Intro,3,1,Sun,09:00,10:00\n"

    for fn, payload in [
        (load_catalog_csv_bytes, b""),
        (load_catalog_csv_bytes, timetable_csv),
        (load_catalog_csv_bytes, b"code,name\n101,Intro\n"),
        (load_catalog_csv_bytes, b"code,name,credits\n"),
        (load_timetable_csv_bytes, b""),
        (load_timetable_csv_bytes, catalog_csv),
        (load_timetable_csv_bytes, b"code,days\n101,Sun\n"),
        (load_timetable_csv_bytes, b"code,section\n"),
        (parse_guide_markdown, b"# Just a heading\nNo articles here."),
    ]:
        with pytest.raises(ValueError) as exc_info:
            fn(payload)
        msg = str(exc_info.value)
        assert "|" in msg and _has_arabic(msg), f"Expected bilingual AR | EN error, got: {msg}"


def test_rules_violations_include_bilingual_message_ar_and_message_en():
    from app.rules import validate_schedule_rules

    courses = {
        "C1": {"code": "C1", "credits": 3, "difficulty": 4, "prerequisites": "P1", "corequisites": "CO1"},
        "C2": {"code": "C2", "credits": 3, "difficulty": 4, "prerequisites": "80CH", "corequisites": ""},
        "C3": {"code": "C3", "credits": 3, "difficulty": 4, "prerequisites": "", "corequisites": ""},
    }
    sections = [
        {"code": "C1", "section": "1", "days": "Sun", "start_min": 540, "end_min": 600, "term": "2026-2", "seats": 0, "seats_known": 1},
        {"code": "C1", "section": "2", "days": "Sun", "start_min": 599, "end_min": 660, "term": "", "seats": 5, "seats_known": 1},
        {"code": "C2", "section": "1", "days": "Mon", "start_min": 540, "end_min": 600, "term": "2026-2", "seats": 5, "seats_known": 1},
        {"code": "C3", "section": "1", "days": "Tue", "start_min": 540, "end_min": 600, "term": "2026-2", "seats": 5, "seats_known": 1},
    ]
    standing = {
        "passed_grades": {"C3": "B"},
        "in_progress_codes": [],
        "completed_hours": 30,
        "completed_hours_without_remedial": 30,
        "on_probation": True,
        "gpa": 1.5,
    }
    viols = validate_schedule_rules(chosen_sections=sections, courses_by_code=courses, standing=standing)
    rules_hit = {v["rule"] for v in viols}
    assert {"R1", "R2", "R3", "R5", "R6", "R7", "R8", "R9"}.issubset(rules_hit)
    for v in viols:
        assert v["message"] == v["message_en"] and len(v["message_en"]) > 5
        assert _has_arabic(v["message_ar"]), f"Missing Arabic violation message: {v}"


def test_scheduler_preferences_and_conditional_notes_are_bilingual():
    from app.rules import evaluate_course_eligibility
    from app.scheduler import generate_schedules

    courses = [
        {"code": "C1", "name": "Course 1", "credits": 3, "prerequisites": "PRE1", "corequisites": "", "difficulty": 2, "category": "required"},
        {"code": "C2", "name": "Course 2", "credits": 3, "prerequisites": "", "corequisites": "", "difficulty": 2, "category": "required"},
        {"code": "C3", "name": "Course 3", "credits": 3, "prerequisites": "", "corequisites": "", "difficulty": 2, "category": "required"},
    ]
    sections = [
        {"term": "2026-2", "code": "C1", "name": "Course 1", "credits": 3, "section": "1", "days": "Sun|Tue", "start_min": 540, "end_min": 630, "seats": 10, "seats_known": 1},
        {"term": "2026-2", "code": "C2", "name": "Course 2", "credits": 3, "section": "1", "days": "Mon|Wed", "start_min": 540, "end_min": 630, "seats": 10, "seats_known": 1},
        {"term": "2026-2", "code": "C3", "name": "Course 3", "credits": 3, "section": "1", "days": "Sun|Tue", "start_min": 630, "end_min": 720, "seats": 10, "seats_known": 1},
    ]
    standing = {
        "gpa": 3.0, "completed_hours": 30, "completed_hours_without_remedial": 30,
        "on_probation": False, "passed_grades": {}, "in_progress_codes": ["PRE1"],
        "retaking_failed_codes": [], "max_credits": 18, "max_hard_courses": 2,
    }
    elig = evaluate_course_eligibility(courses=courses, sections=sections, standing=standing, articles_by_num={})
    res = generate_schedules(
        eligibility=elig, courses=courses, standing=standing,
        intent={"conditions": {"target_credits": 12}, "preferences": {"free_days": ["Thu"], "prefer_start_after_min": 600}},
        articles_by_num={},
    )
    assert res["schedules"]
    top = res["schedules"][0]
    assert top["preferences_satisfied"] and all(_has_arabic(x) for x in top["preferences_satisfied_ar"])
    assert top["preferences_unsatisfied"] and all(_has_arabic(x) for x in top["preferences_unsatisfied_ar"])
    assert top["conditional_notes"] and all(_has_arabic(x) for x in top["conditional_notes_ar"])


def test_plan_parser_ocr_unavailable_returns_bilingual_questions_and_warnings(monkeypatch):
    from app import plan_parser

    buf = io.BytesIO()
    Image.new("RGB", (400, 400), color=(240, 240, 240)).save(buf, format="PNG")
    monkeypatch.setattr(plan_parser, "_get_easyocr_reader", lambda: None)

    res = plan_parser.parse_study_plan_file(file_bytes=buf.getvalue(), detected_type="png", courses_catalog=[])
    assert res["parser_method"] == "local_ocr_unavailable"
    assert res["warnings"] and all(_has_arabic(w) for w in res["warnings_ar"])
    assert res["questions"] and all(_has_arabic(q) for q in res["questions_ar"])


def test_pdf_bbox_pii_redaction_covers_name_and_id_on_all_official_layouts():
    """Regression test: deterministic PyMuPDF bbox redaction must cover 100% of student name/ID rows."""
    import pymupdf
    from app.arabic import normalize_arabic, unfold_presentation_forms
    from app.plan_parser import compute_pdf_pii_band_ratios, mask_header_pii_locally
    import cv2
    import numpy as np

    official_pdfs = [
        (REPO_ROOT / "requirements and resources" / "resources" / "plans" / "s1001-plan.pdf", ["ساره", "محمود", "2024-0457"]),
        (REPO_ROOT / "requirements and resources" / "resources" / "plans" / "s1002-plan.pdf", ["ليث", "عمران", "2023-0311"]),
        (REPO_ROOT / "requirements and resources" / "resources" / "report-sample" / "plan-report.pdf", ["ريم", "خالد", "المثال"]),
    ]
    present = [(p, tokens) for p, tokens in official_pdfs if p.exists()]
    if not present:
        pytest.skip("Official gitignored PDFs not present locally")

    for pdf_path, pii_tokens in present:
        doc = pymupdf.open(str(pdf_path))
        page = doc[0]
        page_h = float(page.rect.height)
        y1_r, y2_r = compute_pdf_pii_band_ratios(page)
        assert 0.0 <= y1_r < y2_r <= 0.30, f"{pdf_path.name}: unexpected band {y1_r}..{y2_r}"

        # Every single PII word bbox must lie completely inside [y1_r, y2_r]!
        matched_any = 0
        for x0, y0, x1, y1, txt, *_ in page.get_text("words"):
            if y0 > page_h * 0.30:
                continue
            ntxt = normalize_arabic(unfold_presentation_forms(txt))
            if any(tok in ntxt for tok in pii_tokens):
                matched_any += 1
                assert (y0 / page_h) >= y1_r, f"{pdf_path.name}: PII word '{txt}' top {y0/page_h:.3f} leaked ABOVE mask y1={y1_r}"
                assert (y1 / page_h) <= y2_r, f"{pdf_path.name}: PII word '{txt}' bottom {y1/page_h:.3f} leaked BELOW mask y2={y2_r}"
        assert matched_any >= 2, f"{pdf_path.name}: expected to find PII tokens in PDF text layer"

        # Rendered preview must have opaque dark bar covering the entire [y1_r, y2_r] band
        pix = page.get_pixmap(dpi=150)
        img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGBA2BGR if pix.n == 4 else cv2.COLOR_RGB2BGR)
        masked = mask_header_pii_locally(img_bgr, top_ratio=y2_r, y1_ratio=y1_r)
        h = masked.shape[0]
        band = masked[int(h * y1_r) : int(h * y2_r), :]
        dark_ratio = float(np.mean((band[:, :, 0] == 24) & (band[:, :, 1] == 24) & (band[:, :, 2] == 27)))
        assert dark_ratio > 0.85, f"{pdf_path.name}: redaction bar coverage too low ({dark_ratio:.2f})"
        doc.close()


def test_png_fallback_mask_covers_widened_4_5_to_17_5_band():
    import numpy as np
    from app.plan_parser import mask_header_pii_locally

    img = np.full((1000, 800, 3), 255, dtype=np.uint8)
    # Place fake PII ink at y = 60 (6% of height — previously leaked above old 9% cutoff!)
    img[55:75, 100:500] = (10, 10, 200)
    masked = mask_header_pii_locally(img)
    # 100% of PII ink at 5.5%..7.5% must be destroyed by widened 4.5%..17.5% fallback mask!
    leaked = np.sum((masked[55:75, 100:500, 2] > 170) & (masked[55:75, 100:500, 0] < 70))
    assert leaked == 0
