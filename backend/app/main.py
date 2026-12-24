from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .routers import admin, advisor, auth, chat, student
from .seed import seed_all


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_all()
    yield


app = FastAPI(
    title="Smart Registration Advisor API",
    version="1.0.0",
    description="3-tier bilingual Arabic/English Smart Registration Advisor with deterministic R1–R9 enforcement, local offline OCR/header PII masking, hybrid SQLite FTS5 RAG, and consent-gated advisor chat.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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
    }
