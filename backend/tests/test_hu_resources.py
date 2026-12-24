"""Read-only checks for the local HU bundle. OCR is opt-in and layout specific."""
import os

import cv2
import numpy as np
import pymupdf
import pytest

from app.config import settings
from app.data_loader import load_catalog_csv_bytes, load_timetable_csv_bytes

ROOT = settings.DATA_DIR / "الخطط" / "الخطط"
pytestmark = pytest.mark.skipif(not ROOT.exists(), reason="Private HU bundle unavailable")


def test_inventory_and_arabic_year_duplicates():
    expected = {"plans/2022": (12, 126), "plans/2026": (12, 126),
                "ارشادية": (6, 9), "شجرية": (6, 6)}
    for folder, (count, pages) in expected.items():
        files = list((ROOT / folder).glob("*.pdf"))
        assert len(files) == count
        total = 0
        for path in files:
            with pymupdf.open(path) as doc:
                total += len(doc)
        assert total == pages
    for pattern in ("*حاسوب *", "*معلومات حاسوبية*"):
        left, right = sorted((ROOT / "plans").glob(f"*/{pattern}.pdf"))
        assert left.read_bytes() != right.read_bytes()
        with pymupdf.open(left) as a, pymupdf.open(right) as b:
            assert len(a) == len(b) == 11
            for x, y in zip(a, b):
                assert x.get_pixmap().samples == y.get_pixmap().samples


def _table_rows(page):
    """Isolate code, credits and prerequisite columns of the English scans."""
    import pytesseract

    pix = page.get_pixmap(dpi=210, colorspace=pymupdf.csGRAY)
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    assert image.shape == (2310, 1785)
    lines = np.flatnonzero((image < 120).sum(axis=1) > 1100)
    lines = lines[lines >= 425]  # bottom of the column headings
    lines = lines[np.r_[True, np.diff(lines) > 8]]
    assert len(lines) >= 2
    strip = np.full((len(lines) * 100, 940), 255, np.uint8)
    for i, (top, bottom) in enumerate(zip(lines, lines[1:])):
        for left, right, dest in [(56, 310, 15), (805, 940, 365), (1265, 1610, 565)]:
            cell = image[top + 4:min(bottom - 3, top + 92), left:right]
            start = i * 100 + 5
            strip[start:start + len(cell), dest:dest + right - left] = cell
    data = pytesseract.image_to_data(strip, config="--psm 6", output_type=pytesseract.Output.DICT)
    rows = [["", "", ""] for _ in lines[1:]]
    for x, y, token in zip(data["left"], data["top"], data["text"]):
        if token.strip():
            rows[y // 100][0 if x < 300 else 1 if x < 550 else 2] += token + " "
    for code, credits, prerequisite in rows:
        assert code.strip().isdigit() and credits.strip().endswith(".000"), (code, credits)
        yield code.strip().lstrip("0"), int(float(credits)), prerequisite.strip()


@pytest.mark.skipif(os.getenv("HU_OCR") != "1", reason="Set HU_OCR=1 for Tesseract scan")
@pytest.mark.parametrize("major,counts", [
    ("AI", (115, 118)), ("BIT", (117, 120)), ("CIS", (119, 123)),
    ("CS", (119, 120)), ("CSE", (119, 120)), ("SE", (112, 115)),
])
def test_english_plan_tables(major, counts):
    catalog, _ = load_catalog_csv_bytes((settings.DATA_DIR / "catalog.csv").read_bytes())
    sections, _, _ = load_timetable_csv_bytes((settings.DATA_DIR / "timetable_2026-2.csv").read_bytes())
    for year, count in zip((2022, 2026), counts):
        path = ROOT / "plans" / str(year) / f"{major} plan {year}.pdf"
        with pymupdf.open(path) as doc:
            pages = {p: list(_table_rows(doc[p-1])) for p in range(2, 11)}
        courses = {code: credits for rows in pages.values() for code, credits, _ in rows}
        assert len(courses) == count
        for record in catalog + sections:
            if record["code"] in courses:
                assert courses[record["code"]] == record["credits"], (path, record["code"])
        for group, required in [([2], 18), ([6], 22), ([7, 8], 71)]:
            assert sum(cr for p in group for _, cr, _ in pages[p]) == required
        gates = {code: pre for code, _, pre in pages[6]}
        if major == "CIS" and year == 2022:
            assert gates["151001250"] == "151001111 OR 111001111"
        else:
            assert gates["1910011250"] == "1910011111"
