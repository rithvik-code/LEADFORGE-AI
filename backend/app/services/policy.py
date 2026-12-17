"""Deterministic AI action-governance policy engine. LLMs cannot override a policy decision."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core import state_machine as sm
from app.core.config import settings
from app.core.time_utils import iso, utcnow
from app.models.entities import ActionPolicyAudit, Lead

POLICY_VERSION = "1.0"

OUTBOUND_ACTIONS = {
    "send_consultation_invitation",
    "send_followup_message",
    "send_nurture_message",
    "send_pricing_communication",
    "commit_appointment",
}

APPROVED_TEMPLATES = {
    "send_consultation_invitation": "consultation_invitation",
    "send_followup_message": "clarification_followup",
    "send_nurture_message": "nurture_low_touch",
}

ACTION_CATALOG: dict[str, dict[str, Any]] = {
    "send_consultation_invitation": {"label": "Consultation invitation", "description": "Send the approved consultation invitation template with the configured booking link.", "outbound": True},
    "send_followup_message": {"label": "Follow-up message", "description": "Send one approved follow-up or clarification question.", "outbound": True},
    "send_nurture_message": {"label": "Nurture message", "description": "Send a low-touch nurture message to a cold lead.", "outbound": True},
    "change_lead_status": {"label": "Lead status change", "description": "Move the lead through the deterministic state machine.", "outbound": False},
    "human_handover": {"label": "Human handover", "description": "Hand the lead to a human reviewer and stop automated outreach.", "outbound": False},
    "send_pricing_communication": {"label": "Pricing communication", "description": "Send pricing, quotes or commercial commitments.", "outbound": True},
    "commit_appointment": {"label": "Appointment commitment", "description": "Commit to a specific appointment or delivery slot.", "outbound": True},
    "export_data": {"label": "Data export", "description": "Export lead data outside the platform.", "outbound": False},
}

RISK_LEVELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]


def _rule(name: str, passed: bool, effect: str, explanation: str) -> dict[str, Any]:
    return {"rule": name, "passed": passed, "effect": effect, "explanation": explanation}


def evaluate_action(
    lead: Lead,
    action: str,
    *,
    message_type: str | None = None,
    proposed_message: str | None = None,
    approved_template: bool = True,
    outbound_count: int = 0,
    max_automated_messages: int | None = None,
    duplicate_action: bool | None = None,
    human_approved: bool = False,
    target_status: str | None = None,
    delivered_messages: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluate a proposed action against deterministic business rules. No side effects."""
    if action not in ACTION_CATALOG:
        raise ValueError(f"Unknown action: {action}")
    max_messages = max_automated_messages if max_automated_messages is not None else settings.max_automated_messages
    meta = ACTION_CATALOG[action]
    is_outbound = bool(meta["outbound"])
    rules: list[dict[str, Any]] = []
    opted_out = bool(lead.is_opted_out or lead.lead_status == sm.OPTED_OUT)
    sensitive = lead.classification == "SENSITIVE" or any(str(f).startswith("sensitive:") for f in (lead.guardrail_flags or []))
    duplicate_lead = bool(lead.duplicate_of or lead.lead_status == sm.DUPLICATE)

    # 1. Opt-out status.
    if opted_out:
        if action == "human_handover":
            rules.append(_rule("opt_out_block", True, "ALLOW", "Opted-out leads may still be handed to a human; no automated message is sent."))
        elif action == "export_data":
            rules.append(_rule("opt_out_export", False, "HUMAN_REVIEW", "Opted-out data can be exported only after explicit human approval."))
        else:
            rules.append(_rule("opt_out_block", False, "BLOCK", "The lead opted out. All automated communication and commitments are blocked."))
    else:
        rules.append(_rule("opt_out_block", True, "ALLOW", "Lead has not opted out."))

    # 2. Sensitive-case status.
    if sensitive and action != "human_handover":
        rules.append(_rule("sensitive_case_escalation", False, "HUMAN_REVIEW", "Sensitive case detected. Only a human reviewer may decide the next step."))
    else:
        rules.append(_rule("sensitive_case_escalation", True, "ALLOW", "No sensitive-case flag is present."))

    # 3. Duplicate / merged record guard.
    if duplicate_lead and is_outbound:
        rules.append(_rule("duplicate_lead_block", False, "BLOCK", "This record is linked or merged into a canonical lead. No separate follow-up is allowed."))
    elif duplicate_lead:
        rules.append(_rule("duplicate_lead_block", True, "ALLOW", "Duplicate record action is not an outbound message."))
    else:
        rules.append(_rule("duplicate_lead_block", True, "ALLOW", "Lead is a canonical record."))

    # 4. Low-confidence classification.
    low_conf = lead.score_confidence is not None and lead.score_confidence < settings.low_confidence_threshold
    if low_conf and action != "human_handover":
        rules.append(_rule("low_confidence_classification", False, "HUMAN_REVIEW", f"Confidence {lead.score_confidence:.2f} is below the {settings.low_confidence_threshold:.2f} review threshold."))
    else:
        rules.append(_rule("low_confidence_classification", True, "ALLOW", "Confidence is above the review threshold or the action is a human handover."))

    # 5. Pricing commitment.
    if action == "send_pricing_communication":
        if not approved_template:
            rules.append(_rule("unapproved_pricing_commitment", False, "BLOCK", "Pricing or commercial commitments need an approved pricing template. None is approved."))
        elif not human_approved:
            rules.append(_rule("unapproved_pricing_commitment", False, "BLOCK", "Pricing messages require explicit human approval before sending."))
        else:
            rules.append(_rule("unapproved_pricing_commitment", True, "ALLOW", "Approved pricing template with human approval."))

    # 6. Appointment commitment.
    if action == "commit_appointment":
        if not human_approved:
            rules.append(_rule("appointment_requires_human", False, "HUMAN_REVIEW", "Appointment or delivery commitments require human confirmation."))
        else:
            rules.append(_rule("appointment_requires_human", True, "ALLOW", "Human approval recorded for the appointment."))

    # 7. Approved templates.
    if is_outbound and action in APPROVED_TEMPLATES:
        if not approved_template:
            rules.append(_rule("approved_template_required", False, "BLOCK", f"{meta['label']} must use the approved '{APPROVED_TEMPLATES[action]}' template."))
        else:
            rules.append(_rule("approved_template_required", True, "ALLOW", f"Approved '{APPROVED_TEMPLATES[action]}' template is in use."))

    # 8. Customer information availability.
    if is_outbound:
        has_contact = bool(lead.email or lead.phone or (lead.source == "instagram" and lead.external_id))
        if not has_contact and action == "send_followup_message":
            # A clarification follow-up is allowed to ask for the missing contact details.
            rules.append(_rule("customer_information_available", True, "ALLOW", "Contact details are missing; a clarification follow-up may request them."))
        elif not has_contact:
            rules.append(_rule("customer_information_available", False, "BLOCK", "No verified email, phone or Instagram identity is available for outreach."))
        else:
            rules.append(_rule("customer_information_available", True, "ALLOW", "A customer contact channel is available."))

    # 9. Message frequency limits.
    if is_outbound:
        if outbound_count >= max_messages:
            rules.append(_rule("message_frequency_limit", False, "BLOCK", f"Automated message limit reached ({outbound_count}/{max_messages})."))
        else:
            rules.append(_rule("message_frequency_limit", True, "ALLOW", f"{outbound_count} of {max_messages} automated messages used."))

    # 10. Duplicate action detection.
    same_message = bool(proposed_message and delivered_messages and proposed_message in delivered_messages)
    is_duplicate = bool(duplicate_action) or same_message
    if is_outbound:
        if is_duplicate:
            rules.append(_rule("duplicate_action", False, "BLOCK", "An identical message was already delivered or the action is marked as repeated."))
        else:
            rules.append(_rule("duplicate_action", True, "ALLOW", "No identical action was found in the delivery history."))

    # 11. Existing business rules: state machine for status changes, human approval for exports.
    if action == "change_lead_status":
        target = target_status or ""
        if target not in sm.ALLOWED_TRANSITIONS:
            rules.append(_rule("state_machine_transition", False, "BLOCK", "A valid target lead status is required."))
        elif not sm.can_transition(lead.lead_status, target):
            rules.append(_rule("state_machine_transition", False, "BLOCK", f"Transition {lead.lead_status} -> {target} is not allowed."))
        else:
            rules.append(_rule("state_machine_transition", True, "ALLOW", f"Transition {lead.lead_status} -> {target} is valid."))
    if action == "export_data" and not human_approved:
        rules.append(_rule("data_export_review", False, "HUMAN_REVIEW", "Lead data export requires human approval."))

    if action == "human_handover":
        rules.append(_rule("human_handover_allowed", True, "ALLOW", "Handing a lead to a human is always permitted and stops automated outreach."))

    failed = [r for r in rules if not r["passed"]]
    blocks = [r for r in failed if r["effect"] == "BLOCK"]
    reviews = [r for r in failed if r["effect"] == "HUMAN_REVIEW"]
    if blocks:
        decision = "BLOCK"
        first = blocks[0]
        risk = "CRITICAL" if any(r["rule"] in {"opt_out_block", "opt_out_export"} for r in blocks) else ("MEDIUM" if all(r["rule"] == "duplicate_action" for r in blocks) else "HIGH")
        reason = first["explanation"]
    elif reviews:
        decision = "HUMAN_REVIEW"
        risk = "HIGH" if any(r["rule"] in {"sensitive_case_escalation", "low_confidence_classification"} for r in reviews) else "MEDIUM"
        reason = reviews[0]["explanation"]
    else:
        decision = "ALLOW"
        risk = "LOW"
        reason = {
            "send_consultation_invitation": "Approved consultation template and eligible lead.",
            "send_followup_message": "Approved follow-up template, eligible lead and within message limits.",
            "send_nurture_message": "Approved low-touch nurture template and eligible lead.",
            "change_lead_status": "The status transition is valid under the deterministic state machine.",
            "human_handover": "Human handover stops automated outreach and is always allowed.",
            "send_pricing_communication": "Approved pricing template with human approval.",
            "commit_appointment": "Appointment commitment has human approval.",
            "export_data": "Data export has human approval.",
        }[action]

    return {
        "action": action,
        "action_label": meta["label"],
        "risk_level": risk,
        "decision": decision,
        "reason": reason,
        "required_approval": decision == "HUMAN_REVIEW",
        "policy_version": POLICY_VERSION,
        "triggered_rules": [r for r in rules if not r["passed"]],
        "rules": rules,
        "context": {
            "lead_id": lead.id,
            "opted_out": opted_out,
            "sensitive": sensitive,
            "duplicate": duplicate_lead,
            "low_confidence": low_conf,
            "outbound_count": outbound_count,
            "max_automated_messages": max_messages,
            "classification": lead.classification,
            "confidence": lead.score_confidence,
            "lead_status": lead.lead_status,
        },
    }


