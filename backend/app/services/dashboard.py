"""Dashboard aggregates. Every number is computed from the database at request time."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core import state_machine as sm
from app.core.config import settings
from app.core.llm import llm_status
from app.core.time_utils import iso, utcnow
from app.models.entities import (
    Activity,
    Conversation,
    ErrorQueue,
    EvaluationRun,
    HumanReview,
    Lead,
    WebhookEvent,
    WorkflowRun,
)
from app.services.serializers import lead_summary


def get_dashboard_summary(db: Session) -> dict[str, Any]:
    total_leads = db.query(func.count(Lead.id)).scalar() or 0
    classification_counts = dict(
        db.query(Lead.classification, func.count(Lead.id)).group_by(Lead.classification).all()
    )
    hot = int(classification_counts.get("HOT", 0) or 0)
    warm = int(classification_counts.get("WARM", 0) or 0)
    cold = int(classification_counts.get("COLD", 0) or 0)
    sensitive = int(classification_counts.get("SENSITIVE", 0) or 0)
    status_counts = dict(db.query(Lead.lead_status, func.count(Lead.id)).group_by(Lead.lead_status).all())
    pipeline = {status: int(status_counts.get(status, 0) or 0) for status in sm.ALLOWED_TRANSITIONS.keys()}
    unscored = sum(pipeline.get(s, 0) for s in (sm.NEW, sm.QUALIFYING, sm.DUPLICATE))
    pending_reviews = db.query(func.count(HumanReview.id)).filter(HumanReview.review_status == "open").scalar() or 0
    follow_ups_sent = (
        db.query(func.count(Conversation.id))
        .filter(Conversation.direction == "outbound", Conversation.delivery_status.in_(["simulated", "sent", "delivered"]))
        .scalar()
        or 0
    )
    linked_duplicates = db.query(func.count(Lead.id)).filter(Lead.duplicate_of.isnot(None)).scalar() or 0
    repeat_hits = db.query(func.coalesce(func.sum(WebhookEvent.duplicate_hits), 0)).scalar() or 0
    duplicate_detections = int(linked_duplicates) + int(repeat_hits)
    synthetic_leads = db.query(func.count(Lead.id)).filter(Lead.is_synthetic.is_(True)).scalar() or 0
    captured_events = db.query(func.count(WebhookEvent.id)).scalar() or 0
    attempts = int(db.query(func.coalesce(func.sum(WebhookEvent.duplicate_hits), 0)).scalar() or 0)

    distribution = [
        {"name": "Hot", "key": "HOT", "value": hot, "color": "#f472b6"},
        {"name": "Warm", "key": "WARM", "value": warm, "color": "#f59e0b"},
        {"name": "Cold", "key": "COLD", "value": cold, "color": "#38bdf8"},
        {"name": "Sensitive", "key": "SENSITIVE", "value": sensitive, "color": "#a78bfa"},
    ]
    other = int(total_leads) - hot - warm - cold - sensitive
    if other > 0:
        distribution.append({"name": "Unscored / duplicate", "key": "OTHER", "value": other, "color": "#64748b"})

    recent = db.query(Lead).order_by(Lead.created_at.desc(), Lead.id.desc()).limit(8).all()
    recent_leads = [lead_summary(lead) for lead in recent]

    activity_rows = db.query(Activity).order_by(Activity.id.desc()).limit(14).all()
    lead_ids = {a.lead_id for a in activity_rows}
    lead_map = {lead.id: lead for lead in db.query(Lead).filter(Lead.id.in_(lead_ids)).all()} if lead_ids else {}
    activity_feed = []
    for activity in activity_rows:
        lead = lead_map.get(activity.lead_id)
        activity_feed.append(
            {
                "id": activity.id,
                "lead_id": activity.lead_id,
                "lead_name": lead.name if lead else None,
                "lead_company": lead.company if lead else None,
                "classification": lead.classification if lead else None,
                "is_synthetic": bool(lead.is_synthetic) if lead else False,
                "activity_type": activity.activity_type,
                "description": activity.description,
                "metadata": activity.meta or {},
                "created_at": iso(activity.created_at),
            }
        )

    run_counts = dict(db.query(WorkflowRun.status, func.count(WorkflowRun.id)).group_by(WorkflowRun.status).all())
    run_total = int(sum(run_counts.values()))
    completed = int(run_counts.get("completed", 0) or 0)
    failed = int(run_counts.get("failed", 0) or 0)
    running = int(run_counts.get("running", 0) or 0)
    avg_duration = (
        db.query(func.avg(WorkflowRun.duration_ms)).filter(WorkflowRun.status == "completed").scalar()
    )
    open_errors = db.query(func.count(ErrorQueue.id)).filter(ErrorQueue.status == "open").scalar() or 0
    workflow_health = {
        "total": run_total,
        "completed": completed,
        "failed": failed,
        "running": running,
        "success_rate": round(completed / (completed + failed), 4) if (completed + failed) else None,
        "average_duration_ms": round(float(avg_duration), 2) if avg_duration is not None else None,
        "open_errors": int(open_errors),
    }

    latest_eval = db.query(EvaluationRun).order_by(EvaluationRun.id.desc()).first()
    evaluation_summary = None
    if latest_eval is not None:
        metrics = latest_eval.metrics or {}
        evaluation_summary = {
            "id": latest_eval.id,
            "prompt_version": latest_eval.prompt_version,
            "model_name": latest_eval.model_name,
            "engine_mode": latest_eval.engine_mode,
            "accuracy": metrics.get("accuracy"),
            "hot_recall": metrics.get("hot_recall"),
            "hot_precision": metrics.get("hot_precision"),
            "extraction_accuracy": metrics.get("extraction_accuracy"),
            "routing_correctness": metrics.get("routing_correctness"),
            "dataset_size": metrics.get("dataset_size"),
            "created_at": iso(latest_eval.created_at),
        }

    status = llm_status()
    return {
        "total_leads": int(total_leads),
        "hot_leads": hot,
        "warm_leads": warm,
        "cold_leads": cold,
        "sensitive_leads": sensitive,
        "unscored_leads": unscored,
        "pending_human_reviews": int(pending_reviews),
        "follow_ups_sent": int(follow_ups_sent),
        "duplicate_detections": int(duplicate_detections),
        "synthetic_leads": int(synthetic_leads),
        "captured_leads": int(captured_events),
        "pipeline": pipeline,
        "distribution": distribution,
        "recent_leads": recent_leads,
        "activity_feed": activity_feed,
        "workflow_health": workflow_health,
        "evaluation_summary": evaluation_summary,
        "engine_mode": status["mode"],
        "engine_mode_label": status["fallback_label"],
        "llm_live_configured": status["live_configured"],
        "fallback_active": status["fallback_active"],
        "generated_at": iso(utcnow()),
    }
