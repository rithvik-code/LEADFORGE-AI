"""Central workflow orchestrator: Capture -> Normalise -> Deduplicate -> Qualify -> Validate -> Score -> Route -> Act -> Audit."""
from __future__ import annotations

import copy
import time
from datetime import datetime
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.agents import rules
from app.agents.qualification_agent import ExtractionResult, QualificationFailed, qualification_agent
from app.core import llm as llm_core
from app.core import state_machine as sm
from app.core.config import settings
from app.core.guardrails import detect_guardrails
from app.core.logging_config import log_event
from app.core.time_utils import iso, utcnow
from app.models.entities import Conversation, ErrorQueue, HumanReview, Lead, WebhookEvent, WorkflowRun
from app.services import dedup, intelligence
from app.services.actions import ActionError, DeliveryError, execute_action
from app.services.audit import add_activity, add_audit, add_error, create_review, transition_lead
from app.services.clarification import build_clarification_questions
from app.services.normalisation import NormalisedEnquiry, build_enquiry
from app.services.routing import ACTION_DUPLICATE, ACTION_HUMAN, ACTION_SENSITIVE, decide_route
from app.services.scoring import score_lead
from app.services.serializers import lead_summary, workflow_out

STAGE_DEFS: list[tuple[str, str]] = [
    ("capture", "Capture"),
    ("normalise", "Normalise"),
    ("deduplicate", "Deduplicate"),
    ("qualify", "Qualify"),
    ("validate", "Validate"),
    ("score", "Score"),
    ("route", "Route"),
    ("act", "Act"),
    ("audit", "Audit"),
]
STAGE_NAMES = [name for name, _ in STAGE_DEFS]


class RetryError(Exception):
    pass


class RetryNotSupportedError(RetryError):
    pass


class RetryLimitError(RetryError):
    pass


class RetryFailedError(RetryError):
    def __init__(self, message: str, error_id: int | None = None, run_id: int | None = None):
        super().__init__(message)
        self.error_id = error_id
        self.run_id = run_id


def make_stages() -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "label": label,
            "status": "pending",
            "started_at": None,
            "completed_at": None,
            "duration_ms": None,
            "detail": {},
        }
        for name, label in STAGE_DEFS
    ]


class StageTracker:
    def __init__(self, db: Session, run: WorkflowRun):
        self.db = db
        self.run = run
        self._timers: dict[str, float] = {}
        if not self.run.stages:
            self.run.stages = make_stages()

    def _stage(self, name: str) -> dict[str, Any]:
        for stage in self.run.stages:
            if stage.get("name") == name:
                return stage
        raise KeyError(f"Unknown stage {name}")

    def _persist(self) -> None:
        # Stages are mutated in place, so plain reassignment can compare equal to the
        # already-mutated in-session value and never reach the database. force flag_modified
        # so GET /workflows always reads the real persisted stage states.
        self.run.stages = copy.deepcopy(self.run.stages)
        flag_modified(self.run, "stages")
        self.db.add(self.run)

    def start(self, name: str, **detail: Any) -> None:
        stage = self._stage(name)
        stage["status"] = "running"
        stage["started_at"] = iso(utcnow())
        stage["completed_at"] = None
        stage["duration_ms"] = None
        stage["detail"] = {**detail}
        self._timers[name] = time.perf_counter()
        self.run.current_stage = name
        self._persist()
        self.db.commit()
        log_event("workflow_stage_started", f"Stage {name} started", run_id=self.run.id, stage=name, status="running")

    def complete(self, name: str, **detail: Any) -> None:
        stage = self._stage(name)
        elapsed = round((time.perf_counter() - self._timers.get(name, time.perf_counter())) * 1000, 2)
        stage["status"] = "completed"
        stage["completed_at"] = iso(utcnow())
        stage["duration_ms"] = elapsed
        stage["detail"] = {**detail}
        if self.run.current_stage == name:
            self.run.current_stage = None
        self._persist()
        self.db.commit()
        log_event("workflow_stage_completed", f"Stage {name} completed", run_id=self.run.id, stage=name, status="completed", latency_ms=elapsed)

    def fail(self, name: str, error_type: str, message: str, **detail: Any) -> None:
        stage = self._stage(name)
        elapsed = round((time.perf_counter() - self._timers.get(name, time.perf_counter())) * 1000, 2)
        stage["status"] = "failed"
        stage["completed_at"] = iso(utcnow())
        stage["duration_ms"] = elapsed
        stage["detail"] = {**detail, "error_type": error_type, "error": message}
        self.run.current_stage = name
        self._persist()
        self.db.commit()
        log_event("workflow_stage_failed", f"Stage {name} failed", run_id=self.run.id, stage=name, status="failed", error_type=error_type)

    def skip_remaining(self, reason: str, after: str | None = None) -> None:
        start_index = 0
        if after in STAGE_NAMES:
            start_index = STAGE_NAMES.index(after) + 1
        now = iso(utcnow())
        for stage in self.run.stages[start_index:]:
            if stage.get("status") == "pending":
                stage["status"] = "skipped"
                stage["completed_at"] = now
                stage["duration_ms"] = 0
                stage["detail"] = {"reason": reason}
        self._persist()
        self.db.commit()

    def reset_from(self, name: str) -> None:
        start_index = STAGE_NAMES.index(name)
        for stage in self.run.stages[start_index:]:
            stage["status"] = "pending"
            stage["started_at"] = None
            stage["completed_at"] = None
            stage["duration_ms"] = None
            stage["detail"] = {}
        self._timers = {k: v for k, v in self._timers.items() if STAGE_NAMES.index(k) < start_index}
        self.run.current_stage = None
        self._persist()
        self.db.commit()


def _elapsed_since(started: datetime | None) -> float:
    if started is None:
        return 0.0
    now = utcnow()
    if started.tzinfo is None:
        started = started.replace(tzinfo=now.tzinfo)
    return round((now - started).total_seconds() * 1000, 2)


def _seed_for_lead(lead: Lead) -> dict[str, Any]:
    return {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "location": lead.location,
        "username": lead.username,
    }


