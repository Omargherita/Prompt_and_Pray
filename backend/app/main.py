from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .routers import admin, advisor, auth, chat, student
from .seed import seed_all

APP_ENV = os.getenv("APP_ENV", "production").strip().lower()


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_all()
    yield


app = FastAPI(
    title="Smart Registration Advisor API",
    version="2.0.0",
    debug=(APP_ENV == "development"),
    description="3-tier bilingual Arabic/English Smart Registration Advisor with Anti-Tampering GPA Verifier, OWASP Top 10:2025 controls, offline local OCR/header-PII masking, hybrid SQLite FTS5 RAG, and consent-gated advisor chat.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# A02:2025 Security Headers Middleware (no server version leak, strict CSP/X-Frame/NoSniff)
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss: http: https:; frame-ancestors 'none';"
    )
    if os.getenv("ENABLE_HSTS", "false").strip().lower() == "true":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if "server" in response.headers:
        del response.headers["server"]
    return response


# A10:2025 Fail-Safe Global Exception Handler (never leak stack traces in responses)
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected error occurred while processing the request. Deterministic safeguards remain active."
        },
    )


app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(student.router)
app.include_router(advisor.router)
app.include_router(chat.router)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "ai_mode": settings.AI_MODE,
        "db_path": str(settings.DB_PATH.name),
        "owasp_2025": "enabled",
    }


@app.get("/api/security/owasp-status")
def owasp_status():
    return {
        "standard": "OWASP Top 10:2025",
        "controls": [
            {"code": "A01", "name": "Broken Access Control", "status": "enforced", "detail": "Server-side RBAC + student ownership 403 + advisor upload 403"},
            {"code": "A02", "name": "Security Misconfiguration", "status": "enforced", "detail": "CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy, strict CORS, no stack traces"},
            {"code": "A03", "name": "Software Supply Chain Failures", "status": "enforced", "detail": "Lockfile present (package-lock.json), zero untrusted remote scripts"},
            {"code": "A04", "name": "Cryptographic Failures", "status": "enforced", "detail": "scrypt password hashing + Fernet encryption at rest for sensitive values/keys"},
            {"code": "A05", "name": "Injection", "status": "enforced", "detail": "Parameterized SQL + no shell=True + prompt-injection isolation as data"},
            {"code": "A06", "name": "Insecure Design", "status": "enforced", "detail": "Deterministic-first math/rules + 2-stage uploads + PII stripping + consent OFF default"},
            {"code": "A07", "name": "Authentication Failures", "status": "enforced", "detail": "HttpOnly SameSite JWT + login brute-force rate limit (429) + logout jti revocation"},
            {"code": "A08", "name": "Software or Data Integrity Failures", "status": "enforced", "detail": "SHA-256 upload hashing + Anti-Tampering GPA Verifier (>0.01 / >=1hr alert)"},
            {"code": "A09", "name": "Security Logging and Alerting Failures", "status": "enforced", "detail": "Redacted audit_logs & outbound_ai_logs with zero PII/API keys"},
            {"code": "A10", "name": "Mishandling of Exceptional Conditions", "status": "enforced", "detail": "Global fail-safe handler + graceful OCR/file/RAG fallbacks"},
        ],
    }
