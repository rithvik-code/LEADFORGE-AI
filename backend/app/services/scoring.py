"""Deterministic, explainable hybrid scoring and calibrated confidence.

Signal weights: need 20, budget 25, timeline 20, authority 15, intent 20.
Thresholds: HOT 70-100, WARM 40-69, COLD 0-39.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.agents import rules
from app.core.config import settings
from app.core.guardrails import normalise_for_checks

HOT_THRESHOLD = 70
WARM_THRESHOLD = 40
MAX_SIGNAL_POINTS = {"need": 20, "budget": 25, "timeline": 20, "authority": 15, "intent": 20}
TOTAL_WEIGHT = 100

CURRENCY_TO_INR = {"INR": 1.0, "USD": 83.0, "EUR": 90.0, "GBP": 105.0}
TIMELINE_POINTS = {"urgent": 20, "near_term": 12, "long_term": 5, "flexible": 5, "unknown": 0}

SERVICE_NEED_SIGNALS = [
    "chatbot", "chat bot", "ai agent", "agentic", "automation", "whatsapp", "website", "web development",
    "web app", "web application", "mobile app", "android", "ios", "saas", "crm", "erp", "data analytics",
    "dashboard", "business intelligence", "power bi", "tableau", "machine learning", "computer vision",
    "nlp", "predictive", "cloud", "devops", "kubernetes", "aws", "azure", "seo", "digital marketing",
    "software", "portal", "e-commerce", "ecommerce", "api", "integration", "tech project", "technology project",
]


class ScoringError(ValueError):
    pass


@dataclass
class ScoringResult:
    score: int
    classification: str
    confidence: float
    reason: str
    signals: dict[str, int]
    human_review: bool
    human_review_reason: str | None
    evidence: list[dict[str, Any]]
    missing_fields: list[str]
    out_of_scope: bool
    timeline_bucket: str
    raw_confidence_factors: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "classification": self.classification,
            "confidence": self.confidence,
            "reason": self.reason,
            "signals": self.signals,
            "human_review": self.human_review,
            "human_review_reason": self.human_review_reason,
            "evidence": self.evidence,
            "missing_fields": self.missing_fields,
            "out_of_scope": self.out_of_scope,
            "timeline_bucket": self.timeline_bucket,
            "confidence_factors": self.raw_confidence_factors,
        }


def is_out_of_scope(message: str) -> bool:
    text = normalise_for_checks(message)
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in rules.OUT_OF_SCOPE_PATTERNS)


def _has_service_signal(need: str | None) -> bool:
    if not need:
        return False
    low = need.lower()
    return any(sig in low for sig in SERVICE_NEED_SIGNALS)


def _budget_in_inr(extraction: dict[str, Any]) -> tuple[float | None, str | None]:
    bmax = extraction.get("budget_max")
    bmin = extraction.get("budget_min")
    if bmax is None and bmin is None:
        return None, None
    value = float(bmax if bmax is not None else bmin)
    currency = (extraction.get("currency") or "INR").upper()
    rate = CURRENCY_TO_INR.get(currency)
    if rate is None:
        return value, f"Unknown currency {currency}; budget is not treated as aligned"
    return value * rate, None


def compute_confidence(
    extraction: dict[str, Any],
    signals: dict[str, int],
    *,
    message: str,
    out_of_scope: bool,
    guardrails: dict[str, Any],
    schema_valid: bool = True,
) -> tuple[float, dict[str, Any]]:
    """Observable-factor confidence, not raw LLM self-confidence.

    confidence = 0.30 + 0.35*completeness + 0.25*evidence_coverage + 0.10*valid
                 - ambiguity_penalty - sensitive_penalty - injection_penalty
    """
    need_known = bool(extraction.get("need")) and not out_of_scope
    budget_known = extraction.get("budget_min") is not None and extraction.get("budget_max") is not None
    timeline_known = bool(extraction.get("timeline")) and rules.timeline_bucket(extraction.get("timeline")) != "unknown"
    authority_known = extraction.get("decision_maker") is not None
    contact_known = bool(extraction.get("email") or extraction.get("phone"))
    completeness = sum([need_known, budget_known, timeline_known, authority_known, contact_known]) / 5.0
    positive_coverage = sum(1 for v in signals.values() if v > 0) / 5.0
    # Clear negative evidence (explicit out-of-scope or explicit disinterest) supports a
    # confident COLD decision even though no positive buying signal exists.
    message_low = (message or "").lower()
    explicit_negative = bool(out_of_scope) or (
        extraction.get("purchase_intent") == "low"
        and not extraction.get("need")
        and any(re.search(p, message_low, flags=re.IGNORECASE) for p in rules.LOW_INTENT_PATTERNS + rules.OUT_OF_SCOPE_PATTERNS)
    )
    evidence_coverage = max(positive_coverage, 0.75 if explicit_negative else 0.0)

    text = (message or "").strip()
    words = re.findall(r"[A-Za-z0-9\u0900-\u097F]+", text)
    ambiguous = False
    ambiguity_reasons: list[str] = []
    if len(words) < 5 and not explicit_negative:
        ambiguous = True
        ambiguity_reasons.append("message is shorter than five words")
    if len(words) <= 2 and not explicit_negative:
        ambiguity_reasons.append("message has almost no usable content")
    if re.search(r"\b(maybe|perhaps|not\s+sure|unsure|just\s+checking|something|somehow|etc\.?|idk|confused)\b", text, flags=re.IGNORECASE):
        ambiguous = True
        ambiguity_reasons.append("hedging or uncertainty language is present")
    if extraction.get("purchase_intent") == "high" and not need_known:
        ambiguous = True
        ambiguity_reasons.append("high intent was stated without a clear business requirement")

    contradictions: list[str] = []
    bmin, bmax = extraction.get("budget_min"), extraction.get("budget_max")
    if bmin is not None and bmax is not None and bmin > bmax:
        contradictions.append("budget minimum is greater than budget maximum")
    if extraction.get("purchase_intent") == "high" and out_of_scope:
        contradictions.append("high purchase intent conflicts with an out-of-scope request")
    if extraction.get("decision_maker") is True and re.search(r"\bneed\s+to\s+ask\s+my\s+(boss|manager|founder|father|husband|wife)\b", text, flags=re.IGNORECASE):
        contradictions.append("decision-maker claim conflicts with a request to ask someone else")

    ambiguity_penalty = 0.15 if ambiguous else 0.0
    contradiction_penalty = 0.20 if contradictions else 0.0
    sensitive_penalty = 0.25 if guardrails.get("is_sensitive") else 0.0
    injection_penalty = 0.05 if guardrails.get("has_prompt_injection") else 0.0

    raw = 0.30 + 0.35 * completeness + 0.25 * evidence_coverage + 0.10 * (1.0 if schema_valid else 0.0)
    raw -= ambiguity_penalty + contradiction_penalty + sensitive_penalty + injection_penalty
    confidence = round(max(0.05, min(0.98, raw)), 2)
    factors = {
        "completeness": round(completeness, 3),
        "evidence_coverage": round(evidence_coverage, 3),
        "positive_signal_coverage": round(positive_coverage, 3),
        "explicit_negative_evidence": explicit_negative,
        "schema_valid": schema_valid,
        "ambiguity_penalty": ambiguity_penalty,
        "contradiction_penalty": contradiction_penalty,
        "sensitive_penalty": sensitive_penalty,
        "injection_penalty": injection_penalty,
        "ambiguity_reasons": ambiguity_reasons,
        "contradictions": contradictions,
        "known_fields": {
            "need": need_known,
            "budget": budget_known,
            "timeline": timeline_known,
            "decision_maker": authority_known,
            "contact": contact_known,
        },
    }
    return confidence, factors


def score_lead(
    extraction: dict[str, Any],
    message: str,
    guardrails: dict[str, Any] | None = None,
    *,
    schema_valid: bool = True,
) -> ScoringResult:
    guardrails = guardrails or {"is_sensitive": False, "has_prompt_injection": False, "sensitive_categories": [], "prompt_injection_flags": []}
    out_of_scope = is_out_of_scope(message)
    need = extraction.get("need")
    evidence: list[dict[str, Any]] = []

    # 1) Need: 20 defined in-scope requirement, 10 vague in-scope request, 0 otherwise.
    if out_of_scope or not need:
        need_points = 0
        need_reason = "No in-scope business requirement was stated." if not out_of_scope else "Request is outside the technology-services scope."
    elif _has_service_signal(need):
        need_points = 20
        need_reason = f"Defined technology-services requirement: {need}."
    else:
        need_points = 10
        need_reason = "A general need was stated, but it is not a specific technology-services requirement."
    evidence.append({"signal": "need", "points": need_points, "max": 20, "reason": need_reason})

    # 2) Budget: 25 explicit aligned budget, 10 explicit below minimum, 0 unknown/vague.
    bmin, bmax = extraction.get("budget_min"), extraction.get("budget_max")
    budget_note = None
    if bmin is None or bmax is None:
        budget_points = 0
        budget_reason = "Budget is unknown or not confirmed; an unknown budget earns no points."
    else:
        inr_value, budget_note = _budget_in_inr(extraction)
        currency = (extraction.get("currency") or "INR").upper()
        if inr_value is None or budget_note:
            budget_points = 0
            budget_reason = budget_note or "Budget currency could not be evaluated."
        elif inr_value >= settings.min_budget_inr:
            budget_points = 25
            budget_reason = f"Explicit budget of {bmin:g}–{bmax:g} {currency} meets the minimum engagement threshold ({settings.min_budget_inr:g} INR)."
        else:
            budget_points = 10
            budget_reason = f"Explicit budget of {bmin:g}–{bmax:g} {currency} is below the minimum engagement threshold ({settings.min_budget_inr:g} INR)."
    evidence.append({"signal": "budget", "points": budget_points, "max": 25, "reason": budget_reason})

    # 3) Timeline: urgent 20, near-term (31-90 days) 12, flexible/long-term 5, unknown 0.
    timeline = extraction.get("timeline")
    bucket = rules.timeline_bucket(timeline) if timeline else "unknown"
    timeline_points = TIMELINE_POINTS.get(bucket, 0)
    timeline_reasons = {
        "urgent": f"Urgent timeline (within about 30 days): {timeline}.",
        "near_term": f"Near-term timeline (roughly 31–90 days): {timeline}.",
        "flexible": f"Flexible or open timeline: {timeline}.",
        "long_term": f"Long-term timeline (more than about 90 days): {timeline}.",
        "unknown": "Timeline is unknown; no urgency points are awarded.",
    }
    evidence.append({"signal": "timeline", "points": timeline_points, "max": 20, "reason": timeline_reasons[bucket]})

    # 4) Authority: 15 only for explicit confirmed authority. Unknown and false both earn 0.
    dm = extraction.get("decision_maker")
    if dm is True:
        authority_points = 15
        authority_reason = "The sender explicitly stated decision-making authority."
    elif dm is False:
        authority_points = 0
        authority_reason = "The sender explicitly stated they are not the final decision-maker."
    else:
        authority_points = 0
        authority_reason = "Decision-making authority is unknown; unknown authority earns no points."
    evidence.append({"signal": "authority", "points": authority_points, "max": 15, "reason": authority_reason})

    # 5) Intent: high 20, medium 10, low/unknown 0. Out-of-scope or malicious claims cannot raise it.
    intent = (extraction.get("purchase_intent") or "").lower()
    if out_of_scope:
        intent_points = 0
        intent_reason = "Out-of-scope requests cannot earn purchase-intent points."
    elif intent == "high":
        intent_points = 20
        intent_reason = "Explicit buying or start-ready language is present."
    elif intent == "medium":
        intent_points = 10
        intent_reason = "The customer expressed interest, but not a firm commitment to buy or start."
    else:
        intent_points = 0
        intent_reason = "Low or unknown purchase intent."
    evidence.append({"signal": "intent", "points": intent_points, "max": 20, "reason": intent_reason})

    signals = {
        "need": need_points,
        "budget": budget_points,
        "timeline": timeline_points,
        "authority": authority_points,
        "intent": intent_points,
    }
    # Hard validation: component scores must be within bounds and sum to the total.
    for key, value in signals.items():
        if not isinstance(value, int) or value < 0 or value > MAX_SIGNAL_POINTS[key]:
            raise ScoringError(f"Signal {key} has invalid points: {value}")
    total = sum(signals.values())
    if total < 0 or total > TOTAL_WEIGHT:
        raise ScoringError("Total score is outside 0–100")
    if total >= HOT_THRESHOLD:
        classification = "HOT"
    elif total >= WARM_THRESHOLD:
        classification = "WARM"
    else:
        classification = "COLD"
    if guardrails.get("is_sensitive"):
        classification = "SENSITIVE"

    missing = list(extraction.get("missing_fields") or [])
    for required in ("need", "budget", "timeline", "decision_maker", "contact"):
        present = {
            "need": bool(need) and not out_of_scope,
            "budget": bmin is not None and bmax is not None,
            "timeline": bool(timeline) and bucket != "unknown",
            "decision_maker": dm is not None,
            "contact": bool(extraction.get("email") or extraction.get("phone")),
        }[required]
        if not present and required not in missing:
            missing.append(required)
        if present and required in missing:
            missing.remove(required)

    confidence, factors = compute_confidence(
        extraction, signals, message=message, out_of_scope=out_of_scope, guardrails=guardrails, schema_valid=schema_valid
    )
    low_confidence = confidence < settings.low_confidence_threshold
    if guardrails.get("is_sensitive"):
        human_review = True
        review_reason = "sensitive: " + ", ".join(guardrails.get("sensitive_categories") or ["sensitive_case"])
    elif guardrails.get("has_prompt_injection"):
        human_review = True
        review_reason = "prompt_injection_guardrail"
    elif low_confidence:
        human_review = True
        review_reason = "low_confidence"
    else:
        human_review = False
        review_reason = None

    strongest = [e for e in evidence if e["points"] > 0 and e["signal"] in {"need", "budget", "timeline", "authority", "intent"}]
    gaps: list[str] = []
    if need_points < 20:
        gaps.append("a concrete technology-services requirement")
    if budget_points < 25:
        gaps.append("a confirmed budget")
    if timeline_points < 20:
        gaps.append("an urgent or clear timeline")
    if authority_points < 15:
        gaps.append("confirmed decision-making authority")
    if intent_points < 20:
        gaps.append("a firm purchase commitment")
    if classification == "SENSITIVE":
        reason = "Sensitive case detected (" + ", ".join(guardrails.get("sensitive_categories") or []) + "). Scoring is recorded for context only, and no automated sales action is allowed."
    elif total == 100:
        reason = "All five signals are evidenced: defined need, aligned budget, urgent timeline, confirmed authority and high intent."
    else:
        strong_names = ", ".join(e["signal"] for e in strongest) if strongest else "no strong signals"
        reason = f"{classification.title()} score of {total}/100. Strong evidence: {strong_names}. Gaps: {', '.join(gaps[:4]) or 'none'}."
        if not strongest:
            reason = f"{classification.title()} score of {total}/100. No scoring signal was supported by customer evidence."

    return ScoringResult(
        score=total,
        classification=classification,
        confidence=confidence,
        reason=reason,
        signals=signals,
        human_review=human_review,
        human_review_reason=review_reason,
        evidence=evidence,
        missing_fields=missing,
        out_of_scope=out_of_scope,
        timeline_bucket=bucket,
        raw_confidence_factors=factors,
    )


def confidence_band(confidence: float | None) -> str:
    if confidence is None:
        return "unknown"
    if confidence >= 0.75:
        return "high"
    if confidence >= settings.low_confidence_threshold:
        return "medium"
    return "low"
