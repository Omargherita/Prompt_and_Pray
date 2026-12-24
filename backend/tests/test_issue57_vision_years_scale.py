from __future__ import annotations

import base64
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def test_default_hu_grading_scale_is_jordan_4_0():
    from app.rules import DEFAULT_GRADING_SCALE, compute_academic_standing, verify_gpa_anti_tampering

    assert DEFAULT_GRADING_SCALE == "jordan_4_0"
    courses = [
        {"raw_code": "1910011100", "catalog_code": "1910011100", "name": "Intro", "credits": 3, "grade": "A", "status": "passed", "term": "2020-1"},
        {"raw_code": "1910011110", "catalog_code": "1910011110", "name": "OOP 1", "credits": 3, "grade": "B", "status": "passed", "term": "2029-2"},
    ]
    st = compute_academic_standing(courses)
    assert st["grading_scale"] == "jordan_4_0"
    # (3.75*3 + 3.00*3) / 6 = 3.375 -> 3.38
    assert st["gpa"] == pytest.approx(3.38, abs=0.01)

    v = verify_gpa_anti_tampering(plan_courses=courses, printed_gpa=3.38, printed_hours=6)
    assert v["status"] == "verified"
    assert v["dual_scale_comparison"]["active_scale"] == "jordan_4_0"


def test_all_plan_and_term_years_supported_without_2026_hardcoding():
    from app.data_loader import load_timetable_csv_bytes
    from app.plan_parser import _detect_pdf_rtl_reversed_digits
    from app.rules import compute_academic_standing, is_summer_term

    # Timetable with varied years (2020, 2022, 2029, 2031) & omitted term column
    tt_2022 = b"term,code,name,credits,section,days,start,end\n2022-1,1910011100,Intro,3,1,Sun,09:00,10:00\n"
    rows_22, _, _ = load_timetable_csv_bytes(tt_2022)
    assert rows_22[0]["term"] == "2022-1"

    tt_2031 = b"term,code,name,credits,section,days,start,end\n2031-S,1910011100,Intro,3,1,Sun,09:00,10:00\n"
    rows_31, _, _ = load_timetable_csv_bytes(tt_2031)
    assert rows_31[0]["term"] == "2031-S"
    assert is_summer_term(rows_31[0]["term"]) is True

    tt_no_term = b"code,name,credits,section,days,start,end\n1910011100,Intro,3,1,Sun,09:00,10:00\n"
    rows_nt, _, _ = load_timetable_csv_bytes(tt_no_term)
    assert rows_nt[0]["term"] != "2026-2"

    # Reversed-digit detector works for 2030/2031 too (0302 / 1302)
    assert _detect_pdf_rtl_reversed_digits("الفصل 0302 والقبول 1302") is True
    assert _detect_pdf_rtl_reversed_digits("Term 2020-1 and 2031-2") is False

    # Art. 12 chronological repeat across 2020-1 -> 2030-2
    st = compute_academic_standing([
        {"raw_code": "1910011100", "catalog_code": "1910011100", "name": "Intro", "credits": 3, "grade": "A", "status": "passed", "term": "2030-2"},
        {"raw_code": "1910011100", "catalog_code": "1910011100", "name": "Intro", "credits": 3, "grade": "D", "status": "passed", "term": "2020-1"},
    ])
    assert st["gpa"] == pytest.approx(3.75, abs=0.01)
    assert "1910011100" in st["repeated_codes"]


