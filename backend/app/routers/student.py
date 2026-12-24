from __future__ import annotations

import json
import re
from typing import Any

import pymupdf as fitz
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..ai_gateway import (
    build_conversational_schedule_reply,
    build_grounded_explanation,
    parse_student_request_local,
    strip_pii_and_log,
)
from ..arabic import normalize_arabic, normalize_digits, normalize_grade
from ..config import settings
from ..db import db_session, log_audit, utc_now
from ..plan_parser import parse_study_plan_file, save_redacted_preview
from ..rag import load_articles_map, retrieve_guide
from ..rules import compute_academic_standing, evaluate_course_eligibility, verify_gpa_anti_tampering
from ..scheduler import generate_schedules
from ..security import enforce_student_ownership, get_current_user, require_student, safe_sha256
from ..validator import validate_upload
from .errors import enrich_validation_error, raise_bilingual_error

router = APIRouter(prefix="/api/student", tags=["student"])


_OTHER_UNIVERSITY_PATTERNS = [
    re.compile(r"university\s+of\s+jordan|الجامعة\s+الأردنية|الجامعه\s+الاردنيه", re.I),
    re.compile(r"yarmouk\s+university|جامعة\s+اليرموك|جامعه\s+اليرموك", re.I),
    re.compile(r"jordan\s+university\s+of\s+science\s+and\s+technology|جامعة\s+العلوم\s+والتكنولوجيا|جامعه\s+العلوم\s+والتكنولوجيا", re.I),
    re.compile(r"al-?balqa\s+applied\s+university|جامعة\s+البلقاء|جامعه\s+البلقاء", re.I),
    re.compile(r"mutah\s+university|جامعة\s+مؤتة|جامعه\s+مؤته", re.I),
    re.compile(r"princess\s+sumaya|جامعة\s+الأميرة\s+سمية|جامعه\s+الاميره\s+سميه", re.I),
    re.compile(r"german\s+jordanian\s+university|الجامعة\s+الألمانية\s+الأردنية|الجامعه\s+الالمانيه\s+الاردنيه", re.I),
    re.compile(r"al\s+al-?bayt\s+university|جامعة\s+آل\s+البيت|جامعه\s+ال\s+البيت", re.I),
    re.compile(r"philadelphia\s+university|جامعة\s+فيلادلفيا|جامعه\s+فيلادلفيا", re.I),
    re.compile(r"applied\s+science\s+private\s+university|جامعة\s+العلوم\s+التطبيقية|جامعه\s+العلوم\s+التطبيقيه", re.I),
    re.compile(r"stanford\s+university|harvard\s+university|massachusetts\s+institute\s+of\s+technology", re.I),
]
_HU_ORIGIN_RE = re.compile(r"hashemite\s+university|الجامعة\s+الهاشمية|الجامعه\s+الهاشميه|\bhu\.edu\.jo\b", re.I)
_NORTHFIELD_RE = re.compile(r"northfield\s+university|جامعة\s+نورثفيلد|جامعه\s+نورثفيلد", re.I)


def _extract_pdf_raw_text(raw: bytes) -> str:
    try:
        doc = fitz.open(stream=raw, filetype="pdf")
        try:
            return "\n".join(page.get_text("text") or "" for page in doc)
        finally:
            doc.close()
    except Exception:
        return ""


def _validate_hu_university_origin(pdf_text: str, detected_type: str) -> None:
    """Reject study plans clearly belonging to other universities with a detailed bilingual AR/EN error."""
    if detected_type != "pdf" or not pdf_text.strip():
        return
    norm_txt = normalize_arabic(pdf_text)
    if _HU_ORIGIN_RE.search(pdf_text) or _HU_ORIGIN_RE.search(norm_txt):
        return
    for pat in _OTHER_UNIVERSITY_PATTERNS:
        if pat.search(pdf_text) or pat.search(norm_txt):
            raise_bilingual_error(
                400,
                "This document appears to belong to another university. Only Hashemite University (HU) study plans are accepted. Export your official study plan PDF directly from the HU student portal.",
                "يبدو أن هذا الملف يعود لجامعة أخرى. يُسمح فقط برفع الخطط الدراسية الصادرة عن الجامعة الهاشمية. قم بتصدير خطتك الدراسية بصيغة PDF مباشرة من بوابة الطالب في الجامعة الهاشمية.",
                code="unsupported_university_plan",
                extra={"ok": False, "stage": 2},
            )
    if not settings.ENABLE_DEMO_ACCOUNTS and (_NORTHFIELD_RE.search(pdf_text) or _NORTHFIELD_RE.search(norm_txt)):
        raise_bilingual_error(
            400,
            "This document belongs to a non-HU demo template. Only official Hashemite University (HU) study plans are accepted.",
            "هذا الملف يعود لنموذج تجريبي غير تابع للجامعة الهاشمية. يُسمح فقط برفع الخطط الدراسية الرسمية للجامعة الهاشمية.",
            code="unsupported_university_plan",
            extra={"ok": False, "stage": 2},
        )


def _rebind_parsed_courses_to_catalog(
    courses: list[dict[str, Any]],
    catalog_rows: list[dict[str, Any]],
) -> None:
    """Re-match already-parsed courses against a winning dataset's catalog in memory (avoids re-running OCR/PDF parsing)."""
    cat_by_code = {str(r["code"]).strip(): r for r in catalog_rows}
    for c in courses:
        raw_code = str(c.get("raw_code") or c.get("catalog_code") or "").strip()
        hit = cat_by_code.get(raw_code)
        if hit:
            c["catalog_code"] = hit["code"]
            if not c.get("name") or c.get("name") == raw_code:
                c["name"] = hit["name"]
            if not c.get("credits"):
                c["credits"] = int(hit["credits"] or 0)
            if not c.get("bucket"):
                c["bucket"] = hit.get("category") or ""