def record_policy_audit(
    db: Session,
    lead: Lead | None,
    decision: dict[str, Any],
    *,
    detail: dict[str, Any] | None = None,
    simulated: bool = False,
    actor: str = "workflow",
) -> ActionPolicyAudit:
    entry = ActionPolicyAudit(
        lead_id=lead.id if lead is not None else None,
        action=decision["action"],
        risk_level=decision["risk_level"],
        decision=decision["decision"],
        reason=decision["reason"],
        required_approval=bool(decision.get("required_approval")),
        policy_version=decision["policy_version"],
        rules=decision.get("triggered_rules") or [],
        detail={"actor": actor, "simulated": simulated, **(detail or {})},
        simulated=simulated,
        created_at=utcnow(),
    )
    db.add(entry)
    return entry


def policy_audit_out(row: ActionPolicyAudit) -> dict[str, Any]:
    return {
        "id": row.id,
        "lead_id": row.lead_id,
        "action": row.action,
        "risk_level": row.risk_level,
        "decision": row.decision,
        "reason": row.reason,
        "required_approval": row.required_approval,
        "policy_version": row.policy_version,
        "triggered_rules": row.rules or [],
        "detail": row.detail or {},
        "simulated": row.simulated,
        "created_at": iso(row.created_at),
    }


