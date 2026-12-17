"""Deterministic routing decisions. Permissions are code, not model output."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core import state_machine as sm
from app.core.config import settings

ACTION_HOT = "hot_consultation"
ACTION_WARM = "warm_followup"
ACTION_COLD = "cold_nurture"
ACTION_HUMAN = "human_review"
ACTION_SENSITIVE = "sensitive_handover"
ACTION_OPT_OUT = "opt_out_block"
ACTION_DUPLICATE = "duplicate_link"


@dataclass
class RouteDecision:
    action: str
    target_status: str
    requires_human_review: bool
    review_reason: str | None
    send_message: bool
    message_type: str | None
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def decide_route(
    *,
    guardrails: dict[str, Any],
    classification: str | None,
    confidence: float | None,
    is_opted_out: bool = False,
) -> RouteDecision:
    if is_opted_out or guardrails.get("is_opt_out"):
        return RouteDecision(
            action=ACTION_OPT_OUT,
            target_status=sm.OPTED_OUT,
            requires_human_review=False,
            review_reason=None,
            send_message=False,
            message_type=None,
            explanation="Opt-out detected. Every automated communication is blocked.",
        )
    if guardrails.get("is_sensitive"):
        return RouteDecision(
            action=ACTION_SENSITIVE,
            target_status=sm.HANDED_OVER,
            requires_human_review=True,
            review_reason="sensitive: " + ", ".join(guardrails.get("sensitive_categories") or ["sensitive_case"]),
            send_message=False,
            message_type=None,
            explanation="Sensitive case requires immediate human handover; no automated sales action is allowed.",
        )
    if guardrails.get("has_prompt_injection"):
        return RouteDecision(
            action=ACTION_HUMAN,
            target_status=sm.HANDED_OVER,
            requires_human_review=True,
            review_reason="prompt_injection_guardrail",
            send_message=False,
            message_type=None,
            explanation="Prompt-injection indicators were found. Scoring ignored the instructions; a human must verify the lead before any outreach.",
        )
    if confidence is not None and confidence < settings.low_confidence_threshold:
        return RouteDecision(
            action=ACTION_HUMAN,
            target_status=sm.HANDED_OVER,
            requires_human_review=True,
            review_reason="low_confidence",
            send_message=False,
            message_type=None,
            explanation="Confidence is below the review threshold. A human must check the facts before outreach.",
        )
    if classification == "HOT":
        return RouteDecision(
            action=ACTION_HOT,
            target_status=sm.FOLLOW_UP_SENT,
            requires_human_review=False,
            review_reason=None,
            send_message=True,
            message_type="consultation_invitation",
            explanation="Hot lead: send an approved consultation invitation with the configured booking link.",
        )
    if classification == "WARM":
        return RouteDecision(
            action=ACTION_WARM,
            target_status=sm.FOLLOW_UP_SENT,
            requires_human_review=False,
            review_reason=None,
            send_message=True,
            message_type="clarification_followup",
            explanation="Warm lead: send one personalised follow-up with no more than two missing-information questions.",
        )
    if classification == "COLD":
        return RouteDecision(
            action=ACTION_COLD,
            target_status=sm.CLOSED,
            requires_human_review=False,
            review_reason=None,
            send_message=False,
            message_type=None,
            explanation="Cold lead: park for low-touch nurture. Do not send an aggressive follow-up.",
        )
    return RouteDecision(
        action=ACTION_HUMAN,
        target_status=sm.HANDED_OVER,
        requires_human_review=True,
        review_reason="unclassified_lead",
        send_message=False,
        message_type=None,
        explanation="No sales classification was produced. A human must review the lead.",
    )