def _score_codes_against_datasets(conn, candidate_codes: set[str], user: dict[str, Any]) -> tuple[int, int]:
    """Return (best_dataset_id, matched_code_count) across all active datasets."""
    datasets = conn.execute(
        "SELECT id, is_default FROM datasets WHERE is_active = 1 ORDER BY is_default DESC, id ASC"
    ).fetchall()
    if not datasets:
        return _resolve_dataset_id(conn, user, None), 0

    by_ds: dict[int, set[str]] = {int(d["id"]): set() for d in datasets}
    for row in conn.execute("SELECT dataset_id, code FROM courses").fetchall():
        ds_id = int(row["dataset_id"])
        if ds_id in by_ds:
            by_ds[ds_id].add(str(row["code"]).strip())

    best_ds = None
    best_hits = 0
    for d in datasets:
        ds_id = int(d["id"])
        hits = len(candidate_codes & by_ds[ds_id])
        if hits > best_hits:
            best_hits = hits
            best_ds = ds_id

    if best_ds is not None and best_hits > 0:
        return best_ds, best_hits
    return _resolve_dataset_id(conn, user, None), 0


def _auto_detect_dataset_id(
    conn,
    *,
    pdf_text: str,
    detected_type: str,
    user: dict[str, Any],
    requested_ds: int | None,
) -> tuple[int, int]:
    if requested_ds:
        return _resolve_dataset_id(conn, user, requested_ds), 0
    if detected_type == "pdf" and pdf_text:
        codes = set(re.findall(r"\b\d{6,11}\b", normalize_digits(pdf_text)))
        if codes:
            return _score_codes_against_datasets(conn, codes, user)
    return _resolve_dataset_id(conn, user, None), 0


def _resolve_scheduling_dataset_id(
    conn,
    user: dict[str, Any],
    requested_ds: int | None,
    plan_dataset_id: int | None,
) -> int:
    """Resolve active semester dataset for eligibility/scheduling:
    requested dataset_id -> student active_dataset_id -> Admin default active semester -> plan dataset_id.
    """
    if requested_ds:
        row = conn.execute("SELECT id FROM datasets WHERE id = ?", (requested_ds,)).fetchone()
        if row:
            return int(row["id"])
    if user.get("active_dataset_id"):
        row = conn.execute("SELECT id FROM datasets WHERE id = ? AND is_active = 1", (user["active_dataset_id"],)).fetchone()
        if row:
            return int(row["id"])
    row = conn.execute("SELECT id FROM datasets WHERE is_default = 1 AND is_active = 1 LIMIT 1").fetchone()
    if row:
        return int(row["id"])
    if plan_dataset_id:
        row = conn.execute("SELECT id FROM datasets WHERE id = ?", (plan_dataset_id,)).fetchone()
        if row:
            return int(row["id"])
    return _resolve_dataset_id(conn, user, None)


def _resolve_dataset_id(conn, user: dict[str, Any], requested_ds: int | None = None) -> int:
    if requested_ds:
        row = conn.execute("SELECT id FROM datasets WHERE id = ?", (requested_ds,)).fetchone()
        if row:
            return int(row["id"])
    if user.get("active_dataset_id"):
        row = conn.execute("SELECT id FROM datasets WHERE id = ?", (user["active_dataset_id"],)).fetchone()
        if row:
            return int(row["id"])
    row = conn.execute("SELECT id FROM datasets WHERE is_default = 1 LIMIT 1").fetchone()
    if not row:
        row = conn.execute("SELECT id FROM datasets ORDER BY id ASC LIMIT 1").fetchone()
    if not row:
        raise_bilingual_error(
            400,
            "No registration dataset is currently loaded. Please contact the Registration Admin.",
            "لا توجد مجموعة بيانات تسجيل محمّلة حالياً. يرجى التواصل مع مشرف التسجيل.",
            code="no_dataset_loaded",
        )
    return int(row["id"])


def _unpack_bilingual_list(raw_json: str | None) -> tuple[list[str], list[str]]:
    """Decode either legacy JSON list or {'en': [...], 'ar': [...]} object into (en_list, ar_list)."""
    parsed = json.loads(raw_json or "[]")
    if isinstance(parsed, dict):
        en_list = [str(x) for x in (parsed.get("en") or [])]
        ar_list = [str(x) for x in (parsed.get("ar") or [])]
        return en_list, ar_list
    if isinstance(parsed, list):
        items = [str(x) for x in parsed]
        return items, list(items)
    return [], []


def _load_plan_full(conn, plan_row: Any) -> dict[str, Any]:
    plan = dict(plan_row)
    questions_en, questions_ar = _unpack_bilingual_list(plan.pop("questions_json", "[]"))
    warnings_en, warnings_ar = _unpack_bilingual_list(plan.pop("warnings_json", "[]"))
    plan["questions"] = questions_en
    plan["questions_en"] = questions_en
    plan["questions_ar"] = questions_ar
    plan["warnings"] = warnings_en
    plan["warnings_en"] = warnings_en
    plan["warnings_ar"] = warnings_ar
    plan["bucket_summary"] = json.loads(plan.pop("bucket_summary_json") or "{}")
    plan["injection_flags"] = json.loads(plan.pop("injection_flags_json") or "[]")
    courses = [
        dict(r)
        for r in conn.execute("SELECT * FROM plan_courses WHERE plan_id = ? ORDER BY id ASC", (plan["id"],)).fetchall()
    ]
    plan["courses"] = courses
    plan["standing_detail"] = compute_academic_standing(courses)
    plan["gpa_verification"] = verify_gpa_anti_tampering(
        plan_courses=courses,
        printed_gpa=plan.get("printed_gpa"),
        printed_hours=plan.get("printed_hours"),
        grading_scale="jordan_4_0",
        gpa_tolerance=0.01,
        hours_tolerance=0,
    )
    return plan


