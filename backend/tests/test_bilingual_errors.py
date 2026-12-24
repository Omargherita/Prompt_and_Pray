from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def _assert_bilingual(detail: dict, *, expected_code: str | None = None) -> None:
    assert isinstance(detail, dict), f"Expected bilingual dict detail, got: {detail!r}"
    assert isinstance(detail.get("error"), str) and detail["error"].strip()
    assert isinstance(detail.get("error_en"), str) and detail["error_en"].strip()
    assert isinstance(detail.get("error_ar"), str) and detail["error_ar"].strip()
    assert detail["error"] == detail["error_en"]
    # Verify Arabic script is actually present in error_ar
    assert any("\u0600" <= ch <= "\u06FF" for ch in detail["error_ar"]), f"Missing Arabic text: {detail['error_ar']}"
    if expected_code is not None:
        assert detail.get("code") == expected_code


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app import config, db, main, security, seed

    db_path = tmp_path / "bilingual_test.db"
    up_dir = tmp_path / "uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config.settings, "ENABLE_DEMO_ACCOUNTS", True)
    monkeypatch.setattr(config.settings, "AI_MODE", "local_binary")
    monkeypatch.setattr(config.settings, "DB_PATH", db_path)
    monkeypatch.setattr(config.settings, "UPLOAD_DIR", up_dir)
    security._FAILED_LOGINS.clear()

    db.init_db()
    seed.seed_all()

    with TestClient(main.app) as c:
        yield c
    security._FAILED_LOGINS.clear()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_auth_bilingual_errors(client: TestClient):
    r_empty = client.post("/api/auth/login", json={"email": "  ", "password": ""})
    assert r_empty.status_code == 400
    _assert_bilingual(r_empty.json()["detail"], expected_code="missing_credentials")

    r_bad = client.post("/api/auth/login", json={"email": "sara@northfield.edu", "password": "WrongPassword!"})
    assert r_bad.status_code == 401
    _assert_bilingual(r_bad.json()["detail"], expected_code="invalid_credentials")

    r_bad_email = client.post(
        "/api/auth/register",
        json={"email": "not-an-email", "password": "Password123!", "full_name": "Test Student"},
    )
    assert r_bad_email.status_code == 400
    _assert_bilingual(r_bad_email.json()["detail"], expected_code="invalid_email")

    r_reserved = client.post(
        "/api/auth/register",
        json={"email": "sara@northfield.edu", "password": "Password123!", "full_name": "Sara Copy"},
    )
    assert r_reserved.status_code == 409
    _assert_bilingual(r_reserved.json()["detail"], expected_code="email_reserved")

    r_ok = client.post(
        "/api/auth/register",
        json={"email": "fresh.student@hu.edu.jo", "password": "Password123!", "full_name": "Fresh Student"},
    )
    assert r_ok.status_code == 201
    r_dup = client.post(
        "/api/auth/register",
        json={"email": "fresh.student@hu.edu.jo", "password": "Password123!", "full_name": "Fresh Student"},
    )
    assert r_dup.status_code == 409
    _assert_bilingual(r_dup.json()["detail"], expected_code="email_already_registered")


def test_admin_bilingual_errors(client: TestClient):
    adm = _login(client, "admin@northfield.edu", "Admin123!")

    r_empty_ds = client.post("/api/admin/datasets", json={"label_en": "   "}, headers=adm)
    assert r_empty_ds.status_code == 400
    _assert_bilingual(r_empty_ds.json()["detail"], expected_code="empty_dataset_label")

    r_missing_ds = client.post("/api/admin/datasets/9999/set-default", headers=adm)
    assert r_missing_ds.status_code == 404
    _assert_bilingual(r_missing_ds.json()["detail"], expected_code="dataset_not_found")

    r_slot = client.post(
        "/api/admin/upload/unknown_slot",
        data={"dataset_id": 1},
        files={"file": ("x.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")},
        headers=adm,
    )
    assert r_slot.status_code == 400
    _assert_bilingual(r_slot.json()["detail"], expected_code="invalid_upload_slot")

    r_bad_file = client.post(
        "/api/admin/upload/catalog",
        data={"dataset_id": 1},
        files={"file": ("evil.exe", io.BytesIO(b"MZ\x90\x00binary"), "application/octet-stream")},
        headers=adm,
    )
    assert r_bad_file.status_code == 400
    det = r_bad_file.json()["detail"]
    assert det["stage"] == 1
    _assert_bilingual(det)


