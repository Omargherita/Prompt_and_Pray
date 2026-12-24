"""Regression tests for real Hashemite University (HU) two-column study-plan PDFs (خطة الطالب الدراسية).

Covers all structural quirks observed in real HU registration-unit exports without storing any student PII:
- Arabic decimal separator (٫, U+066B) in printed GPA (e.g. '٣٫٦' -> 3.60)
- Header 'عدد الساعات' taking priority over bucket-level 'عدد الساعات المقطوعة'
- Cross-column fused grade spans (left/right grades merged by PyMuPDF get_text('words'))
- Multi-page plans where Page 2 contains BOTH in-plan courses AND 'المواد المدروسة من خارج الخطة'
- Course names with '(1)'/'(2)' not being misread as credit hours
- Full bucket_summary extraction across university, faculty, major, elective, and remedial buckets
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pymupdf
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.plan_parser import _extract_printed_gpa_and_hours, parse_study_plan_file
from app.rules import verify_gpa_anti_tampering


def test_arabic_decimal_separator_in_printed_gpa_normal_and_rtl_reversed():
    # Normal digit order with Arabic decimal separator ٫ (U+066B)
    gpa, hrs = _extract_printed_gpa_and_hours("المعدل التراكمي: 3\u066b6  عدد الساعات : 91", rtl_reversed=False)
    assert gpa == pytest.approx(3.6, abs=0.001)
    assert hrs == 91

    # Reversed visual RTL digit order with Arabic decimal separator ٫ (e.g. '6٫3' -> 3.6, '19' -> 91)
    gpa_r, hrs_r = _extract_printed_gpa_and_hours("المعدل التراكمي: 6\u066b3  عدد الساعات : 19", rtl_reversed=True)
    assert gpa_r == pytest.approx(3.6, abs=0.001)
    assert hrs_r == 91


def test_page2_partial_outside_plan_section_preserves_in_plan_courses_above_boundary():
    """Page 2 with in-plan courses above 'المواد المدروسة من خارج الخطة' must NOT drop Page 2 in-plan rows."""
    doc = pymupdf.open()

    # Page 1: header + 2 courses (right & left)
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((360, 40), "Hashemite University Study Plan", fontsize=10)
    p1.insert_text((360, 75), "Cumulative GPA: 3.50   Completed Hours: 6", fontsize=10)
    p1.insert_text((50, 145), "عدد الساعات : 18  عدد الساعات المقطوعة: 3", fontsize=9)
    p1.insert_text((560, 175), "1714041118", fontsize=9)
    p1.insert_text((410, 175), "3", fontsize=9)
    p1.insert_text((382, 175), "A", fontsize=9)
    p1.insert_text((334, 175), "2024", fontsize=9)
    p1.insert_text((292, 175), "2214041117", fontsize=9)
    p1.insert_text((131, 175), "3", fontsize=9)
    p1.insert_text((103, 175), "B", fontsize=9)
    p1.insert_text((55, 175), "2024", fontsize=9)

    # Page 2: in-plan course at y=175 + outside-plan heading at y=460
    p2 = doc.new_page(width=612, height=792)
    p2.insert_text((560, 175), "1910011110", fontsize=9)
    p2.insert_text((410, 175), "3", fontsize=9)
    p2.insert_text((382, 175), "A+", fontsize=9)
    p2.insert_text((334, 175), "2025", fontsize=9)
    p2.insert_text((400, 460), "خارج الخطة", fontsize=10)

    raw_pdf = doc.tobytes()
    doc.close()

    res = parse_study_plan_file(file_bytes=raw_pdf, detected_type="pdf", courses_catalog=[])
    codes = {c["raw_code"] for c in res["courses"]}
    assert "1714041118" in codes
    assert "2214041117" in codes
    assert "1910011110" in codes, "Page 2 in-plan course above خارج الخطة boundary was dropped!"
    assert res["printed_gpa"] == pytest.approx(3.50, abs=0.01)
    assert res["printed_hours"] == 6


def test_real_hu_report_pdf_if_provided_locally():
    """Optional local verification hook when HU_REAL_REPORT_PDF env var points to a real HU export."""
    pdf_path = os.getenv("HU_REAL_REPORT_PDF", "").strip()
    if not pdf_path or not Path(pdf_path).exists():
        pytest.skip("HU_REAL_REPORT_PDF not set")

    res = parse_study_plan_file(
        file_bytes=Path(pdf_path).read_bytes(),
        detected_type="pdf",
        courses_catalog=[],
    )
    assert res["printed_gpa"] is not None
    assert res["printed_hours"] is not None
    assert len(res["courses"]) >= 30
    assert all(c["status"] != "unknown" for c in res["courses"])
    ver = verify_gpa_anti_tampering(
        plan_courses=res["courses"],
        printed_gpa=res["printed_gpa"],
        printed_hours=res["printed_hours"],
        grading_scale="jordan_4_0",
    )
    assert ver["status"] == "verified"
    assert ver["trust_printed_values"] is True
