"""Audit, activity, review, error-queue and status-transition helpers."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core import state_machine as sm
from app.core.pii import mask_input, mask_text
from app.core.time_utils import utcnow
from app.models.entities import Activity, AuditLog, ErrorQueue, HumanReview, Lead


def add_activity(db: Session, lead_id: str, activity_type: str, description: str, metadata: dict[str, Any] | None = None) -> Activity:
    activity = Activity(lead_id=lead_id, activity_type=activity_type, description=description, meta=metadata or {})
    db.add(activity)
    lead = db.get(Lead, lead_id)
    if lead is not None:
        lead.last_activity_at = utcnow()
    return activity


def add_audit(
    db: Session,
    *,
    event_type: str,
    lead_id: str | None = None,
    run_id: int | None = None,
    input_snapshot: dict[str, Any] | None = None,
    model_output: dict[str, Any] | None = None,
    decision: str | None = None,
    action_taken: str | None = None,
    model_name: str | None = None,
    prompt_version: str | None = None,
    latency_ms: float | None = None,
    error_details: str | None = None,
) -> AuditLog:
    log = AuditLog(
        lead_id=lead_id,
        run_id=run_id,
        event_type=event_type,
        input_snapshot=mask_input(input_snapshot) if input_snapshot is not None else None,
        model_output=mask_input(model_output) if model_output is not None else None,
        decision=decision,
        action_taken=action_taken,
        model_name=model_name,
        prompt_version=prompt_version,
        latency_ms=latency_ms,
        error_details=mask_text(error_details, 800) if error_details else None,
    )
    db.add(log)
    return log


def create_review(
    db: Session,
    lead: Lead,
    reason: str,
    *,
    original_classification: str | None = None,
    original_score: int | None = None,
) -> HumanReview:
    existing = (
        db.query(HumanReview)
        .filter(HumanReview.lead_id == lead.id, HumanReview.reason == reason, HumanReview.review_status == "open")
        .first()
    )
    if existing:
        return existing
    review = HumanReview(
        lead_id=lead.id,
        reason=reason,
        original_classification=original_classification if original_classification is not None else lead.classification,
        original_score=original_score if original_score is not None else lead.score,
        review_status="open",
    )
    db.add(review)
    return review


def add_error(
    db: Session,
    *,
    lead_id: str | None,
    run_id: int | None,
    stage: str,
    error_type: str,
    error_message: str,
) -> ErrorQueue:
    error = ErrorQueue(
        lead_id=lead_id,
        run_id=run_id,
        stage=stage,
        error_type=error_type,
        error_message=error_message[:1200],
        status="open",
    )
    db.add(error)
    return error


def transition_lead(db: Session, lead: Lead, target: str, *, reason: str, run_id: int | None = None) -> None:
    """Validate and apply a state transition. Invalid transitions raise InvalidTransitionError."""
    current = lead.lead_status
    if current == target:
        return
    sm.assert_transition(current, target)
    lead.lead_status = target
    lead.last_activity_at = utcnow()
    add_activity(
        db,
        lead.id,
        "status_changed",
        f"Status changed from {sm.STATUS_LABELS.get(current, current)} to {sm.STATUS_LABELS.get(target, target)}. {reason}",
        {"from": current, "to": target, "reason": reason, "run_id": run_id},
    )
