from __future__ import annotations

import csv
import io
import re
import sqlite3
from pathlib import Path
from typing import Any

from .arabic import normalize_arabic, normalize_course_name, normalize_digits


_BIDI_MARKS_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _clean_code_field(val: str | None) -> str:
    """Strip Unicode RTL/LTR bidi marks and convert Arabic-Indic digits (٠-٩) to ASCII English digits."""
    if not val:
        return ""
    return normalize_digits(_BIDI_MARKS_RE.sub("", str(val))).strip()


def parse_time_to_minutes(t: str | None) -> int | None:
    if not t:
        return None
    s = _clean_code_field(t)
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh * 60 + mm


def load_catalog_csv_bytes(raw: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse either main catalog.csv schema or report-sample/catalog.csv schema."""
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("ملف دليل المواد (Catalog CSV) لا يحتوي على صف عناوين. | Catalog CSV has no header row.")
    fields = {f.strip().lower() for f in reader.fieldnames if f}
    # Guard against timetable CSV passed directly into catalog loader
    if "section" in fields and ("days" in fields or ("start" in fields and "end" in fields)):
        raise ValueError("الملف المرفوع يبدو كجدول دراسي وليس دليل مواد. | Uploaded file looks like a timetable, not a course catalog.")
    required = {"code", "name", "credits"}
    if not required.issubset(fields):
        missing = sorted(required - fields)
        raise ValueError(f"ملف دليل المواد يفتقد أعمدة مطلوبة: {missing}. | Catalog CSV missing required columns: {missing}")

    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for i, rec in enumerate(reader, start=2):
        norm_rec = {(k or "").strip().lower(): (v or "").strip() for k, v in rec.items()}
        code = _clean_code_field(norm_rec.get("code", ""))
        if not code:
            continue
        if code in seen:
            warnings.append(f"Duplicate course code {code} on row {i} (skipped)")
            continue
        seen.add(code)
        try:
            credits = int(normalize_digits(norm_rec.get("credits", "0")))
        except ValueError:
            warnings.append(f"Invalid credits for {code} on row {i}")
            credits = 0
        try:
            year = int(normalize_digits(norm_rec.get("year", "0") or "0"))
        except ValueError:
            year = 0
        try:
            diff = int(normalize_digits(norm_rec.get("difficulty", "2") or "2"))
        except ValueError:
            diff = 2

        rows.append(
            {
                "code": code,
                "name": norm_rec.get("name", ""),
                "name_norm": normalize_arabic(norm_rec.get("name", "")),
                "credits": credits,
                "prerequisites": _clean_code_field(norm_rec.get("prerequisites", "")),
                "corequisites": _clean_code_field(norm_rec.get("corequisites", "")),
                "year": year,
                "difficulty": max(1, min(5, diff)),
                "category": norm_rec.get("category", "required") or "required",
                "notes": norm_rec.get("notes", ""),
            }
        )
    if not rows:
        raise ValueError("ملف دليل المواد لا يحتوي على أي مواد صالحة. | Catalog CSV contains zero valid course rows.")
    return rows, warnings


def load_timetable_csv_bytes(raw: bytes) -> tuple[list[dict[str, Any]], bool, list[str]]:
    """Parse either main timetable_2026-2.csv or report-sample/timetable.csv (with optional seats)."""
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("ملف الجدول الدراسي (Timetable CSV) لا يحتوي على صف عناوين. | Timetable CSV has no header row.")
    fields = {f.strip().lower() for f in reader.fieldnames if f}
    # Guard against catalog CSV uploaded into timetable slot
    if "prerequisites" in fields and "days" not in fields and "section" not in fields:
        raise ValueError("الملف المرفوع يبدو كدليل مواد وليس جدولاً دراسياً. | Uploaded file looks like a course catalog, not a timetable.")
    required = {"code", "section"}
    if not required.issubset(fields):
        missing = sorted(required - fields)
        raise ValueError(f"ملف الجدول الدراسي يفتقد أعمدة مطلوبة: {missing}. | Timetable CSV missing required columns: {missing}")

    has_seats = "seats" in fields
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for i, rec in enumerate(reader, start=2):
        norm_rec = {(k or "").strip().lower(): (v or "").strip() for k, v in rec.items()}
        code = _clean_code_field(norm_rec.get("code", ""))
        section = _clean_code_field(norm_rec.get("section", ""))
        if not code or not section:
            continue
        try:
            credits = int(normalize_digits(norm_rec.get("credits", "0") or "0"))
        except ValueError:
            credits = 0
        start_s = _clean_code_field(norm_rec.get("start", ""))
        end_s = _clean_code_field(norm_rec.get("end", ""))
        start_min = parse_time_to_minutes(start_s)
        end_min = parse_time_to_minutes(end_s)
        if start_s and end_s and (start_min is None or end_min is None or end_min <= start_min):
            warnings.append(f"Invalid time window for {code} sec {section} on row {i}")

        seats_val: int | None = None
        seats_known = 0
        if has_seats:
            raw_seats = normalize_digits(norm_rec.get("seats", "")).strip()
            if raw_seats != "":
                try:
                    seats_val = int(raw_seats)
                    seats_known = 1
                except ValueError:
                    warnings.append(f"Non-numeric seats '{raw_seats}' for {code} sec {section} on row {i}")

        rows.append(
            {
                "term": _clean_code_field(norm_rec.get("term", "")) or "current",
                "code": code,
                "name": norm_rec.get("name", ""),
                "name_norm": normalize_arabic(norm_rec.get("name", "")),
                "credits": credits,
                "section": section,
                "days": norm_rec.get("days", ""),
                "start_time": start_s,
                "end_time": end_s,
                "start_min": start_min,
                "end_min": end_min,
                "room": norm_rec.get("room", ""),
                "instructor": norm_rec.get("instructor", ""),
                "department": norm_rec.get("department", ""),
                "seats": seats_val,
                "seats_known": seats_known,
            }
        )
    if not rows:
        raise ValueError("ملف الجدول الدراسي لا يحتوي على أي شعب صالحة. | Timetable CSV contains zero valid section rows.")
    return rows, has_seats, warnings


def parse_guide_markdown(raw: bytes) -> list[dict[str, Any]]:
    """Split registration-guide.md into exact article records with page numbers and verbatim text."""
    text = raw.decode("utf-8-sig", errors="replace")
    page = 1
    chapter = ""
    articles: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None

    for line in text.splitlines():
        pm = re.match(r"<!--\s*page:\s*(\d+)\s*-->", line.strip(), re.I)
        if pm:
            page = int(pm.group(1))
            continue
        cm = re.match(r"^##\s+(.+)$", line.strip())
        if cm:
            chapter = cm.group(1).strip()
            continue
        am = re.match(r"^###\s+المادة\s+(\d+)\s*:\s*(.+)$", line.strip())
        if not am:
            # Support English article format if an admin uploads an English guide
            am = re.match(r"^###\s+Article\s+(\d+)\s*:\s*(.+)$", line.strip(), re.I)
        if am:
            if cur:
                cur["body"] = "\n".join(cur["_lines"]).strip()
                cur["body_norm"] = normalize_arabic(f"{cur['title']} {cur['body']}")
                del cur["_lines"]
                articles.append(cur)
            cur = {
                "article_number": int(am.group(1)),
                "page_number": page,
                "chapter": chapter,
                "title": line.strip().lstrip("#").strip(),
                "_lines": [],
            }
            continue
        if cur is not None:
            if line.strip():
                cur["_lines"].append(line.strip())

    if cur:
        cur["body"] = "\n".join(cur["_lines"]).strip()
        cur["body_norm"] = normalize_arabic(f"{cur['title']} {cur['body']}")
        del cur["_lines"]
        articles.append(cur)

    if not articles:
        raise ValueError("دليل التسجيل لا يحتوي على مواد نظامية قابلة للقراءة (يُتوقع '### المادة N: ...'). | Registration guide contains no recognizable articles (expected '### المادة N: ...').")
    return articles


BUNDLED_HU_GUIDE_PATH = Path(__file__).resolve().parent / "guides" / "hu_registration_guide.md"


def load_bundled_hu_guide_articles() -> list[dict[str, Any]]:
    """Load and parse the server-bundled Hashemite University registration guide (official jordan_4_0 scale)."""
    return parse_guide_markdown(BUNDLED_HU_GUIDE_PATH.read_bytes())


def replace_dataset_courses(conn: sqlite3.Connection, dataset_id: int, courses: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM courses WHERE dataset_id = ?", (dataset_id,))
    conn.executemany(
        """
        INSERT INTO courses (dataset_id, code, name, name_norm, credits, prerequisites, corequisites, year, difficulty, category, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                dataset_id,
                c["code"],
                c["name"],
                c["name_norm"],
                c["credits"],
                c["prerequisites"],
                c["corequisites"],
                c["year"],
                c["difficulty"],
                c["category"],
                c["notes"],
            )
            for c in courses
        ],
    )


