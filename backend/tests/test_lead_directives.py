from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def test_db_username_column_and_fernet_encrypted_ai_settings(monkeypatch):
    from app import config, db

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        monkeypatch.setattr(config.settings, "DB_PATH", tmp / "lead_test.db")
        db.init_db()

        with db.db_session() as conn:
            # Fresh DB defaults to cli_agent mode (auto-selecting first installed local CLI binary)
            monkeypatch.delenv("AI_MODE", raising=False)
            fresh_mode = config.Settings().AI_MODE
            assert fresh_mode == "cli_agent"
            monkeypatch.setattr(config.settings, "AI_MODE", fresh_mode)
            defaults = db.get_ai_settings(conn, include_secret=False)
            assert defaults["mode"] == "cli_agent"

            # Verify users.username column exists
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            assert "username" in cols

            # Save AI settings with Claude API key -> stored encrypted at rest, masked on read!
            saved = db.save_ai_settings(
                conn,
                mode="claude",
                cli_binary="claude",
                model="claude-sonnet-4-20250514",
                api_key="sk-ant-secret-test-9876",
            )
            assert saved["mode"] == "claude"
            assert saved["cli_binary"] == "claude"
            assert saved["has_api_key"] is True
            assert saved["api_key_masked"].endswith("9876")
            assert "sk-ant" not in saved["api_key_masked"]

            # Raw DB row must NOT contain plaintext secret
            raw_row = conn.execute("SELECT api_key_encrypted FROM ai_settings WHERE id = 1").fetchone()
            assert "sk-ant-secret-test-9876" not in raw_row["api_key_encrypted"]

            # Internal read decrypts cleanly
            full = db.get_ai_settings(conn, include_secret=True)
            assert full["api_key"] == "sk-ant-secret-test-9876"

            # Accept extended local CLI agents (t3, agy, opencode, t3-code, aider)
            for agent in ("t3", "agy", "opencode", "t3-code", "aider"):
                saved_cli = db.save_ai_settings(conn, mode="cli_agent", cli_binary=agent)
                assert saved_cli["cli_binary"] == agent
                assert isinstance(saved_cli["detected_cli_binaries"], list)
                assert any(d["name"] == agent for d in saved_cli["detected_cli_binaries"])

            # Reject arbitrary/unlisted CLI binary (security allowlist)
            with pytest.raises(ValueError):
                db.save_ai_settings(conn, mode="cli_agent", cli_binary="rm -rf /")


def test_arabic_picture_ocr_and_unreadable_text_asks_student_for_correction(monkeypatch):
    from app import plan_parser

    img = np.full((1000, 800, 3), 245, dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok

    class _FakeArabicAndUnreadableReader:
        def readtext(self, crop, detail=1, paragraph=False):
            return [
                # Arabic-Indic digits + Arabic course name + Arabic grade ب+ + Arabic semester
                ([[10, 40], [120, 40], [120, 60], [10, 60]], "١٩١٠٠١١١٠٠", 0.94),
                ([[150, 40], [360, 40], [360, 60], [150, 60]], "مقدمة في البرمجة", 0.90),
                ([[400, 40], [430, 40], [430, 60], [400, 60]], "٣", 0.95),
                ([[460, 40], [490, 40], [490, 60], [460, 60]], "ب+", 0.93),
                ([[530, 40], [650, 40], [650, 60], [530, 60]], "الأول ٢٠٢٤", 0.92),
                # Low-confidence row with unreadable grade -> MUST ask student for correction!
                ([[10, 100], [120, 100], [120, 120], [10, 120]], "1910011110", 0.52),
                ([[460, 100], [490, 100], [490, 120], [460, 120]], "???", 0.30),
                ([[530, 100], [620, 100], [620, 120], [530, 120]], "2024-2", 0.85),
                # Completely garbled/unreadable line with digits -> MUST emit bilingual correction prompt!
                ([[10, 170], [260, 170], [260, 190], [10, 190]], "### 99812 ???", 0.25),
            ]

    monkeypatch.setattr(plan_parser, "_get_easyocr_reader", lambda: _FakeArabicAndUnreadableReader())
    catalog = [
        {"code": "1910011100", "name": "مقدمة في البرمجة", "credits": 3, "category": "required"},
        {"code": "1910011110", "name": "برمجة كينونية 1", "credits": 3, "category": "required"},
    ]
    res = plan_parser.parse_study_plan_file(file_bytes=buf.tobytes(), detected_type="png", courses_catalog=catalog)
    by_code = {c["catalog_code"]: c for c in res["courses"]}

    # Row 1: Arabic-Indic code + Arabic grade ب+ + Arabic semester decoded cleanly!
    assert "1910011100" in by_code
    assert by_code["1910011100"]["grade"] == "B+"
    assert by_code["1910011100"]["term"] == "2024-1"

    # Row 2: Unreadable grade flagged for student confirmation + bilingual question!
    assert "1910011110" in by_code
    assert by_code["1910011110"]["needs_confirmation"] is True
    assert any("1910011110" in q for q in res["questions"])
    assert any("1910011110" in q for q in res["questions_ar"])

    # Row 3: Garbled line surfaced with bilingual correction request (never silently dropped!)
    assert any("99812" in q for q in res["questions"])
    assert any("99812" in q for q in res["questions_ar"])