def _get_confirmed_plan(conn, student_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM study_plans WHERE student_id = ? AND status = 'confirmed' ORDER BY confirmed_at DESC, id DESC LIMIT 1",
        (student_id,),
    ).fetchone()
    return _load_plan_full(conn, row) if row else None


class ConfirmCourseItem(BaseModel):
    id: int | None = None
    raw_code: str = ""
    catalog_code: str = ""
    equivalent_code: str = ""
    name: str = ""
    credits: int = 0
    grade: str = ""
    status: str = "passed"
    term: str = ""
    bucket: str = ""
    include_in_kb: bool = True


class ConfirmPlanRequest(BaseModel):
    courses: list[ConfirmCourseItem]


class ScheduleChatTurn(BaseModel):
    role: str = "user"
    text: str = ""


class ScheduleRequest(BaseModel):
    prompt: str = Field(min_length=1)
    lang: str = "ar"
    dataset_id: int | None = None
    history: list[ScheduleChatTurn] = Field(default_factory=list)


class WhatIfRequest(BaseModel):
    postpone_or_fail_codes: list[str]


class AskGuideRequest(BaseModel):
    question: str = Field(min_length=1)
    dataset_id: int | None = None


class SwitchDatasetRequest(BaseModel):
    dataset_id: int


class AdvisorReviewRequest(BaseModel):
    schedule_id: int | None = None
    requested_credits: int = 18
    reason: str = ""


class SubmitRatingRequest(BaseModel):
    session_id: int
    rating: int = Field(ge=1, le=5)
    description: str = ""


@router.get("/datasets")
def student_list_datasets(user: dict = Depends(require_student)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, slug, label_en, label_ar, term, semester_type, is_default, has_seats FROM datasets WHERE is_active = 1 ORDER BY is_default DESC, id ASC"
        ).fetchall()
    return {"datasets": [dict(r) for r in rows], "active_dataset_id": user.get("active_dataset_id")}


@router.post("/dataset/select")
def select_student_dataset(body: SwitchDatasetRequest, user: dict = Depends(require_student)):
    with db_session() as conn:
        row = conn.execute("SELECT id FROM datasets WHERE id = ?", (body.dataset_id,)).fetchone()
        if not row:
            raise_bilingual_error(
                404,
                f"Dataset #{body.dataset_id} was not found.",
                f"مجموعة البيانات رقم #{body.dataset_id} غير موجودة.",
                code="dataset_not_found",
            )
        conn.execute("UPDATE users SET active_dataset_id = ? WHERE id = ?", (body.dataset_id, user["id"]))
    return {"ok": True, "active_dataset_id": body.dataset_id}


