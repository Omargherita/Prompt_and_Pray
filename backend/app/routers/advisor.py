from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..db import db_session, log_audit, utc_now
from ..rules import compute_academic_standing
from ..security import require_advisor

router = APIRouter(prefix="/api/advisor", tags=["advisor"])


def _consent_filtered_session(conn, sess_row: Any) -> dict[str, Any]:
    """PRIVACY BY DEFAULT: omit student name and subject grades unless explicitly consented!"""
    s = dict(sess_row)
    share_name = bool(s["share_name_consent"])
    share_grades = bool(s["share_grades_consent"])

    student_info: dict[str, Any] = {
        "anonymous_alias": f"Student #{s['student_id']}",
        "name_shared": share_name,
        "grades_shared": share_grades,
    }
    if share_name:
        u = conn.execute("SELECT full_name FROM users WHERE id = ?", (s["student_id"],)).fetchone()
        if u:
            student_info["full_name"] = u["full_name"]

    if share_grades:
        plan = conn.execute(
            "SELECT id, computed_gpa, computed_completed_hours, standing FROM study_plans WHERE student_id = ? AND status = 'confirmed' ORDER BY id DESC LIMIT 1",
            (s["student_id"],),
        ).fetchone()
        if plan:
            courses = [
                {
                    "code": r["catalog_code"] or r["raw_code"],
                    "name": r["name"],
                    "credits": r["credits"],
                    "grade": r["grade"],
                    "status": r["status"],
                    "term": r["term"],
                }
                for r in conn.execute("SELECT * FROM plan_courses WHERE plan_id = ? ORDER BY id", (plan["id"],)).fetchall()
            ]
            student_info["academic_summary"] = {
                "gpa": plan["computed_gpa"],
                "completed_hours": plan["computed_completed_hours"],
                "standing": plan["standing"],
                "courses": courses,
            }

    return {
        "id": s["id"],
        "status": s["status"],
        "topic": s["topic"],
        "share_name_consent": share_name,
        "share_grades_consent": share_grades,
        "created_at": s["created_at"],
        "accepted_at": s["accepted_at"],
        "completed_at": s["completed_at"],
        "student": student_info,
    }


@router.post("/upload")
@router.post("/upload/{slot:path}")
@router.put("/upload")
@router.put("/upload/{slot:path}")
async def advisor_upload_forbidden(request: Request, advisor: dict = Depends(require_advisor)):
    """Advisors are STRICTLY forbidden from uploading any files (server-side enforcement)."""
    with db_session() as conn:
        log_audit(
            conn,
            actor_id=advisor["id"],
            actor_role="advisor",
            action="advisor_upload_blocked",
            status="denied",
            detail={"method": request.method, "path": str(request.url.path)},
        )
    raise HTTPException(
        status_code=403,
        detail="Forbidden: Academic Advisors cannot upload files. Contact the Registration Admin to update global files.",
    )


