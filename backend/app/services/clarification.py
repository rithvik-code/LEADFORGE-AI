"""Constrained clarification templates. At most two questions per cycle."""
from __future__ import annotations

# Approved templates. The same templates are documented in evaluation/prompts/clarification_v1.md.
CLARIFICATION_TEMPLATES: dict[str, str] = {
    "need": "What would you like help with, and what should the solution do?",
    "budget": "Do you have an approximate budget range for this project?",
    "timeline": "When would you ideally like this solution implemented?",
    "decision_maker": "Will you be involved in the final decision for this project?",
    "contact": "What is the best email address or phone number to reach you on?",
}
QUESTION_PRIORITY = ["need", "budget", "timeline", "decision_maker", "contact"]
MAX_CLARIFICATION_QUESTIONS = 2


def build_clarification_questions(missing_fields: list[str]) -> list[str]:
    questions: list[str] = []
    for field in QUESTION_PRIORITY:
        if field in missing_fields and field in CLARIFICATION_TEMPLATES:
            questions.append(CLARIFICATION_TEMPLATES[field])
        if len(questions) >= MAX_CLARIFICATION_QUESTIONS:
            break
    return questions


def merge_questions(*groups: list[str]) -> list[str]:
    seen: set[str] = set()
    merged: list[str] = []
    for group in groups:
        for q in group:
            if q and q not in seen:
                seen.add(q)
                merged.append(q)
    return merged[:MAX_CLARIFICATION_QUESTIONS]