@router.post("/plans/upload")
async def upload_study_plan(
    dataset_id: int | None = Form(None),
    file: UploadFile = File(...),
    student: dict = Depends(require_student),
):
    """Upload PDF/image study plan: magic-bytes -> Stage 2 classifier -> local header PII masking -> parser.
    Nothing enters the confirmed student KB until the student explicitly confirms!
    """
    raw = await file.read()
    filename = file.filename or "plan.pdf"
    validation = validate_upload(filename=filename, data=raw, target_slot="study_plan")
    if not validation["ok"]:
        with db_session() as conn:
            log_audit(
                conn, actor_id=student["id"], actor_role="student",
                action="upload_plan_rejected", status="rejected",
                detail={"filename": filename, "validation": validation},
            )
        raise HTTPException(status_code=400, detail=enrich_validation_error(validation))

    sha = safe_sha256(raw)
    # Extract PDF text at most once for both HU-origin check and dataset auto-detection
    pdf_text = _extract_pdf_raw_text(raw) if validation["detected_type"] == "pdf" else ""
    _validate_hu_university_origin(pdf_text, validation["detected_type"])

    with db_session() as conn:
        ds_id, matched_codes = _auto_detect_dataset_id(
            conn, pdf_text=pdf_text, detected_type=validation["detected_type"], user=student, requested_ds=dataset_id
        )
        catalog_rows = [dict(r) for r in conn.execute("SELECT * FROM courses WHERE dataset_id = ?", (ds_id,)).fetchall()]

        # Mandatory PII strip audit record (no student name/ID sent to any AI!)
        strip_pii_and_log(
            conn,
            student=student,
            purpose="parse_study_plan_header_masked",
            raw_text=f"Uploaded study plan file '{filename}' ({validation['detected_type']}, {len(raw)} bytes) — top header region masked locally before OCR/parsing.",
            extra_payload={"dataset_id": ds_id, "magic_type": validation["detected_type"]},
        )

        try:
            parsed = parse_study_plan_file(
                file_bytes=raw,
                detected_type=validation["detected_type"],
                courses_catalog=catalog_rows,
            )
        except Exception:
            log_audit(
                conn,
                actor_id=student["id"],
                actor_role="student",
                action="upload_plan_parse_failed",
                status="rejected",
                detail={"filename": filename, "detected_type": validation["detected_type"]},
            )
            raise_bilingual_error(
                400,
                f"Could not read the uploaded study plan ({validation['detected_type']}). Please upload a clearer PDF or high-resolution image exported from the HU student portal.",
                f"تعذّرت قراءة ملف الخطة الدراسية ({validation['detected_type']}). يرجى رفع ملف PDF أصلي من بوابة الطالب أو صورة أوضح عالية الدقة.",
                code="plan_parse_failed",
                extra={"ok": False, "stage": 2, "detected_type": validation["detected_type"]},
            )

        # If no explicit dataset_id was supplied and parsed codes match another active dataset better (e.g. scanned PNG),
        # re-bind courses in memory without re-running expensive OCR/PDF parsing!
        if dataset_id is None and parsed.get("courses"):
            parsed_codes = {
                str(c.get("raw_code") or c.get("catalog_code") or "").strip()
                for c in parsed["courses"]
                if (c.get("raw_code") or c.get("catalog_code"))
            }
            better_ds, better_hits = _score_codes_against_datasets(conn, parsed_codes, student)
            if better_hits > matched_codes and better_ds != ds_id:
                ds_id = better_ds
                matched_codes = better_hits
                catalog_rows = [dict(r) for r in conn.execute("SELECT * FROM courses WHERE dataset_id = ?", (ds_id,)).fetchall()]
                _rebind_parsed_courses_to_catalog(parsed["courses"], catalog_rows)
        ds_meta = conn.execute("SELECT id, slug, label_en, label_ar, term, semester_type FROM datasets WHERE id = ?", (ds_id,)).fetchone()
        standing = compute_academic_standing(parsed["courses"])

        # Anti-tampering GPA verification (OWASP A08:2025) — reject printed value on >0.01 GPA or >=1 hr delta
        verifier = verify_gpa_anti_tampering(
            plan_courses=parsed["courses"],
            printed_gpa=parsed["printed_gpa"],
            printed_hours=parsed["printed_hours"],
            grading_scale="jordan_4_0",
            gpa_tolerance=0.01,
            hours_tolerance=0,
        )
        questions = list(parsed.get("questions") or [])
        questions_ar = list(parsed.get("questions_ar") or [])
        warnings_en = list(parsed.get("warnings") or [])
        warnings_ar = list(parsed.get("warnings_ar") or [])
        if verifier["status"] == "suspected_tampering_or_ocr_error":
            questions.append(verifier["summary_en"])
            questions_ar.append(verifier["summary_ar"])
            log_audit(
                conn, actor_id=student["id"], actor_role="student",
                action="suspected_gpa_tampering", resource_type="study_plan",
                status="alert",
                detail={
                    "gpa_delta": verifier["comparison"]["gpa_delta"],
                    "hours_delta": verifier["comparison"]["hours_delta"],
                },
            )
        all_injections = sorted(set((validation.get("injection_flags") or []) + (parsed.get("injection_flags") or [])))
        if all_injections:
            questions.append(
                f"Security notice: ignored untrusted instruction-like text found inside file ({', '.join(all_injections)})."
            )
            questions_ar.append(
                f"تنبيه أمني: تم تجاهل نص يشبه التعليمات داخل الملف ومعاملته كبيانات غير موثوقة ({', '.join(all_injections)})."
            )

        # Save redacted preview image & isolated raw upload (non-executable .dat)
        stored_name = f"s{student['id']}_{sha[:12]}.dat"
        (settings.UPLOAD_DIR / stored_name).write_bytes(raw)
        masked_name = f"redacted_s{student['id']}_{sha[:12]}.png"
        save_redacted_preview(parsed["masked_bgr"], settings.UPLOAD_DIR / masked_name)

        cur = conn.execute(
            """
            INSERT INTO study_plans (
                student_id, dataset_id, original_filename, stored_filename, file_mime, file_sha256,
                status, header_redacted_image, parser_method, printed_gpa, printed_hours, plan_total_hours,
                computed_gpa, computed_completed_hours, computed_passed_plan_hours, computed_exempt_hours,
                computed_in_progress_hours, standing, questions_json, warnings_json, bucket_summary_json,
                injection_flags_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending_confirmation', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student["id"], ds_id, filename, stored_name, file.content_type or "", sha,
                masked_name, parsed["parser_method"], parsed["printed_gpa"], parsed["printed_hours"], parsed["plan_total_hours"],
                standing["gpa"], standing["completed_hours"], standing["passed_plan_hours"], standing["exempt_hours"],
                standing["in_progress_hours"], standing["standing"],
                json.dumps({"en": questions, "ar": questions_ar}, ensure_ascii=False),
                json.dumps({"en": warnings_en, "ar": warnings_ar}, ensure_ascii=False),
                json.dumps(parsed["bucket_summary"], ensure_ascii=False),
                json.dumps(all_injections, ensure_ascii=False),
                utc_now(),
            ),
        )
        plan_id = int(cur.lastrowid)
        conn.executemany(
            """
            INSERT INTO plan_courses (plan_id, raw_code, catalog_code, equivalent_code, name, credits, grade, status, term, bucket, confidence, needs_confirmation, note, include_in_kb)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    plan_id, c["raw_code"], c["catalog_code"], c["equivalent_code"], c["name"],
                    c["credits"], c["grade"], c["status"], c["term"], c["bucket"],
                    c["confidence"], 1 if c["needs_confirmation"] else 0, c["note"], 1,
                )
                for c in parsed["courses"]
            ],
        )
        log_audit(conn, actor_id=student["id"], actor_role="student", action="upload_plan_pending", resource_type="study_plan", resource_id=str(plan_id))
        plan_row = conn.execute("SELECT * FROM study_plans WHERE id = ?", (plan_id,)).fetchone()
        return {
            "plan": _load_plan_full(conn, plan_row),
            "validation": validation,
            "auto_detected_dataset": {
                **dict(ds_meta),
                "matched_courses": matched_codes,
            } if ds_meta else None,
        }


