from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from ..config import settings
from ..db import db_session, log_audit, utc_now
from ..security import enforce_student_ownership, get_current_user, get_user_from_token, require_student

router = APIRouter(tags=["chat"])


class ConnectionManager:
    def __init__(self) -> None:
        self.rooms: dict[int, list[WebSocket]] = {}

    async def connect(self, session_id: int, ws: WebSocket) -> None:
        await ws.accept()
        self.rooms.setdefault(session_id, []).append(ws)

    def disconnect(self, session_id: int, ws: WebSocket) -> None:
        conns = self.rooms.get(session_id, [])
        if ws in conns:
            conns.remove(ws)

    async def broadcast(self, session_id: int, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.rooms.get(session_id, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(session_id, ws)


manager = ConnectionManager()


class StartSessionRequest(BaseModel):
    topic: str = ""
    share_name_consent: bool = False   # OFF by default
    share_grades_consent: bool = False # OFF by default


class ConsentUpdateRequest(BaseModel):
    share_name_consent: bool
    share_grades_consent: bool


class SendMessageRequest(BaseModel):
    content: str


def _assert_session_participant(user: dict[str, Any], sess: Any) -> None:
    if user["role"] == "admin":
        return
    if user["role"] == "student" and int(user["id"]) == int(sess["student_id"]):
        return
    if user["role"] == "advisor" and (sess["advisor_id"] is None or int(user["id"]) == int(sess["advisor_id"])):
        return
    raise HTTPException(status_code=403, detail="Forbidden: you are not a participant in this chat session.")


@router.post("/api/chat/sessions", status_code=201)
def create_chat_session(body: StartSessionRequest, student: dict = Depends(require_student)):
    with db_session() as conn:
        # Return existing waiting/active session if student already has one open
        existing = conn.execute(
            "SELECT * FROM chat_sessions WHERE student_id = ? AND status IN ('waiting', 'active') ORDER BY id DESC LIMIT 1",
            (student["id"],),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE chat_sessions SET share_name_consent = ?, share_grades_consent = ?, topic = ? WHERE id = ?",
                (1 if body.share_name_consent else 0, 1 if body.share_grades_consent else 0, body.topic.strip() or existing["topic"], existing["id"]),
            )
            row = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (existing["id"],)).fetchone()
            return {"session": dict(row)}

        cur = conn.execute(
            """
            INSERT INTO chat_sessions (student_id, advisor_id, status, share_name_consent, share_grades_consent, topic, created_at)
            VALUES (?, NULL, 'waiting', ?, ?, ?, ?)
            """,
            (student["id"], 1 if body.share_name_consent else 0, 1 if body.share_grades_consent else 0, body.topic.strip(), utc_now()),
        )
        sid = int(cur.lastrowid)
        log_audit(conn, actor_id=student["id"], actor_role="student", action="create_chat_session", resource_type="chat_session", resource_id=str(sid))
        row = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (sid,)).fetchone()
    return {"session": dict(row)}


@router.get("/api/chat/my-sessions")
def list_student_chat_sessions(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        if user["role"] == "student":
            rows = conn.execute(
                """
                SELECT cs.*, r.rating AS my_rating, r.description AS my_rating_description
                FROM chat_sessions cs
                LEFT JOIN session_ratings r ON r.session_id = cs.id
                WHERE cs.student_id = ?
                ORDER BY cs.id DESC
                """,
                (user["id"],),
            ).fetchall()
        elif user["role"] == "advisor":
            rows = conn.execute("SELECT * FROM chat_sessions WHERE advisor_id = ? OR status = 'waiting' ORDER BY id DESC", (user["id"],)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM chat_sessions ORDER BY id DESC LIMIT 50").fetchall()
    return {"sessions": [dict(r) for r in rows]}


@router.patch("/api/chat/sessions/{session_id}/consent")
async def update_consent(session_id: int, body: ConsentUpdateRequest, student: dict = Depends(require_student)):
    with db_session() as conn:
        sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail="Session not found")
        enforce_student_ownership(student, int(sess["student_id"]), "chat_session_consent", session_id)
        conn.execute(
            "UPDATE chat_sessions SET share_name_consent = ?, share_grades_consent = ? WHERE id = ?",
            (1 if body.share_name_consent else 0, 1 if body.share_grades_consent else 0, session_id),
        )
        log_audit(
            conn, actor_id=student["id"], actor_role="student", action="update_chat_consent",
            resource_type="chat_session", resource_id=str(session_id),
            detail={"share_name": body.share_name_consent, "share_grades": body.share_grades_consent},
        )
    await manager.broadcast(
        session_id,
        {
            "type": "consent_updated",
            "share_name_consent": body.share_name_consent,
            "share_grades_consent": body.share_grades_consent,
        },
    )
    return {"ok": True, "share_name_consent": body.share_name_consent, "share_grades_consent": body.share_grades_consent}


@router.get("/api/chat/sessions/{session_id}/messages")
def get_messages(session_id: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail="Session not found")
        _assert_session_participant(user, sess)
        msgs = conn.execute(
            "SELECT id, session_id, sender_id, sender_role, content, created_at FROM chat_messages WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
    return {"session_status": sess["status"], "messages": [dict(m) for m in msgs]}


@router.post("/api/chat/sessions/{session_id}/messages", status_code=201)
async def post_message(session_id: int, body: SendMessageRequest, user: dict = Depends(get_current_user)):
    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    with db_session() as conn:
        sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail="Session not found")
        _assert_session_participant(user, sess)
        if sess["status"] == "completed":
            raise HTTPException(status_code=400, detail="Session is completed; no further messages allowed.")
        now = utc_now()
        cur = conn.execute(
            "INSERT INTO chat_messages (session_id, sender_id, sender_role, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, user["id"], user["role"], content, now),
        )
        msg = {
            "type": "message",
            "id": int(cur.lastrowid),
            "session_id": session_id,
            "sender_id": user["id"],
            "sender_role": user["role"],
            "content": content,
            "created_at": now,
        }
    await manager.broadcast(session_id, msg)
    return {"message": msg}


@router.websocket("/ws/chat/{session_id}")
async def ws_chat(websocket: WebSocket, session_id: int):
    token = websocket.cookies.get(settings.COOKIE_NAME) or websocket.query_params.get("token")
    if not token:
        await websocket.close(code=4401)
        return
    try:
        user = get_user_from_token(token)
        with db_session() as conn:
            sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
            if not sess:
                await websocket.close(code=4404)
                return
            _assert_session_participant(user, sess)
    except Exception:
        await websocket.close(code=4403)
        return

    await manager.connect(session_id, websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
                content = str(data.get("content", "")).strip()
            except json.JSONDecodeError:
                content = raw.strip()
            if not content:
                continue
            with db_session() as conn:
                sess = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
                if not sess or sess["status"] == "completed":
                    continue
                now = utc_now()
                cur = conn.execute(
                    "INSERT INTO chat_messages (session_id, sender_id, sender_role, content, created_at) VALUES (?, ?, ?, ?, ?)",
                    (session_id, user["id"], user["role"], content, now),
                )
                msg = {
                    "type": "message",
                    "id": int(cur.lastrowid),
                    "session_id": session_id,
                    "sender_id": user["id"],
                    "sender_role": user["role"],
                    "content": content,
                    "created_at": now,
                }
            await manager.broadcast(session_id, msg)
    except WebSocketDisconnect:
        manager.disconnect(session_id, websocket)
