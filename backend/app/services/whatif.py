"""What-if simulator. Reuses the single deterministic scoring service; never mutates the lead."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.guardrails import detect_guardrails
from app.models.entities import Lead, LeadExperiment
from app.services.clarification import CLARIFICATION_TEMPLATES
from app.services.scoring import score_lead

HYPOTHETICAL_DISCLAIMER = "HYPOTHETICAL SIMULATION ONLY. The original lead was not modified and no hypothetical score was saved as an actual score."

ALLOWED_OVERRIDES = {
    "need",
    "budget_min",
    "budget_max",
    "budget_currency",
    "currency",
    "timeline",
    "decision_maker",
    "purchase_intent",
}

HINGLISH_QUESTIONS = {
    "need": "Aap kis process ko AI se automate karna chahte hain?",
    "budget": "Is project ke liye approximate budget kitna soch rahe hain?",
    "timeline": "Aap is solution ko kab tak implement karna chahte hain?",
    "decision_maker": "Kya final decision aap hi lenge is project par?",
    "contact": "Aapko contact karne ke liye best email ya phone number kya hai?",
}


class SimulationError(ValueError):
    pass


def lead_extraction(lead: Lead) -> dict[str, Any]:
    """The real stored facts of the lead, in the scoring extraction shape."""
    return {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "location": lead.location,
        "need": lead.extracted_need,
        "budget_min": lead.budget_min,
        "budget_max": lead.budget_max,
        "currency": lead.budget_currency or ("INR" if lead.budget_min is not None else None),
        "timeline": lead.timeline,
        "decision_maker": lead.decision_maker,
        "purchase_intent": lead.purchase_intent,
        "missing_fields": list(lead.missing_fields or []),
        "language": lead.language,
        "evidence": list(lead.extraction_evidence or []),
    }


def _validate_overrides(overrides: dict[str, Any]) -> dict[str, Any]:
    unknown = set(overrides) - ALLOWED_OVERRIDES
    if unknown:
        raise SimulationError(f"Unsupported hypothetical field(s): {', '.join(sorted(unknown))}")
    clean: dict[str, Any] = {}
    for key, value in overrides.items():
        if key in {"budget_min", "budget_max"} and value is not None:
            try:
                value = float(value)
            except (TypeError, ValueError) as exc:
                raise SimulationError(f"{key} must be a number") from exc
            if value < 0 or value > 10_000_000_000:
                raise SimulationError(f"{key} is out of range")
        if key == "decision_maker" and value is not None and not isinstance(value, bool):
            raise SimulationError("decision_maker must be true, false or null")
        if key == "purchase_intent" and value not in (None, "high", "medium", "low"):
            raise SimulationError("purchase_intent must be high, medium, low or null")
        if key in {"need", "timeline", "currency", "budget_currency"} and value is not None:
            if not isinstance(value, str):
                raise SimulationError(f"{key} must be text")
            value = value.strip() or None
        clean[key] = value
    if "currency" in clean and "budget_currency" not in clean:
        clean["budget_currency"] = clean.pop("currency")
    return clean


def apply_overrides(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    data = dict(base)
    for key, value in overrides.items():
        if key == "currency":
            key = "budget_currency"
        data[key] = value
    bmin, bmax = data.get("budget_min"), data.get("budget_max")
    if bmin is not None and bmax is None:
        data["budget_max"] = bmin
    if bmax is not None and bmin is None:
        data["budget_min"] = bmax
    if data.get("budget_min") is None:
        data["currency"] = None
    elif not data.get("currency"):
        data["currency"] = "INR"
    # Keep missing_fields consistent with the hypothetical facts.
    missing = []
    if not data.get("need"):
        missing.append("need")
    if data.get("budget_min") is None or data.get("budget_max") is None:
        missing.append("budget")
    if not data.get("timeline"):
        missing.append("timeline")
    if data.get("decision_maker") is None:
        missing.append("decision_maker")
    if not data.get("email") and not data.get("phone"):
        missing.append("contact")
    data["missing_fields"] = missing
    return data


def _score(lead: Lead, extraction: dict[str, Any], guardrails: dict[str, Any]):
    message = lead.normalised_message or lead.original_message
    return score_lead(extraction, message, guardrails, schema_valid=True)


def simulate(db: Session, lead: Lead, overrides: dict[str, Any]) -> dict[str, Any]:
    """Score a hypothetical version of the lead without touching the stored record."""
    clean = _validate_overrides(overrides)
    base = lead_extraction(lead)
    message = lead.normalised_message or lead.original_message
    guardrails = detect_guardrails(message)
    original = _score(lead, base, guardrails)
    hypothetical_extraction = apply_overrides(base, clean)
    hypo = _score(lead, hypothetical_extraction, guardrails)

    changed_signals = []
    for signal, item in zip(original.signals.keys(), original.evidence):
        new_points = hypo.signals.get(signal, 0)
        if new_points != item["points"]:
            changed_signals.append(
                {
                    "signal": signal,
                    "original_points": item["points"],
                    "hypothetical_points": new_points,
                    "max": item["max"],
                    "explanation": next((e["reason"] for e in hypo.evidence if e["signal"] == signal), ""),
                }
            )

    return {
        "hypothetical": True,
        "disclaimer": HYPOTHETICAL_DISCLAIMER,
        "lead_id": lead.id,
        "overrides": clean,
        "original": {
            "score": lead.score if lead.score is not None else original.score,
            "classification": lead.classification if lead.classification is not None else original.classification,
            "confidence": lead.score_confidence if lead.score_confidence is not None else original.confidence,
            "confidence_band": _band(lead.score_confidence if lead.score_confidence is not None else original.confidence),
            "signals": original.signals,
            "missing_fields": original.missing_fields,
        },
        "hypothetical_result": {
            "score": hypo.score,
            "classification": hypo.classification,
            "confidence": hypo.confidence,
            "confidence_band": _band(hypo.confidence),
            "signals": hypo.signals,
            "missing_fields": hypo.missing_fields,
            "reason": hypo.reason,
            "human_review_recommended": hypo.human_review,
            "human_review_reason": hypo.human_review_reason,
            "confidence_factors": hypo.raw_confidence_factors,
        },
        "score_delta": hypo.score - original.score,
        "confidence_delta": round(hypo.confidence - original.confidence, 2),
        "changed_signals": changed_signals,
        "scoring_explanation": hypo.evidence,
        "missing_information": [
            field for field in ("need", "budget", "timeline", "decision_maker", "contact") if field in hypo.missing_fields
        ],
        "engine": {"method": "deterministic_rubric", "weights": {"need": 20, "budget": 25, "timeline": 20, "authority": 15, "intent": 20}},
    }


def _band(confidence: float | None) -> str:
    if confidence is None:
        return "unknown"
    if confidence >= 0.75:
        return "high"
    if confidence >= settings.low_confidence_threshold:
        return "medium"
    return "low"


# Candidate hypothetical values for each unknown field, strongest realistic value first.
SENSITIVITY_CANDIDATES: list[tuple[str, Any, str]] = [
    ("decision_maker", True, "Decision-maker confirmed"),
    ("budget", {"budget_min": 100000, "budget_max": 100000, "budget_currency": "INR"}, "Budget confirmed above minimum threshold"),
    ("timeline", "within two weeks", "Urgent timeline (within two weeks)"),
    ("need", "AI automation solution", "Defined technology requirement"),
    ("contact", {"email": "lead@example.com"}, "Contact details provided"),
]


def sensitivity(db: Session, lead: Lead) -> dict[str, Any]:
    """Rank what is unknown by its potential impact on the deterministic score."""
    base = lead_extraction(lead)
    message = lead.normalised_message or lead.original_message
    guardrails = detect_guardrails(message)
    baseline = _score(lead, base, guardrails)
    missing = set(lead.missing_fields or [])
    candidates = []
    for field, value, label in SENSITIVITY_CANDIDATES:
        key = "budget" if isinstance(value, dict) and "budget_min" in value else field
        is_unknown = key in missing or (key == "decision_maker" and lead.decision_maker is None) or (key == "budget" and lead.budget_min is None)
        if not is_unknown:
            continue
        overrides = value if isinstance(value, dict) else {field: value}
        try:
            hypo = _score(lead, apply_overrides(base, _validate_overrides(overrides)), guardrails)
        except SimulationError:
            continue
        candidates.append(
            {
                "field": key,
                "label": label,
                "hypothetical_value": value,
                "potential_score_gain": hypo.score - baseline.score,
                "potential_confidence_gain": round(hypo.confidence - baseline.confidence, 2),
                "resulting_score": hypo.score,
                "resulting_classification": hypo.classification,
            }
        )
    candidates.sort(key=lambda c: (c["potential_score_gain"], c["potential_confidence_gain"]), reverse=True)
    return {
        "hypothetical": True,
        "disclaimer": HYPOTHETICAL_DISCLAIMER,
        "lead_id": lead.id,
        "baseline_score": baseline.score,
        "baseline_classification": baseline.classification,
        "candidates": candidates,
    }


def question_language(lead: Lead) -> str:
    lang = (lead.language or "English").lower()
    return "hinglish" if lang in {"hinglish", "hindi"} else "english"


def next_best_question(db: Session, lead: Lead) -> dict[str, Any]:
    language = question_language(lead)
    analysis = sensitivity(db, lead)
    candidates = analysis["candidates"]
    if not candidates:
        return {
            "lead_id": lead.id,
            "sufficient_information": True,
            "question": None,
            "field": None,
            "language": language,
            "potential_score_gain": 0,
            "potential_confidence_gain": 0.0,
            "rationale": "No critical qualification fields are missing. Stop asking questions.",
        }
    best = candidates[0]
    field = best["field"]
    question = HINGLISH_QUESTIONS[field] if language == "hinglish" else CLARIFICATION_TEMPLATES[field]
    rationale = (
        f"{best['label']} is unknown. Confirming it could raise the deterministic score by up to "
        f"{best['potential_score_gain']} points (to {best['resulting_score']}/100, {best['resulting_classification']})."
    )
    return {
        "lead_id": lead.id,
        "sufficient_information": False,
        "question": question,
        "field": field,
        "language": language,
        "potential_score_gain": best["potential_score_gain"],
        "potential_confidence_gain": best["potential_confidence_gain"],
        "rationale": rationale,
        "ranked_gaps": candidates,
        "hypothetical": True,
    }


def experiment_out(e: LeadExperiment) -> dict[str, Any]:
    from app.core.time_utils import iso

    return {
        "id": e.id,
        "lead_id": e.lead_id,
        "name": e.name,
        "overrides": e.overrides or {},
        "original_score": e.original_score,
        "original_classification": e.original_classification,
        "hypothetical_score": e.hypothetical_score,
        "hypothetical_classification": e.hypothetical_classification,
        "result": e.result or {},
        "created_by": e.created_by,
        "created_at": iso(e.created_at),
        "hypothetical": True,
    }


def save_experiment(db: Session, lead: Lead, name: str, overrides: dict[str, Any], created_by: str = "reviewer") -> LeadExperiment:
    result = simulate(db, lead, overrides)
    experiment = LeadExperiment(
        lead_id=lead.id,
        name=name,
        overrides=result["overrides"],
        original_score=result["original"]["score"],
        original_classification=result["original"]["classification"],
        hypothetical_score=result["hypothetical_result"]["score"],
        hypothetical_classification=result["hypothetical_result"]["classification"],
        result=result,
        created_by=created_by,
    )
    db.add(experiment)
    db.commit()
    db.refresh(experiment)
    return experiment