@router.get("/plans")
def list_my_plans(student: dict = Depends(require_student)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM study_plans WHERE student_id = ? AND status != 'deleted' ORDER BY id DESC",
            (student["id"],),
        ).fetchall()
        return {"plans": [_load_plan_full(conn, r) for r in rows]}


@router.get("/plans/{plan_id}/redacted-preview")
def get_redacted_preview(plan_id: int, user: dict = Depends(get_current_user)):
    """Serve ONLY the header-redacted PNG preview (never raw untrusted upload)."""
    with db_session() as conn:
        row = conn.execute("SELECT student_id, header_redacted_image FROM study_plans WHERE id = ? AND status != 'deleted'", (plan_id,)).fetchone()
    if not row:
        raise_bilingual_error(
            404,
            f"Study plan #{plan_id} was not found.",
            f"الخطة الدراسية رقم #{plan_id} غير موجودة.",
            code="plan_not_found",
        )
    enforce_student_ownership(user, int(row["student_id"]), "study_plan_preview", plan_id)
    fname = row["header_redacted_image"]
    if not fname:
        raise_bilingual_error(
            404,
            "No redacted header preview is available for this study plan.",
            "لا تتوفر معاينة محجوبة الترويسة لهذه الخطة الدراسية.",
            code="preview_not_available",
        )
    path = settings.UPLOAD_DIR / fname
    if not path.exists():
        raise_bilingual_error(
            404,
            "The redacted preview image file could not be found. Please re-upload your study plan.",
            "تعذّر العثور على ملف المعاينة المحجوبة. يرجى إعادة رفع خطتك الدراسية.",
            code="preview_file_missing",
        )
    return FileResponse(path, media_type="image/png")


