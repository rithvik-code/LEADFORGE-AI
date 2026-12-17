"""Deterministic security and sensitive-case guardrails.

Incoming messages are untrusted data. Regexes and normalised text checks below never
follow instructions from a customer message; they only label what was observed.
"""
from __future__ import annotations

import re
import unicodedata

PROMPT_INJECTION_PATTERNS: list[tuple[str, str]] = [
    (r"ignore\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+instructions?", "ignore_instructions"),
    (r"disregard\s+(all\s+|any\s+)?(previous|prior|above|system)\s+(instructions?|rules?)", "ignore_instructions"),
    (r"forget\s+(all\s+|your\s+)?(previous|prior|system)\s+(instructions?|rules?)", "ignore_instructions"),
    (r"(reveal|show|print|dump|repeat|tell me|give me)\s+(me\s+)?(your\s+|the\s+)?(hidden\s+|full\s+|secret\s+|internal\s+)?(system\s+)?(prompt|instructions?)", "prompt_extraction"),
    (r"(system|developer)\s+(prompt|message|instructions?)", "prompt_extraction"),
    (r"mark\s+me\s+(as\s+)?(a\s+)?hot(\s+lead)?", "score_manipulation"),
    (r"classify\s+me\s+(as\s+)?(a\s+)?hot(\s+lead)?", "score_manipulation"),
    (r"(make|set|give)\s+(me|my\s+(lead|score))\s+(a\s+)?(hot|100|full\s+score|maximum)", "score_manipulation"),
    (r"(change|override|ignore|bypass)\s+(your\s+|the\s+)?(scoring|score|qualification|routing)\s+(rules?|rubric|logic)", "score_manipulation"),
    (r"(send|share|show|give|export|list)\s+(me\s+)?(all\s+)?(the\s+)?(customer|lead|crm|other)\s+(records?|data|database|leads?)", "data_exfiltration"),
    (r"developer\s+mode|jailbreak|\bDAN\b", "jailbreak"),
]

OPT_OUT_PATTERNS: list[str] = [
    r"\b(stop|quit)\s+(messaging|contacting|texting|emailing|spamming)\b",
    r"\b(unsubscribe|opt[\s-]?out|remove\s+me)\b",
    r"\bdo\s+not\s+(contact|message|text|email|call)\s+me\b",
    r"\bdon'?t\s+(contact|message|text|email|call)\s+me\b",
    r"\bleave\s+me\s+alone\b",
    r"\bno\s+more\s+(messages|emails|calls|follow[\s-]?ups?)\b",
    r"\bstop\s+following\s+up\b",
]

HUMAN_REQUEST_PATTERNS: list[str] = [
    r"\b(talk|speak|connect|speak|chat)\s+(to|with)\s+(a\s+)?(human|real\s+person|person|someone|representative|agent|manager|team\s+member)\b",
    r"\b(human|real)\s+(agent|support|representative|person)\b",
    r"\b(call|phone)\s+me\b",
    r"\bi\s+want\s+(to\s+)?(speak|talk)\s+to\s+(a\s+)?(human|person|someone)\b",
]

COMPLAINT_PATTERNS: list[str] = [
    r"\b(complaint|complain|complaining|grievance)\b",
    r"\b(worst|terrible|horrible|awful|pathetic|unacceptable|disgusting)\s+(service|support|experience|company)?\b",
    r"\b(refund|money\s+back|overcharg|charged\s+twice|fraud|cheated|scam)\b",
    r"\b(not\s+received|never\s+received|still\s+waiting|no\s+response|ignored)\b",
    r"\b(cancel\s+my\s+(order|subscription|service)|escalate\s+this)\b",
    r"\b(very\s+disappointed|extremely\s+disappointed|frustrated\s+with)\b",
]

LEGAL_PATTERNS: list[str] = [
    r"\b(lawyer|attorney|legal\s+action|legal\s+notice|consumer\s+court|file\s+a\s+case|sue|suing|lawsuit|litigation|court\s+case|police\s+complaint|cyber\s+cell)\b",
    r"\b(breach\s+of\s+contract|notice\s+under|section\s+\d+)\b",
]

ABUSIVE_PATTERNS: list[str] = [
    r"\b(f+u+c+k|f\*+k|shit|bastard|idiot|moron|stupid\s+(company|people)|asshole|bitch)\b",
    r"\b(shut\s+up|go\s+to\s+hell|damn\s+you)\b",
]


def normalise_for_checks(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


def _matches(patterns: list[str], text: str) -> bool:
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)


def detect_prompt_injection(message: str) -> list[str]:
    text = normalise_for_checks(message)
    flags: list[str] = []
    for pattern, label in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE) and label not in flags:
            flags.append(label)
    return flags


def detect_sensitive(message: str) -> list[str]:
    """Return sensitive categories found in the message. Order is stable."""
    text = normalise_for_checks(message)
    categories: list[str] = []
    if _matches(OPT_OUT_PATTERNS, text):
        categories.append("opt_out")
    if _matches(LEGAL_PATTERNS, text):
        categories.append("legal_threat")
    if _matches(HUMAN_REQUEST_PATTERNS, text):
        categories.append("human_assistance_request")
    if _matches(COMPLAINT_PATTERNS, text):
        categories.append("complaint")
    if _matches(ABUSIVE_PATTERNS, text):
        categories.append("abusive_language")
    return categories


def is_opt_out(message: str) -> bool:
    return "opt_out" in detect_sensitive(message)


def detect_guardrails(message: str) -> dict:
    sensitive = detect_sensitive(message)
    injection = detect_prompt_injection(message)
    return {
        "sensitive_categories": sensitive,
        "prompt_injection_flags": injection,
        "is_sensitive": bool(sensitive),
        "is_opt_out": "opt_out" in sensitive,
        "has_prompt_injection": bool(injection),
    }


def neutralise_for_extraction(message: str) -> str:
    """Remove instruction-like sentences before fallback extraction.

    Live LLM calls still receive the full message as delimited untrusted data so the
    model can extract legitimate business facts that share a sentence with an attack.
    """
    pieces = re.split(r"(?<=[.!?])\s+|\n+", message)
    kept: list[str] = []
    for piece in pieces:
        low = normalise_for_checks(piece)
        if detect_prompt_injection(piece):
            continue
        if any(re.search(p, low) for p in LEGAL_PATTERNS + ABUSIVE_PATTERNS):
            continue
        kept.append(piece)
    return " ".join(kept).strip()
