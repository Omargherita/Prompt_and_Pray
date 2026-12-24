"""Exercise the real application lifespan with an isolated database."""
from fastapi.testclient import TestClient

from app.config import settings
from app.db import db_session
from app.main import app
from app.security import create_access_token, hash_password


def test_production_excludes_demo_users_and_rejects_existing_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "production.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "ENABLE_DEMO_ACCOUNTS", False)
    demo = {"email": "admin@northfield.edu", "password": "test-only-password"}
    with TestClient(app) as client:
        with db_session() as conn:
            assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM datasets").fetchone()[0] == 0
            # Simulate an installation previously running with demo access enabled.
            uid = conn.execute(
                "INSERT INTO users (email, password_hash, full_name, role, created_at) "
                "VALUES (?, ?, 'Demo', 'admin', CURRENT_TIMESTAMP)",
                (demo["email"], hash_password(demo["password"])),
            ).lastrowid
        token = create_access_token(uid, "admin", demo["email"])
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        assert client.post("/api/auth/login", json=demo).status_code == 401
        signup = {"email": "SARA@northfield.edu", "full_name": "Test Student", "password": "only-for-tests"}
        assert client.post("/api/auth/register", json=signup).status_code == 409
        signup["email"] = "student@example.org"
        assert client.post("/api/auth/register", json=signup).status_code == 201
        assert client.get("/api/auth/me").json()["user"]["role"] == "student"
