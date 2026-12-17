"""Human review queue endpoints."""
from __future__ import annotations

import math
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.models.entities import HumanReview, Lead
from app.schemas import ReviewListOut
from app.services.serializers import review_out

router = APIRouter(prefix="/reviews", tags=["human review"], dependencies=[Depends(require_admin)])


@router.get("", response_model=ReviewListOut, summary="List the human review queue with original AI decisions")
def list_reviews(
    db: Session = Depends(get_db),
    status: Optional[str] = Query(default=None, pattern="^(open|resolved)$"),
    reason: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict:
    query = db.query(HumanReview)
    if status:
        query = query.filter(HumanReview.review_status == status)
    if reason:
        query = query.filter(HumanReview.reason == reason)
    total = query.count()
    rows = query.order_by(HumanReview.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    lead_ids = {r.lead_id for r in rows}
    lead_map = {lead.id: lead for lead in db.query(Lead).filter(Lead.id.in_(lead_ids)).all()} if lead_ids else {}
    items = []
    for review in rows:
        item = review_out(review)
        lead = lead_map.get(review.lead_id)
        if lead is not None:
            item.update(
                {
                    "lead_name": lead.name,
                    "lead_email": lead.email,
                    "lead_company": lead.company,
                    "lead_classification": lead.classification,
                    "lead_score": lead.score,
                    "lead_status": lead.lead_status,
                    "is_synthetic": bool(lead.is_synthetic),
                }
            )
        items.append(item)
    open_count = db.query(HumanReview).filter(HumanReview.review_status == "open").count()
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)) if total else 1,
        "open_count": open_count,
    }
