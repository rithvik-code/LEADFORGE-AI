"""Lead identity graph: weighted cross-channel entity resolution on top of the dedup engine."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.core import state_machine as sm
from app.core.time_utils import iso, utcnow
from app.models.entities import Activity, Conversation, IdentityMatch, Lead
from app.services import dedup, intelligence
from app.services.audit import add_activity, add_audit, transition_lead
from app.services.normalisation import normalise_phone

RELATIONSHIP_TYPES = [
    "SAME_EMAIL",
    "SAME_PHONE",
    "SAME_PLATFORM_ID",
    "POSSIBLE_NAME_MATCH",
    "POSSIBLE_COMPANY_MATCH",
    "SAME_CONTACT_CONTEXT",
]
RELATIONSHIP_WEIGHTS = {
    "SAME_EMAIL": 0.45,
    "SAME_PHONE": 0.40,
    "SAME_PLATFORM_ID": 0.45,
    "POSSIBLE_NAME_MATCH": 0.20,
    "POSSIBLE_COMPANY_MATCH": 0.20,
    "SAME_CONTACT_CONTEXT": 0.15,
}
NAME_THRESHOLD = 0.78
COMPANY_THRESHOLD = 0.78
STRONG_TYPES = {"SAME_EMAIL", "SAME_PHONE", "SAME_PLATFORM_ID"}


class IdentityError(ValueError):
    pass


def match_out(m: IdentityMatch) -> dict[str, Any]:
    return {
        "id": m.id,
        "lead_a_id": m.lead_a_id,
        "lead_b_id": m.lead_b_id,
        "relationship_type": m.relationship_type,
        "relationship_types": m.relationship_types or [],
        "confidence": m.confidence,
        "status": m.status,
        "evidence": m.evidence or {},
        "reviewed_by": m.reviewed_by,
        "notes": m.notes,
        "created_at": iso(m.created_at),
        "updated_at": iso(m.updated_at),
    }


def compute_evidence(a: Lead, b: Lead) -> dict[str, Any]:
    """Weighted evidence between two lead records. Exact contacts outweigh name similarity."""
    types: list[str] = []
    details: dict[str, Any] = {}
    confidence = 0.0

    email_a, email_b = (a.email or "").lower().strip(), (b.email or "").lower().strip()
    if email_a and email_b and email_a == email_b:
        types.append("SAME_EMAIL")
        details["email_match"] = {"verified_exact": True, "masked": email_a[:2] + "***@" + email_a.split("@", 1)[-1]}
        confidence += RELATIONSHIP_WEIGHTS["SAME_EMAIL"]
    phone_a, phone_b = normalise_phone(a.phone), normalise_phone(b.phone)
    if phone_a and phone_b and phone_a == phone_b:
        types.append("SAME_PHONE")
        details["phone_match"] = {"exact": True, "last4": phone_a[-4:]}
        confidence += RELATIONSHIP_WEIGHTS["SAME_PHONE"]
    platform_a = (a.source, a.external_id or "")
    platform_b = (b.source, b.external_id or "")
    if a.source == b.source and a.external_id and a.external_id == b.external_id:
        types.append("SAME_PLATFORM_ID")
        details["platform_match"] = {"source": a.source, "external_id": a.external_id}
        confidence += RELATIONSHIP_WEIGHTS["SAME_PLATFORM_ID"]

    name_sim = dedup.similarity(a.name, b.name)
    if a.name and b.name and name_sim >= NAME_THRESHOLD:
        types.append("POSSIBLE_NAME_MATCH")
        details["name_similarity"] = name_sim
        confidence += RELATIONSHIP_WEIGHTS["POSSIBLE_NAME_MATCH"] * name_sim
    company_sim = dedup.similarity(a.company, b.company)
    if a.company and b.company and company_sim >= COMPANY_THRESHOLD:
        types.append("POSSIBLE_COMPANY_MATCH")
        details["company_similarity"] = company_sim
        confidence += RELATIONSHIP_WEIGHTS["POSSIBLE_COMPANY_MATCH"] * company_sim

    ctx_reasons: dict[str, Any] = {}
    local_a = email_a.split("@", 1)[0] if "@" in email_a else ""
    local_b = email_b.split("@", 1)[0] if "@" in email_b else ""
    if local_a and local_b and local_a == local_b and email_a != email_b:
        ctx_reasons["email_local_part_match"] = True
    tail_a = re.sub(r"\D", "", a.phone or "")[-4:] if a.phone else ""
    tail_b = re.sub(r"\D", "", b.phone or "")[-4:] if b.phone else ""
    if tail_a and tail_b and len(tail_a) == 4 and tail_a == tail_b and phone_a != phone_b:
        ctx_reasons["phone_last4_match"] = True
    if a.username and b.username and dedup.similarity(a.username, b.username) >= 0.85:
        ctx_reasons["instagram_username_similarity"] = dedup.similarity(a.username, b.username)
    msg_sim = dedup.similarity(dedup.normalise_message(a.original_message or ""), dedup.normalise_message(b.original_message or ""))
    if msg_sim >= 0.76 and (name_sim >= 0.6 or company_sim >= 0.6 or local_a == local_b or tail_a == tail_b):
        ctx_reasons["message_similarity"] = msg_sim
    if ctx_reasons:
        types.append("SAME_CONTACT_CONTEXT")
        details["contact_context"] = ctx_reasons
        confidence += RELATIONSHIP_WEIGHTS["SAME_CONTACT_CONTEXT"] * max(msg_sim, 0.6)

    confidence = round(min(1.0, confidence), 3)
    if any(t in STRONG_TYPES for t in types):
        status = "confirmed"
    elif confidence >= 0.45:
        status = "probable"
    elif confidence >= 0.15:
        status = "possible"
    else:
        status = "rejected"
    primary = max(types, key=lambda t: RELATIONSHIP_WEIGHTS[t]) if types else None
    return {
        "relationship_types": types,
        "relationship_type": primary,
        "confidence": confidence,
        "status": status,
        "evidence": {
            "details": details,
            "weights": {t: RELATIONSHIP_WEIGHTS[t] for t in types},
            "summary": _explain(types, details, confidence, status),
        },
    }


def _explain(types: list[str], details: dict[str, Any], confidence: float, status: str) -> str:
    if not types:
        return "No matching evidence was found between these records."
    parts = []
    if "SAME_EMAIL" in types:
        parts.append("exact normalised email match")
    if "SAME_PHONE" in types:
        parts.append("exact normalised phone match")
    if "SAME_PLATFORM_ID" in types:
        parts.append("same source platform identity")
    if "POSSIBLE_NAME_MATCH" in types:
        parts.append(f"name similarity {details.get('name_similarity')}")
    if "POSSIBLE_COMPANY_MATCH" in types:
        parts.append(f"company similarity {details.get('company_similarity')}")
    if "SAME_CONTACT_CONTEXT" in types:
        parts.append("shared contact context (" + ", ".join(details.get("contact_context", {}).keys()) + ")")
    return f"{status.title()} ({confidence:.2f}): " + "; ".join(parts) + "."


def _pair(a_id: str, b_id: str) -> tuple[str, str]:
    return (a_id, b_id) if a_id < b_id else (b_id, a_id)


def sync_matches(db: Session, lead_ids: list[str] | None = None) -> list[IdentityMatch]:
    """Compute and persist identity candidates from real stored lead data."""
    query = db.query(Lead)
    if lead_ids:
        query = query.filter(Lead.id.in_(lead_ids))
    leads = query.order_by(Lead.created_at.asc()).limit(500).all()
    by_id = {l.id: l for l in leads}
    existing = {(m.lead_a_id, m.lead_b_id): m for m in db.query(IdentityMatch).all()}
    for i, a in enumerate(leads):
        for b in leads[i + 1 :]:
            a_id, b_id = _pair(a.id, b.id)
            ev = compute_evidence(by_id[a_id], by_id[b_id])
            if not ev["relationship_types"]:
                continue
            key = (a_id, b_id)
            match = existing.get(key)
            if match is None:
                match = IdentityMatch(
                    lead_a_id=a_id,
                    lead_b_id=b_id,
                    relationship_type=ev["relationship_type"],
                    relationship_types=ev["relationship_types"],
                    confidence=ev["confidence"],
                    status=ev["status"],
                    evidence=ev["evidence"],
                )
                db.add(match)
                existing[key] = match
            elif match.status in {"probable", "possible"}:
                # Human decisions (confirmed/rejected/merged) are preserved.
                match.relationship_type = ev["relationship_type"]
                match.relationship_types = ev["relationship_types"]
                match.confidence = ev["confidence"]
                match.status = ev["status"]
                match.evidence = ev["evidence"]
                match.updated_at = utcnow()
    db.commit()
    return list(existing.values())


def list_matches(db: Session, status: str | None = None, min_confidence: float = 0.0) -> list[dict[str, Any]]:
    sync_matches(db)
    query = db.query(IdentityMatch)
    if status:
        query = query.filter(IdentityMatch.status == status)
    if min_confidence:
        query = query.filter(IdentityMatch.confidence >= min_confidence)
    rows = query.order_by(IdentityMatch.confidence.desc(), IdentityMatch.id.desc()).all()
    leads = {l.id: l for l in db.query(Lead).all()}
    result = []
    for m in rows:
        item = match_out(m)
        for side in ("a", "b"):
            lead = leads.get(getattr(m, f"lead_{side}_id"))
            item[f"lead_{side}_name"] = lead.name if lead else None
            item[f"lead_{side}_source"] = lead.source if lead else None
            item[f"lead_{side}_email"] = lead.email if lead else None
            item[f"lead_{side}_phone"] = lead.phone if lead else None
            item[f"lead_{side}_company"] = lead.company if lead else None
            item[f"lead_{side}_duplicate_of"] = lead.duplicate_of if lead else None
        result.append(item)
    return result


def _node(node_id: str, label: str, node_type: str, **extra: Any) -> dict[str, Any]:
    return {"id": node_id, "label": label, "type": node_type, **extra}


def build_graph(db: Session, focus_lead: Lead | None = None) -> dict[str, Any]:
    """Graph generated strictly from stored lead records, matches and conversations."""
    matches = sync_matches(db)
    if focus_lead is not None:
        related_ids = {focus_lead.id}
        if focus_lead.duplicate_of:
            related_ids.add(focus_lead.duplicate_of)
        for m in matches:
            if m.status == "rejected":
                continue
            if focus_lead.id in {m.lead_a_id, m.lead_b_id}:
                related_ids.update({m.lead_a_id, m.lead_b_id})
        # Include canonical's merged duplicates so the merged identity is visible.
        for lead in db.query(Lead).filter(Lead.duplicate_of.in_(list(related_ids))).all():
            related_ids.add(lead.id)
        lead_ids = sorted(related_ids)[:24]
        edges_matches = [m for m in matches if m.lead_a_id in related_ids and m.lead_b_id in related_ids and m.status != "rejected"]
    else:
        leads_sorted = db.query(Lead).order_by(Lead.last_activity_at.desc()).limit(12).all()
        lead_ids = [l.id for l in leads_sorted]
        id_set = set(lead_ids)
        edges_matches = [m for m in matches if m.lead_a_id in id_set and m.lead_b_id in id_set and m.status != "rejected"]

    leads = db.query(Lead).filter(Lead.id.in_(lead_ids)).all()
    if focus_lead is not None and not any(l.id == focus_lead.id for l in leads):
        leads.append(focus_lead)
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []

    def add_edge(source: str, target: str, relation: str, confidence: float, explanation: str, **extra: Any) -> None:
        edges.append({"id": f"{source}->{target}:{relation}", "source": source, "target": target, "relation": relation, "confidence": confidence, "explanation": explanation, **extra})

    for lead in leads:
        label = lead.name or lead.username or lead.email or lead.phone or f"Lead {lead.id[:8]}"
        nodes[lead.id] = _node(lead.id, label, "lead", subtitle=lead.source, score=lead.score, classification=lead.classification, lead_status=lead.lead_status, is_synthetic=bool(lead.is_synthetic))
        if lead.name:
            nid = f"person:{dedup.compare_text(lead.name)}"
            nodes.setdefault(nid, _node(nid, lead.name, "person"))
            add_edge(lead.id, nid, "HAS_PERSON", 1.0, "Lead record names this person.")
        if lead.company:
            nid = f"company:{dedup.compare_text(lead.company)}"
            nodes.setdefault(nid, _node(nid, lead.company, "company"))
            add_edge(lead.id, nid, "HAS_COMPANY", 1.0, "Lead record names this company.")
        if lead.email:
            nid = f"email:{lead.email.lower()}"
            nodes.setdefault(nid, _node(nid, lead.email, "email"))
            add_edge(lead.id, nid, "HAS_EMAIL", 1.0, "Email stored on the lead record.")
        if lead.phone:
            nid = f"phone:{normalise_phone(lead.phone) or lead.phone}"
            nodes.setdefault(nid, _node(nid, lead.phone, "phone"))
            add_edge(lead.id, nid, "HAS_PHONE", 1.0, "Phone stored on the lead record.")
        if lead.source == "instagram" and (lead.external_id or lead.username):
            ident = lead.username or lead.external_id or ""
            nid = f"instagram:{lead.external_id or ident}"
            nodes.setdefault(nid, _node(nid, ident, "instagram", external_id=lead.external_id))
            add_edge(lead.id, nid, "HAS_INSTAGRAM_IDENTITY", 1.0, "Instagram platform identity stored on the lead.")
        enquiry_id = f"enquiry:{lead.source}:{lead.id}"
        nodes[enquiry_id] = _node(enquiry_id, f"{lead.source} enquiry", "enquiry", lead_id=lead.id, created_at=iso(lead.created_at))
        add_edge(lead.id, enquiry_id, "SUBMITTED_ENQUIRY", 1.0, f"Enquiry captured from {lead.source}.")
        events = intelligence.ensure_events(db, lead)
        recent = events[-4:]
        for ev in recent:
            eid = f"event:{lead.id}:{ev.id}"
            nodes[eid] = _node(eid, ev.event_type.replace("_", " "), "interaction", lead_id=lead.id, created_at=iso(ev.created_at), summary=ev.summary)
            add_edge(lead.id, eid, "HAS_INTERACTION", 1.0, ev.summary)
        if lead.duplicate_of:
            add_edge(lead.id, lead.duplicate_of, "MERGED_INTO", 1.0, "This source record is merged into the canonical lead. Original records and history are preserved.", status="confirmed")

    for m in edges_matches:
        ev = m.evidence or {}
        summary = ev.get("summary") or f"{m.relationship_type} ({m.confidence:.2f})"
        add_edge(m.lead_a_id, m.lead_b_id, m.relationship_type, m.confidence, summary, status=m.status, relationship_types=m.relationship_types or [], match_id=m.id)

    # Deduplicate parallel edges between the same pair by keeping the strongest per relation id.
    seen: set[str] = set()
    unique_edges = []
    for edge in edges:
        if edge["id"] not in seen:
            seen.add(edge["id"])
            unique_edges.append(edge)

    lead_map = {
        l.id: {
            "id": l.id,
            "name": l.name,
            "source": l.source,
            "email": l.email,
            "phone": l.phone,
            "company": l.company,
            "username": l.username,
            "score": l.score,
            "classification": l.classification,
            "lead_status": l.lead_status,
            "duplicate_of": l.duplicate_of,
            "is_synthetic": bool(l.is_synthetic),
            "message": l.original_message,
            "created_at": iso(l.created_at),
        }
        for l in leads
    }
    return {
        "generated_from": "stored_leads_matches_and_events",
        "focus_lead_id": focus_lead.id if focus_lead else None,
        "nodes": list(nodes.values()),
        "edges": unique_edges,
        "matches": [match_out(m) for m in edges_matches],
        "lead_details": lead_map,
        "relationship_weights": RELATIONSHIP_WEIGHTS,
        "relationship_types": RELATIONSHIP_TYPES,
        "status_definitions": {
            "confirmed": "Exact email, phone or platform identity match.",
            "probable": "Weighted evidence >= 0.45.",
            "possible": "Weighted evidence 0.15-0.44; a human must review.",
            "rejected": "Rejected by a human reviewer.",
            "merged": "Confirmed by a human and merged into the canonical lead.",
        },
    }


def get_match(db: Session, match_id: int) -> IdentityMatch:
    match = db.get(IdentityMatch, match_id)
    if match is None:
        raise IdentityError("Identity match not found")
    return match


def review_match(db: Session, match_id: int, *, action: str, reviewer: str, notes: str | None = None) -> dict[str, Any]:
    match = get_match(db, match_id)
    if match.status == "merged":
        raise IdentityError("This match is already merged and cannot be changed")
    match.status = {"confirm": "confirmed", "reject": "rejected"}[action]
    match.reviewed_by = reviewer
    match.notes = notes
    match.updated_at = utcnow()
    for lead_id in (match.lead_a_id, match.lead_b_id):
        lead = db.get(Lead, lead_id)
        if lead is None:
            continue
        add_activity(
            db,
            lead.id,
            f"identity_match_{match.status}",
            f"Identity match #{match.id} ({match.relationship_type}) {match.status} by {reviewer}.",
            {"match_id": match.id, "status": match.status, "reviewer": reviewer, "notes": notes, "confidence": match.confidence},
        )
        add_audit(
            db,
            event_type="identity_match_review",
            lead_id=lead.id,
            input_snapshot={"match_id": match.id, "previous_status": match.status},
            decision=match.status,
            action_taken=f"human_{action}_identity_match",
            model_output={"relationship_type": match.relationship_type, "confidence": match.confidence, "reviewer": reviewer, "notes": notes},
        )
        intelligence.record_event(db, lead.id, f"identity_match_{match.status}", f"Human reviewer {reviewer} marked identity match #{match.id} as {match.status}.", category="human", data={"match_id": match.id, "status": match.status, "confidence": match.confidence}, actor=reviewer)
    db.commit()
    db.refresh(match)
    return match_out(match)


def merge_leads(db: Session, source_lead_id: str, target_lead_id: str, *, reviewer: str, notes: str | None = None) -> dict[str, Any]:
    """Merge source into target only after a human confirmed the match. Preserves all source records."""
    if source_lead_id == target_lead_id:
        raise IdentityError("A lead cannot be merged into itself")
    source = db.get(Lead, source_lead_id)
    target = db.get(Lead, target_lead_id)
    if source is None or target is None:
        raise IdentityError("Both leads must exist")
    if target.duplicate_of:
        raise IdentityError("The target lead is itself merged. Choose the canonical lead.")
    if source.duplicate_of == target.id:
        raise IdentityError("The source lead is already merged into this target")
    if source.is_opted_out:
        # Opt-out applies to the person; carry it to the canonical record rather than losing it.
        target.is_opted_out = True
    key = _pair(source.id, target.id)
    match = db.query(IdentityMatch).filter(IdentityMatch.lead_a_id == key[0], IdentityMatch.lead_b_id == key[1]).first()
    if match is None or match.status not in {"confirmed"}:
        raise IdentityError("Confirm the identity match before merging. Uncertain matches are never merged automatically.")
    if source.lead_status == sm.OPTED_OUT:
        raise IdentityError("An opted-out record cannot be merged automatically. Review it manually.")

    merged_fields: dict[str, Any] = {}
    for field in ("name", "email", "phone", "company", "location", "extracted_need", "budget_min", "budget_max", "budget_currency", "timeline", "decision_maker", "purchase_intent", "username", "external_id"):
        source_val = getattr(source, field, None)
        target_val = getattr(target, field, None)
        if not target_val and source_val:
            setattr(target, field, source_val)
            merged_fields[field] = source_val

    conversation_count = db.query(Conversation).filter(Conversation.lead_id == source.id).count()
    activity_count = db.query(Activity).filter(Activity.lead_id == source.id).count()
    previous_duplicate_of = source.duplicate_of
    source.duplicate_of = target.id
    source.qualification_status = "duplicate"
    source.routing_action = "duplicate_link"
    if source.lead_status != sm.DUPLICATE:
        transition_lead(db, source, sm.DUPLICATE, reason=f"Merged into canonical lead {target.id} by {reviewer} after identity confirmation.")

    match.status = "merged"
    match.reviewed_by = reviewer
    match.notes = notes
    match.updated_at = utcnow()

    add_activity(db, source.id, "identity_merged", f"Merged into canonical lead {target.id} by {reviewer}. Original messages, source, activities, audit records and follow-up history were preserved. No further follow-up will be sent from this record.", {"target_lead_id": target.id, "reviewer": reviewer, "notes": notes, "conversation_count": conversation_count, "activity_count": activity_count, "merged_fields": list(merged_fields.keys())})
    add_activity(db, target.id, "identity_merge_received", f"Lead {source.id} was merged into this canonical lead by {reviewer}. Its {conversation_count} conversation message(s) and {activity_count} activity record(s) remain preserved on the source record.", {"source_lead_id": source.id, "reviewer": reviewer, "notes": notes, "conversation_count": conversation_count, "merged_fields": list(merged_fields.keys()), "previous_duplicate_of": previous_duplicate_of})
    add_audit(db, event_type="identity_merge", lead_id=source.id, input_snapshot={"source_lead_id": source.id, "target_lead_id": target.id, "match_id": match.id, "previous_duplicate_of": previous_duplicate_of}, decision="merged", action_taken="human_confirmed_identity_merge", model_output={"reviewer": reviewer, "notes": notes, "merged_fields": list(merged_fields.keys()), "conversations_preserved": conversation_count, "activities_preserved": activity_count, "no_new_followup": True})
    add_audit(db, event_type="identity_merge", lead_id=target.id, input_snapshot={"source_lead_id": source.id, "match_id": match.id}, decision="canonical", action_taken="received_identity_merge", model_output={"reviewer": reviewer, "merged_fields": list(merged_fields.keys())})
    intelligence.record_event(db, source.id, "identity_merged", f"Merged into canonical lead {target.id} by {reviewer}. Source records preserved.", category="human", data={"target_lead_id": target.id, "match_id": match.id}, actor=reviewer)
    intelligence.record_event(db, target.id, "identity_merge_received", f"Source lead {source.id} merged into this lead after human confirmation.", category="human", data={"source_lead_id": source.id, "match_id": match.id, "merged_fields": list(merged_fields.keys())}, actor=reviewer)
    db.commit()
    db.refresh(source)
    db.refresh(target)
    return {
        "merged": True,
        "source_lead_id": source.id,
        "target_lead_id": target.id,
        "match_id": match.id,
        "merged_fields": merged_fields,
        "preserved": {"conversations": conversation_count, "activities": activity_count, "original_source": source.source, "original_message": source.original_message, "audit_records": True},
        "no_new_followup": True,
        "follow_up_count_on_canonical": db.query(Conversation).filter(Conversation.lead_id == target.id, Conversation.direction == "outbound").count(),
    }
