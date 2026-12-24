from __future__ import annotations

import json
import re
import shutil
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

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


def _detect_cli_binaries() -> dict[str, bool]:
    return {name: bool(shutil.which(name)) for name in ("codex", "gemini", "claude")}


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


@router.get("/ai-config")
def get_admin_ai_config(admin: dict = Depends(require_admin)):
    """Return active AI provider/CLI agent configuration (never returns plaintext API key)."""
    with db_session() as conn:
        cfg = get_ai_settings(conn, include_secret=False)
    return {
        **cfg,
        "detected_cli_binaries": _detect_cli_binaries(),
    }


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
        raise_bilingual_error(
            400,
            f"Unsupported CLI agent '{cli_clean}'. Allowed agents: codex, gemini, claude.",
            f"أداة السطر البرمجي '{cli_clean}' غير مدعومة. الأدوات المتاحة: codex، gemini، claude.",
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
    return {
        **updated,
        "detected_cli_binaries": _detect_cli_binaries(),
    }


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