def test_advisor_and_chat_bilingual_errors_and_ws_reasons(client: TestClient):
    sara = _login(client, "sara@northfield.edu", "Student123!")
    laith = _login(client, "laith@northfield.edu", "Student123!")
    adv = _login(client, "advisor@northfield.edu", "Advisor123!")

    # Advisor upload strictly 403 bilingual
    r_up = client.post("/api/advisor/upload/catalog", headers=adv)
    assert r_up.status_code == 403
    _assert_bilingual(r_up.json()["detail"], expected_code="advisor_upload_forbidden")

    # Advisor missing session / invalid decision / missing review
    assert client.post("/api/advisor/sessions/9999/accept", headers=adv).status_code == 404
    _assert_bilingual(client.post("/api/advisor/sessions/9999/accept", headers=adv).json()["detail"], expected_code="session_not_found")

    r_dec = client.post("/api/advisor/reviews/9999/decide", json={"decision": "maybe"}, headers=adv)
    assert r_dec.status_code == 400
    _assert_bilingual(r_dec.json()["detail"], expected_code="invalid_review_decision")

    r_rev_404 = client.post("/api/advisor/reviews/9999/decide", json={"decision": "approved"}, headers=adv)
    assert r_rev_404.status_code == 404
    _assert_bilingual(r_rev_404.json()["detail"], expected_code="review_not_found")

    # Create two sessions to test 409 busy advisor, 403 non-participant, rating before completion, completed chat message
    s1 = client.post("/api/chat/sessions", json={"topic": "Topic 1"}, headers=sara).json()["session"]["id"]
    s2 = client.post("/api/chat/sessions", json={"topic": "Topic 2"}, headers=laith).json()["session"]["id"]

    # Non-participant student cannot view messages
    r_forb = client.get(f"/api/chat/sessions/{s1}/messages", headers=laith)
    assert r_forb.status_code == 403
    _assert_bilingual(r_forb.json()["detail"], expected_code="chat_not_participant")

    # Empty & too-long message rejected bilingually
    r_empty = client.post(f"/api/chat/sessions/{s1}/messages", json={"content": "   "}, headers=sara)
    assert r_empty.status_code == 400
    _assert_bilingual(r_empty.json()["detail"], expected_code="empty_message")

    r_long = client.post(f"/api/chat/sessions/{s1}/messages", json={"content": "x" * 2005}, headers=sara)
    assert r_long.status_code == 400
    _assert_bilingual(r_long.json()["detail"], expected_code="message_too_long")

    # Rating before completion rejected bilingually
    r_early_rate = client.post("/api/student/ratings", json={"session_id": s1, "rating": 5, "description": "early"}, headers=sara)
    assert r_early_rate.status_code == 400
    _assert_bilingual(r_early_rate.json()["detail"], expected_code="session_not_completed")

    # Accept s1 -> accepting s2 returns 409 bilingual
    assert client.post(f"/api/advisor/sessions/{s1}/accept", headers=adv).status_code == 200
    r_busy = client.post(f"/api/advisor/sessions/{s2}/accept", headers=adv)
    assert r_busy.status_code == 409
    _assert_bilingual(r_busy.json()["detail"], expected_code="advisor_session_busy")

    # Complete s1 -> completing again returns 400, posting message returns 400
    assert client.post(f"/api/advisor/sessions/{s1}/complete", headers=adv).status_code == 200
    r_comp_again = client.post(f"/api/advisor/sessions/{s1}/complete", headers=adv)
    assert r_comp_again.status_code == 400
    _assert_bilingual(r_comp_again.json()["detail"], expected_code="session_already_completed")

    r_after = client.post(f"/api/chat/sessions/{s1}/messages", json={"content": "hello"}, headers=sara)
    assert r_after.status_code == 400
    _assert_bilingual(r_after.json()["detail"], expected_code="session_completed")

    # WebSocket close reasons must be bilingual and <= 123 UTF-8 bytes
    from app.routers.chat import _WS_CLOSE_AUTH_REQUIRED, _WS_CLOSE_FORBIDDEN, _WS_CLOSE_NOT_FOUND

    for reason in (_WS_CLOSE_AUTH_REQUIRED, _WS_CLOSE_FORBIDDEN, _WS_CLOSE_NOT_FOUND):
        assert len(reason.encode("utf-8")) <= 123
        assert any("\u0600" <= ch <= "\u06FF" for ch in reason)

    # WebSocket empty & completed-session error frames are bilingual
    sara_tok = sara["Authorization"].split(" ", 1)[1]
    with client.websocket_connect(f"/ws/chat/{s1}?token={sara_tok}") as ws:
        ws.send_json({"content": "   "})
        err_empty = ws.receive_json()
        assert err_empty["type"] == "error"
        _assert_bilingual(err_empty, expected_code="empty_message")

        ws.send_json({"content": "After completion"})
        err_comp = ws.receive_json()
        assert err_comp["type"] == "error"
        _assert_bilingual(err_comp, expected_code="session_completed")


def test_student_and_rag_bilingual_errors(client: TestClient):
    sara = _login(client, "sara@northfield.edu", "Student123!")

    # Whitespace prompt & guide question
    r_sp = client.post("/api/student/build-schedule", json={"prompt": "   ", "lang": "ar"}, headers=sara)
    assert r_sp.status_code == 400
    _assert_bilingual(r_sp.json()["detail"], expected_code="empty_schedule_prompt")

    r_gq = client.post("/api/student/ask-guide", json={"question": "   "}, headers=sara)
    assert r_gq.status_code == 400
    _assert_bilingual(r_gq.json()["detail"], expected_code="empty_guide_question")

    r_wi = client.post("/api/student/what-if", json={"postpone_or_fail_codes": ["  "]}, headers=sara)
    assert r_wi.status_code == 400
    _assert_bilingual(r_wi.json()["detail"], expected_code="empty_what_if_codes")

    r_scale = client.get("/api/student/plans/1/verify-gpa?scale=invalid", headers=sara)
    assert r_scale.status_code == 400
    _assert_bilingual(r_scale.json()["detail"], expected_code="invalid_grading_scale")

    r_plan404 = client.get("/api/student/plans/9999/verify-gpa?scale=northfield_4_0", headers=sara)
    assert r_plan404.status_code == 404
    _assert_bilingual(r_plan404.json()["detail"], expected_code="plan_not_found")

    r_cr = client.post("/api/student/advisor-reviews", json={"requested_credits": 30}, headers=sara)
    assert r_cr.status_code == 400
    _assert_bilingual(r_cr.json()["detail"], expected_code="invalid_requested_credits")

    # Fresh student without confirmed plan gets bilingual 400
    reg = client.post(
        "/api/auth/register",
        json={"email": "noplan@hu.edu.jo", "password": "Password123!", "full_name": "No Plan"},
    )
    assert reg.status_code == 201
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    for method, path, payload in [
        ("GET", "/api/student/what-can-i-take", None),
        ("POST", "/api/student/build-schedule", {"prompt": "بدي 15 ساعة", "lang": "ar"}),
        ("POST", "/api/student/what-if", {"postpone_or_fail_codes": ["1910011100"]}),
    ]:
        r = client.request(method, path, json=payload, headers=hdr)
        assert r.status_code == 400
        _assert_bilingual(r.json()["detail"], expected_code="confirmed_plan_required")

    # RAG out-of-scope refusal is bilingual with verified Art. 19 citation
    r_oos = client.post("/api/student/ask-guide", json={"question": "وين موقف الباصات؟"}, headers=sara)
    assert r_oos.status_code == 200
    d = r_oos.json()
    assert d["covered"] is False
    assert d["answer_ar"].strip() and d["answer_en"].strip()
    assert d["referral_citation"]["article"] == 19
    assert d["referral_citation"]["verified_verbatim"] is True

    # arabic.py OCR warning is bilingual
    from app.arabic import term_code_ocr_fix

    fixed, warns = term_code_ocr_fix("1910O11100")
    assert fixed == "1910011100"
    assert warns and any("\u0600" <= ch <= "\u06FF" for ch in warns[0])


