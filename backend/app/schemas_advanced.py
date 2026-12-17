"""Pydantic request/response schemas for the advanced intelligence endpoints."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ExperimentOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")

    need: str | None = Field(default=None, max_length=500)
    budget_min: float | None = Field(default=None, ge=0, le=10_000_000_000)
    budget_max: float | None = Field(default=None, ge=0, le=10_000_000_000)
    budget_currency: str | None = Field(default=None, max_length=8)
    timeline: str | None = Field(default=None, max_length=160)
    decision_maker: bool | None = None
    purchase_intent: Literal["high", "medium", "low"] | None = None
    currency: str | None = Field(default=None, max_length=8)

    @field_validator("budget_currency", "currency")
    @classmethod
    def upper_currency(cls, v: str | None) -> str | None:
        return v.upper() if v else None


class ExperimentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=160)
    overrides: ExperimentOverrides = Field(default_factory=ExperimentOverrides)
    created_by: str | None = Field(default=None, max_length=120)


class ConversationContinueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=5000)
    simulate_send: bool = True
    takeover: bool = False
    actor: str | None = Field(default=None, max_length=120)

    @field_validator("message")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message must not be blank")
        return v


class IdentityReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer: str = Field(min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)


class IdentityMergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_lead_id: str = Field(min_length=1, max_length=36)
    target_lead_id: str = Field(min_length=1, max_length=36)
    reviewer: str = Field(min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)


class ActionSimulateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lead_id: str = Field(min_length=1, max_length=36)
    action: Literal[
        "send_consultation_invitation",
        "send_followup_message",
        "send_nurture_message",
        "change_lead_status",
        "human_handover",
        "send_pricing_communication",
        "commit_appointment",
        "export_data",
    ]
    message_type: str | None = Field(default=None, max_length=60)
    approved_template: bool = True
    human_approved: bool = False
    proposed_message: str | None = Field(default=None, max_length=5000)
    duplicate_action: bool = False
    target_status: str | None = Field(default=None, max_length=32)


class ActionSimulateResponse(BaseModel):
    action: str
    action_label: str
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    decision: Literal["ALLOW", "HUMAN_REVIEW", "BLOCK"]
    reason: str
    required_approval: bool
    policy_version: str
    triggered_rules: list[dict[str, Any]] = []
    rules: list[dict[str, Any]] = []
    context: dict[str, Any] = {}
    simulated: bool = True
    notice: str = "Simulation only. No action was executed and the lead was not modified."
