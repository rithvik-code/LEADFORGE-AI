"""Lead inbox, detail, scoring, qualification, review, opt-out and duplicate endpoints."""
from __future__ import annotations

import math
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.models.entities import Activity, AuditLog, Conversation, HumanReview, Lead
from app.schemas import (
    DuplicateResolveRequest,
    IngestResponse,
    LeadCreate,
    LeadDetailOut,
    LeadListOut,
    LeadOut,
    LeadUpdate,
    OptOutRequest,
    ReviewRequest,
)
from app.services import lead_operations
from app.services.actions import ActionError
from app.services.serializers import activity_out, audit_out, conversation_out, lead_detail, lead_summary, review_out
from app.workflows.orchestrator import ingest_enquiry

router = APIRouter(prefix="/leads", tags=["leads"], dependencies=[Depends(require_admin)])


def _get_lead_or_404(db: Session, lead_id: str) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


def _detail(db: Session, lead: Lead) -> dict:
    activities = db.query(Activity).filter_by(lead_id=lead.id).order_by(Activity.id.desc()).all()
    conversations = db.query(Conversation).filter_by(lead_id=lead.id).order_by(Conversation.id.asc()).all()
    reviews = db.query(HumanReview).filter_by(lead_id=lead.id).order_by(HumanReview.id.desc()).all()
    audits = db.query(AuditLog).filter_by(lead_id=lead.id).order_by(AuditLog.id.desc()).limit(150).all()
    return lead_detail(lead, activities, conversations, reviews, audits)


@router.get("", response_model=LeadListOut, summary="List, search, filter and sort leads")
def list_leads(
    db: Session = Depends(get_db),
    search: Optional[str] = Query(default=None, max_length=200),
    classification: Optional[Literal["HOT", "WARM", "COLD", "SENSITIVE"]] = None,
    status: Optional[Literal["NEW", "QUALIFYING", "SCORED", "FOLLOW_UP_SENT", "HANDED_OVER", "CLOSED", "OPTED_OUT", "DUPLICATE"]] = None,
    source: Optional[Literal["website", "instagram"]] = None,
    synthetic: Optional[bool] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: Literal["created_at", "updated_at", "last_activity_at", "score"] = "created_at",
    sort_dir: Literal["asc", "desc"] = "desc",
) -> dict:
    query = db.query(Lead)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Lead.name.ilike(pattern),
                Lead.email.ilike(pattern),
                Lead.phone.ilike(pattern),
                Lead.company.ilike(pattern),
                Lead.original_message.ilike(pattern),
                Lead.extracted_need.ilike(pattern),
                Lead.id.ilike(pattern),
            )
        )
    if classification:
        query = query.filter(Lead.classification == classification)
    if status:
        query = query.filter(Lead.lead_status == status)
    if source:
        query = query.filter(Lead.source == source)
    if synthetic is not None:
        query = query.filter(Lead.is_synthetic.is_(synthetic))

    total = query.count()
    column = getattr(Lead, sort_by)
    order = column.asc() if sort_dir == "asc" else column.desc()
    # Stable secondary ordering keeps pagination deterministic.
    rows = query.order_by(order, Lead.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    pages = max(1, math.ceil(total / page_size)) if total else 1
    return {
        "items": [lead_summary(lead) for lead in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "filters": {
            "search": search,
            "classification": classification,
            "status": status,
            "source": source,
            "synthetic": synthetic,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        },
    }


@router.post("", response_model=IngestResponse, status_code=201, summary="Create and process a lead through the workflow")
def create_lead(payload: LeadCreate, response: Response, db: Session = Depends(get_db)) -> dict:
    if payload.source == "instagram":
        data = {
            "platform_user_id": payload.external_id or f"api_{uuid.uuid4().hex[:16]}",
            "username": None,
            "message": payload.message,
        }
    else:
        data = {
            "name": payload.name,
            "email": str(payload.email) if payload.email else None,
            "phone": payload.phone,
            "company": payload.company,
            "message": payload.message,
        }
    result = ingest_enquiry(db, payload.source, data, idempotency_header=payload.external_id if payload.source == "instagram" else None)
    if result.get("duplicate_webhook") or (result.get("workflow") or {}).get("status") == "failed":
        response.status_code = 200
    return result


@router.get("/{lead_id}", response_model=LeadDetailOut, summary="Get lead detail with activities, conversations, reviews and audit logs")
def get_lead(lead_id: str, db: Session = Depends(get_db)) -> dict:
    return _detail(db, _get_lead_or_404(db, lead_id))


@router.patch("/{lead_id}", response_model=LeadOut, summary="Update editable contact fields or owner")
def patch_lead(lead_id: str, payload: LeadUpdate, db: Session = Depends(get_db)) -> dict:
    lead = _get_lead_or_404(db, lead_id)
    updates = payload.model_dump(exclude_unset=True)
    lead = lead_operations.update_lead_fields(db, lead, updates, actor="api")
    return lead_summary(lead)


@router.post("/{lead_id}/qualify", response_model=IngestResponse, summary="Re-run the full qualification workflow for an existing lead")
def qualify_lead(lead_id: str, db: Session = Depends(get_db)) -> dict:
    lead = _get_lead_or_404(db, lead_id)
    try:
        return lead_operations.requalify_lead(db, lead)
    except lead_operations.LeadOperationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{lead_id}/score", summary="Recompute the deterministic score from stored extracted facts")
def score_lead(lead_id: str, db: Session = Depends(get_db)) -> dict:
    lead = _get_lead_or_404(db, lead_id)
    try:
        return lead_operations.rescore_lead(db, lead)
    except lead_operations.LeadOperationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{lead_id}/review", response_model=LeadDetailOut, summary="Record a human review, correction, ownership and takeover")
def review_lead(lead_id: str, payload: ReviewRequest, db: Session = Depends(get_db)) -> dict:
    lead = _get_lead_or_404(db, lead_id)
    try:
        return lead_operations.human_review_lead(db, lead, payload.model_dump())
    except lead_operations.LeadOperationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{lead_id}/opt-out", response_model=LeadOut, summary="Record an opt-out and block every automated message")
def opt_out_lead(lead_id: str, payload: OptOutRequest, db: Session = Depends(get_db)) -> dict:
    lead = _get_lead_or_404(db, lead_id)
    try:
        lead = lead_operations.opt_out_lead(db, lead, reason=payload.reason, actor=payload.actor)
    except lead_operations.LeadOperationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return lead_summary(lead)


@router.post("/{lead_id}/resolve-duplicate", response_model=LeadDetailOut, summary="Manually link or unlink an uncertain duplicate")
def resolve_duplicate(lead_id: str, payload: DuplicateResolveRequest, db: Session = Depends(get_db)) -> dict:
    lead = _get_lead_or_404(db, lead_id)
    try:
        return lead_operations.resolve_duplicate_lead(db, lead, payload.model_dump())
    except lead_operations.LeadOperationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