def _apply_extraction(lead: Lead, extraction: ExtractionResult) -> None:
    """Never erase a known value with null; this preserves facts across follow-ups."""
    if extraction.name:
        lead.name = extraction.name
    if extraction.email:
        lead.email = extraction.email
    if extraction.phone:
        lead.phone = extraction.phone
    if extraction.company:
        lead.company = extraction.company
    if extraction.location:
        lead.location = extraction.location
    if extraction.need:
        lead.extracted_need = extraction.need
    if extraction.budget_min is not None and extraction.budget_max is not None:
        lead.budget_min = extraction.budget_min
        lead.budget_max = extraction.budget_max
        lead.budget_currency = extraction.currency or lead.budget_currency or "INR"
    if extraction.timeline:
        lead.timeline = extraction.timeline
    if extraction.decision_maker is not None:
        lead.decision_maker = extraction.decision_maker
    if extraction.purchase_intent is not None:
        lead.purchase_intent = extraction.purchase_intent
    if extraction.language:
        lead.language = extraction.language
    lead.missing_fields = extraction.missing_fields
    lead.extraction_evidence = extraction.evidence


def _run_output(lead: Lead, action: str, *, result: dict[str, Any] | None = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    result = result or {}
    output = {
        "outcome": action,
        "classification": lead.classification,
        "score": lead.score,
        "confidence": lead.score_confidence,
        "routing_action": lead.routing_action,
        "lead_status": lead.lead_status,
        "human_review": bool(result.get("human_review")),
        "review_reason": result.get("review_reason"),
        "review_id": result.get("review_id"),
        "sent": bool(result.get("sent")),
        "simulated": bool(result.get("simulated", True)),
        "conversation_id": result.get("conversation_id"),
        "delivery_status": result.get("delivery_status"),
        "pending_approval": bool(result.get("pending_approval")),
        "duplicate_of": lead.duplicate_of,
        "engine_mode": lead.engine_mode,
        "synthetic": bool(lead.is_synthetic),
    }
    if extra:
        output.update(extra)
    return output


def _response(lead: Lead | None, run: WorkflowRun, outcome: str, message: str, *, duplicate_webhook: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "duplicate_webhook": duplicate_webhook,
        "outcome": outcome,
        "message": message,
        "lead": lead_summary(lead) if lead is not None else None,
        "workflow": workflow_out(run),
    }
    if extra:
        data.update(extra)
    return data


def _event_for_run(db: Session, run: WorkflowRun, lead: Lead | None = None) -> WebhookEvent | None:
    event = db.query(WebhookEvent).filter(WebhookEvent.run_id == run.id).order_by(WebhookEvent.id.desc()).first()
    if event is None and lead is not None and lead.capture_event_id:
        event = db.get(WebhookEvent, lead.capture_event_id)
    return event


def _finalize_run(db: Session, run: WorkflowRun, event: WebhookEvent | None, lead: Lead, output: dict[str, Any]) -> None:
    run.output = output
    run.status = "completed"
    run.current_stage = None
    run.error = None
    run.completed_at = utcnow()
    run.duration_ms = _elapsed_since(run.started_at)
    if event is not None:
        event.processing_status = "processed"
        event.error_message = None
    db.add(run)
    db.commit()


def _finish_duplicate(
    db: Session,
    *,
    event: WebhookEvent,
    run: WorkflowRun,
    new_lead: Lead,
    canonical: Lead,
    method: str,
    match_score: float,
    tracker: StageTracker,
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    tracker.skip_remaining("Duplicate record linked to the canonical lead; no second qualification or follow-up is allowed.", after="deduplicate")
    output = {
        "outcome": "duplicate_linked",
        "duplicate_of": canonical.id,
        "canonical_id": canonical.id,
        "duplicate_lead_id": new_lead.id,
        "method": method,
        "match_score": match_score,
        "candidate_count": len(candidates),
        "new_followup_sent": False,
    }
    _finalize_run(db, run, event, new_lead, output)
    return _response(
        canonical,
        run,
        "duplicate_linked",
        "New source record linked to an existing lead. No new follow-up was sent.",
        extra={"duplicate_of": canonical.id, "duplicate_lead_id": new_lead.id, "dedup_method": method, "match_score": match_score},
    )


def _link_duplicate(
    db: Session,
    *,
    new_lead: Lead,
    canonical: Lead,
    enquiry: NormalisedEnquiry,
    event: WebhookEvent,
    run: WorkflowRun,
    method: str,
    match_score: float,
) -> tuple[Lead | None, str | None]:
    """Link and merge safely. Return the canonical lead only when a clarification reply requalifies it."""
    new_lead.duplicate_of = canonical.id
    new_lead.qualification_status = "duplicate"
    new_lead.routing_action = ACTION_DUPLICATE

    changed = dedup.merge_missing_fields(canonical, enquiry)
    transition_lead(db, new_lead, sm.DUPLICATE, reason="Linked as a duplicate source record; both source records are preserved.", run_id=run.id)
    add_activity(
        db,
        new_lead.id,
        "duplicate_linked",
        f"Linked to canonical lead {canonical.id} by {method} (match {match_score:.2f}).",
        {"canonical_lead_id": canonical.id, "method": method, "match_score": match_score, "run_id": run.id},
    )
    add_activity(
        db,
        canonical.id,
        "duplicate_source_received",
        f"Duplicate source record {new_lead.id} received from {enquiry.source} and linked to this lead.",
        {"duplicate_lead_id": new_lead.id, "method": method, "match_score": match_score, "merged_fields": list(changed.keys()), "run_id": run.id},
    )
    add_audit(
        db,
        event_type="deduplication",
        lead_id=new_lead.id,
        run_id=run.id,
        input_snapshot=enquiry.raw_payload,
        decision="duplicate_linked",
        action_taken=f"linked_to_canonical:{canonical.id}:{method}",
        model_output={"method": method, "match_score": match_score, "merged_fields": list(changed.keys())},
    )

    # Every source message is kept in conversations, even for linked duplicates.
    inbound_key = f"lead:{new_lead.id}:inbound:initial"
    if not db.query(Conversation).filter(Conversation.idempotency_key == inbound_key).first():
        db.add(
            Conversation(
                lead_id=new_lead.id,
                direction="inbound",
                message=enquiry.message,
                message_type="duplicate_source_message",
                delivery_status="received",
                approved=True,
                simulated=False,
                idempotency_key=inbound_key,
            )
        )

    can_enrich = (
        canonical.clarification_status == "pending"
        and canonical.lead_status in {sm.SCORED, sm.FOLLOW_UP_SENT}
        and not canonical.is_opted_out
        and not canonical.duplicate_of
    )
    if can_enrich and _adds_missing_info(canonical, enquiry):
        key = f"lead:{canonical.id}:inbound:{new_lead.id}"
        if not db.query(Conversation).filter(Conversation.idempotency_key == key).first():
            db.add(
                Conversation(
                    lead_id=canonical.id,
                    direction="inbound",
                    message=enquiry.message,
                    message_type="clarification_reply",
                    delivery_status="received",
                    approved=True,
                    simulated=False,
                    idempotency_key=key,
                )
            )
        canonical.normalised_message = (canonical.normalised_message or canonical.original_message) + "\n\nCustomer follow-up: " + enquiry.normalised_message
        canonical.clarification_status = "answered"
        transition_lead(db, canonical, sm.QUALIFYING, reason="Customer replied with new information; requalifying the canonical lead.", run_id=run.id)
        add_activity(
            db,
            canonical.id,
            "follow_up_received",
            "A reply with new information was received. The lead is being requalified.",
            {"duplicate_source_id": new_lead.id, "run_id": run.id, "source": enquiry.source},
        )
        run.lead_id = canonical.id
        event.lead_id = canonical.id
        db.commit()
        return canonical, canonical.normalised_message

    db.commit()
    return None, None


def _adds_missing_info(canonical: Lead, enquiry: NormalisedEnquiry) -> bool:
    missing = set(canonical.missing_fields or [])
    if not missing:
        return False
    det = rules.deterministic_extract(enquiry.message, {"email": enquiry.email, "phone": enquiry.phone})
    if "need" in missing and det.get("need"):
        return True
    if "budget" in missing and det.get("budget_min") is not None:
        return True
    if "timeline" in missing and det.get("timeline"):
        return True
    if "decision_maker" in missing and det.get("decision_maker") is not None:
        return True
    if "contact" in missing and (enquiry.email or enquiry.phone or det.get("email") or det.get("phone")):
        return True
    return False


def _qualify_and_finish(
    db: Session,
    *,
    event: WebhookEvent | None,
    run: WorkflowRun,
    lead: Lead,
    message: str,
    prompt_version: str | None,
    tracker: StageTracker,
    force_deterministic: bool = False,
    response_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # Enter QUALIFYING from NEW, or re-enter it when a clarification reply is being requalified.
    if lead.lead_status != sm.QUALIFYING:
        transition_lead(db, lead, sm.QUALIFYING, reason="Lead entered the qualification workflow.", run_id=run.id)
        db.commit()

    seed = _seed_for_lead(lead)
    tracker.start("qualify", engine_mode="live" if settings.live_llm_available and not force_deterministic else "deterministic_fallback", prompt_version=prompt_version or settings.prompt_version)

    outcome = qualification_agent.qualify(
        message,
        seed_fields=seed,
        prompt_version=prompt_version,
        force_deterministic=force_deterministic,
    )
    extraction = outcome.extraction
    run.engine_mode = outcome.engine_mode
    run.model_name = outcome.model_name
    run.prompt_version = outcome.prompt_version
    lead.engine_mode = outcome.engine_mode
    previous_state = {"score": lead.score, "classification": lead.classification, "confidence": lead.score_confidence}
    _apply_extraction(lead, extraction)
    intelligence.record_event(
        db,
        lead.id,
        "qualification_extracted",
        f"AI extracted qualification fields with {outcome.model_name} ({outcome.engine_mode}).",
        category="extraction",
        data={
            "inferred": {k: v for k, v in extraction.model_dump().items() if k in {"need", "budget_min", "budget_max", "currency", "timeline", "decision_maker", "purchase_intent"} and v is not None},
            "evidence": extraction.evidence,
            "engine_mode": outcome.engine_mode,
            "model_name": outcome.model_name,
            "missing_fields": extraction.missing_fields,
            "run_id": run.id,
        },
        actor="ai",
    )

    add_audit(
        db,
        event_type="qualification",
        lead_id=lead.id,
        run_id=run.id,
        input_snapshot={"message": message, **seed},
        model_output=extraction.model_dump(),
        decision="extracted" if outcome.attempts == 1 else f"extracted_after_{outcome.attempts}_attempts",
        action_taken="structured_extraction",
        model_name=outcome.model_name,
        prompt_version=outcome.prompt_version,
        latency_ms=outcome.latency_ms,
    )
    add_activity(
        db,
        lead.id,
        "qualification_completed",
        f"Structured extraction completed with {outcome.model_name} ({outcome.engine_mode}).",
        {"engine_mode": outcome.engine_mode, "model_name": outcome.model_name, "prompt_version": outcome.prompt_version, "latency_ms": outcome.latency_ms, "attempts": outcome.attempts},
    )
    lead.qualification_status = "extracted"
    db.commit()
    tracker.complete(
        "qualify",
        engine_mode=outcome.engine_mode,
        model_name=outcome.model_name,
        prompt_version=outcome.prompt_version,
        latency_ms=outcome.latency_ms,
        estimated_cost=outcome.estimated_cost,
        attempts=outcome.attempts,
        fallback_reason=outcome.fallback_reason,
        extracted_fields={k: v for k, v in extraction.model_dump().items() if k not in {"evidence"} and v is not None},
    )

    # Dedicated schema validation stage.
    tracker.start("validate", checks=["pydantic_extraction_schema", "budget_range", "contact_shape"])
    validated = ExtractionResult.model_validate(extraction.model_dump())
    if validated.budget_min is not None and validated.budget_max is not None and validated.budget_min > validated.budget_max:
        raise ValueError("budget_min is greater than budget_max")
    tracker.complete("validate", valid=True, errors=[], missing_fields=validated.missing_fields)

    tracker.start("score", method="deterministic_rubric", weights={"need": 20, "budget": 25, "timeline": 20, "authority": 15, "intent": 20})
    guardrails = detect_guardrails(message)
    scoring = score_lead(validated.model_dump(), message, guardrails, schema_valid=True)
    lead.score = scoring.score
    lead.classification = scoring.classification
    lead.score_confidence = scoring.confidence
    lead.score_reason = scoring.reason
    lead.missing_fields = scoring.missing_fields
    lead.evidence_signals = scoring.evidence
    lead.extraction_evidence = validated.evidence
    flags: list[str] = [f"sensitive:{c}" for c in guardrails.get("sensitive_categories", [])]
    flags += [f"prompt_injection:{f}" for f in guardrails.get("prompt_injection_flags", [])]
    lead.guardrail_flags = flags
    lead.qualification_status = "qualified"
    if guardrails.get("is_opt_out"):
        lead.is_opted_out = True
    questions = build_clarification_questions(scoring.missing_fields) if scoring.classification == "WARM" and not scoring.human_review else []
    lead.clarification_questions = questions
    lead.clarification_status = "not_needed"

    add_audit(
        db,
        event_type="scoring",
        lead_id=lead.id,
        run_id=run.id,
        input_snapshot={k: validated.model_dump().get(k) for k in ("need", "budget_min", "budget_max", "currency", "timeline", "decision_maker", "purchase_intent")},
        model_output={"score": scoring.score, "classification": scoring.classification, "signals": scoring.signals, "confidence": scoring.confidence, "confidence_factors": scoring.raw_confidence_factors, "guardrails": guardrails},
        decision=lead.classification,
        action_taken="deterministic_score_applied",
        model_name="deterministic-rubric-v1",
        latency_ms=0.0,
    )
    add_activity(
        db,
        lead.id,
        "lead_scored",
        f"Scored {scoring.score}/100 as {lead.classification} with confidence {scoring.confidence:.2f}.",
        {"score": scoring.score, "classification": lead.classification, "confidence": scoring.confidence, "signals": scoring.signals, "human_review_recommended": scoring.human_review, "run_id": run.id},
    )
    intelligence.record_event(
        db,
        lead.id,
        "score_applied",
        f"Score changed from {previous_state['score']} ({previous_state['classification']}) to {scoring.score} ({scoring.classification})."
        if previous_state["score"] is not None
        else f"Lead classified {scoring.classification} with score {scoring.score}/100.",
        category="score",
        data={"previous": previous_state, "score": scoring.score, "classification": lead.classification, "confidence": scoring.confidence, "signals": scoring.signals, "run_id": run.id},
        actor="ai",
    )
    db.commit()
    tracker.complete(
        "score",
        score=scoring.score,
        classification=lead.classification,
        confidence=scoring.confidence,
        signals=scoring.signals,
        confidence_factors=scoring.raw_confidence_factors,
        human_review_recommended=scoring.human_review,
        guardrail_flags=flags,
        missing_fields=scoring.missing_fields,
    )

    # Scoring always moves the lead to SCORED before routing/acting. The action stage then
    # transitions SCORED -> FOLLOW_UP_SENT / HANDED_OVER / CLOSED / OPTED_OUT through the state machine.
    transition_lead(
        db,
        lead,
        sm.SCORED,
        reason=f"Deterministic score applied: {scoring.score}/100 ({scoring.classification}).",
        run_id=run.id,
    )
    db.commit()

    tracker.start("route", precedence="opt_out > sensitive > prompt_injection > low_confidence > classification")
    routing = decide_route(
        guardrails=guardrails,
        classification=lead.classification,
        confidence=lead.score_confidence,
        is_opted_out=lead.is_opted_out,
    )
    lead.routing_action = routing.action
    add_audit(
        db,
        event_type="routing",
        lead_id=lead.id,
        run_id=run.id,
        input_snapshot={"classification": lead.classification, "score": lead.score, "confidence": lead.score_confidence, "guardrails": guardrails},
        decision=routing.action,
        action_taken=routing.explanation,
        model_output=routing.to_dict(),
    )
    add_activity(db, lead.id, "routing_decided", f"Routing decision: {routing.action}. {routing.explanation}", {"action": routing.action, "requires_human_review": routing.requires_human_review, "run_id": run.id})
    intelligence.record_event(db, lead.id, "routing_decided", f"Routing decision: {routing.action}. {routing.explanation}", category="route", data={"action": routing.action, "target_status": routing.target_status, "requires_human_review": routing.requires_human_review, "run_id": run.id}, actor="ai")
    db.commit()
    tracker.complete("route", action=routing.action, target_status=routing.target_status, requires_human_review=routing.requires_human_review, review_reason=routing.review_reason, explanation=routing.explanation)

    tracker.start("act", action=routing.action)
    result = execute_action(db, lead, routing, questions=questions, run_id=run.id)
    add_audit(
        db,
        event_type="action",
        lead_id=lead.id,
        run_id=run.id,
        input_snapshot={"action": routing.action},
        model_output=result,
        decision=routing.action,
        action_taken=result.get("delivery_status") or routing.action,
    )
    tracker.complete("act", **result)
    intelligence.record_event(
        db,
        lead.id,
        "action_executed",
        f"Action {routing.action} recorded with delivery status {result.get('delivery_status') or result.get('reason') or routing.action}.",
        category="action",
        data={**result, "run_id": run.id, "simulated": bool(result.get("simulated", True))},
        actor="workflow",
    )
    db.commit()

    tracker.start("audit", event_type="workflow_completed")
    output = _run_output(lead, routing.action, result=result, extra=response_extra)
    add_audit(
        db,
        event_type="workflow_completed",
        lead_id=lead.id,
        run_id=run.id,
        input_snapshot={"source": lead.source, "is_synthetic": lead.is_synthetic},
        model_output=output,
        decision=lead.classification,
        action_taken=routing.action,
        model_name=outcome.model_name,
        prompt_version=outcome.prompt_version,
    )
    tracker.complete("audit", outcome=routing.action)
    _finalize_run(db, run, event, lead, output)
    log_event("workflow_completed", "Lead workflow completed", run_id=run.id, lead_id=lead.id, status="completed", prompt_version=outcome.prompt_version, model_name=outcome.model_name)
    return _response(lead, run, routing.action, _outcome_message(routing.action, result), extra=response_extra)


def _outcome_message(action: str, result: dict[str, Any]) -> str:
    if action == "hot_consultation":
        if result.get("pending_approval"):
            return "Hot lead scored. Consultation invitation is waiting for human approval."
        if result.get("reason") == "max_automated_messages_reached":
            return "Hot lead scored. The automated message limit was already reached; no follow-up was created."
        if result.get("sent"):
            return "Hot lead scored. Consultation invitation recorded as simulated delivery."
    if action == "warm_followup":
        if result.get("pending_approval"):
            return "Warm lead scored. Clarification follow-up is waiting for human approval."
        if result.get("reason") == "max_automated_messages_reached":
            return "Warm lead scored. The automated message limit was already reached; no follow-up was created."
        if result.get("sent"):
            return "Warm lead scored. Clarification follow-up recorded as simulated delivery."
    if action == "cold_nurture":
        return "Cold lead parked for low-touch nurture. No follow-up was sent."
    if action in {"human_review", "sensitive_handover"}:
        return "Lead handed to a human reviewer. No automated outreach was sent."
    if action == "opt_out_block":
        return "Opt-out recorded. All automated communication is blocked."
    return "Workflow completed."


def _duplicate_webhook_response(db: Session, event: WebhookEvent) -> dict[str, Any]:
    lead = db.get(Lead, event.lead_id) if event.lead_id else None
    canonical = dedup.canonical_for(db, lead) if lead is not None else None
    run = db.get(WorkflowRun, event.run_id) if event.run_id else None
    if run is None and canonical is not None:
        run = db.query(WorkflowRun).filter(WorkflowRun.lead_id == canonical.id).order_by(WorkflowRun.id.desc()).first()
    if run is None:
        # Minimal transient result for a webhook that failed before a run row was stored.
        return {
            "duplicate_webhook": True,
            "outcome": "duplicate_webhook",
            "message": "This webhook was already received. No new lead or follow-up was created.",
            "lead": lead_summary(canonical) if canonical else None,
            "workflow": None,
        }
    return _response(
        canonical or lead,
        run,
        "duplicate_webhook",
        "This webhook was already received. No new lead or follow-up was created.",
        duplicate_webhook=True,
        extra={"duplicate_lead_id": lead.id if lead is not None and lead.duplicate_of else None},
    )


def ingest_enquiry(
    db: Session,
    source: str,
    payload: dict[str, Any],
    *,
    idempotency_header: str | None = None,
    prompt_version: str | None = None,
    is_synthetic: bool = False,
    demo_scenario: str | None = None,
    force_deterministic: bool = False,
) -> dict[str, Any]:
    """Public entry point for website and Instagram capture. Idempotent under repeat delivery."""
    enquiry = build_enquiry(source, payload, idempotency_header)
    version = (prompt_version or settings.prompt_version or "v2").lower()
    if version not in {"v1", "v2"}:
        version = "v2"

    existing = db.query(WebhookEvent).filter(WebhookEvent.idempotency_key == enquiry.idempotency_key).first()
    if existing is not None:
        existing.duplicate_hits = (existing.duplicate_hits or 0) + 1
        db.commit()
        return _duplicate_webhook_response(db, existing)

    event = WebhookEvent(
        source=source,
        idempotency_key=enquiry.idempotency_key,
        payload_hash=enquiry.payload_hash,
        payload=enquiry.raw_payload,
        processing_status="received",
    )
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        # Concurrent delivery of the same webhook: the unique constraint decides the winner.
        db.rollback()
        existing = db.query(WebhookEvent).filter(WebhookEvent.idempotency_key == enquiry.idempotency_key).first()
        if existing is not None:
            existing.duplicate_hits = (existing.duplicate_hits or 0) + 1
            db.commit()
            return _duplicate_webhook_response(db, existing)
        raise

    run = WorkflowRun(
        source=source,
        status="running",
        stages=make_stages(),
        prompt_version=version,
        engine_mode="deterministic_fallback" if (force_deterministic or not settings.live_llm_available) else "live",
        model_name=settings.llm_model if settings.live_llm_available and not force_deterministic else "deterministic-rules-v1",
    )
    db.add(run)
    db.commit()
    event.run_id = run.id
    event.processing_status = "processing"
    db.commit()

    tracker = StageTracker(db, run)
    lead: Lead | None = None
    try:
        # Stage 1: Capture.
        tracker.start("capture", source=source, synthetic=is_synthetic, demo_scenario=demo_scenario, idempotency_key=enquiry.idempotency_key)
        lead = Lead(
            source=enquiry.source,
            external_id=enquiry.external_id,
            name=enquiry.name,
            email=enquiry.email,
            phone=enquiry.phone,
            company=enquiry.company,
            original_message=enquiry.message,
            normalised_message=enquiry.normalised_message,
            username=enquiry.username,
            is_synthetic=is_synthetic,
            demo_scenario=demo_scenario,
            lead_status=sm.NEW,
            qualification_status="pending",
            capture_event_id=event.id,
            engine_mode=run.engine_mode,
            created_at=enquiry.received_at,
            updated_at=enquiry.received_at,
            last_activity_at=enquiry.received_at,
        )
        db.add(lead)
        db.flush()
        run.lead_id = lead.id
        event.lead_id = lead.id
        db.add(
            Conversation(
                lead_id=lead.id,
                direction="inbound",
                message=enquiry.message,
                message_type="initial_enquiry",
                delivery_status="received",
                approved=True,
                simulated=False,
                idempotency_key=f"lead:{lead.id}:inbound:initial",
            )
        )
        add_activity(
            db,
            lead.id,
            "lead_captured",
            f"Lead captured from {source}" + (" (synthetic demo data)." if is_synthetic else "."),
            {"source": source, "external_id": enquiry.external_id, "is_synthetic": is_synthetic, "demo_scenario": demo_scenario, "run_id": run.id},
        )
        intelligence.record_event(
            db,
            lead.id,
            "enquiry_submitted",
            f"Customer submitted an enquiry from {source}.",
            category="message",
            data={"source": source, "message": enquiry.message, "external_id": enquiry.external_id, "synthetic": is_synthetic, "run_id": run.id},
            actor="customer",
        )
        add_audit(
            db,
            event_type="capture",
            lead_id=lead.id,
            run_id=run.id,
            input_snapshot={**enquiry.raw_payload, "source": source},
            decision="captured",
            action_taken=f"normalised_from_{source}",
            model_name=None,
            prompt_version=version,
        )
        db.commit()
        tracker.complete("capture", lead_id=lead.id, source=source, external_id=enquiry.external_id, synthetic=is_synthetic)

        # Stage 2: Normalise.
        tracker.start("normalise", rules="unicode_nfkc_whitespace_email_case_phone_digits_message_clean")
        lead.normalised_message = enquiry.normalised_message
        add_audit(
            db,
            event_type="normalisation",
            lead_id=lead.id,
            run_id=run.id,
            input_snapshot=enquiry.raw_payload,
            model_output={"normalised_message_length": len(enquiry.normalised_message), "idempotency_key": enquiry.idempotency_key, "payload_hash": enquiry.payload_hash},
            decision="normalised",
            action_taken="one_internal_enquiry_schema",
        )
        db.commit()
        tracker.complete("normalise", payload_hash=enquiry.payload_hash, idempotency_key=enquiry.idempotency_key)

        # Stage 3: Deduplicate.
        tracker.start("deduplicate", methods=["external_identity", "exact_email", "exact_phone", "name_and_company", "contact_and_message"])
        dup = dedup.find_duplicates(db, enquiry, exclude_lead_id=lead.id)
        candidate_payload = dedup.uncertain_candidates_payload(dup)
        if dup.canonical_id:
            canonical = db.get(Lead, dup.canonical_id)
            if canonical is None:  # pragma: no cover - defensive
                raise RuntimeError("Duplicate canonical lead disappeared")
            add_audit(
                db,
                event_type="deduplication",
                lead_id=lead.id,
                run_id=run.id,
                input_snapshot=enquiry.raw_payload,
                decision="duplicate_match",
                action_taken=dup.method,
                model_output={"canonical_id": canonical.id, "method": dup.method, "score": dup.score, "evidence": dup.evidence, "candidates": candidate_payload},
            )
            old_lead = lead
            canonical_or_none, combined_message = _link_duplicate(
                db,
                new_lead=lead,
                canonical=canonical,
                enquiry=enquiry,
                event=event,
                run=run,
                method=dup.method or "unknown",
                match_score=dup.score,
            )
            if canonical_or_none is None:
                tracker.complete("deduplicate", duplicate=True, duplicate_of=canonical.id, method=dup.method, match_score=dup.score, candidates=candidate_payload, merged="safe_missing_fields_only")
                return _finish_duplicate(
                    db,
                    event=event,
                    run=run,
                    new_lead=old_lead,
                    canonical=canonical,
                    method=dup.method or "unknown",
                    match_score=dup.score,
                    tracker=tracker,
                    candidates=candidate_payload,
                )
            # Clarification reply: requalify the canonical lead, not the duplicate wrapper.
            lead = canonical_or_none
            add_audit(
                db,
                event_type="requalification",
                lead_id=lead.id,
                run_id=run.id,
                input_snapshot=enquiry.raw_payload,
                decision="requalify_canonical",
                action_taken="clarification_reply_merged",
                model_output={"duplicate_source_id": old_lead.id, "method": dup.method},
            )
            tracker.complete("deduplicate", duplicate=True, enriched_canonical_id=lead.id, duplicate_source_id=old_lead.id, method=dup.method, match_score=dup.score, candidates=candidate_payload, merged="new_information_detected")
            return _qualify_and_finish(
                db,
                event=event,
                run=run,
                lead=lead,
                message=combined_message or lead.normalised_message,
                prompt_version=version,
                tracker=tracker,
                force_deterministic=force_deterministic,
                response_extra={
                    "duplicate_of": lead.id,
                    "duplicate_lead_id": old_lead.id,
                    "dedup_method": dup.method,
                    "match_score": dup.score,
                },
            )

        add_audit(
            db,
            event_type="deduplication",
            lead_id=lead.id,
            run_id=run.id,
            input_snapshot=enquiry.raw_payload,
            decision="no_duplicate",
            action_taken="created_new_canonical_lead",
            model_output={"candidates": candidate_payload, "methods_checked": ["external_identity", "exact_email", "exact_phone", "name_and_company", "contact_and_message"]},
        )
        db.commit()
        tracker.complete("deduplicate", duplicate=False, candidates=candidate_payload, note="Weak candidates are never merged automatically.")

        return _qualify_and_finish(
            db,
            event=event,
            run=run,
            lead=lead,
            message=enquiry.message,
            prompt_version=version,
            tracker=tracker,
            force_deterministic=force_deterministic,
        )

    except QualificationFailed as exc:
        return _handle_qualification_failed(db, run=run, event=event, lead=lead, tracker=tracker, exc=exc)
    except DeliveryError as exc:
        return _handle_delivery_failed(db, run=run, event=event, lead=lead, tracker=tracker, exc=exc)
    except SQLAlchemyError:
        db.rollback()
        raise
    except Exception as exc:  # unexpected workflow exception
        return _handle_unexpected(db, run_id=run.id, event_id=event.id, lead_id=lead.id if lead is not None else None, exc=exc)


def _handle_qualification_failed(
    db: Session,
    *,
    run: WorkflowRun,
    event: WebhookEvent | None,
    lead: Lead | None,
    tracker: StageTracker,
    exc: QualificationFailed,
) -> dict[str, Any]:
    stage = run.current_stage if run.current_stage in STAGE_NAMES else "qualify"
    error_type = exc.error_type
    message_text = exc.message
    tracker.fail(stage, error_type, message_text, attempts=exc.attempts, model_name=exc.model_name, prompt_version=exc.prompt_version)
    tracker.skip_remaining("Skipped because qualification failed.", after=stage)

    if lead is not None:
        if lead.lead_status in {sm.NEW, sm.QUALIFYING, sm.SCORED}:
            try:
                transition_lead(db, lead, sm.HANDED_OVER, reason="Qualification failed after bounded retries; a human must review the lead.", run_id=run.id)
            except sm.InvalidTransitionError:
                pass
        lead.qualification_status = "qualification_failed"
        lead.routing_action = ACTION_HUMAN
        lead.engine_mode = exc.engine_mode
        review = create_review(db, lead, "qualification_failed")
        add_activity(
            db,
            lead.id,
            "qualification_failed",
            f"Qualification failed ({error_type}) after {exc.attempts} attempt(s). Lead handed to human review; no automated outreach was sent.",
            {"error_type": error_type, "attempts": exc.attempts, "review_id": review.id, "run_id": run.id},
        )
        add_error(db, lead_id=lead.id, run_id=run.id, stage=stage, error_type=error_type, error_message=message_text)
        add_audit(
            db,
            event_type="qualification_failed",
            lead_id=lead.id,
            run_id=run.id,
            input_snapshot={"original_message": lead.original_message},
            model_output={"raw_output": (exc.raw_output or "")[:2000]} if exc.raw_output else None,
            decision="human_review",
            action_taken="handed_over_after_failure",
            model_name=exc.model_name,
            prompt_version=exc.prompt_version,
            latency_ms=exc.latency_ms,
            error_details=message_text,
        )
    run.status = "failed"
    run.error = f"{error_type}: {message_text}"[:1200]
    run.completed_at = utcnow()
    run.duration_ms = _elapsed_since(run.started_at)
    run.output = {"outcome": "human_review", "human_review": True, "review_reason": "qualification_failed", "error_type": error_type, "sent": False}
    if event is not None:
        event.processing_status = "failed"
        event.error_message = message_text[:1000]
    db.commit()
    return _response(
        lead,
        run,
        "human_review",
        "Qualification failed after bounded retries. The lead was saved and handed to a human reviewer.",
    )


def _handle_delivery_failed(
    db: Session,
    *,
    run: WorkflowRun,
    event: WebhookEvent | None,
    lead: Lead | None,
    tracker: StageTracker,
    exc: DeliveryError,
) -> dict[str, Any]:
    tracker.fail("act", exc.error_type, str(exc))
    tracker.skip_remaining("Skipped because message delivery failed.", after="act")
    existing_error = None
    if lead is not None:
        existing_error = (
            db.query(ErrorQueue)
            .filter(ErrorQueue.lead_id == lead.id, ErrorQueue.stage == "act", ErrorQueue.status == "open")
            .order_by(ErrorQueue.id.desc())
            .first()
        )
        if existing_error is not None:
            existing_error.run_id = run.id
        else:
            add_error(db, lead_id=lead.id, run_id=run.id, stage="act", error_type=exc.error_type, error_message=str(exc))
        add_audit(
            db,
            event_type="delivery_failed",
            lead_id=lead.id,
            run_id=run.id,
            input_snapshot={"routing_action": lead.routing_action},
            decision="delivery_failed",
            action_taken="lead_preserved_for_retry",
            error_details=str(exc),
        )
    run.status = "failed"
    run.error = f"{exc.error_type}: {exc}"[:1200]
    run.completed_at = utcnow()
    run.duration_ms = _elapsed_since(run.started_at)
    run.output = {"outcome": "delivery_failed", "routing_action": lead.routing_action if lead else None, "sent": False, "lead_preserved": True}
    if event is not None:
        event.processing_status = "failed"
        event.error_message = str(exc)[:1000]
    db.commit()
    return _response(
        lead,
        run,
        "delivery_failed",
        "Message delivery failed. The lead was not recreated. The failed message is in the error queue for bounded manual retry.",
    )


def _handle_unexpected(db: Session, *, run_id: int, event_id: int, lead_id: str | None, exc: Exception) -> dict[str, Any]:
    db.rollback()
    run = db.get(WorkflowRun, run_id)
    event = db.get(WebhookEvent, event_id)
    lead = db.get(Lead, lead_id) if lead_id else (db.get(Lead, run.lead_id) if run and run.lead_id else None)
    if run is None:
        raise exc
    tracker = StageTracker(db, run)
    stage = run.current_stage if run.current_stage in STAGE_NAMES else "capture"
    error_type = type(exc).__name__
    message_text = str(exc) or error_type
    if tracker._stage(stage).get("status") == "running":
        tracker.fail(stage, error_type, message_text)
    tracker.skip_remaining("Skipped because an earlier stage raised an unexpected error.", after=stage)
    if lead is not None:
        if lead.lead_status in {sm.NEW, sm.QUALIFYING, sm.SCORED, sm.FOLLOW_UP_SENT}:
            try:
                transition_lead(db, lead, sm.HANDED_OVER, reason=f"Unexpected workflow error ({error_type}); a human must review the lead.", run_id=run.id)
            except sm.InvalidTransitionError:
                pass
        lead.qualification_status = "workflow_error"
        lead.routing_action = ACTION_HUMAN
        review = create_review(db, lead, "workflow_error")
        add_activity(db, lead.id, "workflow_error", f"Unexpected workflow error ({error_type}). Lead handed to human review.", {"error_type": error_type, "review_id": review.id, "run_id": run.id})
        add_audit(db, event_type="workflow_error", lead_id=lead.id, run_id=run.id, decision="human_review", action_taken="handed_over_after_error", error_details=f"{error_type}: {message_text}")
        add_error(db, lead_id=lead.id, run_id=run.id, stage=stage, error_type=error_type, error_message=message_text)
    run.status = "failed"
    run.error = f"{error_type}: {message_text}"[:1200]
    run.completed_at = utcnow()
    run.duration_ms = _elapsed_since(run.started_at)
    run.output = {"outcome": "human_review" if lead is not None else "failed", "human_review": lead is not None, "error_type": error_type, "sent": False}
    if event is not None:
        event.processing_status = "failed"
        event.error_message = message_text[:1000]
    db.commit()
    return _response(lead, run, "human_review" if lead is not None else "failed", f"The workflow failed with {error_type}. The failure was recorded in the error queue.")


def retry_error(db: Session, error_id: int) -> dict[str, Any]:
    """Bounded manual retry for qualification or delivery failures. Never creates a new lead."""
    error = db.get(ErrorQueue, error_id)
    if error is None:
        raise RetryNotSupportedError("Error record not found")
    if error.status == "resolved":
        return {"retried": False, "message": "This error is already resolved.", "error_id": error.id}
    if error.retry_count >= settings.max_error_retries:
        error.status = "abandoned"
        db.commit()
        raise RetryLimitError(f"Retry limit reached ({settings.max_error_retries}); manual intervention is required")
    if error.run_id is None or error.lead_id is None:
        raise RetryNotSupportedError("This error has no saved lead/run context and cannot be retried automatically")
    run = db.get(WorkflowRun, error.run_id)
    lead = db.get(Lead, error.lead_id)
    if run is None or lead is None:
        raise RetryNotSupportedError("The workflow run or lead for this error no longer exists")

    error.retry_count += 1
    error.status = "retrying"
    run.status = "running"
    run.error = None
    run.completed_at = None
    run.current_stage = None
    run.duration_ms = None
    event = _event_for_run(db, run, lead)
    if event is not None:
        event.processing_status = "processing"
        event.retry_count = (event.retry_count or 0) + 1
        event.error_message = None
    db.commit()
    tracker = StageTracker(db, run)

    try:
        if error.stage in {"qualify", "validate"}:
            tracker.reset_from("qualify")
            message = lead.normalised_message or lead.original_message
            result = _qualify_and_finish(
                db,
                event=event,
                run=run,
                lead=lead,
                message=message,
                prompt_version=run.prompt_version or settings.prompt_version,
                tracker=tracker,
                force_deterministic=not settings.live_llm_available,
            )
            # A successful retry supersedes the automatic failure review while keeping its original record.
            reviews = (
                db.query(HumanReview)
                .filter(HumanReview.lead_id == lead.id, HumanReview.review_status == "open", HumanReview.reason.in_(["qualification_failed", "validation_failed", "workflow_error"]))
                .all()
            )
            for review in reviews:
                review.review_status = "resolved"
                review.reviewer = review.reviewer or "system_retry"
                review.reviewer_notes = review.reviewer_notes or "Closed automatically after a successful manual workflow retry."
                review.resolved_at = utcnow()
            error.status = "resolved"
            error.resolved_at = utcnow()
            db.commit()
            log_event("workflow_retry_completed", "Failed qualification retried successfully", run_id=run.id, lead_id=lead.id, status="completed")
            return {"retried": True, "outcome": result.get("outcome"), "error_id": error.id, "run_id": run.id, "lead_id": lead.id}

        if error.stage in {"act", "delivery"}:
            tracker.reset_from("act")
            guardrails = detect_guardrails(lead.normalised_message or lead.original_message)
            routing = decide_route(guardrails=guardrails, classification=lead.classification, confidence=lead.score_confidence, is_opted_out=lead.is_opted_out)
            lead.routing_action = routing.action
            tracker.start("act", action=routing.action, retry=True)
            result = execute_action(db, lead, routing, questions=lead.clarification_questions or [], run_id=run.id)
            add_audit(db, event_type="action_retry", lead_id=lead.id, run_id=run.id, input_snapshot={"action": routing.action}, model_output=result, decision=routing.action, action_taken=result.get("delivery_status") or routing.action)
            tracker.complete("act", **{**result, "retried": True})
            tracker.start("audit", event_type="workflow_retry_completed")
            output = _run_output(lead, routing.action, result=result, extra={"retried": True})
            add_audit(db, event_type="workflow_retry_completed", lead_id=lead.id, run_id=run.id, model_output=output, decision=lead.classification, action_taken=routing.action)
            tracker.complete("audit", outcome=routing.action)
            _finalize_run(db, run, event, lead, output)
            error.status = "resolved"
            error.resolved_at = utcnow()
            db.commit()
            log_event("workflow_retry_completed", "Failed action retried successfully", run_id=run.id, lead_id=lead.id, status="completed")
            return {"retried": True, "outcome": routing.action, "error_id": error.id, "run_id": run.id, "lead_id": lead.id}

        raise RetryNotSupportedError(f"Automatic retry is not supported for stage '{error.stage}'")

    except (QualificationFailed, DeliveryError, ActionError, RetryNotSupportedError) as exc:
        error_type = getattr(exc, "error_type", type(exc).__name__)
        stage = "act" if isinstance(exc, (DeliveryError, ActionError)) else (run.current_stage or "qualify")
        if run.current_stage in STAGE_NAMES and tracker._stage(run.current_stage).get("status") == "running":
            tracker.fail(run.current_stage, error_type, str(exc))
        tracker.skip_remaining("Retry failed; the error remains in the queue.", after=stage if stage in STAGE_NAMES else None)
        error.status = "open"
        error.error_message = f"Retry failed: {exc}"[:1200]
        run.status = "failed"
        run.error = f"{error_type}: {exc}"[:1200]
        run.completed_at = utcnow()
        run.duration_ms = _elapsed_since(run.started_at)
        if event is not None:
            event.processing_status = "failed"
            event.error_message = str(exc)[:1000]
        db.commit()
        raise RetryFailedError(str(exc), error_id=error.id, run_id=run.id) from exc
    except SQLAlchemyError:
        db.rollback()
        raise
