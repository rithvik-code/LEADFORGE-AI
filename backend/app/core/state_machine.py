"""Deterministic lead status state machine. LLMs can never change a lead status directly."""
from __future__ import annotations

NEW = "NEW"
QUALIFYING = "QUALIFYING"
SCORED = "SCORED"
FOLLOW_UP_SENT = "FOLLOW_UP_SENT"
HANDED_OVER = "HANDED_OVER"
CLOSED = "CLOSED"
OPTED_OUT = "OPTED_OUT"
DUPLICATE = "DUPLICATE"

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    NEW: {QUALIFYING, HANDED_OVER, OPTED_OUT, DUPLICATE},
    QUALIFYING: {SCORED, HANDED_OVER, CLOSED, OPTED_OUT, DUPLICATE},
    SCORED: {QUALIFYING, SCORED, FOLLOW_UP_SENT, HANDED_OVER, CLOSED, OPTED_OUT, DUPLICATE},
    FOLLOW_UP_SENT: {QUALIFYING, SCORED, FOLLOW_UP_SENT, HANDED_OVER, CLOSED, OPTED_OUT, DUPLICATE},
    HANDED_OVER: {QUALIFYING, SCORED, FOLLOW_UP_SENT, CLOSED, OPTED_OUT, DUPLICATE},
    CLOSED: {QUALIFYING, OPTED_OUT, DUPLICATE},
    DUPLICATE: {OPTED_OUT},
    OPTED_OUT: set(),
}

STATUS_LABELS: dict[str, str] = {
    NEW: "New",
    QUALIFYING: "Qualifying",
    SCORED: "Scored",
    FOLLOW_UP_SENT: "Follow-up sent",
    HANDED_OVER: "Handed to a human",
    CLOSED: "Closed",
    OPTED_OUT: "Opted out",
    DUPLICATE: "Duplicate record",
}


class InvalidTransitionError(ValueError):
    def __init__(self, current: str, target: str):
        self.current = current
        self.target = target
        super().__init__(f"Invalid lead status transition: {current} -> {target}")


def can_transition(current: str, target: str) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, set())


def assert_transition(current: str, target: str) -> None:
    if not can_transition(current, target):
        raise InvalidTransitionError(current, target)
