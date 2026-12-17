"""Dashboard, activities and conversation endpoints."""
from __future__ import annotations

import math
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.models.entities import Activity, Conversation, Lead
from app.schemas import (
    ConversationApproveRequest,
    ConversationListOut,
    DashboardOut,
    PaginatedOut,
)
from app.services.actions import (
    ActionError,
    ConversationNotApprovedError,
    DeliveryError,
    OptOutBlockedError,
    approve_conversation,
    simulate_send_conversation,
)
from app.services.dashboard import get_dashboard_summary
from app.services.serializers import activity_out, conversation_out

router = APIRouter(tags=["dashboard"], dependencies=[Depends(require_admin)])


@router.get("/dashboard/summary", response_model=DashboardOut, summary="Live dashboard aggregates computed from the database")
def dashboard_summary(db: Session = Depends(get_db)) -> dict:
    return get_dashboard_summary(db)


@router.get("/activities", response_model=PaginatedOut, summary="Audit-linked lead activity feed")
def list_activities(
    db: Session = Depends(get_db),
    lead_id: Optional[str] = None,
    activity_type: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict:
    query = db.query(Activity)
    if lead_id:
        query = query.filter(Activity.lead_id == lead_id)
    if activity_type:
        query = query.filter(Activity.activity_type == activity_type)
    total = query.count()
    rows = query.order_by(Activity.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    lead_ids = {a.lead_id for a in rows}
    lead_map = {lead.id: lead for lead in db.query(Lead).filter(Lead.id.in_(lead_ids)).all()} if lead_ids else {}
    items = []
    for activity in rows:
        item = activity_out(activity)
        lead = lead_map.get(activity.lead_id)
        item["lead_name"] = lead.name if lead else None
        item["lead_company"] = lead.company if lead else None
        item["classification"] = lead.classification if lead else None
        item["is_synthetic"] = bool(lead.is_synthetic) if lead else False
        items.append(item)
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": max(1, math.ceil(total / page_size)) if total else 1}


@router.get("/conversations", response_model=ConversationListOut, summary="Conversation history with delivery and opt-out state")
def list_conversations(
    db: Session = Depends(get_db),
    lead_id: Optional[str] = None,
    direction: Optional[str] = Query(default=None, pattern="^(inbound|outbound)$"),
    delivery_status: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict:
    query = db.query(Conversation)
    if lead_id:
        query = query.filter(Conversation.lead_id == lead_id)
    if direction:
        query = query.filter(Conversation.direction == direction)
    if delivery_status:
        query = query.filter(Conversation.delivery_status == delivery_status)
    total = query.count()
    rows = query.order_by(Conversation.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    lead_ids = {c.lead_id for c in rows}
    lead_map = {lead.id: lead for lead in db.query(Lead).filter(Lead.id.in_(lead_ids)).all()} if lead_ids else {}
    items = []
    for conv in rows:
        item = conversation_out(conv)
        lead = lead_map.get(conv.lead_id)
        if lead is not None:
            item.update(
                {
                    "lead_name": lead.name,
                    "lead_email": lead.email,
                    "lead_company": lead.company,
                    "lead_classification": lead.classification,
                    "lead_status": lead.lead_status,
                    "is_opted_out": lead.is_opted_out,
                    "assigned_owner": lead.assigned_owner,
                    "is_synthetic": bool(lead.is_synthetic),
                }
            )
        items.append(item)
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": max(1, math.ceil(total / page_size)) if total else 1}


@router.post("/conversations/{conversation_id}/approve", summary="Approve an outbound conversation before sending")
def approve(
    conversation_id: int,
    payload: ConversationApproveRequest = Body(default=ConversationApproveRequest()),
    db: Session = Depends(get_db),
) -> dict:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    try:
        conv = approve_conversation(db, conv, reviewer=payload.reviewer)
    except ActionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"conversation": conversation_out(conv), "message": "Outbound message approved. Approval alone does not send it; use simulated send."}


@router.post("/conversations/{conversation_id}/simulate-send", summary="Simulate sending an approved outbound conversation")
def simulate_send(
    conversation_id: int,
    payload: dict | None = Body(default=None),
    db: Session = Depends(get_db),
) -> dict:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    try:
        conv = simulate_send_conversation(db, conv)
    except ConversationNotApprovedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OptOutBlockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DeliveryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ActionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    lead = db.get(Lead, conv.lead_id)
    return {
        "conversation": conversation_out(conv),
        "lead_status": lead.lead_status if lead else None,
        "message": "Simulated send recorded. No real customer was contacted."
        if conv.simulated
        else "Delivery adapter reported a successful send.",
    }
