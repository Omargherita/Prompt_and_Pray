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


def test_hu_pdf_printed_gpa_and_hours_rtl_reversed_and_normal():
    from app.plan_parser import _detect_pdf_rtl_reversed_digits, _extract_printed_gpa_and_hours

    # RTL-reversed digits where decimal < 4.5 (e.g., 00.3 -> 3.00, 01.2 -> 2.10, 38.2 -> 2.83)
    txt_rev_300 = "التاريخ 6202-12-12 المعدل التراكمي: 00.3 عدد الساعات : 58"
    assert _detect_pdf_rtl_reversed_digits(txt_rev_300) is True
    gpa, hrs = _extract_printed_gpa_and_hours(txt_rev_300, True)
    assert gpa == pytest.approx(3.00, abs=0.01)
    assert hrs == 58 or hrs == 85
    assert hrs == 85

    txt_rev_210 = "التاريخ 5202-10-01 المعدل التراكمي: 01.2 عدد الساعات : 011"
    gpa2, hrs2 = _extract_printed_gpa_and_hours(txt_rev_210, True)
    assert gpa2 == pytest.approx(2.10, abs=0.01)
    assert hrs2 == 110

    # Normal (non-reversed) digits
    txt_norm = "2026-12-01 3.45 : المعدل التراكمي 79 : الساعات المعتمدة المنجزة"
    assert _detect_pdf_rtl_reversed_digits(txt_norm) is False
    gpa3, hrs3 = _extract_printed_gpa_and_hours(txt_norm, False)
    assert gpa3 == pytest.approx(3.45, abs=0.01)
    assert hrs3 == 79


def test_hu_pdf_grade_extraction_arabic_flipped_split_compound_and_latin():
    from app.arabic import normalize_grade
    from app.plan_parser import _extract_grade_token_from_row

    cases = [
        (["1910011100", "3", "+ب", "2024"], "B+", "passed"),
        (["1910011100", "3", "ب", "+", "2024"], "B+", "passed"),
        (["1910011100", "3", "-", "ا", "2024"], "A-", "passed"),
        (["1910011100", "3ب+", "2024"], "B+", "passed"),
        (["1910011100", "3", "هـ/تدرس", "2026"], "F", "retaking_failed"),
        (["1910011100", "3", "تدرس/هـ", "2026"], "F", "retaking_failed"),
        (["1910011100", "3", "منسحب", "2025"], "W", "withdrawn"),
        (["1910011100", "3", "غير", "مكتمل", "2025"], "I", "incomplete"),
        (["1910011100", "3", "TR", "2024"], "P", "passed"),
        (["1910011100", "3", "A-", "2024"], "A-", "passed"),
    ]
    for toks, exp_grade, exp_status in cases:
        raw_g = _extract_grade_token_from_row(toks, " ".join(toks))
        g_code, g_status = normalize_grade(raw_g)
        assert (g_code, g_status) == (exp_grade, exp_status), f"Failed on {toks}: got {(raw_g, g_code, g_status)}"


def test_hu_twocol_parser_keeps_non_77_hu_course_codes_without_dropping():
    import pymupdf
    from app.plan_parser import parse_study_plan_file

    # Synthetic 2-column HU report using real HU prefixes (1910011100, 2010042101, 2610011251) NOT in catalog
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=792)
    page.insert_text((40, 50), "Student Name: Test HU   University ID: 2024-5555", fontsize=10)
    page.insert_text((40, 75), "Cumulative GPA: 3.25   Completed Hours: 60   عدد الساعات المقطوعة", fontsize=10)
    page.insert_text((40, 105), "CODE   Course   Credits   Grade   Term", fontsize=10)
    # Right column (x >= 300) and left column (x < 300)
    page.insert_text((340, 160), "1910011100  3  A  2024", fontsize=10)
    page.insert_text((60, 160), "2010042101  3  B+  2025", fontsize=10)
    page.insert_text((340, 190), "2610011251  2  TR  2026", fontsize=10)
    raw_pdf = doc.tobytes()
    doc.close()

    res = parse_study_plan_file(file_bytes=raw_pdf, detected_type="pdf", courses_catalog=[])
    codes = {c["raw_code"] for c in res["courses"]}
    assert {"1910011100", "2010042101", "2610011251"}.issubset(codes)
    assert res["printed_gpa"] == pytest.approx(3.25, abs=0.01)
    assert res["warnings"] and res["warnings_ar"]
    assert all(c["needs_confirmation"] is True for c in res["courses"])


def test_scanned_pdf_multipage_ocr_extracts_all_pages_and_warns_on_truncation(monkeypatch):
    import pymupdf
    from app import plan_parser

    # Build a 2-page image-only (0 text chars) PDF
    doc2 = pymupdf.open()
    for _ in range(2):
        doc2.new_page(width=400, height=500)
    pdf2_bytes = doc2.tobytes()
    doc2.close()

    call_idx = {"n": 0}

    class _FakeMultiPageReader:
        def readtext(self, crop, detail=1, paragraph=False):
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return [
                    ([[10, 40], [110, 40], [110, 60], [10, 60]], "1910011100", 0.96),
                    ([[200, 40], [230, 40], [230, 60], [200, 60]], "A", 0.96),
                    ([[260, 40], [330, 40], [330, 60], [260, 60]], "2024-1", 0.95),
                ]
            return [
                ([[10, 40], [110, 40], [110, 60], [10, 60]], "1910011110", 0.97),
                ([[200, 40], [230, 40], [230, 60], [200, 60]], "B", 0.97),
                ([[260, 40], [330, 40], [330, 60], [260, 60]], "2024-2", 0.96),
                ([[50, 200], [250, 200], [250, 220], [50, 220]], "GPA 3.50 Hours 60", 0.95),
            ]

    monkeypatch.setattr(plan_parser, "_get_easyocr_reader", lambda: _FakeMultiPageReader())
    catalog = [
        {"code": "1910011100", "name": "Intro", "credits": 3, "category": "required"},
        {"code": "1910011110", "name": "OOP 1", "credits": 3, "category": "required"},
    ]
    res2 = plan_parser.parse_study_plan_file(file_bytes=pdf2_bytes, detected_type="pdf", courses_catalog=catalog)
    assert call_idx["n"] == 2
    assert {c["catalog_code"] for c in res2["courses"]} == {"1910011100", "1910011110"}
    assert res2["printed_gpa"] == pytest.approx(3.50, abs=0.01)
    assert res2["printed_hours"] == 60

    # Build a 14-page image-only PDF -> must cap at MAX_SCANNED_OCR_PAGES (12) and emit bilingual warning
    doc14 = pymupdf.open()
    for _ in range(14):
        doc14.new_page(width=300, height=400)
    pdf14_bytes = doc14.tobytes()
    doc14.close()

    pages_seen = {"n": 0}

    class _CountingReader:
        def readtext(self, crop, detail=1, paragraph=False):
            pages_seen["n"] += 1
            return []

    monkeypatch.setattr(plan_parser, "_get_easyocr_reader", lambda: _CountingReader())
    res14 = plan_parser.parse_study_plan_file(file_bytes=pdf14_bytes, detected_type="pdf", courses_catalog=catalog)
    assert pages_seen["n"] == plan_parser.MAX_SCANNED_OCR_PAGES == 12
    assert any("14 pages" in w and "12 pages" in w for w in res14["warnings"])
    assert any(_has_arabic(w) and "14" in w and "12" in w for w in res14["warnings_ar"])
