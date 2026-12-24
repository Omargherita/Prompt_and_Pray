from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def bilingual_detail(
    error_en: str,
    error_ar: str,
    *,
    code: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a backwards-compatible bilingual error payload.

    Preserves `error` (English fallback for existing clients/tests) and adds
    `error_en`, `error_ar`, and optional machine-readable `code` + extra fields.
    """
    payload: dict[str, Any] = {
        "error": error_en,
        "error_en": error_en,
        "error_ar": error_ar,
    }
    if code:
        payload["code"] = code
    if extra:
        payload.update(extra)
    return payload


def raise_bilingual_error(
    status_code: int,
    error_en: str,
    error_ar: str,
    *,
    code: str = "",
    extra: dict[str, Any] | None = None,
) -> None:
    raise HTTPException(
        status_code=status_code,
        detail=bilingual_detail(error_en, error_ar, code=code, extra=extra),
    )


def enrich_validation_error(
    validation: dict[str, Any],
    *,
    fallback_ar: str = "تعذّر قبول الملف المرفوع. يرجى التحقق من نوع الملف ومحتواه والمحاولة مرة أخرى.",
) -> dict[str, Any]:
    """Preserve all validator.py keys (stage, detected_slot, error, etc.) while guaranteeing detailed bilingual hints."""
    out = dict(validation)
    stage = out.get("stage")
    detected_slot = str(out.get("detected_slot") or "")
    err_en = str(out.get("error_en") or out.get("error") or "Uploaded file validation failed.")
    err_ar = str(out.get("error_ar") or fallback_ar)

    hint_en = str(out.get("hint_en") or "")
    hint_ar = str(out.get("hint_ar") or "")
    if not hint_en or not hint_ar:
        if detected_slot == "non_hu_university":
            hint_en = "Export your official study plan PDF directly from the Hashemite University student portal."
            hint_ar = "قم بتصدير ملف الخطة الدراسية بصيغة PDF مباشرة من بوابة الطالب في الجامعة الهاشمية."
        elif stage == 1:
            hint_en = "Upload an unmodified PDF, PNG, or JPEG study plan (max 15 MB) — renamed or executable files are blocked."
            hint_ar = "يرجى رفع ملف PDF أو صورة PNG/JPEG أصلية للخطة الدراسية (بحد أقصى 15 ميجابايت)؛ يتم رفض الملفات التنفيذية أو التي تم تغيير امتدادها."
        elif stage == 2:
            hint_en = "Make sure the file is a student study plan containing course codes and grades, not a catalog, timetable, or unrelated document."
            hint_ar = "تأكد أن الملف هو خطة دراسية للطالب تحتوي على رموز المواد وعلاماتها، وليس دليل مواد أو جدولاً دراسياً أو مستنداً آخر."
        else:
            hint_en = "Check the file format and try uploading again."
            hint_ar = "تحقق من صيغة الملف ومحتواه ثم أعد المحاولة."

    if hint_en and hint_en not in err_en:
        err_en = f"{err_en} {hint_en}".strip()
    if hint_ar and hint_ar not in err_ar:
        err_ar = f"{err_ar} {hint_ar}".strip()

    out["error"] = err_en
    out["error_en"] = err_en
    out["error_ar"] = err_ar
    out["hint_en"] = hint_en
    out["hint_ar"] = hint_ar
    default_code = (
        "unsupported_university_plan"
        if detected_slot == "non_hu_university"
        else "upload_validation_failed"
    )
    out.setdefault("code", default_code)
    return out
