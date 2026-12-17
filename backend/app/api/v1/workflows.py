"""Workflow monitor endpoints."""
from __future__ import annotations

import math
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.models.entities import ErrorQueue, Lead, WorkflowRun
from app.schemas import WorkflowListOut, WorkflowOut
from app.services.serializers import error_out, workflow_out
from app.workflows.orchestrator import STAGE_DEFS

router = APIRouter(prefix="/workflows", tags=["workflows"], dependencies=[Depends(require_admin)])


@router.get("", response_model=WorkflowListOut, summary="List workflow runs and aggregate stage state")
def list_workflows(
    db: Session = Depends(get_db),
    status: Optional[str] = Query(default=None, pattern="^(running|completed|failed)$"),
    source: Optional[str] = Query(default=None, pattern="^(website|instagram)$"),
    lead_id: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> dict:
    query = db.query(WorkflowRun)
    if status:
        query = query.filter(WorkflowRun.status == status)
    if source:
        query = query.filter(WorkflowRun.source == source)
    if lead_id:
        query = query.filter(WorkflowRun.lead_id == lead_id)
    total = query.count()
    rows = query.order_by(WorkflowRun.id.desc()).offset((page - 1) * page_size).limit(page_size).all()

    # Stage overview is computed from the most recent 200 runs (all matching filters).
    recent = query.order_by(WorkflowRun.id.desc()).limit(200).all()
    overview: list[dict] = []
    for name, label in STAGE_DEFS:
        counts = {"completed": 0, "running": 0, "failed": 0, "pending": 0, "skipped": 0, "retried": 0}
        for run in recent:
            stage = next((s for s in (run.stages or []) if s.get("name") == name), None)
            if stage:
                st = stage.get("status", "pending")
                counts[st] = counts.get(st, 0) + 1
                if (stage.get("detail") or {}).get("retried"):
                    counts["retried"] += 1
            else:
                counts["pending"] += 1
        overview.append({"name": name, "label": label, "counts": counts, "total": len(recent)})

    return {
        "items": [workflow_out(run, include_stages=False) for run in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)) if total else 1,
        "stage_overview": overview,
    }


@router.get("/{workflow_id}", response_model=WorkflowOut, summary="Inspect one workflow run and its stage details")
def get_workflow(workflow_id: int, db: Session = Depends(get_db)) -> dict:
    run = db.get(WorkflowRun, workflow_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    return workflow_out(run)
