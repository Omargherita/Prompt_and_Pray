"""Tests for unified OCR pipeline across both pictures (PNG/JPEG) and scanned/image PDFs."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import plan_parser


def test_direct_tesseract_cli_tsv_fallback_parses_arabic_and_english_rows(monkeypatch):
    """When pytesseract isn't installed, _run_tesseract_ocr calls tesseract CLI directly (Windows/Linux safe)."""
    import shutil

    img = np.full((1000, 800, 3), 245, dtype=np.uint8)
    # Put dark synthetic text strokes so page is not classified as blank
    cv2.putText(img, "1910011100 Intro Prog 3 A 2024-1", (40, 260), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 20), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok

    fake_tsv = "\n".join([
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
        "5\t1\t1\t1\t1\t1\t20\t200\t120\t24\t95\t1910011100",
        "5\t1\t1\t1\t1\t2\t160\t200\t90\t24\t92\tبرمجة",
        "5\t1\t1\t1\t1\t3\t280\t200\t24\t24\t96\t3",
        "5\t1\t1\t1\t1\t4\t330\t200\t30\t24\t94\tب+",
        "5\t1\t1\t1\t1\t5\t390\t200\t90\t24\t93\t2024-1",
        "5\t1\t1\t1\t2\t1\t20\t620\t120\t24\t95\t1910011110",
        "5\t1\t1\t1\t2\t2\t280\t620\t24\t24\t96\t3",
        "5\t1\t1\t1\t2\t3\t330\t620\t30\t24\t94\tA-",
        "5\t1\t1\t1\t2\t4\t390\t620\t90\t24\t93\t2024-2",
    ])

    class _FakeProc:
        def __init__(self, stdout: str, returncode: int = 0):
            self.stdout = stdout
            self.returncode = returncode

    calls = []

    def _fake_run(cmd, **kw):
        calls.append((cmd, kw))
        assert kw.get("stdin") == subprocess.DEVNULL
        assert kw.get("encoding") == "utf-8"
        assert kw.get("shell") is False
        if "--list-langs" in cmd:
            return _FakeProc("List of available languages (2):\nara\neng\n")
        return _FakeProc(fake_tsv)

    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: "/usr/bin/tesseract" if name == "tesseract" else None)
    monkeypatch.setattr(subprocess, "run", _fake_run)
    monkeypatch.setattr(plan_parser, "_get_easyocr_reader", lambda: None)
    monkeypatch.setitem(sys.modules, "pytesseract", None)  # Force direct CLI TSV path

    catalog = [
        {"code": "1910011100", "name": "مقدمة في البرمجة", "credits": 3, "category": "required"},
        {"code": "1910011110", "name": "البرمجة الكينونية 1", "credits": 3, "category": "required"},
    ]
    res = plan_parser.parse_study_plan_file(file_bytes=buf.tobytes(), detected_type="png", courses_catalog=catalog)
    by_code = {c["catalog_code"]: c for c in res["courses"]}
    # Verify BOTH top row AND bottom row (>68% height!) were extracted — no bottom cropping!
    assert "1910011100" in by_code and by_code["1910011100"]["grade"] == "B+"
    assert "1910011110" in by_code and by_code["1910011110"]["grade"] == "A-"
    assert any("-l" in cmd and "ara+eng" in cmd for cmd, _ in calls)


def test_scanned_pdf_uses_ocr_and_all_8_cli_vision_fallback(monkeypatch):
    """Scanned image-only PDF dispatches to multi-page OCR and supports extended CLI agents (e.g. agy)."""
    import shutil

    # Build a 1-page image-only PDF (zero embedded text)
    img = np.full((900, 700, 3), 245, dtype=np.uint8)
    cv2.putText(img, "1910011100 3 A 2024-1", (40, 300), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (15, 15, 15), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=buf.tobytes())
    pdf_bytes = doc.tobytes()
    doc.close()

    monkeypatch.setattr(plan_parser, "_get_easyocr_reader", lambda: None)
    monkeypatch.setattr(plan_parser, "_run_tesseract_ocr", lambda crop: None)
    monkeypatch.setattr(
        plan_parser,
        "_load_active_ai_config",
        lambda: {"mode": "cli_agent", "cli_binary": "agy", "model": "gemini-helium-medium", "api_key": "", "base_url": ""},
    )

    from app import db
    monkeypatch.setattr(
        db,
        "detect_installed_cli_binaries",
        lambda: [{"name": "agy", "installed": True, "path": "/usr/local/bin/agy"}],
    )
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: "/usr/local/bin/agy" if name == "agy" else None)

    seen_cmds = []

    class _FakeProc:
        returncode = 0
        stdout = '[{"code":"1910011100","credits":3,"grade":"A","term":"2024-1"}]'

    def _fake_run(cmd, **kw):
        seen_cmds.append((cmd, kw))
        assert kw.get("stdin") == subprocess.DEVNULL
        assert kw.get("encoding") == "utf-8"
        assert kw.get("shell") is False
        return _FakeProc()

    monkeypatch.setattr(subprocess, "run", _fake_run)

    res = plan_parser.parse_study_plan_file(
        file_bytes=pdf_bytes,
        detected_type="pdf",
        courses_catalog=[{"code": "1910011100", "name": "Intro Prog", "credits": 3, "category": "required"}],
    )
    assert res["parser_method"] == "local_header_mask_plus_vision_ai_fallback"
    assert any(c["catalog_code"] == "1910011100" for c in res["courses"])
    assert seen_cmds, "Expected agy CLI Vision fallback to be invoked on scanned PDF"
    cmd0 = seen_cmds[0][0]
    assert "--output-format" in cmd0 and "text" in cmd0 and "--disable-slash-commands" in cmd0
    assert "--model" in cmd0 and "gemini-helium-medium" in cmd0
