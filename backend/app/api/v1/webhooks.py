"""Public webhook endpoints for the two supported capture sources."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas import IngestResponse
from app.services.normalisation import InstagramWebhookPayload, WebsiteWebhookPayload
from app.workflows.orchestrator import ingest_enquiry

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post(
    "/website",
    response_model=IngestResponse,
    status_code=201,
    summary="Capture a website enquiry",
    description="Validates the form payload, normalises it, and runs the full Capture → Audit workflow. Repeated payloads are idempotent. The optional Idempotency-Key header overrides payload-hash idempotency.",
)
def website_webhook(
    payload: WebsiteWebhookPayload,
    response: Response,
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    x_prompt_version: Optional[str] = Header(default=None, alias="X-Prompt-Version"),
) -> dict:
    result = ingest_enquiry(
        db,
        "website",
        payload.model_dump(mode="json"),
        idempotency_header=idempotency_key,
        prompt_version=x_prompt_version,
    )
    if result.get("duplicate_webhook") or (result.get("workflow") or {}).get("status") == "failed":
        response.status_code = 200
    return result


@router.post(
    "/instagram",
    response_model=IngestResponse,
    status_code=201,
    summary="Capture an Instagram-style message",
    description="Simulator-compatible endpoint with the same contract a Meta webhook adapter could call. The platform_user_id is stored as the external identity for deduplication.",
)
def instagram_webhook(
    payload: InstagramWebhookPayload,
    response: Response,
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    x_prompt_version: Optional[str] = Header(default=None, alias="X-Prompt-Version"),
) -> dict:
    result = ingest_enquiry(
        db,
        "instagram",
        payload.model_dump(mode="json"),
        idempotency_header=idempotency_key,
        prompt_version=x_prompt_version,
    )
    if result.get("duplicate_webhook") or (result.get("workflow") or {}).get("status") == "failed":
        response.status_code = 200
    return result