def test_plan_upload_and_retrieval_expose_questions_ar_and_warnings_ar(client: TestClient):
    sara = _login(client, "sara@northfield.edu", "Student123!")

    # Existing seeded plan (legacy list JSON) still exposes questions_ar and warnings_ar lists
    plans_before = client.get("/api/student/plans", headers=sara).json()["plans"]
    assert len(plans_before) >= 1
    for p in plans_before:
        assert isinstance(p["questions"], list)
        assert isinstance(p["questions_ar"], list)
        assert isinstance(p["warnings"], list)
        assert isinstance(p["warnings_ar"], list)

    # Upload real study plan PDF and verify upload response + subsequent GET /plans expose questions_ar & warnings_ar
    pdf_path = REPO_ROOT / "requirements and resources" / "resources" / "plans" / "s1001-plan.pdf"
    if pdf_path.exists():
        with pdf_path.open("rb") as f:
            r_up = client.post(
                "/api/student/plans/upload",
                files={"file": ("s1001-plan.pdf", f, "application/pdf")},
                headers=sara,
            )
        assert r_up.status_code == 200, r_up.text
        up_plan = r_up.json()["plan"]
        assert isinstance(up_plan["questions"], list)
        assert isinstance(up_plan["questions_en"], list)
        assert isinstance(up_plan["questions_ar"], list)
        assert isinstance(up_plan["warnings"], list)
        assert isinstance(up_plan["warnings_en"], list)
        assert isinstance(up_plan["warnings_ar"], list)
        assert up_plan["questions"] == up_plan["questions_en"]
        assert up_plan["warnings"] == up_plan["warnings_en"]

        # Verify persisted retrieval matches upload payload
        fetched = next(p for p in client.get("/api/student/plans", headers=sara).json()["plans"] if p["id"] == up_plan["id"])
        assert fetched["questions_ar"] == up_plan["questions_ar"]
        assert fetched["warnings_ar"] == up_plan["warnings_ar"]


def test_auto_detect_dataset_hu_origin_and_special_statuses(client: TestClient):
    from app.arabic import is_remedial_99, normalize_grade

    # 1) All special course statuses normalize cleanly (never dropped or miscounted)
    assert normalize_grade("معفى") == ("EXEMPT", "exempt")
    assert normalize_grade("تدرس") == ("IN_PROGRESS", "in_progress")
    assert normalize_grade("تدرس/هـ") == ("F", "retaking_failed")
    assert normalize_grade("هـ/تدرس") == ("F", "retaking_failed")
    assert normalize_grade("ب+ (معادة)") == ("B+", "passed")
    assert normalize_grade("C+ معادة") == ("C+", "passed")
    assert normalize_grade("منسحب") == ("W", "withdrawn")
    assert normalize_grade("W") == ("W", "withdrawn")
    assert normalize_grade("غير مكتمل") == ("I", "incomplete")
    assert normalize_grade("I") == ("I", "incomplete")
    assert normalize_grade("T") == ("P", "passed")
    assert normalize_grade("TR") == ("P", "passed")
    assert normalize_grade("مك") == ("P", "passed")
    assert normalize_grade("معادلة") == ("P", "passed")
    assert normalize_grade("راسب") == ("F", "failed")
    assert is_remedial_99("7706061099", "لغة إنجليزية استدراكي") is True

    sara = _login(client, "sara@northfield.edu", "Student123!")

    # 2) Server-side dataset auto-detection when uploading ONLY `file` (no dataset_id)
    report_pdf = REPO_ROOT / "requirements and resources" / "resources" / "report-sample" / "plan-report.pdf"
    if report_pdf.exists():
        with report_pdf.open("rb") as f:
            r_auto = client.post(
                "/api/student/plans/upload",
                files={"file": ("plan-report.pdf", f, "application/pdf")},
                headers=sara,
            )
        assert r_auto.status_code == 200, r_auto.text
        body = r_auto.json()
        assert "report-sample" in body["auto_detected_dataset"]["slug"]
        assert body["auto_detected_dataset"]["matched_courses"] >= 10
        assert body["plan"]["dataset_id"] == body["auto_detected_dataset"]["id"]

    # 3) Foreign university PDF is rejected with clear bilingual AR/EN error
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 72),
        "University of Jordan - Official Academic Transcript\n"
        "Student ID: 20240001\n"
        "Course Code   Course Name   Credits   Grade\n"
        "1901101       Calculus 1    3         A\n"
        "1901102       Physics 1     3         B+\n"
        "GPA: 3.65   Completed Hours: 6",
    )
    foreign_bytes = doc.tobytes()
    doc.close()

    r_foreign = client.post(
        "/api/student/plans/upload",
        files={"file": ("uj-plan.pdf", io.BytesIO(foreign_bytes), "application/pdf")},
        headers=sara,
    )
    assert r_foreign.status_code == 400, r_foreign.text
    det_foreign = r_foreign.json()["detail"]
    _assert_bilingual(det_foreign, expected_code="unsupported_university_plan")
    assert det_foreign.get("hint_en") and det_foreign.get("hint_ar")

    # 4) Verify parse_study_plan_file is called ONLY ONCE during upload (no double-parsing on dataset auto-detect)
    if report_pdf.exists():
        import app.routers.student as student_router

        orig_parse = student_router.parse_study_plan_file
        call_count = {"n": 0}

        def _counting_parse(*args, **kwargs):
            call_count["n"] += 1
            return orig_parse(*args, **kwargs)

        student_router.parse_study_plan_file = _counting_parse
        try:
            with report_pdf.open("rb") as f:
                r_once = client.post(
                    "/api/student/plans/upload",
                    files={"file": ("plan-report.pdf", f, "application/pdf")},
                    headers=sara,
                )
            assert r_once.status_code == 200, r_once.text
            assert call_count["n"] == 1
        finally:
            student_router.parse_study_plan_file = orig_parse


