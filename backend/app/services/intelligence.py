"""AI Lead Digital Twin: append-only events and an intelligence summary per lead."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.time_utils import iso, utcnow
from app.models.entities import Conversation, HumanReview, Lead, LeadIntelligenceEvent
from app.services.serializers import lead_summary

MISSING_LABELS = {
    "need": "defined business requirement",
    "budget": "confirmed budget",
    "timeline": "timeline",
    "decision_maker": "decision-making authority",
    "contact": "contact details",
}


def record_event(
    db: Session,
    lead_id: str,
    event_type: str,
    summary: str,
    *,
    category: str = "system",
    data: dict[str, Any] | None = None,
    actor: str = "system",
) -> LeadIntelligenceEvent:
    """Append one event. Existing rows are never updated or deleted."""
    event = LeadIntelligenceEvent(
        lead_id=lead_id,
        event_type=event_type,
        category=category,
        summary=summary,
        data=data or {},
        actor=actor,
        created_at=utcnow(),
    )
    db.add(event)
    return event


def event_out(e: LeadIntelligenceEvent) -> dict[str, Any]:
    return {
        "id": e.id,
        "lead_id": e.lead_id,
        "event_type": e.event_type,
        "category": e.category,
        "summary": e.summary,
        "data": e.data or {},
        "actor": e.actor,
        "created_at": iso(e.created_at),
    }


def _backfill_events(db: Session, lead: Lead) -> None:
    """Create baseline twin events for leads captured before the twin existed."""
    created = lead.created_at or utcnow()
    ev = record_event(
        db,
        lead.id,
        "enquiry_submitted",
        f"Customer submitted an enquiry from {lead.source}.",
        category="message",
        data={"source": lead.source, "message": lead.original_message, "synthetic": bool(lead.is_synthetic)},
        actor="customer",
    )
    ev.created_at = created
    if lead.extracted_need or lead.score is not None:
        record_event(
            db,
            lead.id,
            "qualification_extracted",
            "AI extracted qualification fields from the stored lead record.",
            category="extraction",
            data={
                "inferred": {
                    "need": lead.extracted_need,
                    "budget_min": lead.budget_min,
                    "budget_max": lead.budget_max,
                    "budget_currency": lead.budget_currency,
                    "timeline": lead.timeline,
                    "decision_maker": lead.decision_maker,
                    "purchase_intent": lead.purchase_intent,
                },
                "engine_mode": lead.engine_mode,
                "missing_fields": lead.missing_fields or [],
            },
        )
    if lead.score is not None:
        record_event(
            db,
            lead.id,
            "score_applied",
            f"Lead scored {lead.score}/100 ({lead.classification}) with confidence {lead.score_confidence or 0:.2f}.",
            category="score",
            data={
                "score": lead.score,
                "classification": lead.classification,
                "confidence": lead.score_confidence,
                "signals": {e.get("signal"): e.get("points") for e in (lead.evidence_signals or []) if isinstance(e, dict)},
            },
        )
    for review in db.query(HumanReview).filter(HumanReview.lead_id == lead.id, HumanReview.corrected_classification.isnot(None)).all():
        if review.corrected_classification and review.corrected_classification != review.original_classification:
            record_event(
                db,
                lead.id,
                "human_correction",
                f"Human reviewer {review.reviewer or 'reviewer'} changed the classification from {review.original_classification} to {review.corrected_classification}.",
                category="human",
                data={
                    "original_classification": review.original_classification,
                    "original_score": review.original_score,
                    "corrected_classification": review.corrected_classification,
                    "reviewer": review.reviewer,
                    "notes": review.reviewer_notes,
                },
                actor=review.reviewer or "human",
            )
    db.flush()


def ensure_events(db: Session, lead: Lead) -> list[LeadIntelligenceEvent]:
    events = (
        db.query(LeadIntelligenceEvent)
        .filter(LeadIntelligenceEvent.lead_id == lead.id)
        .order_by(LeadIntelligenceEvent.id.asc())
        .all()
    )
    if not events:
        _backfill_events(db, lead)
        db.commit()
        events = (
            db.query(LeadIntelligenceEvent)
            .filter(LeadIntelligenceEvent.lead_id == lead.id)
            .order_by(LeadIntelligenceEvent.id.asc())
            .all()
        )
    return events


def timeline(db: Session, lead: Lead) -> list[dict[str, Any]]:
    return [event_out(e) for e in ensure_events(db, lead)]


def _fact_profile(lead: Lead, events: list[LeadIntelligenceEvent]) -> dict[str, Any]:
    """Separate confirmed facts, AI inferences and unknown information."""
    confirmed: dict[str, Any] = {}
    for key in ("name", "email", "phone", "company", "username", "external_id", "source"):
        value = getattr(lead, key, None)
        if value not in (None, ""):
            confirmed[key] = value
    for e in events:
        if e.event_type == "human_confirmation":
            for key, value in (e.data or {}).get("facts", {}).items():
                confirmed[key] = value
    inferred = {
        "need": lead.extracted_need,
        "budget_min": lead.budget_min,
        "budget_max": lead.budget_max,
        "budget_currency": lead.budget_currency,
        "timeline": lead.timeline,
        "decision_maker": lead.decision_maker,
        "purchase_intent": lead.purchase_intent,
    }
    inferred = {k: v for k, v in inferred.items() if v is not None}
    missing = list(lead.missing_fields or [])
    unknown = [label for key, label in MISSING_LABELS.items() if key in missing]
    return {"confirmed": confirmed, "inferred": inferred, "unknown": unknown, "missing_fields": missing}


def intelligence(db: Session, lead: Lead) -> dict[str, Any]:
    events = ensure_events(db, lead)
    facts = _fact_profile(lead, events)
    score_events = [e for e in events if e.event_type == "score_applied"]
    corrections = [e for e in events if e.event_type == "human_correction"]
    actions = db.query(Conversation).filter(Conversation.lead_id == lead.id, Conversation.direction == "outbound").count()

    what_we_know = []
    for key, value in facts["confirmed"].items():
        if key in {"name", "email", "phone", "company", "username"}:
            what_we_know.append(f"Confirmed {key}: {value}")
    for key, value in facts["inferred"].items():
        what_we_know.append(f"AI-inferred {key}: {value}")
    if lead.score is not None:
        what_we_know.append(f"Current score {lead.score}/100 ({lead.classification}), confidence {lead.score_confidence or 0:.2f}")

    what_we_do_not_know = [
        f"No {label} recorded yet" for label in facts["unknown"]
    ] or ["No critical qualification gaps remain."]

    what_changed = [e.summary for e in events if e.category in {"score", "human", "route", "action", "conversation"}][-5:]
    if len(score_events) >= 2:
        prev, curr = score_events[-2], score_events[-1]
        why = (
            f"Score moved from {prev.data.get('score')} ({prev.data.get('classification')}) to "
            f"{curr.data.get('score')} ({curr.data.get('classification')}) after {curr.summary.lower()}"
        )
    elif corrections:
        last = corrections[-1]
        why = (
            f"AI classification {last.data.get('original_classification')} was corrected by a human to "
            f"{last.data.get('corrected_classification')}. The original AI decision is preserved."
        )
    elif lead.score is not None:
        why = lead.score_reason or f"Initial deterministic score {lead.score}/100 ({lead.classification})."
    else:
        why = "The lead has not been scored yet."

    recommended = lead.routing_action or "Run qualification to get a routing recommendation."
    if lead.is_opted_out or lead.lead_status == "OPTED_OUT":
        recommended = "No action. The lead opted out and all automated communication is blocked."
    elif lead.duplicate_of:
        recommended = f"Work with the canonical lead {lead.duplicate_of}; no follow-up is allowed for this duplicate."
    elif lead.clarification_status == "pending" and lead.clarification_questions:
        recommended = f"Ask the customer: {lead.clarification_questions[0]}"
    elif lead.lead_status == "HANDED_OVER":
        recommended = "A human reviewer must handle this lead before any automated outreach."
    elif lead.classification == "HOT" and lead.lead_status in {"SCORED", "FOLLOW_UP_SENT"}:
        recommended = "Invite the lead to a consultation."
    elif lead.classification == "WARM":
        recommended = recommended or "Follow up and collect the missing qualification details."

    return {
        "lead_id": lead.id,
        "saved_at": iso(utcnow()),
        "lead": lead_summary(lead),
        "facts": facts,
        "classification_history": [
            {
                "score": e.data.get("score"),
                "classification": e.data.get("classification"),
                "confidence": e.data.get("confidence"),
                "at": iso(e.created_at),
                "event_id": e.id,
            }
            for e in score_events
        ],
        "score_history": [
            {
                "score": e.data.get("score"),
                "confidence": e.data.get("confidence"),
                "at": iso(e.created_at),
            }
            for e in score_events
        ],
        "human_corrections": [event_out(e) for e in corrections],
        "previous_actions": [event_out(e) for e in events if e.category in {"action", "route"}],
        "outbound_action_count": actions,
        "recommended_next_action": recommended,
        "summary": {
            "what_we_know": what_we_know,
            "what_we_do_not_know": what_we_do_not_know,
            "what_changed": what_changed or ["No changes recorded yet."],
            "why_classification_changed": why,
            "what_should_happen_next": recommended,
        },
        "events": [event_out(e) for e in events],
        "event_count": len(events),
    }
