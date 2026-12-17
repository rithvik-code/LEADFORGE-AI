"""LEADFORGE AI FastAPI application."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1 import advanced, assistant, dashboard, demo, evaluation, leads, reviews, system, webhooks, workflows
from app.core.config import settings
from app.core.logging_config import log_event, logger
from app.database.init_db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_db()
    except Exception as exc:  # Start degraded so /system/health can report the database problem.
        log_event("startup_database_error", "Database initialisation failed at startup", error_type=type(exc).__name__)
    yield


app = FastAPI(
    title="LEADFORGE AI API",
    version="1.0.0",
    description=(
        "Agentic lead automation platform: capture, normalise, deduplicate, qualify, validate, score, route and act. "
        "Scoring, permissions, state transitions and idempotency are deterministic Python. LLMs only extract language facts. "
        "When no LLM key is configured, a clearly labelled deterministic fallback engine is used."
    ),
    lifespan=lifespan,
    openapi_tags=[
        {"name": "webhooks", "description": "Public website and Instagram-style capture endpoints."},
        {"name": "leads", "description": "Lead inbox, detail, scoring, qualification, human review, opt-out and duplicate resolution."},
        {"name": "dashboard", "description": "Live dashboard aggregates, activities and conversations."},
        {"name": "human review", "description": "Human review queue."},
        {"name": "workflows", "description": "Workflow executions and stage inspection."},
        {"name": "system", "description": "System health, error queue and bounded manual retry."},
        {"name": "evaluation", "description": "Evaluation runs, dataset and comparison."},
        {"name": "assistant", "description": "Contextual Forge Assistant."},
        {"name": "demo", "description": "Synthetic demo data."},
        {"name": "intelligence", "description": "Lead digital twin, what-if simulator and adaptive interviewer."},
        {"name": "identity", "description": "Cross-channel lead identity graph and reviewed merges."},
        {"name": "actions", "description": "Deterministic action risk policy simulator and audit."},
    ],
)

origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api/v1"
for module in (webhooks, leads, dashboard, reviews, workflows, system, evaluation, assistant, demo, advanced):
    app.include_router(module.router, prefix=API_PREFIX)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = []
    for err in exc.errors():
        errors.append(
            {
                "loc": ".".join(str(part) for part in err.get("loc", [])),
                "msg": err.get("msg", "Invalid value"),
                "type": err.get("type", "validation_error"),
            }
        )
    return JSONResponse(status_code=422, content={"detail": "Invalid request payload", "errors": errors})


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("Database error on %s %s: %s", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable. The operation was not completed; no success is claimed."})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error. The failure was logged."})


@app.get("/", tags=["system"], summary="Service root")
def root() -> dict:
    return {
        "name": "LEADFORGE AI",
        "version": "1.0.0",
        "status": "ok",
        "api_prefix": API_PREFIX,
        "docs": "/docs",
        "health": f"{API_PREFIX}/system/health",
        "engine_mode": settings.active_mode,
    }


@app.get("/health", tags=["system"], summary="Simple liveness check")
def health() -> dict:
    return {"status": "ok", "service": "leadforge-api"}