def test_username_auth_bundled_guide_and_admin_ai_config(client: TestClient):
    # 1) Login with username / identifier / email prefix
    r_id = client.post("/api/auth/login", json={"identifier": "sara", "password": "Student123!"})
    assert r_id.status_code == 200, r_id.text
    assert r_id.json()["user"]["username"] == "sara"

    r_un = client.post("/api/auth/login", json={"username": "advisor", "password": "Advisor123!"})
    assert r_un.status_code == 200, r_un.text
    assert r_un.json()["user"]["role"] == "advisor"

    # Register with invalid username -> bilingual 400
    r_bad_u = client.post(
        "/api/auth/register",
        json={"email": "new1@hu.edu.jo", "username": "bad name!", "password": "Password123!", "full_name": "New One"},
    )
    assert r_bad_u.status_code == 400
    _assert_bilingual(r_bad_u.json()["detail"], expected_code="invalid_username")

    # Register with custom username, login with it, and reject duplicate username -> bilingual 409
    r_reg = client.post(
        "/api/auth/register",
        json={"email": "ahmad@hu.edu.jo", "username": "ahmad_hu", "password": "Password123!", "full_name": "Ahmad HU"},
    )
    assert r_reg.status_code == 201, r_reg.text
    assert r_reg.json()["user"]["username"] == "ahmad_hu"
    assert client.post("/api/auth/login", json={"identifier": "ahmad_hu", "password": "Password123!"}).status_code == 200

    r_dup_u = client.post(
        "/api/auth/register",
        json={"email": "ahmad2@hu.edu.jo", "username": "ahmad_hu", "password": "Password123!", "full_name": "Ahmad Two"},
    )
    assert r_dup_u.status_code == 409
    _assert_bilingual(r_dup_u.json()["detail"], expected_code="username_already_taken")

    # 2) Admin dataset creation auto-indexes bundled HU guide + guide upload rejected with bilingual 400
    adm = _login(client, "admin@northfield.edu", "Admin123!")
    r_ds = client.post("/api/admin/datasets", json={"label_en": "HU Software Engineering", "label_ar": "هندسة البرمجيات"}, headers=adm)
    assert r_ds.status_code == 201, r_ds.text
    new_ds_id = r_ds.json()["id"]
    ds_list = client.get("/api/admin/datasets", headers=adm).json()["datasets"]
    created = next(d for d in ds_list if d["id"] == new_ds_id)
    assert created["article_count"] >= 20
    assert created["guide_filename"] == "hu_registration_guide.md"
    assert created["term"] == ""

    r_guide_up = client.post(
        "/api/admin/upload/guide",
        data={"dataset_id": new_ds_id},
        files={"file": ("guide.md", io.BytesIO(b"# Guide\n"), "text/markdown")},
        headers=adm,
    )
    assert r_guide_up.status_code == 400
    _assert_bilingual(r_guide_up.json()["detail"], expected_code="guide_bundled_server_side")

    # 3) Admin GET/PUT /api/admin/ai-config with Fernet key retention & validation
    r_get = client.get("/api/admin/ai-config", headers=adm)
    assert r_get.status_code == 200, r_get.text
    cfg = r_get.json()
    assert isinstance(cfg["detected_cli_binaries"], list)
    names = {item["name"] for item in cfg["detected_cli_binaries"]}
    assert {"codex", "gemini", "claude", "t3", "t3-code", "agy", "opencode", "aider"}.issubset(names)
    assert all(isinstance(item["installed"], bool) and "path" in item for item in cfg["detected_cli_binaries"])

    # Accepts expanded CLI binaries (e.g. t3, opencode, agy)
    r_cli_ok = client.put("/api/admin/ai-config", json={"mode": "cli_agent", "cli_binary": "opencode"}, headers=adm)
    assert r_cli_ok.status_code == 200, r_cli_ok.text
    assert r_cli_ok.json()["cli_binary"] == "opencode"
    assert isinstance(r_cli_ok.json()["detected_cli_binaries"], list)

    r_bad_mode = client.put("/api/admin/ai-config", json={"mode": "ollama"}, headers=adm)
    assert r_bad_mode.status_code == 400
    _assert_bilingual(r_bad_mode.json()["detail"], expected_code="invalid_ai_mode")

    r_bad_cli = client.put("/api/admin/ai-config", json={"mode": "cli_agent", "cli_binary": "bash"}, headers=adm)
    assert r_bad_cli.status_code == 400
    _assert_bilingual(r_bad_cli.json()["detail"], expected_code="invalid_cli_binary")

    r_save = client.put(
        "/api/admin/ai-config",
        json={"mode": "gemini", "cli_binary": "gemini", "model": "gemini-2.5-flash", "api_key": "sk-hu-test-9876"},
        headers=adm,
    )
    assert r_save.status_code == 200, r_save.text
    saved = r_save.json()
    assert saved["mode"] == "gemini"
    assert saved["has_api_key"] is True
    assert saved["api_key_masked"].endswith("9876")
    assert "api_key" not in saved

    # Blank/omitted api_key retains existing encrypted key
    r_retain = client.put(
        "/api/admin/ai-config",
        json={"mode": "gemini", "cli_binary": "gemini", "model": "gemini-2.5-pro", "api_key": ""},
        headers=adm,
    )
    assert r_retain.status_code == 200
    assert r_retain.json()["has_api_key"] is True
    assert r_retain.json()["api_key_masked"].endswith("9876")

    # clear_api_key=True removes it
    r_clear = client.put(
        "/api/admin/ai-config",
        json={"mode": "local_binary", "cli_binary": "codex", "clear_api_key": True},
        headers=adm,
    )
    assert r_clear.status_code == 200
    assert r_clear.json()["has_api_key"] is False
    assert r_clear.json()["api_key_masked"] == ""

    # Verify audit logs never contain the plaintext key
    logs = client.get("/api/admin/audit-logs?limit=20", headers=adm).json()["logs"]
    assert all("sk-hu-test-9876" not in str(lg) for lg in logs)