def test_rotated_low_contrast_and_noisy_scan_preprocessing():
    from app.plan_parser import _preprocess_noisy_scan, mask_header_pii_locally

    # Create a low-contrast, rotated (+4 deg), noisy synthetic scan
    img = np.full((1000, 800, 3), 215, dtype=np.uint8)
    # PII in top band (6%..15%)
    cv2.putText(img, "Student: Secret Name 2024-7777", (60, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (140, 140, 210), 2)
    for idx in range(5):
        cv2.putText(img, f"191001110{idx}  Course {idx}  3  A  2022-1", (60, 260 + idx * 55), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (150, 150, 150), 2)
    mat = cv2.getRotationMatrix2D((400, 500), 4.0, 1.0)
    rotated = cv2.warpAffine(img, mat, (800, 1000), borderValue=(215, 215, 215))
    rng = np.random.default_rng(7)
    noisy_rot = np.clip(rotated.astype(np.float32) + rng.normal(0, 14, rotated.shape), 0, 255).astype(np.uint8)

    masked = mask_header_pii_locally(noisy_rot)
    clean = _preprocess_noisy_scan(masked)
    assert clean.shape == noisy_rot.shape
    # CLAHE should expand contrast (std on text band increases vs low-contrast gray)
    assert float(np.max(clean[240:550, :]) - np.min(clean[240:550, :])) > 120


def test_vision_ai_fallback_offline_and_pii_safe_when_configured(monkeypatch):
    from app import config, plan_parser
    import httpx

    # Synthetic scan with bright red/blue PII ink in header band (y=80..120)
    img = np.full((1000, 800, 3), 245, dtype=np.uint8)
    img[80:120, 80:520] = (10, 10, 220)  # Simulated PII ink in header
    ok, buf = cv2.imencode(".png", img)
    assert ok
    png_bytes = buf.tobytes()

    catalog = [
        {"code": "1910011100", "name": "Intro Programming", "credits": 3, "category": "required"},
        {"code": "1910011110", "name": "OOP 1", "credits": 3, "category": "required"},
    ]

    # Case 1: Offline local_binary mode (no key) -> ZERO network calls + bilingual offline warning
    monkeypatch.setattr(plan_parser, "_get_easyocr_reader", lambda: None)
    monkeypatch.setattr(config.settings, "AI_MODE", "local_binary")
    called = {"net": 0}
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: called.__setitem__("net", called["net"] + 1))

    res_off = plan_parser.parse_study_plan_file(file_bytes=png_bytes, detected_type="png", courses_catalog=catalog)
    assert called["net"] == 0
    assert res_off["parser_method"] == "local_ocr_unavailable"
    assert any("Vision AI" in w for w in res_off["warnings"])
    assert any("Vision AI" in w for w in res_off["warnings_ar"])

    # Case 2: Configured Gemini Vision fallback -> receives ONLY header-masked image (ZERO PII ink!)
    monkeypatch.setattr(config.settings, "AI_MODE", "gemini")
    monkeypatch.setattr(config.settings, "GEMINI_API_KEY", "test-fake-key-only")
    captured_b64 = {}

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": '[{"code":"1910011100","credits":3,"grade":"A","term":"2022-1"},{"code":"1910011110","credits":3,"grade":"B","term":"2023-2"}]'
                        }]
                    }
                }]
            }

    def _fake_post(url, json=None, **kw):
        captured_b64["data"] = json["contents"][0]["parts"][1]["inline_data"]["data"]
        return _FakeResp()

    monkeypatch.setattr(httpx, "post", _fake_post)
    res_vis = plan_parser.parse_study_plan_file(file_bytes=png_bytes, detected_type="png", courses_catalog=catalog)
    assert res_vis["parser_method"] == "local_header_mask_plus_vision_ai_fallback"
    assert {c["catalog_code"] for c in res_vis["courses"]} == {"1910011100", "1910011110"}
    assert all(c["needs_confirmation"] is True for c in res_vis["courses"])

    # Decode the exact image sent to Vision AI and verify 100% of header PII ink was destroyed before sending!
    sent_arr = np.frombuffer(base64.b64decode(captured_b64["data"]), np.uint8)
    sent_bgr = cv2.imdecode(sent_arr, cv2.IMREAD_COLOR)
    leaked_pii = np.sum((sent_bgr[80:120, 80:520, 2] > 170) & (sent_bgr[80:120, 80:520, 0] < 70))
    assert leaked_pii == 0


def test_hu_origin_validation_rejects_other_universities_and_allows_hu():
    import pymupdf
    from app.validator import validate_upload

    def _pdf(lines: list[str]) -> bytes:
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        y = 70
        for ln in lines:
            page.insert_text((50, y), ln, fontsize=11)
            y += 22
        raw = doc.tobytes()
        doc.close()
        return raw

    # Other university study plan -> REJECTED with bilingual AR/EN error!
    other_pdf = _pdf([
        "University of Jordan - Student Study Plan",
        "1910011100   Intro Programming   3   A   2024-1",
        "Cumulative GPA: 3.50   Completed Hours: 30",
    ])
    res_other = validate_upload(filename="uj_plan.pdf", data=other_pdf, target_slot="study_plan")
    assert res_other["ok"] is False
    assert res_other["stage"] == 2
    assert res_other["detected_slot"] == "non_hu_university"
    assert "Hashemite University" in res_other["error_en"]
    assert "الجامعة الهاشمية" in res_other["error_ar"]

    # Hashemite University study plan -> ALLOWED!
    hu_pdf = _pdf([
        "The Hashemite University - Student Study Plan",
        "1910011100   Intro Programming   3   A   2024-1",
        "Cumulative GPA: 3.75   Completed Hours: 3",
    ])
    res_hu = validate_upload(filename="hu_plan.pdf", data=hu_pdf, target_slot="study_plan")
    assert res_hu["ok"] is True


