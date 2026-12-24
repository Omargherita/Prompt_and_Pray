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


# Team-only LAN IP allowlist (MOAHSA + IbDX + Omargherita + Abdulmuiz-Hannini)
ALLOWED_CLIENT_IPS: set[str] = {
    ip.strip()
    for ip in os.getenv(
        "ALLOWED_CLIENT_IPS",
        "127.0.0.1,::1,testclient,192.168.100.181,192.168.100.178,192.168.100.179,192.168.100.180",
    ).split(",")
    if ip.strip()
}


@app.middleware("http")
async def ip_allowlist_middleware(request: Request, call_next):
    client_ip = request.client.host if request.client else ""
    # Allow explicit team IPs only; block any other device on the LAN with 403
    if ALLOWED_CLIENT_IPS and "*" not in ALLOWED_CLIENT_IPS and client_ip not in ALLOWED_CLIENT_IPS:
        return JSONResponse(status_code=403, content={"detail": "Forbidden: IP not in team allowlist."})
    return await call_next(request)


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
        "scope": "Static control inventory. See ARCHITECTURE.md for validation and deployment limits.",
        "controls": [
            {"code": "A01", "name": "Broken Access Control", "status": "implemented", "detail": "Server-side RBAC + student ownership 403 + advisor upload 403"},
            {"code": "A02", "name": "Security Misconfiguration", "status": "implemented", "detail": "CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy, configured CORS allowlist"},
            {"code": "A03", "name": "Software Supply Chain Failures", "status": "implemented", "detail": "Frontend lockfile present. Python requirements specify lower bounds."},
            {"code": "A04", "name": "Cryptographic Failures", "status": "implemented", "detail": "scrypt password hashing. Fernet helper available. SQLite and uploads require host protection."},
            {"code": "A05", "name": "Injection", "status": "implemented", "detail": "Parameterized SQL + no shell=True + prompt-injection isolation as data"},
            {"code": "A06", "name": "Insecure Design", "status": "implemented", "detail": "Deterministic-first math/rules + 2-stage uploads + PII stripping + consent OFF default"},
            {"code": "A07", "name": "Authentication Failures", "status": "implemented", "detail": "HttpOnly SameSite JWT + login brute-force rate limit (429) + logout jti revocation"},
            {"code": "A08", "name": "Software or Data Integrity Failures", "status": "implemented", "detail": "SHA-256 upload hashing + Anti-Tampering GPA Verifier (>0.01 / >=1hr alert)"},
            {"code": "A09", "name": "Security Logging and Alerting Failures", "status": "implemented", "detail": "Audit events and filtered AI previews. Protect logs as sensitive data."},
            {"code": "A10", "name": "Mishandling of Exceptional Conditions", "status": "implemented", "detail": "Generic HTTP 500 response and local parsing fallbacks"},
        ],
    }
