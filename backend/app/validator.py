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


_OTHER_UNIVERSITY_MARKERS = (
    "الجامعه الاردنيه",
    "university of jordan",
    "العلوم والتكنولوجيا",
    "jordan university of science",
    "جامعه اليرموك",
    "yarmouk university",
    "الاميره سميه",
    "princess sumaya",
    "جامعه البترا",
    "university of petra",
    "البلقاء التطبيقيه",
    "al balqa",
    "جامعه مؤته",
    "mutah university",
    "جامعه فيلادلفيا",
    "philadelphia university",
    "جامعه الزرقاء",
    "zarqa university",
    "عمان الاهليه",
    "al ahliyya",
    "العلوم التطبيقيه",
    "applied science private",
    "جامعه الزيتونه",
    "zaytoonah",
    "الشرق الاوسط",
    "middle east university",
    "الجامعه الالمانيه",
    "german jordanian",
    "الحسين التقنيه",
    "al hussein technical",
    "جامعه ال البيت",
    "al al bayt",
    "جامعه الطفيله",
    "tafila technical",
    "stanford university",
    "harvard university",
    "massachusetts institute",
)

_HU_OR_BENCHMARK_MARKERS = (
    "الجامعه الهاشميه",
    "الهاشميه",
    "hashemite university",
    "hashemite",
    "نورثفيلد",
    "northfield",
)


def _check_hu_origin(all_text: str) -> tuple[bool, str]:
    """Return (is_allowed, matched_other_university).

    Rejects study plans belonging to other universities while keeping Hashemite University
    plans and official benchmark/test plans allowed.
    """
    norm = normalize_arabic(all_text)
    if any(m in norm for m in _HU_OR_BENCHMARK_MARKERS):
        return True, ""
    for other in _OTHER_UNIVERSITY_MARKERS:
        if other in norm:
            return False, other
    return True, ""


_SLOT_LABELS_AR = {
    "catalog": "دليل المواد (Catalog CSV)",
    "timetable": "الجدول الدراسي (Timetable CSV)",
    "guide": "دليل التسجيل (Registration Guide)",
    "study_plan": "الخطة الدراسية للطالب",
    "study_plan_csv": "ملف علامات/خطة بصيغة CSV",
    "unknown": "نوع ملف غير معروف",
}

_MAGIC_LABELS_AR = {
    "executable_pe": "ملف تنفيذي (Windows EXE/DLL)",
    "executable_elf": "ملف تنفيذي (Linux ELF)",
    "zip_archive": "ملف مضغوط (ZIP)",
    "html_or_script": "صفحة ويب أو نص برمجي (HTML/Script)",
    "binary_unknown": "ملف ثنائي غير مدعوم",
    "pdf": "ملف PDF",
    "png": "صورة PNG",
    "jpeg": "صورة JPEG",
    "text": "ملف نصي (CSV/Markdown)",
}


