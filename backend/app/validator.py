from __future__ import annotations

import csv
import io
from typing import Any

from .arabic import detect_prompt_injection, normalize_arabic
from .config import settings


# Stage 1: Deterministic magic-byte signatures (never trust filename extensions or Content-Type)
MAGIC_SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpeg": (b"\xff\xd8\xff",),
}


def detect_magic_type(data: bytes) -> str:
    if not data:
        return "empty"
    # Reject obvious executables / scripts / zip bombs disguised as docs
    if data[:2] == b"MZ":
        return "executable_pe"
    if data[:4] == b"\x7fELF":
        return "executable_elf"
    if data[:4] == b"PK\x03\x04":
        return "zip_archive"

    head = data[:16]
    for kind, sigs in MAGIC_SIGNATURES.items():
        if any(head.startswith(s) for s in sigs):
            return kind

    # Check if valid UTF-8 / UTF-8-BOM text (CSV or Markdown)
    sample = data[:4096]
    if b"\x00" in sample:
        return "binary_unknown"
    try:
        text = sample.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "binary_unknown"

    stripped = text.lstrip()
    if stripped.startswith(("<!DOCTYPE", "<html", "<script", "<?php")):
        return "html_or_script"
    return "text"


def _classify_text_slot(text: str) -> tuple[str, dict[str, Any]]:
    """Stage 2 (offline local content classifier): infer real document slot from structure/content."""
    first_line = ""
    for ln in text.splitlines():
        if ln.strip():
            first_line = ln.strip()
            break

    # Try CSV header parsing
    if "," in first_line and not first_line.startswith("#"):
        try:
            reader = csv.reader(io.StringIO(text[:4096]))
            header = [h.strip().lower().lstrip("\ufeff") for h in next(reader, [])]
        except Exception:
            header = []
        hset = set(header)
        if {"section", "days"} & hset or ("start" in hset and "end" in hset):
            return "timetable", {"header": header, "reason": "Detected section/days/time columns"}
        if "prerequisites" in hset or "difficulty" in hset or ({"code", "name", "credits"}.issubset(hset) and "section" not in hset):
            return "catalog", {"header": header, "reason": "Detected catalog columns (code/name/credits/prerequisites/difficulty)"}
        if {"code", "grade"} & hset:
            return "study_plan_csv", {"header": header, "reason": "Looks like a student transcript CSV"}

    norm = normalize_arabic(text[:6000])
    if ("الماده" in norm or "article" in norm) and ("<!-- page:" in text.lower() or "دليل التسجيل" in text or "registration guide" in norm):
        return "guide", {"reason": "Detected registration guide articles and markers"}
    if "### المادة" in text or "### article" in text.lower():
        return "guide", {"reason": "Detected markdown article headings"}

    if any(k in norm for k in ["خطه الطالب", "الخطه الدراسيه", "المعدل التراكمي", "gpa", "completed hours"]):
        return "study_plan", {"reason": "Detected study plan keywords"}

    return "unknown", {"reason": "Content does not match catalog, timetable, guide, or study plan structure"}


