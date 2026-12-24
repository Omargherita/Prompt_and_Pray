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