def test_admin_and_student_semester_type_wiring(client: TestClient):
    adm = _login(client, "admin@northfield.edu", "Admin123!")
    sara = _login(client, "sara@northfield.edu", "Student123!")

    # Invalid semester_type returns bilingual 400
    r_bad = client.post(
        "/api/admin/datasets",
        json={"label_en": "Winter Term", "semester_type": "winter"},
        headers=adm,
    )
    assert r_bad.status_code == 400
    _assert_bilingual(r_bad.json()["detail"], expected_code="invalid_semester_type")

    # Valid summer semester creation persists and exposes semester_type='summer'
    r_sum = client.post(
        "/api/admin/datasets",
        json={"label_en": "Summer 2027", "label_ar": "الصيفي 2027", "semester_type": "summer"},
        headers=adm,
    )
    assert r_sum.status_code == 201, r_sum.text
    assert r_sum.json()["semester_type"] == "summer"
    sum_id = r_sum.json()["id"]

    adm_ds = next(d for d in client.get("/api/admin/datasets", headers=adm).json()["datasets"] if d["id"] == sum_id)
    assert adm_ds["semester_type"] == "summer"
    stu_ds = next(d for d in client.get("/api/student/datasets", headers=sara).json()["datasets"] if d["id"] == sum_id)
    assert stu_ds["semester_type"] == "summer"

    # When Sara's active dataset is switched to semester_type='summer', build-schedule enforces <= 9 credits
    from app.db import db_session

    with db_session() as conn:
        conn.execute("UPDATE datasets SET semester_type = 'summer' WHERE id = 1")
    r_sched = client.post(
        "/api/student/build-schedule",
        json={"prompt": "بدي أسجل 15 ساعة هالفصل", "lang": "ar"},
        headers=sara,
    )
    assert r_sched.status_code == 200, r_sched.text
    body = r_sched.json()
    assert body["semester_type"] == "summer"
    assert body["rule_max_credits"] == 9
    for sc in body["schedules"]:
        assert sc["total_credits"] <= 9


