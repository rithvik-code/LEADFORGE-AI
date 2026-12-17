"""Adaptive AI interviewer: asks one useful clarification question at a time (max two per cycle)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.agents.qualification_agent import ExtractionResult, QualificationFailed, qualification_agent
from app.core import state_machine as sm
from app.core.config import settings
from app.core.guardrails import detect_guardrails
from app.core.time_utils import utcnow
from app.models.entities import Conversation, Lead, LeadIntelligenceEvent
from app.services import intelligence, policy, whatif
from app.services.actions import ActionError
from app.services.audit import add_activity, add_audit
from app.services.routing import ACTION_HOT, decide_route
from app.services.scoring import score_lead
from app.services.serializers import conversation_out, lead_summary

MAX_QUESTIONS_PER_CYCLE = 2

ENGLISH_QUESTIONS = {
    "need": "What process are you hoping to automate or improve?",
    "budget": "Do you have an approximate budget allocated for this project?",
    "timeline": "By when would you like the solution implemented?",
    "decision_maker": "Will you be making the final decision for this project?",
    "contact": "What is the best email address or phone number to reach you on?",
}
HINGLISH_QUESTIONS = whatif.HINGLISH_QUESTIONS


class InterviewerError(ValueError):
    pass


def _prefix(source: str) -> str:
    return "[SIMULATED EMAIL] " if source == "website" else "[SIMULATED INSTAGRAM DM] "


def _cycle_events(db: Session, lead_id: str) -> list[LeadIntelligenceEvent]:
    events = (
        db.query(LeadIntelligenceEvent)
        .filter(LeadIntelligenceEvent.lead_id == lead_id)
        .order_by(LeadIntelligenceEvent.id.asc())
        .all()
    )
    cycle: list[LeadIntelligenceEvent] = []
    for event in events:
        if event.event_type == "adaptive_cycle_closed":
            cycle = []
        else:
            cycle.append(event)
    return cycle


def asked_fields(db: Session, lead_id: str) -> list[str]:
    fields: list[str] = []
    for event in _cycle_events(db, lead_id):
        if event.event_type == "adaptive_question_asked":
            field = (event.data or {}).get("field")
            if field:
                fields.append(field)
    return fields


def next_question(db: Session, lead: Lead) -> dict[str, Any]:
    """Pick one question from missing information. Never repeat a question in the same cycle."""
    if lead.is_opted_out or lead.lead_status == sm.OPTED_OUT:
        return {"lead_id": lead.id, "should_ask": False, "reason": "opted_out", "question": None, "field": None, "questions_asked": len(asked_fields(db, lead.id)), "max_questions": MAX_QUESTIONS_PER_CYCLE}
    if lead.duplicate_of or lead.lead_status == sm.DUPLICATE:
        return {"lead_id": lead.id, "should_ask": False, "reason": "duplicate", "question": None, "field": None, "questions_asked": len(asked_fields(db, lead.id)), "max_questions": MAX_QUESTIONS_PER_CYCLE}
    asked = asked_fields(db, lead.id)
    analysis = whatif.next_best_question(db, lead)
    ranked = analysis.get("ranked_gaps") or []
    ranked = [c for c in ranked if c["field"] not in asked]
    language = whatif.question_language(lead)
    if len(asked) >= MAX_QUESTIONS_PER_CYCLE:
        return {"lead_id": lead.id, "should_ask": False, "reason": "max_questions_reached", "question": None, "field": None, "questions_asked": len(asked), "max_questions": MAX_QUESTIONS_PER_CYCLE, "sufficient_information": analysis.get("sufficient_information", False), "language": language}
    if not ranked:
        return {"lead_id": lead.id, "should_ask": False, "reason": "sufficient_information", "question": None, "field": None, "questions_asked": len(asked), "max_questions": MAX_QUESTIONS_PER_CYCLE, "sufficient_information": True, "language": language}
    best = ranked[0]
    templates = HINGLISH_QUESTIONS if language == "hinglish" else ENGLISH_QUESTIONS
    return {
        "lead_id": lead.id,
        "should_ask": True,
        "reason": "missing_information",
        "question": templates[best["field"]],
        "field": best["field"],
        "language": language,
        "questions_asked": len(asked),
        "questions_remaining": MAX_QUESTIONS_PER_CYCLE - len(asked),
        "max_questions": MAX_QUESTIONS_PER_CYCLE,
        "potential_score_gain": best["potential_score_gain"],
        "potential_confidence_gain": best["potential_confidence_gain"],
        "rationale": best["label"],
        "already_asked_fields": asked,
        "sufficient_information": False,
    }


def _lead_seed(lead: Lead) -> dict[str, Any]:
    return {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "location": lead.location,
        "username": lead.username,
        "language": lead.language,
    }


def _apply_new_facts(lead: Lead, extraction: dict[str, Any]) -> dict[str, Any]:
    """Store only new non-null facts. Existing confirmed facts are never erased."""
    changed: dict[str, Any] = {}
    mapping = {
        "name": "name",
        "email": "email",
        "phone": "phone",
        "company": "company",
        "location": "location",
        "need": "extracted_need",
        "timeline": "timeline",
        "decision_maker": "decision_maker",
        "purchase_intent": "purchase_intent",
        "language": "language",
    }
    for src, dest in mapping.items():
        value = extraction.get(src)
        if value is not None and getattr(lead, dest) != value:
            setattr(lead, dest, value)
            changed[dest] = value
    if extraction.get("budget_min") is not None and extraction.get("budget_max") is not None:
        if lead.budget_min != extraction["budget_min"] or lead.budget_max != extraction["budget_max"]:
            lead.budget_min = extraction["budget_min"]
            lead.budget_max = extraction["budget_max"]
            lead.budget_currency = extraction.get("currency") or lead.budget_currency or "INR"
            changed["budget"] = {"min": lead.budget_min, "max": lead.budget_max, "currency": lead.budget_currency}
    return changed


def continue_conversation(
    db: Session,
    lead: Lead,
    message: str,
    *,
    simulate_send: bool = True,
    takeover: bool = False,
    actor: str | None = None,
) -> dict[str, Any]:
    text = (message or "").strip()
    if not text:
        raise InterviewerError("Message must not be blank")
    if lead.is_opted_out or lead.lead_status == sm.OPTED_OUT:
        raise InterviewerError("Opted-out leads cannot continue an automated conversation")
    if lead.duplicate_of or lead.lead_status == sm.DUPLICATE:
        raise InterviewerError("Merged duplicate records cannot run their own conversation. Use the canonical lead")

    intelligence.ensure_events(db, lead)
    if takeover:
        add_activity(db, lead.id, "human_takeover", f"{actor or 'A human reviewer'} took over the conversation. Automated questions are paused.", {"actor": actor})
        add_audit(db, event_type="human_takeover", lead_id=lead.id, decision="human_takeover", action_taken="adaptive_questions_paused", model_output={"actor": actor})
        intelligence.record_event(db, lead.id, "human_takeover", f"{actor or 'A human reviewer'} took over communication.", category="human", actor=actor or "human")
        lead.clarification_status = "human_taken_over"
        lead.assigned_owner = lead.assigned_owner or actor or "Human reviewer"
        db.commit()
        return {
            "lead": lead_summary(lead),
            "human_takeover": True,
            "message": "Human takeover recorded. Automated questions are paused.",
            "new_messages": [],
            "next_question": None,
            "rescore": None,
            "recommended_action": lead.routing_action,
        }

    # 1. Store the inbound customer message.
    inbound_count = db.query(Conversation).filter(Conversation.lead_id == lead.id, Conversation.direction == "inbound").count()
    inbound_key = f"lead:{lead.id}:inbound:conversation:{inbound_count + 1}"
    inbound = Conversation(
        lead_id=lead.id,
        direction="inbound",
        message=text,
        message_type="clarification_reply",
        delivery_status="received",
        approved=True,
        simulated=False,
        idempotency_key=inbound_key,
    )
    db.add(inbound)
    db.flush()
    intelligence.record_event(db, lead.id, "customer_reply", f"Customer replied: {text[:240]}", category="message", data={"conversation_id": inbound.id, "message": text, "answer_to": (asked_fields(db, lead.id) or [None])[-1]}, actor="customer")

    # 2. Re-extract fields using the existing qualification agent (live or labelled fallback).
    prior_fields = whatif.lead_extraction(lead)
    combined_message = (lead.normalised_message or lead.original_message) + "\nCustomer reply: " + text
    try:
        outcome = qualification_agent.qualify(text, seed_fields=_lead_seed(lead), force_deterministic=False)
    except QualificationFailed:
        outcome = qualification_agent.qualify(text, seed_fields=_lead_seed(lead), force_deterministic=True)
    extraction = ExtractionResult.model_validate(outcome.extraction.model_dump())
    # 3. Validate extraction and merge new facts (never erase existing facts).
    changed = _apply_new_facts(lead, extraction.model_dump())
    lead.extraction_evidence = [*list(lead.extraction_evidence or []), *extraction.evidence][-20:]
    lead.engine_mode = outcome.engine_mode
    intelligence.record_event(
        db,
        lead.id,
        "re_extraction",
        f"Customer reply re-extracted with {outcome.model_name} ({outcome.engine_mode}).",
        category="extraction",
        data={"engine_mode": outcome.engine_mode, "model_name": outcome.model_name, "extracted": extraction.model_dump(), "changed": changed, "answer": text},
    )

    # 4/5. Recalculate the actual score using the existing deterministic scoring engine.
    merged = whatif.apply_overrides(whatif.lead_extraction(lead), {})
    guardrails = detect_guardrails(combined_message)
    before = {"score": lead.score, "classification": lead.classification, "confidence": lead.score_confidence}
    scoring = score_lead(merged, combined_message, guardrails, schema_valid=True)
    lead.score = scoring.score
    lead.classification = scoring.classification
    lead.score_confidence = scoring.confidence
    lead.score_reason = scoring.reason
    lead.missing_fields = scoring.missing_fields
    lead.evidence_signals = scoring.evidence
    lead.guardrail_flags = [f"sensitive:{c}" for c in guardrails.get("sensitive_categories", [])] + [f"prompt_injection:{f}" for f in guardrails.get("prompt_injection_flags", [])]
    lead.qualification_status = "qualified"
    add_activity(
        db,
        lead.id,
        "requalified_from_conversation",
        f"Conversation answer requalified: {scoring.score}/100 ({scoring.classification}), confidence {scoring.confidence:.2f}.",
        {"previous": before, "score": scoring.score, "classification": scoring.classification, "confidence": scoring.confidence, "changed_fields": sorted(changed.keys())},
    )
    add_audit(
        db,
        event_type="adaptive_requalification",
        lead_id=lead.id,
        input_snapshot={"message": text, "previous": before},
        model_output={"extraction": extraction.model_dump(), "score": scoring.score, "classification": scoring.classification, "signals": scoring.signals, "confidence_factors": scoring.raw_confidence_factors},
        decision=scoring.classification,
        action_taken="conversation_answer_requalified",
        model_name=outcome.model_name if outcome.engine_mode == "live" else "deterministic-rubric-v1",
    )
    intelligence.record_event(
        db,
        lead.id,
        "score_applied",
        f"Score changed from {before['score']} ({before['classification']}) to {scoring.score} ({scoring.classification}) after customer reply.",
        category="score",
        data={"previous": before, "score": scoring.score, "classification": scoring.classification, "confidence": scoring.confidence, "signals": scoring.signals, "changed_fields": sorted(changed.keys())},
    )

    # Keep state machine valid for later routing/actions.
    if lead.lead_status not in {sm.SCORED, sm.QUALIFYING, sm.FOLLOW_UP_SENT, sm.HANDED_OVER}:
        if sm.can_transition(lead.lead_status, sm.QUALIFYING):
            lead.lead_status = sm.QUALIFYING
        if sm.can_transition(lead.lead_status, sm.SCORED):
            lead.lead_status = sm.SCORED
    db.flush()

    # 6. Decide whether another question is needed.
    decision = next_question(db, lead)
    new_messages: list[dict[str, Any]] = []
    recommended_action = lead.routing_action
    sent_question = False

    if decision.get("should_ask"):
        question = decision["question"]
        outbound_text = _prefix(lead.source) + question
        outbound_count = db.query(Conversation).filter(Conversation.lead_id == lead.id, Conversation.direction == "outbound").count()
        # Policy engine governs every automated message.
        policy_decision = policy.evaluate_action(
            lead,
            "send_followup_message",
            message_type="clarification_question",
            proposed_message=outbound_text,
            approved_template=True,
            outbound_count=outbound_count,
            max_automated_messages=settings.max_automated_messages,
        )
        if policy_decision["decision"] == "ALLOW":
            auto_send = bool(simulate_send and settings.auto_send_followups)
            question_row = Conversation(
                lead_id=lead.id,
                direction="outbound",
                message=outbound_text,
                message_type="clarification_question",
                delivery_status="simulated" if auto_send else "pending_approval",
                approved=auto_send,
                simulated=True,
                idempotency_key=f"lead:{lead.id}:adaptive:{outbound_count + 1}",
            )
            db.add(question_row)
            db.flush()
            policy.record_policy_audit(db, lead, policy_decision, detail={"message_type": "clarification_question", "conversation_id": question_row.id, "adaptive": True})
            lead.clarification_questions = [question]
            lead.clarification_status = "pending"
            intelligence.record_event(
                db,
                lead.id,
                "adaptive_question_asked",
                f"Adaptive interviewer asked about {decision['field']}: {question}",
                category="conversation",
                data={"field": decision["field"], "question": question, "language": decision["language"], "conversation_id": question_row.id, "delivery_status": question_row.delivery_status, "simulated": True},
                actor="adaptive_interviewer",
            )
            add_activity(
                db,
                lead.id,
                "adaptive_question_" + ("simulated" if auto_send else "pending_approval"),
                f"Adaptive question about {decision['field']} recorded as {question_row.delivery_status}. No real message was sent."
                if auto_send
                else "Adaptive question generated and waiting for human approval. Nothing was sent.",
                {"conversation_id": question_row.id, "field": decision["field"], "simulated": True, "delivery_status": question_row.delivery_status},
            )
            new_messages.append(conversation_out(question_row))
            sent_question = True
            recommended_action = "ask_clarification"
        else:
            lead.clarification_status = "question_blocked_by_policy"
            recommended_action = "human_review"
    else:
        reason = decision.get("reason")
        if reason == "max_questions_reached":
            intelligence.record_event(db, lead.id, "adaptive_cycle_closed", "Maximum of two clarification questions reached in this cycle. Stopped asking.", category="conversation", data={"reason": reason})
            lead.clarification_status = "max_questions_reached"
        elif reason == "sufficient_information":
            lead.clarification_status = "sufficient"
        lead.clarification_questions = []

    # 7. Route to the appropriate next action when questioning is finished.
    if not sent_question:
        routing = decide_route(
            guardrails=guardrails,
            classification=lead.classification,
            confidence=lead.score_confidence,
            is_opted_out=lead.is_opted_out,
        )
        lead.routing_action = routing.action
        recommended_action = routing.action
        intelligence.record_event(db, lead.id, "routing_decided", f"Routing decision after conversation: {routing.action}. {routing.explanation}", category="route", data={"action": routing.action, "explanation": routing.explanation, "target_status": routing.target_status})
        if routing.requires_human_review:
            if lead.lead_status != sm.HANDED_OVER and sm.can_transition(lead.lead_status, sm.HANDED_OVER):
                lead.lead_status = sm.HANDED_OVER
        elif routing.action == ACTION_HOT and lead.lead_status in {sm.SCORED, sm.QUALIFYING}:
            # Use the real action path (policy-checked, simulated delivery, message limits).
            from app.services.actions import execute_action

            try:
                result = execute_action(db, lead, routing, questions=[], run_id=None)
                recommended_action = routing.action if result.get("sent") or result.get("pending_approval") else result.get("reason", routing.action)
                if result.get("conversation_id"):
                    convo = db.get(Conversation, result["conversation_id"])
                    if convo is not None:
                        new_messages.append(conversation_out(convo))
            except ActionError as exc:
                add_activity(db, lead.id, "action_blocked", f"Routing action was blocked: {exc}", {"action": routing.action})
                recommended_action = "action_blocked"

    db.commit()
    db.refresh(lead)
    return {
        "lead": lead_summary(lead),
        "hypothetical": False,
        "engine_mode": outcome.engine_mode,
        "model_name": outcome.model_name,
        "fallback": outcome.engine_mode != "live",
        "fallback_reason": outcome.fallback_reason,
        "extraction": extraction.model_dump(),
        "changed_fields": changed,
        "rescore": {
            "previous": before,
            "score": scoring.score,
            "classification": scoring.classification,
            "confidence": scoring.confidence,
            "signals": scoring.signals,
            "reason": scoring.reason,
            "missing_fields": scoring.missing_fields,
        },
        "next_question": decision if decision.get("should_ask") else None,
        "question_decision": decision,
        "new_messages": new_messages,
        "recommended_action": recommended_action,
        "human_takeover": False,
    }


def reset_cycle(db: Session, lead: Lead) -> dict[str, Any]:
    intelligence.ensure_events(db, lead)
    intelligence.record_event(db, lead.id, "adaptive_cycle_closed", "Clarification cycle reset by a reviewer.", category="conversation", actor="reviewer")
    lead.clarification_status = "pending" if lead.clarification_questions else lead.clarification_status
    db.commit()
    return next_question(db, lead)