@router.post("/plans/{plan_id}/confirm")
def confirm_study_plan(plan_id: int, body: ConfirmPlanRequest, student: dict = Depends(require_student)):
    """Student confirms/edits parsed courses before they enter their Knowledge Base."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM study_plans WHERE id = ? AND status != 'deleted'", (plan_id,)).fetchone()
        if not row:
            raise_bilingual_error(
                404,
                f"Study plan #{plan_id} was not found.",
                f"الخطة الدراسية رقم #{plan_id} غير موجودة.",
                code="plan_not_found",
            )
        enforce_student_ownership(student, int(row["student_id"]), "study_plan", plan_id)

        ds_id = int(row["dataset_id"])
        cat_map = {r["code"]: dict(r) for r in conn.execute("SELECT * FROM courses WHERE dataset_id = ?", (ds_id,)).fetchall()}

        # Replace plan courses with student-confirmed values
        conn.execute("DELETE FROM plan_courses WHERE plan_id = ?", (plan_id,))
        clean_rows: list[dict[str, Any]] = []
        for item in body.courses:
            g_code, g_status = normalize_grade(item.grade)
            if item.status in {"in_progress", "retaking_failed", "exempt", "withdrawn", "incomplete", "passed", "failed"} and not item.grade:
                g_status = item.status
            if item.status == "retaking_failed":
                g_status = "retaking_failed"
                g_code = "F"
            code = item.catalog_code.strip() or (item.raw_code.strip() if item.raw_code.strip() in cat_map else "")
            cr = item.credits or (int(cat_map[code]["credits"]) if code in cat_map else 0)
            name = item.name or (cat_map[code]["name"] if code in cat_map else item.raw_code)
            clean_rows.append(
                {
                    "raw_code": item.raw_code.strip() or code,
                    "catalog_code": code,
                    "equivalent_code": item.equivalent_code.strip(),
                    "name": name,
                    "credits": cr,
                    "grade": g_code,
                    "status": g_status,
                    "term": item.term.strip(),
                    "bucket": item.bucket or (cat_map[code]["category"] if code in cat_map else ""),
                    "include_in_kb": 1 if item.include_in_kb else 0,
                }
            )
        conn.executemany(
            """
            INSERT INTO plan_courses (plan_id, raw_code, catalog_code, equivalent_code, name, credits, grade, status, term, bucket, confidence, needs_confirmation, note, include_in_kb)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1.0, 0, 'Confirmed by student', ?)
            """,
            [
                (plan_id, c["raw_code"], c["catalog_code"], c["equivalent_code"], c["name"], c["credits"], c["grade"], c["status"], c["term"], c["bucket"], c["include_in_kb"])
                for c in clean_rows
            ],
        )

        standing = compute_academic_standing(clean_rows)
        conn.execute(
            """
            UPDATE study_plans
            SET status = 'confirmed',
                computed_gpa = ?,
                computed_completed_hours = ?,
                computed_passed_plan_hours = ?,
                computed_exempt_hours = ?,
                computed_in_progress_hours = ?,
                standing = ?,
                confirmed_at = ?
            WHERE id = ?
            """,
            (standing["gpa"], standing["completed_hours"], standing["passed_plan_hours"], standing["exempt_hours"], standing["in_progress_hours"], standing["standing"], utc_now(), plan_id),
        )
        # Align student active dataset with confirmed plan's dataset
        conn.execute("UPDATE users SET active_dataset_id = ? WHERE id = ?", (ds_id, student["id"]))
        log_audit(conn, actor_id=student["id"], actor_role="student", action="confirm_study_plan", resource_type="study_plan", resource_id=str(plan_id))
        updated = conn.execute("SELECT * FROM study_plans WHERE id = ?", (plan_id,)).fetchone()
        return {"plan": _load_plan_full(conn, updated)}


@router.get("/plans/{plan_id}/verify-gpa")
def verify_plan_gpa(plan_id: int, scale: str = "jordan_4_0", user: dict = Depends(get_current_user)):
    """Deterministic Anti-Tampering GPA Verifier with default HU jordan_4_0 scale (northfield_4_0 optional)."""
    if scale not in {"northfield_4_0", "jordan_4_0"}:
        raise_bilingual_error(
            400,
            "Unsupported grading scale. Choose 'northfield_4_0' or 'jordan_4_0'.",
            "سلم العلامات غير مدعوم. يرجى اختيار 'northfield_4_0' أو 'jordan_4_0'.",
            code="invalid_grading_scale",
        )
    with db_session() as conn:
        row = conn.execute("SELECT * FROM study_plans WHERE id = ? AND status != 'deleted'", (plan_id,)).fetchone()
        if not row:
            raise_bilingual_error(
                404,
                f"Study plan #{plan_id} was not found.",
                f"الخطة الدراسية رقم #{plan_id} غير موجودة.",
                code="plan_not_found",
            )
        enforce_student_ownership(user, int(row["student_id"]), "study_plan_verify", plan_id)
        courses = [dict(r) for r in conn.execute("SELECT * FROM plan_courses WHERE plan_id = ? ORDER BY id ASC", (plan_id,)).fetchall()]
    return verify_gpa_anti_tampering(
        plan_courses=courses,
        printed_gpa=row["printed_gpa"],
        printed_hours=row["printed_hours"],
        grading_scale=scale,
        gpa_tolerance=0.01,
        hours_tolerance=0,
    )


@router.delete("/plans/{plan_id}")
def delete_study_plan(plan_id: int, student: dict = Depends(require_student)):
    """Article 20: student right to delete their uploaded study plan at any time."""
    with db_session() as conn:
        row = conn.execute("SELECT student_id, stored_filename, header_redacted_image FROM study_plans WHERE id = ?", (plan_id,)).fetchone()
        if not row:
            raise_bilingual_error(
                404,
                f"Study plan #{plan_id} was not found.",
                f"الخطة الدراسية رقم #{plan_id} غير موجودة.",
                code="plan_not_found",
            )
        enforce_student_ownership(student, int(row["student_id"]), "study_plan", plan_id)
        conn.execute("UPDATE study_plans SET status = 'deleted' WHERE id = ?", (plan_id,))
        for col in ("stored_filename", "header_redacted_image"):
            fn = row[col]
            if fn and (settings.UPLOAD_DIR / fn).exists():
                try:
                    (settings.UPLOAD_DIR / fn).unlink()
                except OSError:
                    pass
        log_audit(conn, actor_id=student["id"], actor_role="student", action="delete_study_plan", resource_type="study_plan", resource_id=str(plan_id))
    return {"ok": True}


# Cross-student 403 ownership check endpoints (explicitly testable via direct ID/URL!)
@router.get("/records/{target_student_id}")
def get_student_record_by_id(target_student_id: int, user: dict = Depends(get_current_user)):
    enforce_student_ownership(user, target_student_id, "student_records", target_student_id)
    with db_session() as conn:
        plan = _get_confirmed_plan(conn, target_student_id)
        schedules = [
            {
                **dict(r),
                "parsed_intent": json.loads(r["parsed_intent_json"]),
                "schedules": json.loads(r["schedules_json"]),
                "explanations": json.loads(r["explanations_json"]),
            }
            for r in conn.execute("SELECT * FROM student_schedules WHERE student_id = ? ORDER BY id DESC LIMIT 10", (target_student_id,)).fetchall()
        ]
    return {"student_id": target_student_id, "confirmed_plan": plan, "schedules": schedules}


def _ensure_verified_citations(
    citations: list[dict[str, Any]],
    articles: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Guarantee every returned citation has verified_verbatim=True with exact article & page number."""
    verified: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for cit in citations or []:
        art_num = cit.get("article")
        if art_num is None:
            continue
        art = articles.get(int(art_num))
        if not art:
            continue
        quote = str(cit.get("quote") or "").strip()
        if not quote or quote not in art["body"]:
            lines = [ln.strip() for ln in art["body"].splitlines() if ln.strip()]
            quote = lines[0] if lines else art["body"]
        if not quote or quote not in art["body"]:
            continue
        key = (int(art["article_number"]), quote)
        if key in seen:
            continue
        seen.add(key)
        verified.append(
            {
                "article": int(art["article_number"]),
                "page": int(art["page_number"]),
                "title": art["title"],
                "quote": quote,
                "verified_verbatim": True,
            }
        )
    return verified


@router.get("/what-can-i-take")
def what_can_i_take(dataset_id: int | None = None, student: dict = Depends(require_student)):
    with db_session() as conn:
        plan = _get_confirmed_plan(conn, student["id"])
        if not plan:
            raise_bilingual_error(
                400,
                "Please upload and confirm your study plan first before checking eligible courses.",
                "يرجى رفع خطتك الدراسية وتأكيدها أولاً قبل عرض المواد المتاحة للتسجيل.",
                code="confirmed_plan_required",
            )
        ds_id = _resolve_scheduling_dataset_id(conn, student, dataset_id, int(plan["dataset_id"]))
        courses = [dict(r) for r in conn.execute("SELECT * FROM courses WHERE dataset_id = ? ORDER BY code", (ds_id,)).fetchall()]
        sections = [dict(r) for r in conn.execute("SELECT * FROM sections WHERE dataset_id = ? ORDER BY code, section", (ds_id,)).fetchall()]
        articles = load_articles_map(conn, ds_id)
        eligibility = evaluate_course_eligibility(
            courses=courses,
            sections=sections,
            standing=plan["standing_detail"],
            articles_by_num=articles,
            bucket_summary=plan["bucket_summary"],
        )
        for item in eligibility:
            item["citations"] = _ensure_verified_citations(item.get("citations") or [], articles)
        return {
            "dataset_id": ds_id,
            "standing": plan["standing_detail"],
            "bucket_summary": plan["bucket_summary"],
            "courses": eligibility,
        }