def validate_upload(
    *,
    filename: str,
    data: bytes,
    target_slot: str,  # catalog | timetable | guide | study_plan
) -> dict[str, Any]:
    """Two-stage upload validation:
      Stage 1: deterministic magic-bytes + size + binary/script rejection
      Stage 2: local AI content/structure classifier checking slot compatibility
    """
    if not data:
        return {"ok": False, "stage": 1, "detected_type": "empty", "error": "Uploaded file is empty."}
    if len(data) > settings.MAX_UPLOAD_BYTES:
        mb = settings.MAX_UPLOAD_BYTES / (1024 * 1024)
        return {"ok": False, "stage": 1, "detected_type": "too_large", "error": f"File exceeds max allowed size ({mb:.1f} MB)."}

    magic = detect_magic_type(data)
    if magic in {"executable_pe", "executable_elf", "zip_archive", "html_or_script", "binary_unknown"}:
        return {
            "ok": False,
            "stage": 1,
            "detected_type": magic,
            "error": f"Security rejection (magic bytes): detected '{magic}', not an allowed document format.",
        }

    # Slot-level Stage 1 checks
    if target_slot in {"catalog", "timetable", "guide"} and magic != "text":
        return {
            "ok": False,
            "stage": 1,
            "detected_type": magic,
            "error": f"Slot '{target_slot}' requires plain UTF-8 text/CSV/Markdown, but magic bytes indicate '{magic}'.",
        }
    if target_slot == "study_plan" and magic not in {"pdf", "png", "jpeg"}:
        return {
            "ok": False,
            "stage": 1,
            "detected_type": magic,
            "error": f"Study plan upload requires a valid PDF, PNG, or JPEG (verified by magic bytes), got '{magic}'.",
        }

    # Stage 2: content / structure detector
    injection_flags: list[str] = []
    if magic == "text":
        text = data.decode("utf-8-sig", errors="replace")
        injection_flags = detect_prompt_injection(text)
        detected_slot, meta = _classify_text_slot(text)
        if detected_slot != target_slot:
            return {
                "ok": False,
                "stage": 2,
                "detected_type": magic,
                "detected_slot": detected_slot,
                "injection_flags": injection_flags,
                "error": (
                    f"Slot mismatch: you uploaded to '{target_slot}', "
                    f"but Stage 2 content detector classified this file as '{detected_slot}' ({meta.get('reason', '')})."
                ),
            }
        return {
            "ok": True,
            "stage": 2,
            "detected_type": magic,
            "detected_slot": detected_slot,
            "injection_flags": injection_flags,
            "meta": meta,
        }

    # For PDF/image study plans, inspect extracted text / image dimensions in Stage 2
    if magic == "pdf":
        import pymupdf

        try:
            doc = pymupdf.open(stream=data, filetype="pdf")
            if doc.page_count == 0:
                return {"ok": False, "stage": 2, "detected_type": "pdf", "error": "PDF has 0 pages."}
            all_text = "\n".join(page.get_text() for page in doc[:3])
            doc.close()
        except Exception as exc:
            return {"ok": False, "stage": 1, "detected_type": "pdf_corrupt", "error": f"Corrupted PDF: {exc}"}

        injection_flags = detect_prompt_injection(all_text)
        # Reject obviously unrelated PDFs if text layer exists and has zero academic markers
        if len(all_text.strip()) > 30:
            norm = normalize_arabic(all_text)
            has_digits_codes = any(ch.isdigit() or ch in "٠١٢٣٤٥٦٧٨٩" for ch in all_text)
            has_academic = any(
                k in norm
                for k in ["خطه", "الماده", "ماده", "الساعات", "التقدير", "العلامه", "المعدل", "code", "credits", "grade", "gpa", "study plan", "university", "جامعه"]
            )
            if not (has_digits_codes and has_academic):
                return {
                    "ok": False,
                    "stage": 2,
                    "detected_type": "pdf",
                    "detected_slot": "unrelated_pdf",
                    "injection_flags": injection_flags,
                    "error": "Stage 2 rejected PDF: content does not look like a university study plan (missing course/grade/credit structure).",
                }
        return {
            "ok": True,
            "stage": 2,
            "detected_type": "pdf",
            "detected_slot": "study_plan",
            "injection_flags": injection_flags,
            "meta": {"filename": filename},
        }

    # PNG / JPEG image verification via Pillow
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        img = Image.open(io.BytesIO(data))
        w, h = img.size
        if w < 100 or h < 100:
            return {
                "ok": False,
                "stage": 2,
                "detected_type": magic,
                "error": f"Image too small ({w}x{h}) to be a readable study plan.",
            }
    except Exception as exc:
        return {"ok": False, "stage": 1, "detected_type": "image_corrupt", "error": f"Corrupted image: {exc}"}

    return {
        "ok": True,
        "stage": 2,
        "detected_type": magic,
        "detected_slot": "study_plan",
        "injection_flags": injection_flags,
        "meta": {"width": w, "height": h, "filename": filename},
    }