def test_admin_catalog_and_timetable_preview_and_edit(client: TestClient):
    adm = _login(client, "admin@northfield.edu", "Admin123!")
    sara = _login(client, "sara@northfield.edu", "Student123!")

    # Non-admin strictly 403
    assert client.get("/api/admin/datasets/1/catalog", headers=sara).status_code == 403
    assert client.get("/api/admin/datasets/1/timetable", headers=sara).status_code == 403

    # Missing dataset -> bilingual 404
    r_404 = client.get("/api/admin/datasets/9999/catalog", headers=adm)
    assert r_404.status_code == 404
    _assert_bilingual(r_404.json()["detail"], expected_code="dataset_not_found")

    # Create fresh semester to test full GET/PUT catalog & timetable lifecycle
    ds_id = client.post(
        "/api/admin/datasets",
        json={"label_en": "HU Fall 2027", "label_ar": "الأول 2027", "semester_type": "first", "term": "2027-1"},
        headers=adm,
    ).json()["id"]

    # Invalid catalog payloads -> bilingual 400
    r_dup = client.put(
        f"/api/admin/datasets/{ds_id}/catalog",
        json={
            "courses": [
                {"code": "1910011100", "name": "Intro CS", "credits": 3},
                {"code": "1910011100", "name": "Duplicate CS", "credits": 3},
            ]
        },
        headers=adm,
    )
    assert r_dup.status_code == 400
    _assert_bilingual(r_dup.json()["detail"], expected_code="duplicate_course_code")

    # Valid PUT catalog -> GET catalog reflects edits
    r_cat = client.put(
        f"/api/admin/datasets/{ds_id}/catalog",
        json={
            "courses": [
                {"code": "1910011100", "name": "Programming 1", "credits": 3, "category": "required", "prerequisites": "", "equivalent_codes": "151001100"},
                {"code": "1910011110", "name": "OOP 1", "credits": 3, "category": "required", "prerequisites": "1910011100"},
            ]
        },
        headers=adm,
    )
    assert r_cat.status_code == 200, r_cat.text
    assert r_cat.json()["count"] == 2
    g_cat = client.get(f"/api/admin/datasets/{ds_id}/catalog", headers=adm).json()
    assert g_cat["count"] == 2
    assert g_cat["courses"][0]["code"] == "1910011100"
    assert g_cat["courses"][0]["equivalent_codes"] == "151001100"

    # Invalid timetable time order -> bilingual 400
    r_bad_t = client.put(
        f"/api/admin/datasets/{ds_id}/timetable",
        json={"sections": [{"course_code": "1910011100", "section_no": "1", "days": "Sun Tue", "start_time": "11:00", "end_time": "10:00"}]},
        headers=adm,
    )
    assert r_bad_t.status_code == 400
    _assert_bilingual(r_bad_t.json()["detail"], expected_code="invalid_timetable_row")

    # Valid PUT timetable -> GET timetable reflects edits & enriches course name/credits
    r_tt = client.put(
        f"/api/admin/datasets/{ds_id}/timetable",
        json={
            "sections": [
                {
                    "course_code": "1910011100",
                    "section_no": "1",
                    "days": "Sun Tue Thu",
                    "start_time": "09:30",
                    "end_time": "10:30",
                    "room": "IT-201",
                    "instructor": "Dr. Ahmad",
                    "seats_left": 25,
                    "term": "2027-1",
                }
            ]
        },
        headers=adm,
    )
    assert r_tt.status_code == 200, r_tt.text
    assert r_tt.json()["count"] == 1
    assert r_tt.json()["has_seats"] is True
    g_tt = client.get(f"/api/admin/datasets/{ds_id}/timetable", headers=adm).json()
    assert g_tt["count"] == 1
    sec = g_tt["sections"][0]
    assert sec["course_code"] == "1910011100"
    assert sec["section_no"] == "1"
    assert sec["seats_left"] == 25
    assert sec["name"] == "Programming 1"
    assert sec["credits"] == 3

    # Bidi control marks & Arabic-Indic digits are normalized on PUT catalog & timetable
    r_bidi_cat = client.put(
        f"/api/admin/datasets/{ds_id}/catalog",
        json={
            "courses": [
                {
                    "code": "\u2066١٩١٠٠١١١٠٠\u2069",
                    "name": "Programming 1",
                    "credits": 3,
                    "prerequisites": "\u200e١٩١٠٠١١٠٩٩\u200f",
                    "equivalent_codes": "\u202a١٥١٠٠١١٠٠\u202c",
                }
            ]
        },
        headers=adm,
    )
    assert r_bidi_cat.status_code == 200, r_bidi_cat.text
    c0 = r_bidi_cat.json()["courses"][0]
    assert c0["code"] == "1910011100"
    assert c0["prerequisites"] == "1910011099"
    assert c0["equivalent_codes"] == "151001100"

    r_bidi_tt = client.put(
        f"/api/admin/datasets/{ds_id}/timetable",
        json={
            "sections": [
                {
                    "course_code": "\u200f١٩١٠٠١١١٠٠\u200e",
                    "section_no": "\u2066٢\u2069",
                    "days": "Sun Tue",
                    "start_time": "\u200e٠٩:٣٠\u200f",
                    "end_time": "\u200e١٠:٣٠\u200f",
                }
            ]
        },
        headers=adm,
    )
    assert r_bidi_tt.status_code == 200, r_bidi_tt.text
    s0 = r_bidi_tt.json()["sections"][0]
    assert s0["course_code"] == "1910011100"
    assert s0["section_no"] == "2"
    assert s0["start_time"] == "09:30"
    assert s0["end_time"] == "10:30"

    # POST /api/admin/ai-models (admin-only, curated fallback + validation)
    assert client.post("/api/admin/ai-models", json={"mode": "gemini"}, headers=sara).status_code == 403
    r_m_bad = client.post("/api/admin/ai-models", json={"mode": "ollama"}, headers=adm)
    assert r_m_bad.status_code == 400
    _assert_bilingual(r_m_bad.json()["detail"], expected_code="invalid_ai_mode")

    for payload, exp_provider in [
        ({"mode": "gemini"}, "gemini"),
        ({"mode": "claude"}, "claude"),
        ({"mode": "codex"}, "codex"),
        ({"mode": "cli_agent", "cli_binary": "t3"}, "cli_agent:t3"),
        ({"mode": "local_binary"}, "local_binary"),
    ]:
        rm = client.post("/api/admin/ai-models", json=payload, headers=adm)
        assert rm.status_code == 200, rm.text
        md = rm.json()
        assert md["provider"] == exp_provider
        assert md["source"] in {"live", "fallback"}
        assert isinstance(md["models"], list) and len(md["models"]) >= 1
        assert all("id" in x and "label" in x for x in md["models"])


