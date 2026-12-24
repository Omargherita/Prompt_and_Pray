from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from ..ai_gateway import fetch_available_ai_models
from ..arabic import normalize_course_name, normalize_digits
from ..config import settings
from ..data_loader import (
    BUNDLED_HU_GUIDE_PATH,
    load_bundled_hu_guide_articles,
    load_catalog_csv_bytes,
    load_timetable_csv_bytes,
    replace_dataset_courses,
    replace_dataset_sections,
)
from ..db import (
    ALLOWED_AI_MODES,
    ALLOWED_CLI_BINARIES,
    ALLOWED_SEMESTER_TYPES,
    db_session,
    get_ai_settings,
    log_audit,
    save_ai_settings,
    utc_now,
)
from ..rag import index_guide_articles
from ..security import require_admin, safe_sha256
from ..validator import validate_upload
from .errors import bilingual_detail, enrich_validation_error, raise_bilingual_error

router = APIRouter(prefix="/api/admin", tags=["admin"])


_SEMESTER_TYPE_ALIASES = {
    "first": "first",
    "second": "second",
    "summer": "summer",
    "1": "first",
    "2": "second",
    "3": "summer",
    "s": "summer",
    "أول": "first",
    "اول": "first",
    "الأول": "first",
    "الاول": "first",
    "ثاني": "second",
    "الثاني": "second",
    "صيفي": "summer",
    "الصيفي": "summer",
}


class CreateDatasetRequest(BaseModel):
    label_en: str
    label_ar: str = ""
    term: str = ""
    semester_type: str = ""


class UpdateAiConfigRequest(BaseModel):
    mode: str = "local_binary"
    cli_binary: str = "codex"
    model: str = ""
    base_url: str = ""
    api_key: str | None = None
    clear_api_key: bool = False


class FetchAiModelsRequest(BaseModel):
    mode: str | None = None
    cli_binary: str | None = None
    api_key: str | None = None
    base_url: str | None = None


_BIDI_CONTROL_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def _clean_id_field(val: str | None) -> str:
    """Strip Unicode bidi control marks and normalize Arabic-Indic digits (٠-٩ -> 0-9)."""
    if not val:
        return ""
    return normalize_digits(_BIDI_CONTROL_RE.sub("", val)).strip()


class CatalogCourseInput(BaseModel):
    id: int | None = None
    code: str
    name: str
    credits: int = 3
    category: str = "required"
    prerequisites: str = ""
    corequisites: str = ""
    year: int = 0
    difficulty: int = 2
    equivalent_codes: str = ""
    notes: str = ""


class UpdateCatalogRequest(BaseModel):
    courses: list[CatalogCourseInput]


class TimetableSectionInput(BaseModel):
    id: int | None = None
    course_code: str = ""
    code: str = ""
    name: str = ""
    credits: int = 0
    section_no: str = ""
    section: str = ""
    days: str = ""
    start_time: str = ""
    end_time: str = ""
    room: str = ""
    instructor: str = ""
    department: str = ""
    seats_left: int | None = None
    seats: int | None = None
    term: str = ""


class UpdateTimetableRequest(BaseModel):
    sections: list[TimetableSectionInput]


def _parse_hhmm(val: str) -> int | None:
    s = _clean_id_field(val)
    if not s:
        return None
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if not m:
        return -1
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return -1
    return hh * 60 + mm


def _serialize_course_row(r: Any) -> dict[str, Any]:
    return {
        "id": r["id"],
        "code": r["code"],
        "name": r["name"],
        "credits": r["credits"],
        "category": r["category"] or "required",
        "prerequisites": r["prerequisites"] or "",
        "corequisites": r["corequisites"] or "",
        "year": r["year"] or 0,
        "difficulty": r["difficulty"] if r["difficulty"] is not None else 2,
        "equivalent_codes": r["notes"] or "",
        "notes": r["notes"] or "",
    }


