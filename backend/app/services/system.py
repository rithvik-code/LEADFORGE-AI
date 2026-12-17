"""System health, error queue and operational metrics. Never returns secrets."""
from __future__ import annotations

import time
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.llm import llm_status
from app.core.logging_config import logger
from app.core.time_utils import iso, utcnow
from app.database.session import check_database
from app.models.entities import ErrorQueue, EvaluationRun, Lead, WorkflowRun
from app.services.serializers import error_out

APP_STARTED_AT = time.time()


def get_system_health(db: Session) -> dict[str, Any]:
    db_ok, db_error = check_database(db)
    status = llm_status()

    def safe_scalar(query, default=0):
        try:
            value = query.scalar()
            return value if value is not None else default
        except Exception:
            return default

    open_errors = safe_scalar(db.query(func.count(ErrorQueue.id)).filter(ErrorQueue.status == "open")) if db_ok else 0
    all_errors = safe_scalar(db.query(func.count(ErrorQueue.id))) if db_ok else 0
    retry_sum = safe_scalar(db.query(func.coalesce(func.sum(ErrorQueue.retry_count), 0))) if db_ok else 0
    failed_runs = safe_scalar(db.query(func.count(WorkflowRun.id)).filter(WorkflowRun.status == "failed")) if db_ok else 0
    completed_runs = safe_scalar(db.query(func.count(WorkflowRun.id)).filter(WorkflowRun.status == "completed")) if db_ok else 0
    total_leads = safe_scalar(db.query(func.count(Lead.id))) if db_ok else 0
    total_runs = safe_scalar(db.query(func.count(WorkflowRun.id))) if db_ok else 0

    durations: list[float] = []
    avg_latency = None
    p95_latency = None
    if db_ok:
        try:
            durations = [
                float(d)
                for (d,) in db.query(WorkflowRun.duration_ms)
                .filter(WorkflowRun.status == "completed", WorkflowRun.duration_ms.isnot(None))
                .order_by(WorkflowRun.id.desc())
                .limit(200)
                .all()
            ]
            if durations:
                durations.sort()
                avg_latency = round(sum(durations) / len(durations), 2)
                p95_latency = round(durations[min(len(durations) - 1, int(len(durations) * 0.95))], 2)
        except Exception:
            logger.exception("Failed to compute workflow latency metrics")

    recent_errors: list[dict[str, Any]] = []
    if db_ok:
        try:
            recent_errors = [error_out(e) for e in db.query(ErrorQueue).order_by(ErrorQueue.id.desc()).limit(8).all()]
        except Exception:
            recent_errors = []

    latest_eval = None
    if db_ok:
        try:
            run = db.query(EvaluationRun).order_by(EvaluationRun.id.desc()).first()
            if run is not None:
                latest_eval = {"id": run.id, "engine_mode": run.engine_mode, "created_at": iso(run.created_at), "prompt_version": run.prompt_version}
        except Exception:
            latest_eval = None

    overall = "healthy"
    if not db_ok:
        overall = "unhealthy"
    elif failed_runs > 0 or open_errors > 0:
        overall = "degraded"

    llm_state = "live" if status["live_configured"] else ("fallback_active" if status["provider"] != "openai" or not settings.llm_api_key else "fallback_active")
    return {
        "status": overall,
        "generated_at": iso(utcnow()),
        "backend": {
            "status": "ok",
            "environment": settings.app_env,
            "uptime_seconds": round(time.time() - APP_STARTED_AT, 1),
            "api_version": "v1",
        },
        "database": {
            "status": "ok" if db_ok else "error",
            "backend": "postgresql" if settings.effective_database_url.startswith("postgres") else "sqlite",
            "error": db_error,
        },
        "llm": {
            **status,
            "state": llm_state,
            "warning": None
            if status["live_configured"]
            else "Deterministic fallback engine is active. It is rule-based test mode, not a live LLM.",
        },
        "errors": {
            "open_errors": int(open_errors),
            "total_errors": int(all_errors),
            "failed_workflows": int(failed_runs),
            "completed_workflows": int(completed_runs),
            "total_retries": int(retry_sum),
            "recent": recent_errors,
        },
        "workflow_latency": {
            "average_ms": avg_latency,
            "p95_ms": p95_latency,
            "sample_size": len(durations),
        },
        "counts": {"leads": int(total_leads), "workflow_runs": int(total_runs)},
        "latest_evaluation": latest_eval,
        "config": settings.public_config(),
    }


def list_errors(db: Session, status: str | None = None, stage: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    query = db.query(ErrorQueue)
    if status:
        query = query.filter(ErrorQueue.status == status)
    if stage:
        query = query.filter(ErrorQueue.stage == stage)
    rows = query.order_by(ErrorQueue.id.desc()).limit(max(1, min(limit, 500))).all()
    return [error_out(row) for row in rows]
