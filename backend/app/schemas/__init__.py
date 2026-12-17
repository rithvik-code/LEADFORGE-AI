"""Pydantic request and response schemas for the versioned REST API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class LeadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["website", "instagram"] = "website"
    external_id: str | None = Field(default=None, max_length=160)
    name: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=160)
    message: str = Field(min_length=1, max_length=5000)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value


class LeadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=160)
    location: str | None = Field(default=None, max_length=160)
    assigned_owner: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def at_least_one(self) -> "LeadUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        return self


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer: str = Field(min_length=1, max_length=120)
    reviewer_notes: str | None = Field(default=None, max_length=4000)
    corrected_classification: Literal["HOT", "WARM", "COLD", "SENSITIVE"] | None = None
    assign_owner: str | None = Field(default=None, max_length=120)
    takeover: bool = False
    close_lead: bool = False
    review_status: Literal["resolved", "open"] = "resolved"
    reason: str | None = Field(default=None, max_length=120)
    open_review: bool = False


class OptOutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="Customer requested opt-out", max_length=300)
    actor: str | None = Field(default=None, max_length=120)


class DuplicateResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_lead_id: str | None = None
    reviewer: str = Field(min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)


class ConversationApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer: str | None = Field(default=None, max_length=120)


class AssistantChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    page_context: str | None = Field(default=None, max_length=80)
    lead_id: str | None = Field(default=None, max_length=36)
    evaluation_run_id: int | None = None


class EvaluationRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_version: Literal["v1", "v2", "both"] = "both"
    dataset_version: str = Field(default="v1", max_length=40)


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------
class LeadOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    source: str
    external_id: str | None = None
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    location: str | None = None
    extracted_need: str | None = None
    budget_min: float | None = None
    budget_max: float | None = None
    budget_currency: str | None = None
    timeline: str | None = None
    decision_maker: bool | None = None
    purchase_intent: str | None = None
    missing_fields: list[str] = []
    score: int | None = None
    classification: str | None = None
    score_reason: str | None = None
    score_confidence: float | None = None
    confidence_band: str | None = None
    evidence_signals: list[Any] = []
    qualification_status: str | None = None
    lead_status: str | None = None
    lead_status_label: str | None = None
    assigned_owner: str | None = None
    is_opted_out: bool = False
    duplicate_of: str | None = None
    is_synthetic: bool = False
    demo_scenario: str | None = None
    language: str | None = None
    guardrail_flags: list[str] = []
    routing_action: str | None = None
    clarification_questions: list[str] = []
    clarification_status: str | None = None
    engine_mode: str | None = None
    username: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    last_activity_at: str | None = None


class ActivityOut(BaseModel):
    id: int
    lead_id: str
    activity_type: str
    description: str
    metadata: dict[str, Any] = {}
    created_at: str | None = None


class ConversationOut(BaseModel):
    id: int
    lead_id: str
    direction: str
    message: str
    message_type: str
    delivery_status: str
    approved: bool
    simulated: bool
    idempotency_key: str | None = None
    created_at: str | None = None


class ReviewOut(BaseModel):
    id: int
    lead_id: str
    reason: str
    original_classification: str | None = None
    original_score: int | None = None
    corrected_classification: str | None = None
    reviewer: str | None = None
    reviewer_notes: str | None = None
    review_status: str
    created_at: str | None = None
    resolved_at: str | None = None
    lead_name: str | None = None
    lead_email: str | None = None
    lead_company: str | None = None
    lead_classification: str | None = None
    lead_score: int | None = None
    lead_status: str | None = None
    is_synthetic: bool | None = None


class AuditOut(BaseModel):
    id: int
    lead_id: str | None = None
    run_id: int | None = None
    event_type: str
    input_snapshot: dict[str, Any] | None = None
    model_output: dict[str, Any] | None = None
    decision: str | None = None
    action_taken: str | None = None
    model_name: str | None = None
    prompt_version: str | None = None
    latency_ms: float | None = None
    error_details: str | None = None
    created_at: str | None = None


class LeadDetailOut(LeadOut):
    original_message: str | None = None
    normalised_message: str | None = None
    activities: list[ActivityOut] = []
    conversations: list[ConversationOut] = []
    reviews: list[ReviewOut] = []
    audit_logs: list[AuditOut] = []


class LeadListOut(BaseModel):
    items: list[LeadOut]
    total: int
    page: int
    page_size: int
    pages: int
    filters: dict[str, Any] = {}


class StageOut(BaseModel):
    name: str
    label: str | None = None
    status: str
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: float | None = None
    detail: dict[str, Any] = {}


class WorkflowOut(BaseModel):
    id: int
    lead_id: str | None = None
    correlation_id: str
    source: str
    status: str
    current_stage: str | None = None
    engine_mode: str | None = None
    prompt_version: str | None = None
    model_name: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: float | None = None
    error: str | None = None
    output: dict[str, Any] = {}
    stages: list[StageOut] = []


class WorkflowListOut(BaseModel):
    items: list[WorkflowOut]
    total: int
    page: int
    page_size: int
    pages: int
    stage_overview: list[dict[str, Any]] = []


class IngestResponse(BaseModel):
    duplicate_webhook: bool = False
    outcome: str
    message: str
    lead: LeadOut | None = None
    workflow: WorkflowOut | None = None
    duplicate_of: str | None = None
    duplicate_lead_id: str | None = None
    dedup_method: str | None = None
    match_score: float | None = None


class ErrorOut(BaseModel):
    id: int
    lead_id: str | None = None
    run_id: int | None = None
    stage: str
    error_type: str
    error_message: str
    retry_count: int
    status: str
    created_at: str | None = None
    resolved_at: str | None = None


class EvaluationOut(BaseModel):
    id: int
    dataset_version: str
    prompt_version: str
    model_name: str
    engine_mode: str
    latency: float | None = None
    estimated_cost: float | None = None
    created_at: str | None = None
    metrics: dict[str, Any] = {}
    confusion_matrix: dict[str, Any] = {}


class EvaluationRunListOut(BaseModel):
    items: list[EvaluationOut]
    total: int


class DashboardOut(BaseModel):
    total_leads: int
    hot_leads: int
    warm_leads: int
    cold_leads: int
    sensitive_leads: int
    unscored_leads: int
    pending_human_reviews: int
    follow_ups_sent: int
    duplicate_detections: int
    synthetic_leads: int
    captured_leads: int
    pipeline: dict[str, int]
    distribution: list[dict[str, Any]]
    recent_leads: list[LeadOut]
    activity_feed: list[dict[str, Any]]
    workflow_health: dict[str, Any]
    evaluation_summary: dict[str, Any] | None = None
    engine_mode: str
    engine_mode_label: str
    llm_live_configured: bool
    fallback_active: bool
    generated_at: str


class ConversationListOut(BaseModel):
    items: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
    pages: int


class PaginatedOut(BaseModel):
    items: list[Any]
    total: int
    page: int = 1
    page_size: int = 50
    pages: int = 1


class ReviewListOut(PaginatedOut):
    open_count: int = 0