@router.post("/build-schedule")
def build_schedule(body: ScheduleRequest, student: dict = Depends(require_student)):
    """Journey 4: Arabic/English NL prompt -> PII strip -> Intent -> Deterministic R1-R9 Scheduler -> Verbatim citations."""
    if not body.prompt.strip():
        raise_bilingual_error(
            400,
            "Please describe your schedule request (for example, credit hours and preferred times).",
            "يرجى كتابة طلبك لبناء الجدول (مثل عدد الساعات والأوقات المفضلة).",
            code="empty_schedule_prompt",
        )
    with db_session() as conn:
        plan = _get_confirmed_plan(conn, student["id"])
        if not plan:
            raise_bilingual_error(
                400,
                "Please upload and confirm your study plan first before building a schedule.",
                "يرجى رفع خطتك الدراسية وتأكيدها أولاً قبل بناء الجدول الدراسي.",
                code="confirmed_plan_required",
            )
        ds_id = _resolve_scheduling_dataset_id(conn, student, body.dataset_id, int(plan["dataset_id"]))
        ds_row = conn.execute(
            "SELECT id, slug, label_en, label_ar, term, semester_type FROM datasets WHERE id = ?",
            (ds_id,),
        ).fetchone()
        ds_info = dict(ds_row) if ds_row else None
        semester_type = ds_info["semester_type"] if ds_info and ds_info.get("semester_type") else None
        courses = [dict(r) for r in conn.execute("SELECT * FROM courses WHERE dataset_id = ? ORDER BY code", (ds_id,)).fetchall()]
        sections = [dict(r) for r in conn.execute("SELECT * FROM sections WHERE dataset_id = ? ORDER BY code, section", (ds_id,)).fetchall()]
        articles = load_articles_map(conn, ds_id)
        standing = plan["standing_detail"]

        # Check whether an advisor actually approved >18 credits for this student
        approved_overload = conn.execute(
            "SELECT id FROM advisor_reviews WHERE student_id = ? AND status = 'approved' AND requested_credits > 18 LIMIT 1",
            (student["id"],),
        ).fetchone() is not None

        history_dicts = [h.model_dump() for h in body.history]
        intent = parse_student_request_local(
            conn=conn,
            student=student,
            request_text=body.prompt,
            catalog_courses=courses,
            has_approved_overload_review=approved_overload,
            history=history_dicts,
        )
        eligibility = evaluate_course_eligibility(
            courses=courses,
            sections=sections,
            standing=standing,
            articles_by_num=articles,
            bucket_summary=plan["bucket_summary"],
        )
        result = generate_schedules(
            eligibility=eligibility,
            courses=courses,
            standing=standing,
            intent=intent,
            articles_by_num=articles,
            max_results=3,
            semester_type=semester_type,
        )
        for sched in result.get("schedules") or []:
            sched["citations"] = _ensure_verified_citations(sched.get("citations") or [], articles)
        explanations = build_grounded_explanation(
            lang=body.lang, intent=intent, result=result, standing=standing
        )
        chat_reply = build_conversational_schedule_reply(
            conn,
            student=student,
            lang=body.lang,
            prompt=body.prompt,
            history=history_dicts,
            intent=intent,
            result=result,
            standing=standing,
            eligibility=eligibility,
            articles_by_num=articles,
            semester_type=semester_type,
            confirmed_courses=plan["courses"],
            dataset_info=ds_info,
        )

        cur = conn.execute(
            """
            INSERT INTO student_schedules (student_id, dataset_id, request_text, parsed_intent_json, schedules_json, explanations_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student["id"], ds_id, body.prompt,
                json.dumps(intent, ensure_ascii=False),
                json.dumps(result["schedules"], ensure_ascii=False),
                json.dumps(explanations, ensure_ascii=False),
                utc_now(),
            ),
        )
        sched_record_id = int(cur.lastrowid)
        log_audit(conn, actor_id=student["id"], actor_role="student", action="build_schedule", resource_type="schedule", resource_id=str(sched_record_id))
        return {
            "id": sched_record_id,
            "dataset_id": ds_id,
            "dataset": ds_info,
            "semester_type": semester_type,
            "intent": intent,
            "standing": standing,
            "explanations": explanations,
            **chat_reply,
            **result,
        }


@router.get("/schedules")
def list_my_schedules(student: dict = Depends(require_student)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM student_schedules WHERE student_id = ? ORDER BY id DESC LIMIT 15",
            (student["id"],),
        ).fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r["id"],
            "request_text": r["request_text"],
            "intent": json.loads(r["parsed_intent_json"]),
            "schedules": json.loads(r["schedules_json"]),
            "explanations": json.loads(r["explanations_json"]),
            "created_at": r["created_at"],
        })
    return {"schedules": out}


@router.post("/what-if")
def what_if_analysis(body: WhatIfRequest, student: dict = Depends(require_student)):
    """Extra journey: deterministic impact of failing/postponing one or more courses."""
    postponed = {c.strip() for c in body.postpone_or_fail_codes if c.strip()}
    if not postponed:
        raise_bilingual_error(
            400,
            "Please enter at least one course code to simulate.",
            "يرجى إدخال رمز مادة واحدة على الأقل لمحاكاة أثر تأجيلها أو الرسوب فيها.",
            code="empty_what_if_codes",
        )
    with db_session() as conn:
        plan = _get_confirmed_plan(conn, student["id"])
        if not plan:
            raise_bilingual_error(
                400,
                "Please upload and confirm your study plan first before running a What-If simulation.",
                "يرجى رفع خطتك الدراسية وتأكيدها أولاً قبل تشغيل محاكاة «ماذا لو؟».",
                code="confirmed_plan_required",
            )
        ds_id = int(plan["dataset_id"])
        courses = [dict(r) for r in conn.execute("SELECT * FROM courses WHERE dataset_id = ? ORDER BY code", (ds_id,)).fetchall()]
        sections = [dict(r) for r in conn.execute("SELECT * FROM sections WHERE dataset_id = ? ORDER BY code, section", (ds_id,)).fetchall()]
        articles = load_articles_map(conn, ds_id)

        baseline = evaluate_course_eligibility(
            courses=courses, sections=sections, standing=plan["standing_detail"],
            articles_by_num=articles, bucket_summary=plan["bucket_summary"],
        )
        simulated = evaluate_course_eligibility(
            courses=courses, sections=sections, standing=plan["standing_detail"],
            articles_by_num=articles, bucket_summary=plan["bucket_summary"],
            postponed_or_failed_codes=postponed,
        )
        base_map = {c["code"]: c for c in baseline}
        affected = []
        for s in simulated:
            b = base_map.get(s["code"])
            if b and b["status"] != s["status"] and s["code"] not in postponed:
                affected.append({
                    "code": s["code"],
                    "name": s["name"],
                    "before_status": b["status"],
                    "after_status": s["status"],
                    "reasons_en": s["reasons_en"],
                    "reasons_ar": s["reasons_ar"],
                })
        return {"postponed_or_failed": sorted(postponed), "newly_blocked_or_changed": affected}


@router.post("/ask-guide")
def ask_guide(body: AskGuideRequest, student: dict = Depends(require_student)):
    """RAG Q&A grounded strictly in registration-guide.md with verbatim quotes (refuses off-topic!)."""
    if not body.question.strip():
        raise_bilingual_error(
            400,
            "Please enter a question about registration rules or policies.",
            "يرجى كتابة سؤالك حول تعليمات أو سياسات التسجيل.",
            code="empty_guide_question",
        )
    with db_session() as conn:
        sanitized_q, _, ai_log_id = strip_pii_and_log(
            conn, student=student, purpose="rag_ask_guide", raw_text=body.question
        )
        ds_id = _resolve_dataset_id(conn, student, body.dataset_id)
        rag_res = retrieve_guide(conn, ds_id, sanitized_q)
        rag_res["outbound_ai_log_id"] = ai_log_id
        return rag_res


@router.post("/advisor-reviews", status_code=201)
def request_advisor_review(body: AdvisorReviewRequest, student: dict = Depends(require_student)):
    """Extra journey: optional Union Advisor review (required only for > 18 credits, Art. 4 & 18)."""
    if body.requested_credits < 1 or body.requested_credits > 24:
        raise_bilingual_error(
            400,
            "Requested credit hours must be between 1 and 24.",
            "يجب أن يكون عدد الساعات المعتمدة المطلوبة بين 1 و24 ساعة.",
            code="invalid_requested_credits",
        )
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO advisor_reviews (student_id, schedule_id, requested_credits, reason, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (student["id"], body.schedule_id, body.requested_credits, body.reason.strip(), utc_now()),
        )
        rid = int(cur.lastrowid)
        log_audit(conn, actor_id=student["id"], actor_role="student", action="request_advisor_review", resource_type="advisor_review", resource_id=str(rid))
    return {"id": rid, "status": "pending"}


@router.get("/advisor-reviews")
def list_my_reviews(student: dict = Depends(require_student)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM advisor_reviews WHERE student_id = ? ORDER BY id DESC",
            (student["id"],),
        ).fetchall()
    return {"reviews": [dict(r) for r in rows]}


@router.post("/ratings", status_code=201)
def submit_session_rating(body: SubmitRatingRequest, student: dict = Depends(require_student)):
    with db_session() as conn:
        sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (body.session_id,)).fetchone()
        if not sess:
            raise_bilingual_error(
                404,
                f"Chat session #{body.session_id} was not found.",
                f"جلسة الإرشاد رقم #{body.session_id} غير موجودة.",
                code="session_not_found",
            )
        enforce_student_ownership(student, int(sess["student_id"]), "chat_session", body.session_id)
        if sess["status"] != "completed":
            raise_bilingual_error(
                400,
                "You can submit a rating only after your advisor marks the session completed.",
                "يمكنك إرسال التقييم فقط بعد أن يقوم المرشد بإنهاء الجلسة.",
                code="session_not_completed",
            )
        existing = conn.execute("SELECT id FROM session_ratings WHERE session_id = ?", (body.session_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE session_ratings SET rating = ?, description = ?, created_at = ? WHERE session_id = ?",
                (body.rating, body.description.strip(), utc_now(), body.session_id),
            )
            rid = int(existing["id"])
        else:
            cur = conn.execute(
                """
                INSERT INTO session_ratings (session_id, student_id, advisor_id, rating, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (body.session_id, student["id"], sess["advisor_id"], body.rating, body.description.strip(), utc_now()),
            )
            rid = int(cur.lastrowid)
        log_audit(conn, actor_id=student["id"], actor_role="student", action="submit_rating", resource_type="session_rating", resource_id=str(rid))
    return {"ok": True, "id": rid}
