"""Small serialization helpers shared by API routes, evaluation and the assistant."""
from __future__ import annotations

from typing import Any

from app.models.entities import (
    Activity,
    AuditLog,
    Conversation,
    ErrorQueue,
    EvaluationRun,
    HumanReview,
    Lead,
    WebhookEvent,
    WorkflowRun,
)
from app.core.time_utils import iso
from app.core import state_machine as sm


def lead_summary(lead: Lead) -> dict[str, Any]:
    return {
        "id": lead.id,
        "source": lead.source,
        "external_id": lead.external_id,
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "location": lead.location,
        "extracted_need": lead.extracted_need,
        "budget_min": lead.budget_min,
        "budget_max": lead.budget_max,
        "budget_currency": lead.budget_currency,
        "timeline": lead.timeline,
        "decision_maker": lead.decision_maker,
        "purchase_intent": lead.purchase_intent,
        "missing_fields": lead.missing_fields or [],
        "score": lead.score,
        "classification": lead.classification,
        "score_reason": lead.score_reason,
        "score_confidence": lead.score_confidence,
        "confidence_band": _confidence_band(lead.score_confidence),
        "evidence_signals": lead.evidence_signals or [],
        "qualification_status": lead.qualification_status,
        "lead_status": lead.lead_status,
        "lead_status_label": sm.STATUS_LABELS.get(lead.lead_status, lead.lead_status),
        "assigned_owner": lead.assigned_owner,
        "is_opted_out": lead.is_opted_out,
        "duplicate_of": lead.duplicate_of,
        "is_synthetic": lead.is_synthetic,
        "demo_scenario": lead.demo_scenario,
        "language": lead.language,
        "guardrail_flags": lead.guardrail_flags or [],
        "routing_action": lead.routing_action,
        "clarification_questions": lead.clarification_questions or [],
        "clarification_status": lead.clarification_status,
        "engine_mode": lead.engine_mode,
        "username": lead.username,
        "created_at": iso(lead.created_at),
        "updated_at": iso(lead.updated_at),
        "last_activity_at": iso(lead.last_activity_at),
    }


def _confidence_band(value: float | None) -> str:
    if value is None:
        return "unknown"
    if value >= 0.75:
        return "high"
    if value >= 0.58:
        return "medium"
    return "low"


def lead_detail(lead: Lead, activities: list[Activity], conversations: list[Conversation], reviews: list[HumanReview], audit_logs: list[AuditLog]) -> dict[str, Any]:
    data = lead_summary(lead)
    data.update(
        {
            "original_message": lead.original_message,
            "normalised_message": lead.normalised_message,
            "activities": [activity_out(a) for a in activities],
            "conversations": [conversation_out(c) for c in conversations],
            "reviews": [review_out(r) for r in reviews],
            "audit_logs": [audit_out(a) for a in audit_logs],
        }
    )
    return data


def activity_out(a: Activity) -> dict[str, Any]:
    return {
        "id": a.id,
        "lead_id": a.lead_id,
        "activity_type": a.activity_type,
        "description": a.description,
        "metadata": a.meta or {},
        "created_at": iso(a.created_at),
    }


def conversation_out(c: Conversation) -> dict[str, Any]:
    return {
        "id": c.id,
        "lead_id": c.lead_id,
        "direction": c.direction,
        "message": c.message,
        "message_type": c.message_type,
        "delivery_status": c.delivery_status,
        "approved": c.approved,
        "simulated": c.simulated,
        "idempotency_key": c.idempotency_key,
        "created_at": iso(c.created_at),
    }


def review_out(r: HumanReview) -> dict[str, Any]:
    return {
        "id": r.id,
        "lead_id": r.lead_id,
        "reason": r.reason,
        "original_classification": r.original_classification,
        "original_score": r.original_score,
        "corrected_classification": r.corrected_classification,
        "reviewer": r.reviewer,
        "reviewer_notes": r.reviewer_notes,
        "review_status": r.review_status,
        "created_at": iso(r.created_at),
        "resolved_at": iso(r.resolved_at),
    }


def audit_out(a: AuditLog) -> dict[str, Any]:
    return {
        "id": a.id,
        "lead_id": a.lead_id,
        "run_id": a.run_id,
        "event_type": a.event_type,
        "input_snapshot": a.input_snapshot,
        "model_output": a.model_output,
        "decision": a.decision,
        "action_taken": a.action_taken,
        "model_name": a.model_name,
        "prompt_version": a.prompt_version,
        "latency_ms": a.latency_ms,
        "error_details": a.error_details,
        "created_at": iso(a.created_at),
    }


def workflow_out(w: WorkflowRun, include_stages: bool = True) -> dict[str, Any]:
    data = {
        "id": w.id,
        "lead_id": w.lead_id,
        "correlation_id": w.correlation_id,
        "source": w.source,
        "status": w.status,
        "current_stage": w.current_stage,
        "engine_mode": w.engine_mode,
        "prompt_version": w.prompt_version,
        "model_name": w.model_name,
        "started_at": iso(w.started_at),
        "completed_at": iso(w.completed_at),
        "duration_ms": w.duration_ms,
        "error": w.error,
        "output": w.output or {},
    }
    if include_stages:
        data["stages"] = w.stages or []
    return data


def error_out(e: ErrorQueue) -> dict[str, Any]:
    return {
        "id": e.id,
        "lead_id": e.lead_id,
        "run_id": e.run_id,
        "stage": e.stage,
        "error_type": e.error_type,
        "error_message": e.error_message,
        "retry_count": e.retry_count,
        "status": e.status,
        "created_at": iso(e.created_at),
        "resolved_at": iso(e.resolved_at),
    }


def evaluation_out(run: EvaluationRun, include_details: bool = True) -> dict[str, Any]:
    metrics = run.metrics or {}
    data = {
        "id": run.id,
        "dataset_version": run.dataset_version,
        "prompt_version": run.prompt_version,
        "model_name": run.model_name,
        "engine_mode": run.engine_mode,
        "latency": run.latency,
        "estimated_cost": run.estimated_cost,
        "created_at": iso(run.created_at),
        "metrics": metrics if include_details else {k: metrics.get(k) for k in ("accuracy", "hot_recall", "extraction_accuracy", "routing_correctness", "duplicate_handling_correctness", "dataset_size", "average_latency_ms", "estimated_cost_per_lead")},
        "confusion_matrix": run.confusion_matrix or {},
    }
    return data


def webhook_out(ev: WebhookEvent) -> dict[str, Any]:
    return {
        "id": ev.id,
        "source": ev.source,
        "idempotency_key": ev.idempotency_key,
        "payload_hash": ev.payload_hash,
        "processing_status": ev.processing_status,
        "lead_id": ev.lead_id,
        "retry_count": ev.retry_count,
        "duplicate_hits": ev.duplicate_hits,
        "created_at": iso(ev.created_at),
    }
