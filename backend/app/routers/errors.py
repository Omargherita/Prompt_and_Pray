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
    """Preserve all validator.py keys (stage, detected_slot, error, etc.) while guaranteeing error_en & error_ar."""
    out = dict(validation)
    err_en = str(out.get("error_en") or out.get("error") or "Uploaded file validation failed.")
    err_ar = str(out.get("error_ar") or fallback_ar)
    out["error"] = err_en
    out["error_en"] = err_en
    out["error_ar"] = err_ar
    default_code = (
        "unsupported_university_plan"
        if out.get("detected_slot") == "non_hu_university"
        else "upload_validation_failed"
    )
    out.setdefault("code", default_code)
    return out
