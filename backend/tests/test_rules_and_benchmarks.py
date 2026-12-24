from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Isolate test DB per session so we never pollute local app data
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


@pytest.fixture(scope="session")
def test_client():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        os.environ["DB_PATH"] = str(tmp / "test.db")
        os.environ["UPLOAD_DIR"] = str(tmp / "uploads")
        os.environ["AI_MODE"] = "local_binary"
        os.environ["JWT_SECRET"] = "test-secret-key-for-pytest-only-123456"

        # Reload config with temp paths
        from app import config, db, seed, main
        config.settings.ENABLE_DEMO_ACCOUNTS = True
        config.settings.AI_MODE = "local_binary"
        config.settings.DB_PATH = tmp / "test.db"
        config.settings.UPLOAD_DIR = tmp / "uploads"
        config.settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        seed.seed_all()

        from fastapi.testclient import TestClient
        with TestClient(main.app) as client:
            yield client


def _login(client, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_offline_mode(test_client):
    r = test_client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["ai_mode"] == "local_binary"


def test_s1001_benchmark_gpa_and_hours(test_client):
    hdr = _login(test_client, "sara@northfield.edu", "Student123!")
    r = test_client.get("/api/student/plans", headers=hdr)
    assert r.status_code == 200
    plan = r.json()["plans"][0]
    assert plan["computed_gpa"] == pytest.approx(2.90, abs=0.01)  # default jordan_4_0
    v_nf = test_client.get(f"/api/student/plans/{plan['id']}/verify-gpa?scale=northfield_4_0", headers=hdr).json()
    assert v_nf["comparison"]["computed_gpa"] == pytest.approx(2.87, abs=0.01)
    assert plan["computed_completed_hours"] == 50
    assert plan["standing_detail"]["on_probation"] is False


def test_s1002_benchmark_gpa_and_hours(test_client):
    hdr = _login(test_client, "laith@northfield.edu", "Student123!")
    plan = test_client.get("/api/student/plans", headers=hdr).json()["plans"][0]
    assert plan["computed_gpa"] == pytest.approx(3.33, abs=0.01)  # default jordan_4_0
    v_nf = test_client.get(f"/api/student/plans/{plan['id']}/verify-gpa?scale=northfield_4_0", headers=hdr).json()
    assert v_nf["comparison"]["computed_gpa"] == pytest.approx(3.45, abs=0.01)
    assert plan["computed_completed_hours"] == 79
    assert plan["standing_detail"]["max_credits_with_advisor"] == 21


def test_s1003_benchmark_probation(test_client):
    hdr = _login(test_client, "jude@northfield.edu", "Student123!")
    plan = test_client.get("/api/student/plans", headers=hdr).json()["plans"][0]
    assert plan["computed_gpa"] == pytest.approx(1.66, abs=0.01)  # default jordan_4_0
    v_nf = test_client.get(f"/api/student/plans/{plan['id']}/verify-gpa?scale=northfield_4_0", headers=hdr).json()
    assert v_nf["comparison"]["computed_gpa"] == pytest.approx(1.45, abs=0.01)
    assert plan["computed_completed_hours"] == 29
    assert plan["standing_detail"]["on_probation"] is True
    assert plan["standing_detail"]["max_credits"] == 12
    assert plan["standing_detail"]["max_hard_courses"] == 1


def test_report_sample_benchmark_twocol_arabic_digits(test_client):
    hdr = _login(test_client, "reem@northfield.edu", "Student123!")
    plan = test_client.get("/api/student/plans", headers=hdr).json()["plans"][0]
    assert plan["computed_gpa"] == pytest.approx(2.87, abs=0.01), f"Got {plan['computed_gpa']}, courses={len(plan['courses'])}"
    v_nf = test_client.get(f"/api/student/plans/{plan['id']}/verify-gpa?scale=northfield_4_0", headers=hdr).json()
    assert v_nf["comparison"]["computed_gpa"] == pytest.approx(2.83, abs=0.01)
    assert plan["computed_completed_hours"] == 110, f"Got {plan['computed_completed_hours']} (passed={plan['computed_passed_plan_hours']}, exempt={plan['computed_exempt_hours']})"
    # Verify in-progress courses ('تدرس') are detected
    in_prog = plan["standing_detail"]["in_progress_codes"]
    assert "7704041119" in in_prog  # Graduation Project 1
    assert "7705051203" in in_prog  # Wireless Network Security (تدرس)

    # Check What Can I Take? edge cases on report-sample
    wcit = test_client.get("/api/student/what-can-i-take", headers=hdr).json()["courses"]
    by_code = {c["code"]: c for c in wcit}
    # 7705051206 Operations Research has seats=0 in timetable -> MUST be blocked by R5!
    assert by_code["7705051206"]["status"] == "blocked"
    assert "R5" in by_code["7705051206"]["rule_codes"]
    # 7702021209 is university elective, bucket already completed (9/9) -> MUST be blocked
    assert by_code["7702021209"]["status"] == "blocked"
    # 7704041121 Graduation Project (2) offered under different code 7708880499 -> surfaced!
    assert any(a["code"] == "7708880499" for a in by_code["7704041121"]["alternate_offerings"])
    # 7704041122 Field training (no time) must NOT be dropped -> allowed!
    assert by_code["7704041122"]["status"] == "allowed"
    assert by_code["7704041122"]["sections"][0]["start_min"] is None


def test_sara_arabic_schedule_request_reproducible(test_client):
    hdr = _login(test_client, "sara@northfield.edu", "Student123!")
    prompt = "بدي أسجل 15 ساعة هالفصل، وما بدي محاضرات الساعة 8، والخميس فاضي إذا بتقدر"
    r1 = test_client.post("/api/student/build-schedule", json={"prompt": prompt, "lang": "ar"}, headers=hdr)
    r2 = test_client.post("/api/student/build-schedule", json={"prompt": prompt, "lang": "ar"}, headers=hdr)
    assert r1.status_code == 200 and r2.status_code == 200
    d1, d2 = r1.json(), r2.json()
    # Condition vs Preference separation
    kinds = {(it["kind"], it["text_en"]) for it in d1["intent"]["understood_items"]}
    assert any(k == "condition" and "15" in txt for k, txt in kinds)
    assert any(k == "condition" and "09:00" in txt for k, txt in kinds)
    assert any(k == "preference" and "Thu" in txt for k, txt in kinds)
    # Deterministic reproducibility
    assert d1["schedules"] == d2["schedules"]
    for sched in d1["schedules"]:
        assert sched["is_valid_all_rules"] is True
        assert sched["rule_violations"] == []
        # No 8:00 lectures!
        for sec in sched["sections"]:
            if sec["start_min"] is not None:
                assert sec["start_min"] >= 9 * 60
        # Every citation verbatim
        for cit in sched["citations"]:
            assert cit["verified_verbatim"] is True


def test_rag_arabic_normalization_and_out_of_scope(test_client):
    hdr = _login(test_client, "sara@northfield.edu", "Student123!")
    # Variant spellings: الإنذار vs الانذار, مادة vs ماده
    r_a = test_client.post("/api/student/ask-guide", json={"question": "ما هي أحكام الإنذار الأكاديمي؟"}, headers=hdr).json()
    r_b = test_client.post("/api/student/ask-guide", json={"question": "احكام الانذار الاكاديمي"}, headers=hdr).json()
    assert r_a["covered"] is True and r_b["covered"] is True
    assert r_a["results"][0]["article"] == 5
    assert r_b["results"][0]["article"] == 5
    assert r_a["results"][0]["verified_verbatim"] is True

    # English query
    r_en = test_client.post("/api/student/ask-guide", json={"question": "When can I repeat a passed course?"}, headers=hdr).json()
    assert r_en["covered"] is True
    assert any(res["article"] == 12 for res in r_en["results"])

    # Out-of-scope query (must NOT guess!)
    r_oos = test_client.post("/api/student/ask-guide", json={"question": "وين موقف الباصات؟ Where is the bus stop?"}, headers=hdr).json()
    assert r_oos["covered"] is False
    assert "19" in r_oos["answer_ar"] or "القبول والتسجيل" in r_oos["answer_ar"]
