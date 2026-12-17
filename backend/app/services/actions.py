"""Routing actions, constrained follow-up templates and pluggable simulated delivery."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core import state_machine as sm
from app.core.config import settings
from app.core.logging_config import log_event
from app.core.time_utils import iso, utcnow
from app.models.entities import Conversation, Lead
from app.services import policy
from app.services.audit import add_activity, add_error, create_review, transition_lead
from app.services.routing import (
    ACTION_COLD,
    ACTION_DUPLICATE,
    ACTION_HOT,
    ACTION_HUMAN,
    ACTION_OPT_OUT,
    ACTION_SENSITIVE,
    ACTION_WARM,
    RouteDecision,
)


class ActionError(Exception):
    error_type = "action_error"


class OptOutBlockedError(ActionError):
    error_type = "opt_out_blocked"


class MessageLimitReachedError(ActionError):
    error_type = "message_limit_reached"


class ConversationNotApprovedError(ActionError):
    error_type = "conversation_not_approved"


class DeliveryError(ActionError):
    error_type = "message_delivery_failed"


@dataclass
class DeliveryResult:
    success: bool
    provider: str
    provider_message_id: str | None = None
    detail: str | None = None


class DeliveryAdapter:
    """Adapter interface. A real email/WhatsApp sandbox adapter can implement send()."""

    name = "base"

    def send(self, db: Session, lead: Lead, conversation: Conversation) -> DeliveryResult:  # pragma: no cover - interface
        raise NotImplementedError


class SimulatedDeliveryAdapter(DeliveryAdapter):
    """Default adapter. It never contacts a real customer; it records a labelled simulation."""

    name = "simulated"

    def send(self, db: Session, lead: Lead, conversation: Conversation) -> DeliveryResult:
        provider_id = f"sim_{conversation.id}_{int(utcnow().timestamp())}"
        log_event(
            "simulated_delivery",
            "Simulated outbound message delivered to local outbox only",
            lead_id=lead.id,
            status="simulated",
        )
        return DeliveryResult(
            success=True,
            provider="simulated",
            provider_message_id=provider_id,
            detail="Recorded locally. No real email or Instagram message was sent.",
        )


def get_delivery_adapter() -> DeliveryAdapter:
    return SimulatedDeliveryAdapter()


def _channel_prefix(source: str) -> str:
    return "[SIMULATED EMAIL] " if source == "website" else "[SIMULATED INSTAGRAM DM] "


def _first_name(name: str | None) -> str | None:
    if not name:
        return None
    first = name.strip().split()[0]
    return first[:1].upper() + first[1:] if first else None


def _currency_label(currency: str | None) -> str:
    return (currency or "INR").upper()


def build_followup_message(lead: Lead, action: str, questions: list[str]) -> str:
    """Approved deterministic templates. Never invent price, availability or commitments."""
    prefix = _channel_prefix(lead.source)
    greeting = f"Hi {_first_name(lead.name)}," if _first_name(lead.name) else "Hello,"
    need = lead.extracted_need

    if action == ACTION_HOT:
        about = f"your requirement for {need}" if need else "your technology project"
        details: list[str] = []
        if lead.budget_min is not None and lead.budget_max is not None:
            if lead.budget_min == lead.budget_max:
                details.append(f"We have noted your stated budget of {lead.budget_min:g} {_currency_label(lead.budget_currency)}.")
            else:
                details.append(
                    f"We have noted your stated budget range of {lead.budget_min:g}–{lead.budget_max:g} {_currency_label(lead.budget_currency)}."
                )
        if lead.timeline:
            details.append(f"We have also noted your timeline: {lead.timeline}.")
        line = " ".join(details)
        body = (
            f"{prefix}{greeting} thank you for reaching out to LEADFORGE about {about}. {line} "
            "A short consultation is the best next step to understand the scope together. "
        )
        if settings.booking_url:
            body += f"You can choose a time that works for you here: {settings.booking_url} "
            body += "If the link does not open, reply with a time that suits you."
        else:
            body += "Reply with a time that suits you, and our team will confirm it with you."
        return " ".join(body.split())

    if action == ACTION_WARM:
        about = f"your interest in {need}" if need else "your enquiry"
        body = f"{prefix}{greeting} thank you for sharing {about}. "
        if questions:
            body += "To help with the right next step, could you please share: "
            numbered = " ".join(f"{i + 1}) {q}" for i, q in enumerate(questions[:2]))
            body += numbered
        else:
            body += "What would be the best next step for you at this stage?"
        return " ".join(body.split())

    return ""


def _outbound_count(db: Session, lead_id: str) -> int:
    return int(
        db.query(func.count(Conversation.id))
        .filter(Conversation.lead_id == lead_id, Conversation.direction == "outbound")
        .scalar()
        or 0
    )


def _deliver(db: Session, adapter: DeliveryAdapter, lead: Lead, conversation: Conversation, *, run_id: int | None = None) -> None:
    try:
        result = adapter.send(db, lead, conversation)
    except Exception as exc:  # adapter/network failure
        conversation.delivery_status = "failed"
        add_activity(
            db,
            lead.id,
            "delivery_failed",
            "Simulated message delivery failed. The lead was kept and the failure was queued for retry.",
            {"conversation_id": conversation.id, "error_type": type(exc).__name__},
        )
        db.add(
            ErrorQueueRecord(
                lead_id=lead.id,
                run_id=run_id,
                stage="act",
                error_type="message_delivery_failed",
                error_message=str(exc)[:1000] or type(exc).__name__,
                status="open",
            )
        )
        db.commit()
        raise DeliveryError(f"Message delivery failed for conversation {conversation.id}: {type(exc).__name__}") from exc
    if not result.success:
        conversation.delivery_status = "failed"
        db.commit()
        raise DeliveryError(result.detail or "Delivery adapter reported failure")
    conversation.delivery_status = "simulated" if result.provider == "simulated" else "sent"
    conversation.simulated = result.provider == "simulated"
    db.flush()


# Local import alias keeps the failure helper easy to monkeypatch in tests.
from app.models.entities import ErrorQueue as ErrorQueueRecord  # noqa: E402


def _complete_followup_state(db: Session, lead: Lead, conversation: Conversation, *, run_id: int | None) -> None:
    if lead.lead_status == sm.SCORED:
        transition_lead(
            db,
            lead,
            sm.FOLLOW_UP_SENT,
            reason=f"Approved {conversation.message_type.replace('_', ' ')} recorded as simulated delivery.",
            run_id=run_id,
        )
    add_activity(
        db,
        lead.id,
        "follow_up_simulated",
        "Follow-up recorded in the simulated outbox. No real message was sent.",
        {"conversation_id": conversation.id, "message_type": conversation.message_type, "simulated": True},
    )


def _send_or_queue(
    db: Session,
    lead: Lead,
    *,
    message: str,
    message_type: str,
    run_id: int | None = None,
) -> dict[str, Any]:
    if lead.is_opted_out or lead.lead_status == sm.OPTED_OUT:
        raise OptOutBlockedError("Automated messaging is blocked for an opted-out lead")
    if lead.duplicate_of or lead.lead_status == sm.DUPLICATE:
        add_activity(
            db,
            lead.id,
            "duplicate_followup_blocked",
            "Follow-up blocked: this record is merged or linked to a canonical lead. No new message was created.",
            {"canonical_lead_id": lead.duplicate_of, "run_id": run_id},
        )
        db.commit()
        return {"sent": False, "reason": "duplicate_record_blocked", "conversation_id": None, "simulated": True}

    # Retry the latest failed automated message first. A retry never creates a new message.
    failed = (
        db.query(Conversation)
        .filter(
            Conversation.lead_id == lead.id,
            Conversation.direction == "outbound",
            Conversation.delivery_status == "failed",
        )
        .order_by(Conversation.id.desc())
        .first()
    )
    if failed is not None:
        failed.approved = True
        conversation = failed
        adapter = get_delivery_adapter()
        _deliver(db, adapter, lead, conversation, run_id=run_id)
        _complete_followup_state(db, lead, conversation, run_id=run_id)
        db.commit()
        return {"sent": True, "delivery_status": conversation.delivery_status, "conversation_id": conversation.id, "simulated": conversation.simulated, "retried": True}

    count = _outbound_count(db, lead.id)
    policy_action = "send_consultation_invitation" if message_type == "consultation_invitation" else "send_followup_message"
    previous_outbound = db.query(Conversation).filter(Conversation.lead_id == lead.id, Conversation.direction == "outbound").all()
    delivered_messages = [c.message for c in previous_outbound if c.delivery_status in {"simulated", "sent", "delivered"}]
    policy_decision = policy.evaluate_action(
        lead,
        policy_action,
        message_type=message_type,
        proposed_message=message,
        approved_template=True,
        outbound_count=count,
        delivered_messages=delivered_messages,
    )
    if count >= settings.max_automated_messages:
        # A requalification can reach the Act stage after an earlier follow-up was already sent.
        # Keep the truthful FOLLOW_UP_SENT status instead of leaving the lead in SCORED.
        previously_delivered = (
            db.query(Conversation)
            .filter(
                Conversation.lead_id == lead.id,
                Conversation.direction == "outbound",
                Conversation.delivery_status.in_(["simulated", "sent", "delivered"]),
            )
            .first()
        )
        if lead.lead_status == sm.SCORED and previously_delivered is not None:
            transition_lead(
                db,
                lead,
                sm.FOLLOW_UP_SENT,
                reason="Automated message limit reached; the earlier delivered follow-up remains the active step.",
                run_id=run_id,
            )
        policy.record_policy_audit(db, lead, policy_decision, detail={"message_type": message_type, "run_id": run_id}, actor="workflow")
        add_activity(
            db,
            lead.id,
            "message_limit_reached",
            f"Automated message limit reached ({settings.max_automated_messages}). No further message was created.",
            {"limit": settings.max_automated_messages, "run_id": run_id, "policy_decision": policy_decision["decision"], "policy_version": policy_decision["policy_version"]},
        )
        db.commit()
        return {"sent": False, "reason": "max_automated_messages_reached", "conversation_id": None, "simulated": True}

    policy.record_policy_audit(db, lead, policy_decision, detail={"message_type": message_type, "run_id": run_id}, actor="workflow")
    if policy_decision["decision"] == "BLOCK":
        add_activity(
            db,
            lead.id,
            "action_blocked_by_policy",
            f"Policy blocked {policy_action}: {policy_decision['reason']}",
            {"action": policy_action, "risk_level": policy_decision["risk_level"], "policy_version": policy_decision["policy_version"], "run_id": run_id},
        )
        db.commit()
        return {"sent": False, "reason": "blocked_by_policy", "policy_decision": policy_decision["decision"], "conversation_id": None, "simulated": True}
    if policy_decision["decision"] == "HUMAN_REVIEW":
        review = create_review(db, lead, "action_policy_review")
        add_activity(
            db,
            lead.id,
            "action_escalated_by_policy",
            f"Policy sent {policy_action} to human review: {policy_decision['reason']}",
            {"action": policy_action, "review_id": review.id, "risk_level": policy_decision["risk_level"], "run_id": run_id},
        )
        db.commit()
        return {"sent": False, "reason": "human_review_required", "human_review": True, "review_id": review.id, "policy_decision": "HUMAN_REVIEW", "conversation_id": None, "simulated": True}

    conversation = Conversation(
        lead_id=lead.id,
        direction="outbound",
        message=message,
        message_type=message_type,
        delivery_status="pending_approval" if not settings.auto_send_followups else "sending",
        approved=settings.auto_send_followups,
        simulated=True,
        idempotency_key=f"lead:{lead.id}:auto:{count + 1}",
    )
    db.add(conversation)
    db.flush()

    if not settings.auto_send_followups:
        add_activity(
            db,
            lead.id,
            "follow_up_pending_approval",
            "Follow-up generated and waiting for human approval. Nothing was sent.",
            {"conversation_id": conversation.id, "message_type": message_type, "run_id": run_id},
        )
        db.commit()
        return {"sent": False, "delivery_status": "pending_approval", "conversation_id": conversation.id, "simulated": True, "pending_approval": True}

    adapter = get_delivery_adapter()
    _deliver(db, adapter, lead, conversation, run_id=run_id)
    _complete_followup_state(db, lead, conversation, run_id=run_id)
    db.commit()
    return {"sent": True, "delivery_status": conversation.delivery_status, "conversation_id": conversation.id, "simulated": conversation.simulated}


def execute_action(
    db: Session,
    lead: Lead,
    routing: RouteDecision,
    *,
    questions: list[str] | None = None,
    run_id: int | None = None,
) -> dict[str, Any]:
    """Execute a routing decision. No LLM can call this directly or change statuses."""
    questions = questions or []
    action = routing.action

    if action in {ACTION_OPT_OUT}:
        lead.is_opted_out = True
        transition_lead(db, lead, sm.OPTED_OUT, reason="Customer opted out. All automated communication is blocked.", run_id=run_id)
        lead.qualification_status = "opted_out"
        add_activity(
            db,
            lead.id,
            "opt_out_blocked",
            "Opt-out recorded. Automated follow-ups are permanently blocked for this lead.",
            {"run_id": run_id, "channels_blocked": ["email", "instagram", "whatsapp", "sms"]},
        )
        db.commit()
        return {"action": action, "opted_out": True, "sent": False, "automated_messages_blocked": True}

    if lead.is_opted_out:
        raise OptOutBlockedError("Lead is opted out; no action is allowed")

    if action in {ACTION_SENSITIVE, ACTION_HUMAN}:
        reason = routing.review_reason or "human_review"
        review = create_review(db, lead, reason)
        transition_lead(db, lead, sm.HANDED_OVER, reason=routing.explanation, run_id=run_id)
        lead.qualification_status = "human_review" if action == ACTION_HUMAN else "sensitive"
        add_activity(
            db,
            lead.id,
            "human_handover",
            f"Lead handed to a human reviewer. Reason: {reason}.",
            {"review_id": review.id, "reason": reason, "action": action, "run_id": run_id, "automated_outreach": False},
        )
        db.commit()
        return {"action": action, "human_review": True, "review_id": review.id, "review_reason": reason, "sent": False}

    if action == ACTION_COLD:
        transition_lead(db, lead, sm.CLOSED, reason="Cold lead parked for low-touch nurture; no aggressive follow-up.", run_id=run_id)
        lead.qualification_status = "nurture"
        lead.clarification_questions = []
        lead.clarification_status = "not_needed"
        add_activity(
            db,
            lead.id,
            "parked_for_nurture",
            "Cold lead parked for low-touch nurture. No automated sales follow-up was sent.",
            {"run_id": run_id},
        )
        db.commit()
        return {"action": action, "nurtured": True, "sent": False}

    if action == ACTION_DUPLICATE:
        return {"action": action, "duplicate": True, "sent": False}

    if action in {ACTION_HOT, ACTION_WARM}:
        message = build_followup_message(lead, action, questions)
        lead.clarification_questions = questions if action == ACTION_WARM else []
        lead.clarification_status = "pending" if (action == ACTION_WARM and questions) else "not_needed"
        result = _send_or_queue(db, lead, message=message, message_type=routing.message_type or "follow_up", run_id=run_id)
        result["action"] = action
        return result

    raise ActionError(f"Unsupported routing action: {action}")


def approve_conversation(db: Session, conversation: Conversation, reviewer: str | None = None) -> Conversation:
    if conversation.direction != "outbound":
        raise ActionError("Only outbound conversations can be approved")
    if not conversation.approved:
        conversation.approved = True
        lead = db.get(Lead, conversation.lead_id)
        if lead is not None:
            add_activity(
                db,
                lead.id,
                "message_approved",
                f"Outbound message approved by {reviewer or 'a human reviewer'}. It has not been sent yet.",
                {"conversation_id": conversation.id, "reviewer": reviewer},
            )
        db.commit()
    return conversation


def simulate_send_conversation(db: Session, conversation: Conversation) -> Conversation:
    lead = db.get(Lead, conversation.lead_id)
    if lead is None:
        raise ActionError("Lead not found for conversation")
    if conversation.direction != "outbound":
        raise ActionError("Inbound messages cannot be sent")
    if lead.is_opted_out or lead.lead_status == sm.OPTED_OUT:
        raise OptOutBlockedError("Automated messaging is blocked for an opted-out lead")
    if lead.duplicate_of or lead.lead_status == sm.DUPLICATE:
        raise ActionError("Merged or duplicate records cannot send their own follow-up. Use the canonical lead.")
    if not conversation.approved:
        raise ConversationNotApprovedError("Message must be approved before simulated sending")
    if conversation.delivery_status in {"simulated", "sent", "delivered"}:
        return conversation
    adapter = get_delivery_adapter()
    _deliver(db, adapter, lead, conversation)
    _complete_followup_state(db, lead, conversation, run_id=None)
    # Resolve open delivery errors for this lead after a successful send.
    from app.models.entities import ErrorQueue

    open_errors = (
        db.query(ErrorQueue)
        .filter(ErrorQueue.lead_id == lead.id, ErrorQueue.stage == "act", ErrorQueue.status == "open")
        .all()
    )
    for err in open_errors:
        err.status = "resolved"
        err.resolved_at = utcnow()
    db.commit()
    return conversation