def _serialize_section_row(r: Any) -> dict[str, Any]:
    seats_val = r["seats"] if r["seats_known"] else None
    return {
        "id": r["id"],
        "course_code": r["code"],
        "code": r["code"],
        "name": r["name"] or "",
        "credits": r["credits"] or 0,
        "section_no": r["section"],
        "section": r["section"],
        "days": r["days"] or "",
        "start_time": r["start_time"] or "",
        "end_time": r["end_time"] or "",
        "room": r["room"] or "",
        "instructor": r["instructor"] or "",
        "department": r["department"] or "",
        "seats_left": seats_val,
        "seats": seats_val,
        "term": r["term"] or "",
    }


@router.get("/datasets")
def list_datasets(admin: dict = Depends(require_admin)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT d.*,
                (SELECT COUNT(*) FROM courses c WHERE c.dataset_id = d.id) AS course_count,
                (SELECT COUNT(*) FROM sections s WHERE s.dataset_id = d.id) AS section_count,
                (SELECT COUNT(*) FROM guide_articles g WHERE g.dataset_id = d.id) AS article_count
            FROM datasets d
            ORDER BY d.is_default DESC, d.id ASC
            """
        ).fetchall()
    return {"datasets": [dict(r) for r in rows]}


@router.post("/datasets", status_code=201)
def create_dataset(body: CreateDatasetRequest, admin: dict = Depends(require_admin)):
    label_en = body.label_en.strip()
    if not label_en:
        raise_bilingual_error(
            400,
            "Semester name cannot be empty. Please provide a label.",
            "لا يمكن أن يكون اسم الفصل فارغاً. يرجى إدخال تسمية واضحة.",
            code="empty_dataset_label",
        )
    term_clean = body.term.strip()
    raw_sem = (body.semester_type or "").strip().lower()
    if raw_sem:
        sem_type = _SEMESTER_TYPE_ALIASES.get(raw_sem, "")
        if sem_type not in ALLOWED_SEMESTER_TYPES:
            raise_bilingual_error(
                400,
                "Invalid semester type. Choose 'first' (First), 'second' (Second), or 'summer' (Summer).",
                "نوع الفصل غير صالح. يرجى اختيار «أول» (first) أو «ثاني» (second) أو «صيفي» (summer).",
                code="invalid_semester_type",
            )
    else:
        t_low = term_clean.lower()
        if t_low.endswith(("-s", "-3")) or "summer" in t_low or "صيف" in t_low:
            sem_type = "summer"
        elif t_low.endswith("-2") or "second" in t_low or "ثاني" in t_low:
            sem_type = "second"
        else:
            sem_type = "first"

    slug = re.sub(r"[^a-z0-9]+", "-", label_en.lower()).strip("-") or "dataset"
    with db_session() as conn:
        base_slug = slug
        i = 1
        while conn.execute("SELECT id FROM datasets WHERE slug = ?", (slug,)).fetchone():
            i += 1
            slug = f"{base_slug}-{i}"
        cur = conn.execute(
            """
            INSERT INTO datasets (slug, label_en, label_ar, term, semester_type, is_default, is_active, has_seats, guide_filename, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, 0, 1, 0, ?, ?, ?)
            """,
            (
                slug,
                label_en,
                (body.label_ar or label_en).strip(),
                term_clean,
                sem_type,
                BUNDLED_HU_GUIDE_PATH.name,
                admin["id"],
                utc_now(),
            ),
        )
        ds_id = int(cur.lastrowid)
        # Automatically index the bundled official Hashemite University registration guide
        index_guide_articles(conn, ds_id, load_bundled_hu_guide_articles())
        log_audit(
            conn,
            actor_id=admin["id"],
            actor_role="admin",
            action="create_dataset",
            resource_type="dataset",
            resource_id=str(ds_id),
            detail={"semester_type": sem_type},
        )
    return {"id": ds_id, "slug": slug, "semester_type": sem_type}


@router.post("/datasets/{dataset_id}/set-default")
def set_default_dataset(dataset_id: int, admin: dict = Depends(require_admin)):
    with db_session() as conn:
        exists = conn.execute("SELECT id FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not exists:
            raise_bilingual_error(
                404,
                f"Dataset #{dataset_id} was not found.",
                f"مجموعة البيانات رقم #{dataset_id} غير موجودة.",
                code="dataset_not_found",
            )
        conn.execute("UPDATE datasets SET is_default = 0")
        conn.execute("UPDATE datasets SET is_default = 1 WHERE id = ?", (dataset_id,))
        log_audit(conn, actor_id=admin["id"], actor_role="admin", action="set_default_dataset", resource_type="dataset", resource_id=str(dataset_id))
    return {"ok": True, "default_dataset_id": dataset_id}


@router.post("/upload/{slot}")
async def upload_global_kb_file(
    slot: str,
    dataset_id: int = Form(...),
    file: UploadFile = File(...),
    admin: dict = Depends(require_admin),
):
    """Admin Global Knowledge Base upload (catalog | timetable) with 2-stage validation.
    The official Hashemite University registration guide is bundled server-side.
    """
    if slot == "guide":
        raise_bilingual_error(
            400,
            "The Hashemite University registration guide is bundled server-side and does not need to be uploaded.",
            "دليل التسجيل للجامعة الهاشمية مدمج تلقائياً في النظام ولا يحتاج إلى رفع يدوي.",
            code="guide_bundled_server_side",
        )
    if slot not in {"catalog", "timetable"}:
        raise_bilingual_error(
            400,
            "Invalid upload slot. Choose 'catalog' or 'timetable'.",
            "نوع الملف غير صالح. يرجى اختيار دليل المواد (catalog) أو الجدول الدراسي (timetable).",
            code="invalid_upload_slot",
        )

    raw = await file.read()
    filename = file.filename or f"{slot}.dat"
    validation = validate_upload(filename=filename, data=raw, target_slot=slot)
    if not validation["ok"]:
        with db_session() as conn:
            log_audit(
                conn, actor_id=admin["id"], actor_role="admin",
                action=f"upload_{slot}_rejected", resource_type="dataset", resource_id=str(dataset_id),
                status="rejected", detail={"filename": filename, "validation": validation},
            )
        raise HTTPException(status_code=400, detail=enrich_validation_error(validation))

    sha = safe_sha256(raw)
    warnings: list[str] = []
    count = 0
    has_seats = False

    with db_session() as conn:
        ds = conn.execute("SELECT id FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not ds:
            raise_bilingual_error(
                404,
                f"Dataset #{dataset_id} was not found. Select an existing dataset and try again.",
                f"مجموعة البيانات رقم #{dataset_id} غير موجودة. يرجى اختيار مجموعة بيانات صالحة والمحاولة مرة أخرى.",
                code="dataset_not_found",
            )
        try:
            if slot == "catalog":
                rows, warnings = load_catalog_csv_bytes(raw)
                replace_dataset_courses(conn, dataset_id, rows)
                conn.execute("UPDATE datasets SET catalog_filename = ? WHERE id = ?", (filename, dataset_id))
                count = len(rows)
            elif slot == "timetable":
                rows, has_seats, warnings = load_timetable_csv_bytes(raw)
                replace_dataset_sections(conn, dataset_id, rows, has_seats)
                conn.execute("UPDATE datasets SET timetable_filename = ? WHERE id = ?", (filename, dataset_id))
                count = len(rows)
        except ValueError as exc:
            log_audit(
                conn, actor_id=admin["id"], actor_role="admin",
                action=f"parse_{slot}_failed", resource_type="dataset", resource_id=str(dataset_id),
                status="rejected", detail={"error": str(exc)},
            )
            raise HTTPException(
                status_code=400,
                detail=bilingual_detail(
                    f"Could not parse the uploaded {slot} file: {exc}",
                    f"تعذّرت قراءة ملف ({slot}) المرفوع. يرجى التحقق من تنسيق الأعمدة والمحتوى والمحاولة مرة أخرى.",
                    code="parse_failed",
                    extra={"ok": False, "stage": 2},
                ),
            ) from exc

        # Persist isolated read-only copy (never executable)
        stored_name = f"admin_ds{dataset_id}_{slot}_{sha[:10]}.dat"
        (settings.UPLOAD_DIR / stored_name).write_bytes(raw)

        log_audit(
            conn, actor_id=admin["id"], actor_role="admin",
            action=f"upload_{slot}_ok", resource_type="dataset", resource_id=str(dataset_id),
            detail={"filename": filename, "count": count, "sha256": sha[:16], "warnings": warnings, "injection_flags": validation.get("injection_flags", [])},
        )

    return {
        "ok": True,
        "slot": slot,
        "dataset_id": dataset_id,
        "filename": filename,
        "records_loaded": count,
        "has_seats": has_seats,
        "warnings": warnings,
        "validation": validation,
    }


@router.get("/datasets/{dataset_id}/catalog")
def get_dataset_catalog(dataset_id: int, admin: dict = Depends(require_admin)):
    with db_session() as conn:
        ds = conn.execute("SELECT id FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not ds:
            raise_bilingual_error(
                404,
                f"Semester #{dataset_id} was not found.",
                f"الفصل رقم #{dataset_id} غير موجود.",
                code="dataset_not_found",
            )
        rows = conn.execute(
            "SELECT * FROM courses WHERE dataset_id = ? ORDER BY code ASC, id ASC",
            (dataset_id,),
        ).fetchall()
    courses = [_serialize_course_row(r) for r in rows]
    return {"dataset_id": dataset_id, "count": len(courses), "courses": courses}


@router.put("/datasets/{dataset_id}/catalog")
def update_dataset_catalog(dataset_id: int, body: UpdateCatalogRequest, admin: dict = Depends(require_admin)):
    seen_codes: set[str] = set()
    clean_rows: list[dict[str, Any]] = []
    for idx, item in enumerate(body.courses, start=1):
        code = _clean_id_field(item.code)
        name = (item.name or "").strip()
        if not code or not name:
            raise_bilingual_error(
                400,
                f"Catalog row #{idx} must include both a course code and a course name.",
                f"يجب أن يحتوي الصف رقم #{idx} في دليل المواد على رمز المادة واسمها.",
                code="invalid_catalog_row",
            )
        if code in seen_codes:
            raise_bilingual_error(
                400,
                f"Duplicate course code '{code}' found in catalog payload.",
                f"تم العثور على رمز مادة مكرر «{code}» في دليل المواد.",
                code="duplicate_course_code",
            )
        if item.credits < 0 or item.credits > 12:
            raise_bilingual_error(
                400,
                f"Invalid credits ({item.credits}) for course '{code}'. Credits must be between 0 and 12.",
                f"عدد الساعات ({item.credits}) للمادة «{code}» غير صالح. يجب أن يكون بين 0 و12.",
                code="invalid_catalog_row",
            )
        seen_codes.add(code)
        notes_val = _clean_id_field(item.notes or item.equivalent_codes)
        clean_rows.append(
            {
                "code": code,
                "name": name,
                "name_norm": normalize_course_name(name),
                "credits": int(item.credits),
                "prerequisites": _clean_id_field(item.prerequisites),
                "corequisites": _clean_id_field(item.corequisites),
                "year": max(0, int(item.year or 0)),
                "difficulty": min(5, max(1, int(item.difficulty or 2))),
                "category": (item.category or "required").strip() or "required",
                "notes": notes_val,
            }
        )

    with db_session() as conn:
        ds = conn.execute("SELECT id FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not ds:
            raise_bilingual_error(
                404,
                f"Semester #{dataset_id} was not found.",
                f"الفصل رقم #{dataset_id} غير موجود.",
                code="dataset_not_found",
            )
        replace_dataset_courses(conn, dataset_id, clean_rows)
        log_audit(
            conn,
            actor_id=admin["id"],
            actor_role="admin",
            action="update_catalog",
            resource_type="dataset",
            resource_id=str(dataset_id),
            detail={"count": len(clean_rows)},
        )
        rows = conn.execute(
            "SELECT * FROM courses WHERE dataset_id = ? ORDER BY code ASC, id ASC",
            (dataset_id,),
        ).fetchall()
    courses = [_serialize_course_row(r) for r in rows]
    return {"dataset_id": dataset_id, "count": len(courses), "courses": courses}


@router.get("/datasets/{dataset_id}/timetable")
def get_dataset_timetable(dataset_id: int, admin: dict = Depends(require_admin)):
    with db_session() as conn:
        ds = conn.execute("SELECT id, has_seats FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not ds:
            raise_bilingual_error(
                404,
                f"Semester #{dataset_id} was not found.",
                f"الفصل رقم #{dataset_id} غير موجود.",
                code="dataset_not_found",
            )
        rows = conn.execute(
            "SELECT * FROM sections WHERE dataset_id = ? ORDER BY code ASC, section ASC, id ASC",
            (dataset_id,),
        ).fetchall()
    sections = [_serialize_section_row(r) for r in rows]
    return {"dataset_id": dataset_id, "count": len(sections), "has_seats": bool(ds["has_seats"]), "sections": sections}


@router.put("/datasets/{dataset_id}/timetable")
def update_dataset_timetable(dataset_id: int, body: UpdateTimetableRequest, admin: dict = Depends(require_admin)):
    with db_session() as conn:
        ds = conn.execute("SELECT id, term FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        if not ds:
            raise_bilingual_error(
                404,
                f"Semester #{dataset_id} was not found.",
                f"الفصل رقم #{dataset_id} غير موجود.",
                code="dataset_not_found",
            )
        cat_map = {
            r["code"]: dict(r)
            for r in conn.execute("SELECT code, name, credits FROM courses WHERE dataset_id = ?", (dataset_id,)).fetchall()
        }
        default_term = str(ds["term"] or "")
        clean_rows: list[dict[str, Any]] = []
        any_seats = False
        for idx, item in enumerate(body.sections, start=1):
            code = _clean_id_field(item.course_code or item.code)
            sec = _clean_id_field(item.section_no or item.section)
            if not code or not sec:
                raise_bilingual_error(
                    400,
                    f"Timetable row #{idx} must include both a course code and a section number.",
                    f"يجب أن يحتوي الصف رقم #{idx} في الجدول الدراسي على رمز المادة ورقم الشعبة.",
                    code="invalid_timetable_row",
                )
            start_str = _clean_id_field(item.start_time)
            end_str = _clean_id_field(item.end_time)
            start_min = _parse_hhmm(start_str)
            end_min = _parse_hhmm(end_str)
            if start_min == -1 or end_min == -1:
                raise_bilingual_error(
                    400,
                    f"Invalid time format in timetable row #{idx} ({code} #{sec}). Use HH:MM (e.g. 09:30).",
                    f"صيغة الوقت غير صالحة في الصف رقم #{idx} ({code} شعبة {sec}). استخدم صيغة HH:MM مثل 09:30.",
                    code="invalid_timetable_row",
                )
            if start_min is not None and end_min is not None and end_min <= start_min:
                raise_bilingual_error(
                    400,
                    f"End time must be after start time in timetable row #{idx} ({code} #{sec}).",
                    f"يجب أن يكون وقت النهاية بعد وقت البداية في الصف رقم #{idx} ({code} شعبة {sec}).",
                    code="invalid_timetable_row",
                )
            seats_raw = item.seats_left if item.seats_left is not None else item.seats
            if seats_raw is not None and seats_raw < 0:
                raise_bilingual_error(
                    400,
                    f"Seats left cannot be negative in timetable row #{idx} ({code} #{sec}).",
                    f"لا يمكن أن يكون عدد المقاعد المتبقية سالباً في الصف رقم #{idx} ({code} شعبة {sec}).",
                    code="invalid_timetable_row",
                )
            seats_known = seats_raw is not None
            if seats_known:
                any_seats = True
            cat_entry = cat_map.get(code)
            name = (item.name or (cat_entry["name"] if cat_entry else "") or code).strip()
            credits_val = int(item.credits) if item.credits else int(cat_entry["credits"] if cat_entry else 0)
            clean_rows.append(
                {
                    "term": _clean_id_field(item.term or default_term),
                    "code": code,
                    "name": name,
                    "name_norm": normalize_course_name(name),
                    "credits": credits_val,
                    "section": sec,
                    "days": (item.days or "").strip(),
                    "start_time": start_str,
                    "end_time": end_str,
                    "start_min": start_min,
                    "end_min": end_min,
                    "room": (item.room or "").strip(),
                    "instructor": (item.instructor or "").strip(),
                    "department": (item.department or "").strip(),
                    "seats": int(seats_raw) if seats_known else None,
                    "seats_known": seats_known,
                }
            )

        replace_dataset_sections(conn, dataset_id, clean_rows, any_seats)
        log_audit(
            conn,
            actor_id=admin["id"],
            actor_role="admin",
            action="update_timetable",
            resource_type="dataset",
            resource_id=str(dataset_id),
            detail={"count": len(clean_rows), "has_seats": any_seats},
        )
        rows = conn.execute(
            "SELECT * FROM sections WHERE dataset_id = ? ORDER BY code ASC, section ASC, id ASC",
            (dataset_id,),
        ).fetchall()
    sections = [_serialize_section_row(r) for r in rows]
    return {"dataset_id": dataset_id, "count": len(sections), "has_seats": any_seats, "sections": sections}


@router.get("/ai-config")
def get_admin_ai_config(admin: dict = Depends(require_admin)):
    """Return active AI provider/CLI agent configuration (never returns plaintext API key)."""
    with db_session() as conn:
        return get_ai_settings(conn, include_secret=False)


@router.put("/ai-config")
def update_admin_ai_config(body: UpdateAiConfigRequest, admin: dict = Depends(require_admin)):
    """Update AI provider/CLI agent configuration with Fernet-encrypted key retention."""
    mode_clean = (body.mode or "local_binary").strip().lower()
    if mode_clean not in ALLOWED_AI_MODES:
        raise_bilingual_error(
            400,
            f"Unsupported AI mode '{mode_clean}'. Allowed modes: local_binary, cli_agent, gemini, claude, codex.",
            f"وضع الذكاء الاصطناعي '{mode_clean}' غير مدعوم. الأوضاع المتاحة: local_binary، cli_agent، gemini، claude، codex.",
            code="invalid_ai_mode",
        )
    cli_clean = (body.cli_binary or "codex").strip().lower()
    if cli_clean not in ALLOWED_CLI_BINARIES:
        allowed_list = ", ".join(sorted(ALLOWED_CLI_BINARIES))
        raise_bilingual_error(
            400,
            f"Unsupported CLI agent '{cli_clean}'. Allowed agents: {allowed_list}.",
            f"أداة السطر البرمجي '{cli_clean}' غير مدعومة. الأدوات المتاحة: {allowed_list}.",
            code="invalid_cli_binary",
        )
    with db_session() as conn:
        updated = save_ai_settings(
            conn,
            mode=mode_clean,
            cli_binary=cli_clean,
            model=body.model,
            base_url=body.base_url,
            api_key=body.api_key,
            clear_api_key=body.clear_api_key,
        )
        log_audit(
            conn,
            actor_id=admin["id"],
            actor_role="admin",
            action="update_ai_config",
            resource_type="ai_settings",
            resource_id="1",
            detail={
                "mode": updated["mode"],
                "cli_binary": updated["cli_binary"],
                "model": updated["model"],
                "has_api_key": updated["has_api_key"],
            },
        )
    return updated


@router.post("/ai-models")
def list_admin_ai_models(body: FetchAiModelsRequest | None = None, admin: dict = Depends(require_admin)):
    """Fetch available models for the selected AI provider or local CLI agent (live with safe curated fallback)."""
    req = body or FetchAiModelsRequest()
    if req.mode is not None and req.mode.strip():
        mode_clean = req.mode.strip().lower()
        if mode_clean not in ALLOWED_AI_MODES:
            raise_bilingual_error(
                400,
                f"Unsupported AI mode '{mode_clean}'. Allowed modes: local_binary, cli_agent, gemini, claude, codex.",
                f"وضع الذكاء الاصطناعي '{mode_clean}' غير مدعوم. الأوضاع المتاحة: local_binary، cli_agent، gemini، claude، codex.",
                code="invalid_ai_mode",
            )
    if req.cli_binary is not None and req.cli_binary.strip():
        cli_clean = req.cli_binary.strip().lower()
        if cli_clean not in ALLOWED_CLI_BINARIES:
            allowed_list = ", ".join(sorted(ALLOWED_CLI_BINARIES))
            raise_bilingual_error(
                400,
                f"Unsupported CLI agent '{cli_clean}'. Allowed agents: {allowed_list}.",
                f"أداة السطر البرمجي '{cli_clean}' غير مدعومة. الأدوات المتاحة: {allowed_list}.",
                code="invalid_cli_binary",
            )
    with db_session() as conn:
        return fetch_available_ai_models(
            conn,
            mode=req.mode,
            cli_binary=req.cli_binary,
            api_key=req.api_key,
            base_url=req.base_url,
        )


@router.get("/ratings")
def list_advisor_ratings(admin: dict = Depends(require_admin)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT r.id, r.session_id, r.rating, r.description, r.created_at,
                   s.full_name AS student_name,
                   a.full_name AS advisor_name,
                   cs.topic, cs.completed_at
            FROM session_ratings r
            JOIN users s ON s.id = r.student_id
            LEFT JOIN users a ON a.id = r.advisor_id
            JOIN chat_sessions cs ON cs.id = r.session_id
            ORDER BY r.created_at DESC
            """
        ).fetchall()
        avg_row = conn.execute("SELECT AVG(rating) AS avg_rating, COUNT(*) AS total FROM session_ratings").fetchone()
    return {
        "summary": {
            "average_rating": round(float(avg_row["avg_rating"]), 2) if avg_row and avg_row["avg_rating"] is not None else None,
            "total_ratings": int(avg_row["total"]) if avg_row else 0,
        },
        "ratings": [dict(r) for r in rows],
    }


@router.get("/outbound-ai-logs")
def list_outbound_ai_logs(limit: int = 50, admin: dict = Depends(require_admin)):
    """Privacy audit endpoint proving NO student name/ID ever leaves the server to any AI."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, student_id, purpose, provider, pii_fields_stripped_json, redacted_payload_preview, leak_check_passed, created_at FROM outbound_ai_logs ORDER BY id DESC LIMIT ?",
            (min(limit, 200),),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["pii_fields_stripped"] = json.loads(d.pop("pii_fields_stripped_json") or "[]")
        out.append(d)
    return {"logs": out}


@router.get("/audit-logs")
def list_audit_logs(limit: int = 100, admin: dict = Depends(require_admin)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
            (min(limit, 300),),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["detail"] = json.loads(d.pop("detail_json") or "{}")
        out.append(d)
    return {"logs": out}