def test_all_eight_special_course_statuses_end_to_end_never_miscounted():
    from app.rules import compute_academic_standing, evaluate_course_eligibility

    # All 8 special statuses in one transcript under default jordan_4_0:
    # 1. exempt (معفى) -> +3 exempt_hours, excluded from GPA
    # 2. in_progress (تدرس) -> +3 in_progress_hours, excluded from GPA & completed_hours, conditional prereq
    # 3. retaking_failed (تدرس/هـ) -> +3 in_progress_hours, counts as F (0.0) in GPA
    # 4. repeated (Art. 12: D in 2022-1 -> B+ in 2024-2) -> credits counted ONCE (+3), only B+ (3.25) in GPA
    # 5. withdrawn (W) -> excluded from GPA & completed_hours
    # 6. incomplete (I) -> excluded from GPA & completed_hours
    # 7. transfer / equivalent (T/TR/مك -> P) -> +3 passed_plan_hours, excluded from GPA
    # 8. remedial 99 (099 passed) -> +3 remedial_99_hours, excluded from GPA & passed_plan_hours, satisfies prereq
    courses = [
        {"raw_code": "121602099", "catalog_code": "121602099", "name": "إنجليزي استدراكي", "credits": 3, "grade": "EXEMPT", "status": "exempt", "term": "2022-1", "bucket": "remedial"},
        {"raw_code": "121601099", "catalog_code": "121601099", "name": "عربي استدراكي", "credits": 3, "grade": "A", "status": "passed", "term": "2022-1", "bucket": "remedial"},
        {"raw_code": "1910011100", "catalog_code": "1910011100", "name": "Intro", "credits": 3, "grade": "D", "status": "passed", "term": "2022-1", "bucket": "required"},
        {"raw_code": "1910011100", "catalog_code": "1910011100", "name": "Intro", "credits": 3, "grade": "B+", "status": "passed", "term": "2024-2", "bucket": "required"},
        {"raw_code": "1910011110", "catalog_code": "1910011110", "name": "OOP 1", "credits": 3, "grade": "IN_PROGRESS", "status": "in_progress", "term": "2025-1", "bucket": "required"},
        {"raw_code": "1910011123", "catalog_code": "1910011123", "name": "Logic", "credits": 3, "grade": "F", "status": "retaking_failed", "term": "2025-1", "bucket": "required"},
        {"raw_code": "1910011250", "catalog_code": "1910011250", "name": "Data Structures", "credits": 3, "grade": "W", "status": "withdrawn", "term": "2024-1", "bucket": "required"},
        {"raw_code": "110108101", "catalog_code": "110108101", "name": "Calc 1", "credits": 3, "grade": "I", "status": "incomplete", "term": "2024-2", "bucket": "faculty"},
        {"raw_code": "1714041118", "catalog_code": "1714041118", "equivalent_code": "8810011118", "name": "Transfer National", "credits": 3, "grade": "P", "status": "passed", "term": "2022-1", "bucket": "university"},
    ]
    st = compute_academic_standing(courses)
    # GPA courses: 1910011100 (B+ = 3.25, 3cr) + 1910011123 (retaking_failed F = 0.0, 3cr) -> 9.75 / 6 = 1.625 -> 1.62/1.63
    assert st["gpa_credits"] == 6
    assert st["gpa"] == pytest.approx(1.625, abs=0.01)
    assert st["passed_plan_hours"] == 6   # 1910011100 (3) + transfer P (3)
    assert st["exempt_hours"] == 3        # 121602099 (3)
    assert st["completed_hours"] == 9     # 6 + 3
    assert st["remedial_99_hours"] == 6   # 121602099 (3) + 121601099 (3)
    assert st["in_progress_hours"] == 6   # OOP 1 (3) + Logic retaking_failed (3)
    assert "1910011100" in st["repeated_codes"]
    assert "1910011110" in st["in_progress_codes"]
    assert "1910011123" in st["retaking_failed_codes"]
    assert "1910011250" in st["withdrawn_codes"]
    assert "110108101" in st["incomplete_codes"]
    # Remedial 099 cleared satisfies prerequisite check in evaluate_course_eligibility
    elig = evaluate_course_eligibility(
        courses=[{"code": "121601101", "name": "Arabic 101", "credits": 3, "prerequisites": "121601099", "corequisites": "", "difficulty": 1, "category": "university"}],
        sections=[{"term": "2025-2", "code": "121601101", "name": "Arabic 101", "credits": 3, "section": "1", "days": "Sun", "start_min": 540, "end_min": 600, "seats": 10, "seats_known": 1}],
        standing=st,
        articles_by_num={},
    )
    assert elig[0]["status"] == "allowed"
