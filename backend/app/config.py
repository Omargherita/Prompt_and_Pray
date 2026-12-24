from __future__ import annotations

import os
import secrets
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


_load_dotenv()


def _resolve_path(val: str, default: Path) -> Path:
    if not val:
        return default
    p = Path(val)
    return p if p.is_absolute() else (REPO_ROOT / p).resolve()


class Settings:
    REPO_ROOT: Path = REPO_ROOT
    DATA_DIR: Path = _resolve_path(
        os.getenv("DATA_DIR", ""), REPO_ROOT / "requirements and resources" / "resources"
    )
    DB_PATH: Path = _resolve_path(os.getenv("DB_PATH", ""), REPO_ROOT / "data" / "app.db")
    UPLOAD_DIR: Path = _resolve_path(os.getenv("UPLOAD_DIR", ""), REPO_ROOT / "uploads")
    MAX_UPLOAD_BYTES: int = int(float(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024)

    # Persistent local secret generated under data/ if JWT_SECRET not set
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
    COOKIE_NAME: str = "sra_session"
    # Seeded accounts contain public demo passwords and must be explicitly enabled.
    ENABLE_DEMO_ACCOUNTS: bool = os.getenv("ENABLE_DEMO_ACCOUNTS", "false").strip().lower() == "true"
    DEMO_ACCOUNT_EMAILS: frozenset[str] = frozenset({
        "admin@northfield.edu",
        "advisor@northfield.edu",
        "sara@northfield.edu",
        "laith@northfield.edu",
        "jude@northfield.edu",
        "reem@northfield.edu",
    })

    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000,http://192.168.100.181:3000",
        ).split(",")
        if o.strip()
    ]

    # Default to local CLI agent (falls back gracefully to deterministic local engine if unavailable)
    AI_MODE: str = os.getenv("AI_MODE", "cli_agent").strip().lower()
    OPENAI_COMPAT_BASE_URL: str = os.getenv("OPENAI_COMPAT_BASE_URL", "").strip()
    OPENAI_COMPAT_API_KEY: str = os.getenv("OPENAI_COMPAT_API_KEY", "").strip()
    OPENAI_COMPAT_MODEL: str = os.getenv("OPENAI_COMPAT_MODEL", "").strip()
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

    @property
    def jwt_secret(self) -> str:
        env_secret = os.getenv("JWT_SECRET", "").strip()
        if env_secret and env_secret != "change-me-to-a-long-random-secret":
            return env_secret
        secret_file = self.DB_PATH.parent / ".jwt_secret"
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        if secret_file.exists():
            return secret_file.read_text(encoding="utf-8").strip()
        generated = secrets.token_urlsafe(48)
        secret_file.write_text(generated, encoding="utf-8")
        return generated


settings = Settings()
settings.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