def replace_dataset_sections(
    conn: sqlite3.Connection, dataset_id: int, sections: list[dict[str, Any]], has_seats: bool
) -> None:
    conn.execute("DELETE FROM sections WHERE dataset_id = ?", (dataset_id,))
    conn.executemany(
        """
        INSERT INTO sections (dataset_id, term, code, name, name_norm, credits, section, days, start_time, end_time, start_min, end_min, room, instructor, department, seats, seats_known)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                dataset_id,
                s["term"],
                s["code"],
                s["name"],
                s["name_norm"],
                s["credits"],
                s["section"],
                s["days"],
                s["start_time"],
                s["end_time"],
                s["start_min"],
                s["end_min"],
                s["room"],
                s["instructor"],
                s["department"],
                s["seats"],
                s["seats_known"],
            )
            for s in sections
        ],
    )
    term = next((s["term"] for s in sections if s.get("term")), "")
    if term:
        conn.execute("UPDATE datasets SET has_seats = ?, term = ? WHERE id = ?", (1 if has_seats else 0, term, dataset_id))
    else:
        conn.execute("UPDATE datasets SET has_seats = ? WHERE id = ?", (1 if has_seats else 0, dataset_id))


def find_same_name_different_code(
    course_name: str, course_code: str, sections: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Detect edge case #6: same/similar course offered under a different code in the timetable."""
    target_key = normalize_course_name(course_name)
    if len(target_key) < 4:
        return []
    seen_codes: set[str] = set()
    matches: list[dict[str, Any]] = []
    for s in sections:
        if s["code"] == course_code or s["code"] in seen_codes:
            continue
        sec_key = normalize_course_name(s["name"])
        if not sec_key:
            continue
        # Match exact normalized key or strong substring (avoid false positives on short terms)
        if target_key == sec_key or (len(target_key) >= 7 and (target_key in sec_key or sec_key in target_key)):
            seen_codes.add(s["code"])
            matches.append({"code": s["code"], "name": s["name"], "credits": s["credits"]})
    return matches
