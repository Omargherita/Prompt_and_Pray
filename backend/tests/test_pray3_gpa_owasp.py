from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


@pytest.fixture(scope="session")
def test_client():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        os.environ["DB_PATH"] = str(tmp / "pray3_test.db")
        os.environ["UPLOAD_DIR"] = str(tmp / "uploads")
        os.environ["AI_MODE"] = "local_binary"
        os.environ["JWT_SECRET"] = "test-secret-key-for-pray3-only-123456"

        from app import config, seed, main
        config.settings.ENABLE_DEMO_ACCOUNTS = True
        config.settings.AI_MODE = "local_binary"
        config.settings.DB_PATH = tmp / "pray3_test.db"
        config.settings.UPLOAD_DIR = tmp / "uploads"
        config.settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        seed.seed_all()

        from fastapi.testclient import TestClient
        with TestClient(main.app) as client:
            yield client


def test_anti_tampering_gpa_verifier_and_remedial_99_separation():
    from app.rules import verify_gpa_anti_tampering

    courses = [
        {"raw_code": "121601099", "catalog_code": "121601099", "name": "اللغة العربية استدراكي", "credits": 3, "grade": "F", "status": "failed", "term": "2024-1", "bucket": "remedial"},
        {"raw_code": "1910011100", "catalog_code": "1910011100", "name": "مقدمة في البرمجة", "credits": 3, "grade": "A", "status": "passed", "term": "2024-1", "bucket": "required"},
        {"raw_code": "1910011110", "catalog_code": "1910011110", "name": "برمجة كينونية 1", "credits": 3, "grade": "B", "status": "passed", "term": "2024-2", "bucket": "required"},
    ]
    # True Northfield GPA = (4.0*3 + 3.0*3)/6 = 3.50 (remedial 099 F is EXCLUDED from GPA!)
    # Tampered printed GPA = 3.90 -> MUST trigger suspected_tampering_or_ocr_error!
    res = verify_gpa_anti_tampering(
        plan_courses=courses,
        printed_gpa=3.90,
        printed_hours=6,
        grading_scale="northfield_4_0",
        gpa_tolerance=0.01,
    )
    assert res["status"] == "suspected_tampering_or_ocr_error"
    assert res["trust_printed_values"] is False
    assert res["comparison"]["computed_gpa"] == pytest.approx(3.50, abs=0.01)
    assert res["gpa_mismatch"] is True
    assert any(x["category"] == "remedial_99" and x["code"] == "121601099" for x in res["excluded_breakdown"])

    # Jordan quarter-step scale: A=3.75, B=3.00 -> (3.75+3.00)/2 = 3.375 -> 3.38
    res_jo = verify_gpa_anti_tampering(
        plan_courses=courses,
        printed_gpa=3.38,
        printed_hours=6,
        grading_scale="jordan_4_0",
        gpa_tolerance=0.01,
    )
    assert res_jo["comparison"]["computed_gpa"] == pytest.approx(3.38, abs=0.01)
    assert res_jo["status"] == "verified"


def test_reem_dual_scale_endpoint(test_client):
    tok = test_client.post("/api/auth/login", json={"email": "reem@northfield.edu", "password": "Student123!"}).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}
    plan_id = test_client.get("/api/student/plans", headers=hdr).json()["plans"][0]["id"]

    v_nf = test_client.get(f"/api/student/plans/{plan_id}/verify-gpa?scale=northfield_4_0", headers=hdr).json()
    v_jo = test_client.get(f"/api/student/plans/{plan_id}/verify-gpa?scale=jordan_4_0", headers=hdr).json()
    assert v_nf["comparison"]["computed_gpa"] == pytest.approx(2.83, abs=0.01)
    assert v_jo["comparison"]["computed_gpa"] == pytest.approx(2.87, abs=0.01)


def test_owasp_headers_status_and_fernet_crypto(test_client):
    from app.security import decrypt_secret, encrypt_secret

    r = test_client.get("/api/security/owasp-status")
    assert r.status_code == 200
    assert len(r.json()["controls"]) == 10
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert "content-security-policy" in r.headers

    ct = encrypt_secret("my-super-secret-api-key")
    assert ct != "my-super-secret-api-key"
    assert decrypt_secret(ct) == "my-super-secret-api-key"


def test_jwt_revocation_on_logout_and_adaptive_dialect(test_client):
    from app.arabic import detect_style_and_dialect

    assert detect_style_and_dialect("بدي أسجل 15 ساعة هالفصل، والخميس فاضي إذا بتقدر") == "jordanian_casual"
    assert detect_style_and_dialect("أرغب في تسجيل خمس عشرة ساعة معتمدة هذا الفصل") == "arabic_formal"
    assert detect_style_and_dialect("I want to register 15 credit hours") == "english_formal"

    login = test_client.post("/api/auth/login", json={"email": "sara@northfield.edu", "password": "Student123!"})
    tok = login.json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}
    assert test_client.get("/api/auth/me", headers=hdr).status_code == 200
    # Logout revokes token immediately!
    out = test_client.post("/api/auth/logout", headers=hdr)
    assert out.status_code == 200
    assert out.json()["revoked"] is True
    assert test_client.get("/api/auth/me", headers=hdr).status_code == 401