def _fail(
    *,
    stage: int,
    detected_type: str,
    error_en: str,
    error_ar: str,
    detected_slot: str | None = None,
    injection_flags: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ok": False,
        "stage": stage,
        "detected_type": detected_type,
        "error": error_en,
        "error_en": error_en,
        "error_ar": error_ar,
    }
    if detected_slot is not None:
        out["detected_slot"] = detected_slot
    if injection_flags is not None:
        out["injection_flags"] = injection_flags
    return out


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
        return _fail(
            stage=1,
            detected_type="empty",
            error_en="Uploaded file is empty. Please choose a valid non-empty file.",
            error_ar="الملف المرفوع فارغ. يُرجى اختيار ملف صالح غير فارغ.",
        )
    if len(data) > settings.MAX_UPLOAD_BYTES:
        mb = settings.MAX_UPLOAD_BYTES / (1024 * 1024)
        return _fail(
            stage=1,
            detected_type="too_large",
            error_en=f"File exceeds max allowed size ({mb:.1f} MB). Please upload a smaller file.",
            error_ar=f"حجم الملف يتجاوز الحد الأقصى المسموح به ({mb:.1f} ميجابايت). يُرجى رفع ملف أصغر.",
        )

    magic = detect_magic_type(data)
    if magic in {"executable_pe", "executable_elf", "zip_archive", "html_or_script", "binary_unknown"}:
        magic_ar = _MAGIC_LABELS_AR.get(magic, magic)
        return _fail(
            stage=1,
            detected_type=magic,
            error_en=f"Security rejection (magic bytes): detected '{magic}', not an allowed document format.",
            error_ar=f"تم رفض الملف لأسباب أمنية (فحص البايتات): تم اكتشاف {magic_ar} وهو غير مسموح به.",
        )

    slot_ar = _SLOT_LABELS_AR.get(target_slot, target_slot)
    magic_ar = _MAGIC_LABELS_AR.get(magic, magic)

    # Slot-level Stage 1 checks
    if target_slot in {"catalog", "timetable", "guide"} and magic != "text":
        return _fail(
            stage=1,
            detected_type=magic,
            error_en=f"Slot '{target_slot}' requires plain UTF-8 text/CSV/Markdown, but magic bytes indicate '{magic}'.",
            error_ar=f"خانة «{slot_ar}» تتطلب ملفاً نصياً (CSV أو Markdown)، لكن نوع الملف الفعلي هو {magic_ar}.",
        )
    if target_slot == "study_plan" and magic not in {"pdf", "png", "jpeg"}:
        return _fail(
            stage=1,
            detected_type=magic,
            error_en=f"Study plan upload requires a valid PDF, PNG, or JPEG (verified by magic bytes), got '{magic}'.",
            error_ar=f"رفع الخطة الدراسية يتطلب ملف PDF أو صورة PNG/JPEG صالحة، لكن الملف المرفوع هو {magic_ar}.",
        )

    # Stage 2: content / structure detector
    injection_flags: list[str] = []
    if magic == "text":
        text = data.decode("utf-8-sig", errors="replace")
        injection_flags = detect_prompt_injection(text)
        detected_slot, meta = _classify_text_slot(text)
        if detected_slot != target_slot:
            det_ar = _SLOT_LABELS_AR.get(detected_slot, detected_slot)
            return _fail(
                stage=2,
                detected_type=magic,
                detected_slot=detected_slot,
                injection_flags=injection_flags,
                error_en=(
                    f"Slot mismatch: you uploaded to '{target_slot}', "
                    f"but Stage 2 content detector classified this file as '{detected_slot}' ({meta.get('reason', '')})."
                ),
                error_ar=(
                    f"عدم تطابق نوع الملف: حاولت الرفع في خانة «{slot_ar}»، "
                    f"لكن فحص المحتوى أظهر أن الملف هو «{det_ar}». يُرجى رفعه في الخانة الصحيحة."
                ),
            )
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
                doc.close()
                return _fail(
                    stage=2,
                    detected_type="pdf",
                    error_en="PDF has 0 pages. Please upload a valid study plan PDF.",
                    error_ar="ملف الـ PDF لا يحتوي على أي صفحات. يُرجى رفع ملف خطة دراسية صالح.",
                )
            all_text = "\n".join(page.get_text() for page in doc[:3])
            doc.close()
        except Exception:
            return _fail(
                stage=1,
                detected_type="pdf_corrupt",
                error_en="Corrupted or unreadable PDF file. Please export a fresh copy of your study plan and try again.",
                error_ar="ملف الـ PDF تالف أو غير قابل للقراءة. يُرجى تصدير نسخة جديدة من خطتك الدراسية والمحاولة مرة أخرى.",
            )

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
                return _fail(
                    stage=2,
                    detected_type="pdf",
                    detected_slot="unrelated_pdf",
                    injection_flags=injection_flags,
                    error_en="Stage 2 rejected PDF: content does not look like a university study plan (missing course/grade/credit structure).",
                    error_ar="تم رفض ملف الـ PDF: المحتوى لا يبدو كخطة دراسية جامعية (لا يحتوي على رموز مواد أو ساعات أو تقديرات).",
                )
            hu_ok, other_uni = _check_hu_origin(all_text)
            if not hu_ok:
                return _fail(
                    stage=2,
                    detected_type="pdf",
                    detected_slot="non_hu_university",
                    injection_flags=injection_flags,
                    error_en=(
                        f"Only Hashemite University study plans are supported (detected another institution: '{other_uni}'). "
                        "Please upload your official Hashemite University study plan."
                    ),
                    error_ar=(
                        "هذا النظام مخصص لخطط الجامعة الهاشمية فقط (تم اكتشاف خطة تعود لجامعة أخرى). "
                        "يُرجى رفع خطتك الدراسية الرسمية من الجامعة الهاشمية."
                    ),
                )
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
            return _fail(
                stage=2,
                detected_type=magic,
                error_en=f"Image too small ({w}x{h}) to be a readable study plan. Please upload a clearer scan.",
                error_ar=f"أبعاد الصورة صغيرة جداً ({w}×{h}) ولا يمكن قراءة الخطة الدراسية منها. يُرجى رفع صورة أوضح.",
            )
    except Exception:
        return _fail(
            stage=1,
            detected_type="image_corrupt",
            error_en="Corrupted or unreadable image file. Please upload a valid PNG or JPEG image.",
            error_ar="ملف الصورة تالف أو غير قابل للقراءة. يُرجى رفع صورة PNG أو JPEG صالحة.",
        )

    return {
        "ok": True,
        "stage": 2,
        "detected_type": magic,
        "detected_slot": "study_plan",
        "injection_flags": injection_flags,
        "meta": {"width": w, "height": h, "filename": filename},
    }
