"""Multi-signal deduplication. Weak similarity alone never merges records."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.agents import rules
from app.models.entities import Lead
from app.services.normalisation import NormalisedEnquiry, normalise_message, normalise_phone

NAME_COMPANY_THRESHOLD = 0.88
MESSAGE_WITH_CONTACT_THRESHOLD = 0.82
CANDIDATE_NAME_THRESHOLD = 0.78
CANDIDATE_COMPANY_THRESHOLD = 0.78
CANDIDATE_MESSAGE_THRESHOLD = 0.76
RECENT_SCAN_LIMIT = 500


@dataclass
class DuplicateCandidate:
    lead_id: str
    method: str
    score: float
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class DuplicateResult:
    canonical_id: str | None = None
    method: str | None = None
    score: float = 0.0
    evidence: dict[str, Any] = field(default_factory=dict)
    candidates: list[DuplicateCandidate] = field(default_factory=list)


def compare_text(value: str | None) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value).lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def similarity(a: str | None, b: str | None) -> float:
    left, right = compare_text(a), compare_text(b)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    return round(SequenceMatcher(None, left, right).ratio(), 4)


def _messages_similar(a: str | None, b: str | None) -> float:
    return similarity(normalise_message(a or ""), normalise_message(b or ""))


def _email_local(email: str | None) -> str:
    return email.split("@", 1)[0] if email and "@" in email else ""


def _phone_last4(phone: str | None) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-4:] if len(digits) >= 8 else ""


def _canonical_leads(db: Session, exclude_id: str | None = None) -> list[Lead]:
    query = db.query(Lead).filter(Lead.duplicate_of.is_(None), Lead.qualification_status != "duplicate")
    if exclude_id:
        query = query.filter(Lead.id != exclude_id)
    # A canonical lead can itself be opted out; keep it so opt-out is respected.
    return query.order_by(Lead.created_at.desc()).limit(RECENT_SCAN_LIMIT).all()


def find_duplicates(db: Session, enquiry: NormalisedEnquiry, exclude_lead_id: str | None = None) -> DuplicateResult:
    """Find a strong duplicate and weaker candidates for manual review.

    Strong rules, in priority order:
      1. Same source + same external platform identity.
      2. Exact normalised email.
      3. Exact normalised phone.
      4. Name similarity >= 0.88 AND company similarity >= 0.88 (both non-empty).
      5. A contact/name anchor (same email local part, same phone last 4 digits, or
         name similarity >= 0.86) AND message similarity >= 0.82.
    Candidate rules only surface possible matches; they never merge automatically.
    """
    leads = _canonical_leads(db, exclude_lead_id)
    # Instagram capture has no form fields. Extract obvious contacts from the message for
    # comparison only; the stored lead facts are still produced by the qualification stage.
    from_msg = rules.deterministic_extract(
        enquiry.message,
        {"name": enquiry.name, "email": enquiry.email, "phone": enquiry.phone, "company": enquiry.company},
    )
    cmp_name = enquiry.name or from_msg.get("name")
    cmp_email = (enquiry.email or from_msg.get("email") or None)
    cmp_email = cmp_email.lower() if cmp_email else None
    cmp_phone = normalise_phone(enquiry.phone or from_msg.get("phone"))
    cmp_company = enquiry.company or from_msg.get("company")
    message_sim_cache: dict[str, float] = {}

    def msg_sim(lead: Lead) -> float:
        if lead.id not in message_sim_cache:
            message_sim_cache[lead.id] = _messages_similar(lead.original_message, enquiry.normalised_message)
        return message_sim_cache[lead.id]

    # 1. External platform identity.
    if enquiry.external_id:
        for lead in leads:
            if lead.source == enquiry.source and lead.external_id and lead.external_id == enquiry.external_id:
                return DuplicateResult(
                    canonical_id=lead.id,
                    method="external_identity",
                    score=1.0,
                    evidence={"source": enquiry.source, "external_id": enquiry.external_id},
                )

    # 2. Exact email.
    if cmp_email:
        for lead in leads:
            if lead.email and lead.email.lower() == cmp_email:
                return DuplicateResult(
                    canonical_id=lead.id,
                    method="exact_email",
                    score=1.0,
                    evidence={"email_masked": cmp_email[:2] + "***@" + cmp_email.split("@", 1)[-1]},
                )

    # 3. Exact phone.
    if cmp_phone:
        for lead in leads:
            if lead.phone and re.sub(r"\D", "", lead.phone) == cmp_phone:
                return DuplicateResult(
                    canonical_id=lead.id,
                    method="exact_phone",
                    score=1.0,
                    evidence={"phone_last4": cmp_phone[-4:]},
                )

    strong: DuplicateResult | None = None
    candidates: list[DuplicateCandidate] = []

    for lead in leads:
        name_sim = similarity(lead.name, cmp_name) if lead.name and cmp_name else 0.0
        company_sim = similarity(lead.company, cmp_company) if lead.company and cmp_company else 0.0
        m_sim = msg_sim(lead)
        email_local_match = bool(cmp_email and lead.email and _email_local(cmp_email) == _email_local(lead.email))
        phone_tail_match = bool(cmp_phone and lead.phone and _phone_last4(cmp_phone) == _phone_last4(lead.phone))

        # 4. Name + company similarity.
        if name_sim >= NAME_COMPANY_THRESHOLD and company_sim >= NAME_COMPANY_THRESHOLD:
            score = round((name_sim + company_sim) / 2, 4)
            if strong is None or score > strong.score:
                strong = DuplicateResult(
                    canonical_id=lead.id,
                    method="name_and_company",
                    score=score,
                    evidence={"name_similarity": name_sim, "company_similarity": company_sim},
                )

        # 5. Contact anchor + message similarity.
        contact_anchor = ""
        if email_local_match:
            contact_anchor = "email_local_part"
        elif phone_tail_match:
            contact_anchor = "phone_last4"
        elif name_sim >= 0.86:
            contact_anchor = "name"
        if contact_anchor and m_sim >= MESSAGE_WITH_CONTACT_THRESHOLD:
            score = round(0.5 * m_sim + 0.5 * max(name_sim, 1.0 if contact_anchor in {"email_local_part", "phone_last4"} else 0.0, company_sim), 4)
            score = max(score, 0.86)
            if strong is None or score > strong.score:
                strong = DuplicateResult(
                    canonical_id=lead.id,
                    method="contact_and_message",
                    score=score,
                    evidence={"anchor": contact_anchor, "message_similarity": m_sim, "name_similarity": name_sim, "company_similarity": company_sim},
                )

        # Weak candidates for manual review only.
        candidate_score = 0.0
        candidate_reasons: dict[str, Any] = {}
        if name_sim >= CANDIDATE_NAME_THRESHOLD:
            candidate_score = max(candidate_score, name_sim)
            candidate_reasons["name_similarity"] = name_sim
        if company_sim >= CANDIDATE_COMPANY_THRESHOLD:
            candidate_score = max(candidate_score, company_sim * 0.95)
            candidate_reasons["company_similarity"] = company_sim
        if m_sim >= CANDIDATE_MESSAGE_THRESHOLD and (name_sim >= 0.5 or company_sim >= 0.5 or email_local_match or phone_tail_match):
            candidate_score = max(candidate_score, m_sim * 0.9)
            candidate_reasons["message_similarity"] = m_sim
        if candidate_score > 0 and candidate_reasons:
            candidates.append(DuplicateCandidate(lead.id, "manual_review_candidate", round(candidate_score, 4), candidate_reasons))

    if strong is not None:
        strong.candidates = sorted(candidates, key=lambda c: c.score, reverse=True)[:5]
        return strong
    return DuplicateResult(candidates=sorted(candidates, key=lambda c: c.score, reverse=True)[:5])


def canonical_for(db: Session, lead: Lead) -> Lead:
    seen: set[str] = set()
    current = lead
    while current.duplicate_of and current.duplicate_of not in seen:
        seen.add(current.id)
        parent = db.get(Lead, current.duplicate_of)
        if parent is None:
            break
        current = parent
    return current


def merge_missing_fields(canonical: Lead, enquiry: NormalisedEnquiry) -> dict[str, Any]:
    """Fill only empty canonical fields. Existing values and original messages are never overwritten."""
    from_msg = rules.deterministic_extract(
        enquiry.message,
        {"name": enquiry.name, "email": enquiry.email, "phone": enquiry.phone, "company": enquiry.company},
    )
    candidates = {
        "name": enquiry.name or from_msg.get("name"),
        "email": enquiry.email or from_msg.get("email"),
        "phone": normalise_phone(enquiry.phone or from_msg.get("phone")),
        "company": enquiry.company or from_msg.get("company"),
        "location": getattr(enquiry, "location", None) or from_msg.get("location"),
    }
    changed: dict[str, Any] = {}
    for field, new_value in candidates.items():
        old_value = getattr(canonical, field, None)
        if not old_value and new_value:
            setattr(canonical, field, new_value)
            changed[field] = new_value
    return changed


def uncertain_candidates_payload(result: DuplicateResult) -> list[dict[str, Any]]:
    return [{"lead_id": c.lead_id, "score": c.score, "evidence": c.evidence} for c in result.candidates]