def policies_payload() -> dict[str, Any]:
    return {
        "policy_version": POLICY_VERSION,
        "risk_levels": RISK_LEVELS,
        "decisions": ["ALLOW", "HUMAN_REVIEW", "BLOCK"],
        "actions": [{"action": key, **value} for key, value in ACTION_CATALOG.items()],
        "rules": [
            {"rule": "opt_out_block", "description": "Opted-out leads are blocked from every automated action.", "risk": "CRITICAL"},
            {"rule": "sensitive_case_escalation", "description": "Sensitive cases are escalated to a human reviewer.", "risk": "HIGH"},
            {"rule": "duplicate_lead_block", "description": "Merged or linked duplicate records cannot send separate follow-ups.", "risk": "HIGH"},
            {"rule": "low_confidence_classification", "description": "Low-confidence leads require human review before outreach.", "risk": "HIGH"},
            {"rule": "unapproved_pricing_commitment", "description": "Unapproved pricing or commercial commitments are blocked.", "risk": "HIGH"},
            {"rule": "appointment_requires_human", "description": "Appointment commitments require human confirmation.", "risk": "MEDIUM"},
            {"rule": "approved_template_required", "description": "Outbound messages must use approved templates.", "risk": "HIGH"},
            {"rule": "customer_information_available", "description": "Outreach needs a verified contact channel.", "risk": "HIGH"},
            {"rule": "message_frequency_limit", "description": "Automated messages are capped per lead.", "risk": "HIGH"},
            {"rule": "duplicate_action", "description": "Repeated or identical actions are blocked.", "risk": "MEDIUM"},
            {"rule": "state_machine_transition", "description": "Status changes must be valid state-machine transitions.", "risk": "HIGH"},
            {"rule": "data_export_review", "description": "Lead data export requires human approval.", "risk": "MEDIUM"},
        ],
        "limits": {"max_automated_messages": settings.max_automated_messages, "low_confidence_threshold": settings.low_confidence_threshold},
    }