@router.get("/sessions")
def advisor_list_sessions(advisor: dict = Depends(require_advisor)):
    """Return waiting queue + advisor's active/recent completed sessions (privacy-filtered)."""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT * FROM chat_sessions
            WHERE status = 'waiting' OR advisor_id = ?
            ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'waiting' THEN 1 ELSE 2 END, id DESC
            LIMIT 30
            """,
            (advisor["id"],),
        ).fetchall()
        sessions = [_consent_filtered_session(conn, r) for r in rows]
        active = next((s for s in sessions if s["status"] == "active"), None)
    return {"active_session": active, "sessions": sessions}


@router.post("/sessions/{session_id}/accept")
def accept_session(session_id: int, advisor: dict = Depends(require_advisor)):
    """Advisor accepts ONE active 1-on-1 chat session at a time."""
    with db_session() as conn:
        already_active = conn.execute(
            "SELECT id FROM chat_sessions WHERE advisor_id = ? AND status = 'active'",
            (advisor["id"],),
        ).fetchone()
        if already_active and int(already_active["id"]) != session_id:
            raise HTTPException(
                status_code=409,
                detail=f"You already have an active session (#{already_active['id']}). Complete it before accepting another student.",
            )
        sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail="Session not found")
        if sess["status"] != "waiting":
            raise HTTPException(status_code=400, detail=f"Session is already '{sess['status']}'.")
        conn.execute(
            "UPDATE chat_sessions SET advisor_id = ?, status = 'active', accepted_at = ? WHERE id = ?",
            (advisor["id"], utc_now(), session_id),
        )
        log_audit(conn, actor_id=advisor["id"], actor_role="advisor", action="accept_chat_session", resource_type="chat_session", resource_id=str(session_id))
        updated = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        return {"session": _consent_filtered_session(conn, updated)}


@router.post("/sessions/{session_id}/complete")
def complete_session(session_id: int, advisor: dict = Depends(require_advisor)):
    with db_session() as conn:
        sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail="Session not found")
        if int(sess["advisor_id"] or -1) != int(advisor["id"]):
            raise HTTPException(status_code=403, detail="Only the assigned advisor can complete this session.")
        conn.execute(
            "UPDATE chat_sessions SET status = 'completed', completed_at = ? WHERE id = ?",
            (utc_now(), session_id),
        )
        log_audit(conn, actor_id=advisor["id"], actor_role="advisor", action="complete_chat_session", resource_type="chat_session", resource_id=str(session_id))
        updated = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        return {"session": _consent_filtered_session(conn, updated)}


class ReviewDecisionRequest(BaseModel):
    decision: str  # approved | rejected
    note: str = ""


@router.get("/reviews")
def list_pending_reviews(advisor: dict = Depends(require_advisor)):
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM advisor_reviews ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, id DESC").fetchall()
        out = []
        for r in rows:
            plan = conn.execute(
                "SELECT computed_gpa, standing FROM study_plans WHERE student_id = ? AND status = 'confirmed' ORDER BY id DESC LIMIT 1",
                (r["student_id"],),
            ).fetchone()
            out.append({
                "id": r["id"],
                "student_alias": f"Student #{r['student_id']}",
                "requested_credits": r["requested_credits"],
                "reason": r["reason"],
                "status": r["status"],
                "advisor_note": r["advisor_note"],
                "student_gpa": plan["computed_gpa"] if plan else None,
                "student_standing": plan["standing"] if plan else None,
                "created_at": r["created_at"],
            })
    return {"reviews": out}


@router.post("/reviews/{review_id}/decide")
def decide_review(review_id: int, body: ReviewDecisionRequest, advisor: dict = Depends(require_advisor)):
    if body.decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Decision must be 'approved' or 'rejected'.")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM advisor_reviews WHERE id = ?", (review_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Review request not found")
        if body.decision == "approved" and int(row["requested_credits"]) > 18:
            plan = conn.execute(
                "SELECT computed_gpa FROM study_plans WHERE student_id = ? AND status = 'confirmed' ORDER BY id DESC LIMIT 1",
                (row["student_id"],),
            ).fetchone()
            gpa = float(plan["computed_gpa"]) if plan and plan["computed_gpa"] is not None else 0.0
            if gpa < 3.0 or int(row["requested_credits"]) > 21:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot approve >18 credits unless GPA >= 3.0 and requested credits <= 21 (Article 4).",
                )
        conn.execute(
            "UPDATE advisor_reviews SET status = ?, advisor_id = ?, advisor_note = ?, decided_at = ? WHERE id = ?",
            (body.decision, advisor["id"], body.note.strip(), utc_now(), review_id),
        )
        log_audit(conn, actor_id=advisor["id"], actor_role="advisor", action=f"review_{body.decision}", resource_type="advisor_review", resource_id=str(review_id))
    return {"ok": True, "status": body.decision}
