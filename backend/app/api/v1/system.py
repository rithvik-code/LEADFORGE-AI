"""System health, error queue and bounded manual retry endpoints."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.core.config import settings
from app.database.session import get_db
from app.services.system import get_system_health, list_errors
from app.workflows.orchestrator import RetryFailedError, RetryLimitError, RetryNotSupportedError, retry_error

router = APIRouter(prefix="/system", tags=["system"], dependencies=[Depends(require_admin)])


@router.get("/health", summary="Backend, database, LLM, error-queue and latency health (no secrets)")
def health(db: Session = Depends(get_db)) -> dict:
    return get_system_health(db)


@router.get("/config", summary="Public, non-secret configuration for the Settings page")
def public_config() -> dict:
    return settings.public_config()


@router.get("/errors", summary="List error queue entries")
def errors(
    db: Session = Depends(get_db),
    status: Optional[str] = Query(default=None, pattern="^(open|retrying|resolved|abandoned)$"),
    stage: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict:
    items = list_errors(db, status=status, stage=stage, limit=limit)
    return {"items": items, "total": len(items)}


@router.post("/errors/{error_id}/retry", summary="Retry a failed qualification or delivery with bounded attempts")
def retry(error_id: int, db: Session = Depends(get_db)) -> dict:
    try:
        return retry_error(db, error_id)
    except RetryLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RetryNotSupportedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RetryFailedError as exc:
        raise HTTPException(status_code=502, detail=f"Retry failed: {exc}") from exc
