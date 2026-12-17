"""Human and administrative lead operations. Original AI decisions are never silently overwritten."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core import state_machine as sm
from app.core.config import settings
from app.core.guardrails import detect_guardrails
from app.core.time_utils import utcnow
from app.models.entities import Activity, AuditLog, Conversation, HumanReview, Lead, WebhookEvent, WorkflowRun
from app.services import dedup, intelligence
from app.services.audit import add_activity, add_audit, create_review, transition_lead
from app.services.scoring import score_lead
from app.services.serializers import lead_detail, lead_summary
from app.workflows import orchestrator


class LeadOperationError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _detail(db: Session, lead: Lead) -> dict[str, Any]:
    activities = db.query(Activity).filter_by(lead_id=lead.id).order_by(Activity.id.desc()).all()
    conversations = db.query(Conversation).filter_by(lead_id=lead.id).order_by(Conversation.id.asc()).all()
    reviews = db.query(HumanReview).filter_by(lead_id=lead.id).order_by(HumanReview.id.desc()).all()
    audits = db.query(AuditLog).filter_by(lead_id=lead.id).order_by(AuditLog.id.desc()).limit(100).all()
    return lead_detail(lead, activities, conversations, reviews, audits)


def update_lead_fields(db: Session, lead: Lead, updates: dict[str, Any], actor: str | None = None) -> Lead:
    changed: dict[str, Any] = {}
    for key, value in updates.items():
        if value is None:
            continue
        if key == "email":
            value = str(value).lower()
        if getattr(lead, key) != value:
            setattr(lead, key, value)
            changed[key] = value
    if changed:
        lead.updated_at = utcnow()
        add_activity(db, lead.id, "lead_updated", f"Lead fields updated manually: {', '.join(sorted(changed.keys()))}. Scoring was not recalculated automatically.", {"fields": sorted(changed.keys()), "actor": actor})
        add_audit(db, event_type="manual_update", lead_id=lead.id, input_snapshot=changed, decision="updated", action_taken="lead_fields_updated")
        db.commit()
    return lead


def rescore_lead(db: Session, lead: Lead) -> dict[str, Any]:
    if lead.duplicate_of or lead.lead_status == sm.DUPLICATE:
        raise LeadOperationError("Duplicate records cannot be scored. Work with the canonical lead.")
    if not lead.extracted_need and lead.score is None:
        raise LeadOperationError("Lead has not been qualified yet. Run qualification before scoring.")
    extraction = {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "location": lead.location,
        "need": lead.extracted_need,
        "budget_min": lead.budget_min,
        "budget_max": lead.budget_max,
        "currency": lead.budget_currency,
        "timeline": lead.timeline,
        "decision_maker": lead.decision_maker,
        "purchase_intent": lead.purchase_intent,
        "missing_fields": lead.missing_fields or [],
        "language": lead.language,
        "evidence": lead.extraction_evidence or [],
    }
    message = lead.normalised_message or lead.original_message
    guardrails = detect_guardrails(message)
    scoring = score_lead(extraction, message, guardrails, schema_valid=True)
    old = {"score": lead.score, "classification": lead.classification, "confidence": lead.score_confidence}
    lead.score = scoring.score
    lead.classification = scoring.classification
    lead.score_confidence = scoring.confidence
    lead.score_reason = scoring.reason
    lead.missing_fields = scoring.missing_fields
    lead.evidence_signals = scoring.evidence
    flags = [f"sensitive:{c}" for c in guardrails.get("sensitive_categories", [])] + [f"prompt_injection:{f}" for f in guardrails.get("prompt_injection_flags", [])]
    lead.guardrail_flags = flags
    add_activity(db, lead.id, "lead_rescored", f"Deterministic scoring recalculated: {scoring.score}/100 ({scoring.classification}).", {"previous": old, "score": scoring.score, "classification": scoring.classification, "confidence": scoring.confidence, "signals": scoring.signals})
    intelligence.record_event(db, lead.id, "score_applied", f"Score recalculated from {old['score']} ({old['classification']}) to {scoring.score} ({scoring.classification}).", category="score", data={"previous": old, "score": scoring.score, "classification": scoring.classification, "confidence": scoring.confidence, "signals": scoring.signals}, actor="system")
    add_audit(db, event_type="scoring_rescore", lead_id=lead.id, input_snapshot={"previous": old}, model_output=scoring.to_dict(), decision=scoring.classification, action_taken="deterministic_score_recalculated", model_name="deterministic-rubric-v1")
    db.commit()
    return {"lead": lead_summary(lead), "scoring": scoring.to_dict()}


def opt_out_lead(db: Session, lead: Lead, *, reason: str = "Customer requested opt-out", actor: str | None = None) -> Lead:
    targets = [lead]
    if lead.duplicate_of:
        canonical = dedup.canonical_for(db, lead)
        if canonical.id != lead.id:
            targets.append(canonical)
    for target in targets:
        target.is_opted_out = True
        if target.lead_status != sm.OPTED_OUT:
            try:
                transition_lead(db, target, sm.OPTED_OUT, reason=f"{reason}. Automated communication is permanently blocked.")
            except sm.InvalidTransitionError as exc:
                raise LeadOperationError(str(exc), 409) from exc
        target.qualification_status = "opted_out"
        add_activity(db, target.id, "opt_out_recorded", f"Opt-out recorded manually ({reason}). All automated communication is blocked.", {"actor": actor, "reason": reason})
        add_audit(db, event_type="opt_out", lead_id=target.id, decision="OPTED_OUT", action_taken="block_all_automated_communication", model_output={"reason": reason, "actor": actor})
        intelligence.record_event(db, target.id, "opt_out_recorded", f"Opt-out recorded ({reason}). All automated communication is blocked.", category="human", data={"reason": reason, "actor": actor}, actor=actor or "human")
    db.commit()
    return lead


def human_review_lead(db: Session, lead: Lead, payload: dict[str, Any]) -> dict[str, Any]:
    reason = payload.get("reason") or "manual_human_review"
    reviewer = payload.get("reviewer") or "reviewer"
    notes = payload.get("reviewer_notes")
    corrected = payload.get("corrected_classification")
    assign_owner = payload.get("assign_owner")
    takeover = bool(payload.get("takeover"))
    close_lead = bool(payload.get("close_lead"))
    review_status = payload.get("review_status") or "resolved"

    review = (
        db.query(HumanReview)
        .filter(HumanReview.lead_id == lead.id, HumanReview.review_status == "open")
        .order_by(HumanReview.id.desc())
        .first()
    )
    original_classification = lead.classification
    original_score = lead.score
    if review is None:
        review = HumanReview(
            lead_id=lead.id,
            reason=reason,
            original_classification=original_classification,
            original_score=original_score,
            review_status="open",
        )
        db.add(review)
        db.flush()
    review_id = review.id
    before_review = {"original_classification": review.original_classification, "original_score": review.original_score}

    changed: list[str] = []
    if corrected and corrected != lead.classification:
        # Never overwrite the original AI decision: it stays in the review row and audit log.
        add_audit(
            db,
            event_type="human_classification_override",
            lead_id=lead.id,
            input_snapshot={"ai_classification": lead.classification, "ai_score": lead.score, "reviewer": reviewer},
            model_output={"corrected_classification": corrected, "reviewer_notes": notes},
            decision=corrected,
            action_taken="classification_corrected_by_human",
        )
        add_activity(
            db,
            lead.id,
            "classification_corrected",
            f"Human reviewer changed the classification from {lead.classification} to {corrected}. The original AI decision is preserved. No automatic message was sent.",
            {"from": lead.classification, "to": corrected, "reviewer": reviewer, "review_id": review_id},
        )
        lead.classification = corrected
        lead.qualification_status = "human_corrected"
        lead.routing_action = "human_corrected"
        changed.append("classification")
        intelligence.record_event(
            db,
            lead.id,
            "human_correction",
            f"Human reviewer {reviewer} changed the classification from {original_classification} ({original_score}) to {corrected}. The original AI decision is preserved.",
            category="human",
            data={"original_classification": original_classification, "original_score": original_score, "corrected_classification": corrected, "reviewer": reviewer, "review_id": review_id, "notes": notes},
            actor=reviewer,
        )
    if assign_owner:
        lead.assigned_owner = assign_owner
        add_activity(db, lead.id, "owner_assigned", f"Ownership assigned to {assign_owner}.", {"owner": assign_owner, "reviewer": reviewer, "review_id": review_id})
        changed.append("assigned_owner")
    if takeover:
        add_activity(db, lead.id, "human_takeover", f"{reviewer} took over communication. Automated outreach is not triggered by this action.", {"reviewer": reviewer, "review_id": review_id})
        changed.append("human_takeover")
        intelligence.record_event(db, lead.id, "human_takeover", f"{reviewer} took over communication.", category="human", data={"reviewer": reviewer, "review_id": review_id}, actor=reviewer)
    if close_lead and lead.lead_status != sm.CLOSED:
        try:
            transition_lead(db, lead, sm.CLOSED, reason=f"Closed by human reviewer {reviewer}.")
        except sm.InvalidTransitionError as exc:
            raise LeadOperationError(str(exc), 409) from exc
        changed.append("closed")
    if payload.get("open_review") or review_status == "open":
        review.review_status = "open"
        review.resolved_at = None
    else:
        review.review_status = "resolved"
        review.resolved_at = utcnow()
    review.reviewer = reviewer
    review.reviewer_notes = notes
    if corrected:
        review.corrected_classification = corrected
    add_audit(
        db,
        event_type="human_review",
        lead_id=lead.id,
        input_snapshot={"reviewer": reviewer, "changed": changed, **before_review},
        model_output={"review_status": review.review_status, "corrected_classification": corrected, "assign_owner": assign_owner, "takeover": takeover, "close_lead": close_lead, "reviewer_notes": notes},
        decision=review.review_status,
        action_taken="human_review_recorded",
    )
    add_activity(
        db,
        lead.id,
        "human_review_recorded",
        f"Human review by {reviewer} recorded ({review.review_status})." + (f" Changes: {', '.join(changed)}." if changed else " No classification changes."),
        {"review_id": review_id, "review_status": review.review_status, "changed": changed, "reviewer": reviewer},
    )
    db.commit()
    return _detail(db, lead)


def resolve_duplicate_lead(db: Session, lead: Lead, payload: dict[str, Any]) -> dict[str, Any]:
    canonical_id = payload.get("canonical_lead_id")
    reviewer = payload.get("reviewer") or "reviewer"
    notes = payload.get("notes")
    if canonical_id is None:
        if not lead.duplicate_of:
            raise LeadOperationError("This lead is not linked as a duplicate.")
        previous = lead.duplicate_of
        lead.duplicate_of = None
        lead.lead_status = sm.CLOSED
        lead.qualification_status = "unlinked_needs_requalification"
        lead.routing_action = None
        lead.classification = None
        lead.score = None
        lead.score_confidence = None
        add_activity(db, lead.id, "duplicate_unlinked", f"Duplicate link to {previous} removed manually. Run qualification before any outreach.", {"previous_canonical_id": previous, "reviewer": reviewer, "notes": notes})
        add_audit(db, event_type="duplicate_manual_resolution", lead_id=lead.id, decision="unlinked", action_taken="manual_duplicate_resolution", model_output={"previous_canonical_id": previous, "reviewer": reviewer, "notes": notes})
        db.commit()
        return _detail(db, lead)
    canonical = db.get(Lead, canonical_id)
    if canonical is None:
        raise LeadOperationError("Canonical lead not found.", 404)
    if canonical.id == lead.id:
        raise LeadOperationError("A lead cannot be a duplicate of itself.")
    if canonical.duplicate_of:
        raise LeadOperationError("The selected canonical lead is itself marked as a duplicate. Choose the root canonical lead.")
    if lead.duplicate_of == canonical.id:
        return _detail(db, lead)
    previous = lead.duplicate_of
    lead.duplicate_of = canonical.id
    if lead.lead_status != sm.DUPLICATE:
        try:
            transition_lead(db, lead, sm.DUPLICATE, reason="Manual duplicate resolution linked this record to the canonical lead.")
        except sm.InvalidTransitionError as exc:
            # Still preserve the manual link, but do not pretend the state transition was valid.
            lead.duplicate_of = previous
            db.rollback()
            raise LeadOperationError(str(exc), 409) from exc
    lead.qualification_status = "duplicate"
    lead.routing_action = "duplicate_link"
    if not canonical.name and lead.name:
        canonical.name = lead.name
    if not canonical.company and lead.company:
        canonical.company = lead.company
    if not canonical.email and lead.email:
        canonical.email = lead.email
    if not canonical.phone and lead.phone:
        canonical.phone = lead.phone
    add_activity(db, lead.id, "duplicate_linked_manually", f"Linked manually to canonical lead {canonical.id}. No new follow-up is allowed for this duplicate.", {"canonical_lead_id": canonical.id, "previous_canonical_id": previous, "reviewer": reviewer, "notes": notes})
    add_activity(db, canonical.id, "duplicate_linked_manually", f"Lead {lead.id} was linked manually as a duplicate source record.", {"duplicate_lead_id": lead.id, "reviewer": reviewer, "notes": notes})
    add_audit(db, event_type="duplicate_manual_resolution", lead_id=lead.id, decision="linked", action_taken="manual_duplicate_resolution", model_output={"canonical_lead_id": canonical.id, "previous_canonical_id": previous, "reviewer": reviewer, "notes": notes})
    db.commit()
    return _detail(db, lead)


def requalify_lead(db: Session, lead: Lead, *, prompt_version: str | None = None) -> dict[str, Any]:
    """Run the actual qualification workflow again for an existing lead (manual action)."""
    if lead.is_opted_out or lead.lead_status == sm.OPTED_OUT:
        raise LeadOperationError("Opted-out leads cannot be requalified or messaged.", 409)
    if lead.duplicate_of or lead.lead_status == sm.DUPLICATE:
        raise LeadOperationError("Duplicate records cannot be qualified. Use the canonical lead.", 409)
    version = (prompt_version or settings.prompt_version or "v2").lower()
    if version not in {"v1", "v2"}:
        version = "v2"
    event = db.query(WebhookEvent).filter(WebhookEvent.lead_id == lead.id).order_by(WebhookEvent.id.desc()).first()
    run = WorkflowRun(
        lead_id=lead.id,
        source=lead.source,
        status="running",
        stages=orchestrator.make_stages(),
        prompt_version=version,
        engine_mode="deterministic_fallback" if not settings.live_llm_available else "live",
        model_name=settings.llm_model if settings.live_llm_available else "deterministic-rules-v1",
    )
    now_iso = utcnow().isoformat()
    for stage in run.stages[:3]:
        stage["status"] = "completed"
        stage["started_at"] = now_iso
        stage["completed_at"] = now_iso
        stage["duration_ms"] = 0
        stage["detail"] = {"note": "Existing lead; manual requalification started from the Qualify stage."}
    db.add(run)
    db.commit()
    tracker = orchestrator.StageTracker(db, run)
    try:
        return orchestrator._qualify_and_finish(
            db,
            event=event,
            run=run,
            lead=lead,
            message=lead.normalised_message or lead.original_message,
            prompt_version=version,
            tracker=tracker,
        )
    except Exception as exc:  # Translate workflow failures into structured API errors without hiding them.
        from app.agents.qualification_agent import QualificationFailed

        if isinstance(exc, QualificationFailed):
            return orchestrator._handle_qualification_failed(db, run=run, event=event, lead=lead, tracker=tracker, exc=exc)
        from app.services.actions import DeliveryError

        if isinstance(exc, DeliveryError):
            return orchestrator._handle_delivery_failed(db, run=run, event=event, lead=lead, tracker=tracker, exc=exc)
        return orchestrator._handle_unexpected(db, run_id=run.id, event_id=event.id if event else 0, lead_id=lead.id, exc=exc)
