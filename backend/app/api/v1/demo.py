"""Synthetic demo-data endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.services.demo import seed_demo_data

router = APIRouter(prefix="/demo", tags=["demo"], dependencies=[Depends(require_admin)])


@router.post("/seed", summary="Load clearly labelled synthetic demo scenarios through the real workflow")
def seed_demo(db: Session = Depends(get_db)) -> dict:
    return seed_demo_data(db)