def test_multiturn_schedule_chat_and_configured_ai_invocation(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    adm = _login(client, "admin@northfield.edu", "Admin123!")
    sara = _login(client, "sara@northfield.edu", "Student123!")

    # 1) Multi-turn history refinement (turn 1: 15 cr no 8 AM -> turn 2: refine to 12 cr, allow 8 AM)
    r_mt = client.post(
        "/api/student/build-schedule",
        json={
            "prompt": "طيب خلّيها 12 ساعة وعادي محاضرات الساعة 8",
            "lang": "ar",
            "history": [
                {"role": "user", "text": "بدي أسجل 15 ساعة هالفصل وما بدي محاضرات الساعة 8"},
                {"role": "assistant", "text": "جهزتلك خيارات لـ 15 ساعة."},
            ],
        },
        headers=sara,
    )
    assert r_mt.status_code == 200, r_mt.text
    d_mt = r_mt.json()
    assert d_mt["intent"]["conditions"]["target_credits"] == 12
    assert d_mt["intent"]["conditions"]["no_start_before_min"] is None
    assert d_mt["assistant_reply_ar"].strip() and d_mt["assistant_reply_en"].strip()
    assert d_mt["ai_provider_used"] == "local_binary"
    assert d_mt["used_configured_ai"] is False

    # 2) Configured external AI is actually invoked on PII-stripped prompt when enabled
    r_cfg = client.put(
        "/api/admin/ai-config",
        json={"mode": "gemini", "model": "gemini-2.5-flash", "api_key": "sk-live-test-1234"},
        headers=adm,
    )
    assert r_cfg.status_code == 200

    import app.ai_gateway as gw

    captured: dict = {}

    def _fake_invoke(conn, *, student, purpose, prompt_text, system_prompt=""):
        captured["purpose"] = purpose
        captured["prompt_text"] = prompt_text
        captured["system_prompt"] = system_prompt
        return {
            "used_external": True,
            "provider": "gemini",
            "text": '{"reply_ar": "رتّبتلك جدول بـ 12 ساعة وبأقل أيام دوام ممكنة!", "reply_en": "Built a 12-credit schedule with minimal campus days!"}',
            "outbound_ai_log_id": 1,
        }

    monkeypatch.setattr(gw, "invoke_configured_ai_text", _fake_invoke)
    r_ai = client.post(
        "/api/student/build-schedule",
        json={"prompt": "بدي 12 ساعة بأقل أيام دوام", "lang": "ar", "history": []},
        headers=sara,
    )
    assert r_ai.status_code == 200, r_ai.text
    d_ai = r_ai.json()
    assert d_ai["used_configured_ai"] is True
    assert d_ai["ai_provider_used"] == "gemini"
    assert "أقل أيام دوام" in d_ai["assistant_reply_ar"]
    assert "minimal campus days" in d_ai["assistant_reply_en"]
    assert captured["purpose"] == "schedule_chat_reply"
    assert "hu_rules_digest" in captured["prompt_text"]
    assert "eligibility_summary" in captured["prompt_text"]
    assert "jordan_4_0" in captured["prompt_text"]
    assert "R1-R11" in captured["system_prompt"]
    assert "Article 19" in captured["system_prompt"]
    assert "sara@northfield.edu" not in captured["prompt_text"]
    assert "سارة" not in captured["prompt_text"]

    # 3) Direct follow-up about a blocked course explains the exact reason & suggests alternatives in local mode
    client.put("/api/admin/ai-config", json={"mode": "local_binary", "clear_api_key": True}, headers=adm)
    elig_rows = client.get("/api/student/what-can-i-take", headers=sara).json()["courses"]
    blocked_course = next((c for c in elig_rows if c["status"] == "blocked"), None)
    if blocked_course:
        r_blk = client.post(
            "/api/student/build-schedule",
            json={"prompt": f"ليش ما بقدر آخذ {blocked_course['code']}؟ شو بقدر أسجل بدالها؟", "lang": "ar"},
            headers=sara,
        )
        assert r_blk.status_code == 200, r_blk.text
        db_res = r_blk.json()
        assert blocked_course["code"] in db_res["assistant_reply_ar"]
        assert blocked_course["code"] in db_res["assistant_reply_en"]


def test_register_strict_xor_email_or_university_id_and_login(client: TestClient):
    # Neither email nor university_id -> bilingual 400
    r_neither = client.post(
        "/api/auth/register",
        json={"password": "Password123!", "full_name": "Neither Student"},
    )
    assert r_neither.status_code == 400
    _assert_bilingual(r_neither.json()["detail"], expected_code="register_xor_neither")

    # Both email AND university_id -> bilingual 400
    r_both = client.post(
        "/api/auth/register",
        json={"email": "both@hu.edu.jo", "university_id": "2231456", "password": "Password123!", "full_name": "Both Student"},
    )
    assert r_both.status_code == 400
    _assert_bilingual(r_both.json()["detail"], expected_code="register_xor_both")

    # University ID only (including Arabic-Indic digits!) -> 201 + login by university ID works
    r_uni = client.post(
        "/api/auth/register",
        json={"university_id": "٢٢٣١٤٥٦", "password": "Password123!", "full_name": "Uni ID Student"},
    )
    assert r_uni.status_code == 201, r_uni.text
    u = r_uni.json()["user"]
    assert u["university_id"] == "2231456"
    assert u["email"] == "2231456@id.hu.local"
    assert u["username"] == "2231456"

    # Duplicate University ID -> bilingual 409
    r_dup_uni = client.post(
        "/api/auth/register",
        json={"university_id": "2231456", "password": "Password123!", "full_name": "Dup Uni"},
    )
    assert r_dup_uni.status_code == 409
    _assert_bilingual(r_dup_uni.json()["detail"], expected_code="university_id_already_registered")

    # Login using University ID (ASCII & Arabic-Indic)
    assert client.post("/api/auth/login", json={"identifier": "2231456", "password": "Password123!"}).status_code == 200
    assert client.post("/api/auth/login", json={"identifier": "٢٢٣١٤٥٦", "password": "Password123!"}).status_code == 200


def test_agy_live_model_probe_and_cli_flags(client: TestClient, monkeypatch):
    import types
    import app.ai_gateway as gw
    from app.db import db_session, save_ai_settings

    monkeypatch.setattr(
        gw,
        "detect_installed_cli_binaries",
        lambda: [{"name": "agy", "installed": True, "path": "/usr/local/bin/agy"}],
    )

    recorded_calls: list[dict] = []

    def _fake_run(cmd, **kwargs):
        recorded_calls.append(
            {
                "cmd": list(cmd),
                "timeout": kwargs.get("timeout"),
                "stdin": kwargs.get("stdin"),
                "encoding": kwargs.get("encoding"),
                "errors": kwargs.get("errors"),
            }
        )
        if cmd[1:] == ["models"]:
            return types.SimpleNamespace(
                returncode=0,
                stdout=(
                    "Available models:\n"
                    "  \x1b[32mgemini-helium-medium\x1b[0m   Gemini Helium (Medium)\n"
                    "• gemini-4-hydrogen-high\n"
                ),
                stderr="",
            )
        return types.SimpleNamespace(returncode=0, stdout="OK from agy", stderr="")

    monkeypatch.setattr(gw.subprocess, "run", _fake_run)

    with db_session() as conn:
        # 1) Probe `agy models` live
        res = gw.fetch_available_ai_models(conn, mode="cli_agent", cli_binary="agy")
        assert res["source"] == "live"
        model_ids = [m["id"] for m in res["models"]]
        assert "default" in model_ids
        assert "gemini-helium-medium" in model_ids
        assert "gemini-4-hydrogen-high" in model_ids
        probe_call = recorded_calls[-1]
        assert probe_call["stdin"] == gw.subprocess.DEVNULL
        assert probe_call["encoding"] == "utf-8"
        assert probe_call["errors"] == "replace"

        # 2) Invoke agy with non-default model -> passes --output-format text --disable-slash-commands --model <m> & timeout=60
        save_ai_settings(conn, mode="cli_agent", cli_binary="agy", model="gemini-helium-medium")
        out1 = gw.invoke_configured_ai_text(conn, student=None, purpose="test_agy", prompt_text="Hello")
        assert out1["used_external"] is True
        assert out1["text"] == "OK from agy"
        call1 = recorded_calls[-1]
        assert call1["timeout"] == 60
        assert call1["stdin"] == gw.subprocess.DEVNULL
        assert call1["encoding"] == "utf-8"
        assert call1["errors"] == "replace"
        assert "--output-format" in call1["cmd"]
        assert "text" in call1["cmd"]
        assert "--disable-slash-commands" in call1["cmd"]
        assert "--model" in call1["cmd"]
        assert "gemini-helium-medium" in call1["cmd"]

        # 3) Invoke agy with default model -> omits --model
        save_ai_settings(conn, mode="cli_agent", cli_binary="agy", model="default")
        out2 = gw.invoke_configured_ai_text(conn, student=None, purpose="test_agy_default", prompt_text="Hello")
        assert out2["used_external"] is True
        call2 = recorded_calls[-1]
        assert call2["timeout"] == 60
        assert "--output-format" in call2["cmd"]
        assert "--disable-slash-commands" in call2["cmd"]
        assert "--model" not in call2["cmd"]

        # 4) schedule_chat_reply uses tight 15s CLI timeout so Build Schedule never stalls for 60s
        out3 = gw.invoke_configured_ai_text(conn, student=None, purpose="schedule_chat_reply", prompt_text="Hello")
        assert out3["used_external"] is True
        assert recorded_calls[-1]["timeout"] == 15


def test_build_schedule_grounds_active_semester_and_student_courses(client: TestClient, monkeypatch):
    adm = _login(client, "admin@northfield.edu", "Admin123!")
    sara = _login(client, "sara@northfield.edu", "Student123!")

    # Configure fake external AI to capture summary_obj
    assert client.put(
        "/api/admin/ai-config",
        json={"mode": "gemini", "model": "gemini-2.5-flash", "api_key": "sk-grounding-test"},
        headers=adm,
    ).status_code == 200

    import json as _json
    import app.ai_gateway as gw

    captured: dict = {}

    def _fake_invoke(conn, *, student, purpose, prompt_text, system_prompt=""):
        captured["purpose"] = purpose
        captured["summary"] = _json.loads(prompt_text)
        return {
            "used_external": True,
            "provider": "gemini",
            "text": '{"reply_ar": "جدول مبني على خطتك والفصل الفعّال.", "reply_en": "Schedule grounded on your plan and active semester."}',
            "outbound_ai_log_id": 1,
        }

    monkeypatch.setattr(gw, "invoke_configured_ai_text", _fake_invoke)

    r = client.post(
        "/api/student/build-schedule",
        json={"prompt": "بدي 12 ساعة بأقل أيام دوام", "lang": "ar"},
        headers=sara,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["dataset_id"] >= 1
    assert isinstance(body.get("dataset"), dict) and body["dataset"]["id"] == body["dataset_id"]
    summary = captured["summary"]
    assert isinstance(summary.get("active_semester"), dict)
    assert summary["active_semester"]["label_en"] == body["dataset"]["label_en"]
    assert isinstance(summary.get("passed_courses"), list) and len(summary["passed_courses"]) > 0
    assert "in_progress_courses" in summary and "failed_courses" in summary










