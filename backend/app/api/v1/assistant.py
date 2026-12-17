"""Contextual AI help assistant endpoint. API keys never leave the backend."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.schemas import AssistantChatRequest
from app.services.assistant import assistant_chat

router = APIRouter(prefix="/assistant", tags=["assistant"], dependencies=[Depends(require_admin)])


@router.post("/chat", summary="Ask FORGE ASSISTANT about the current page, lead, evaluation or system health")
def chat(payload: AssistantChatRequest, db: Session = Depends(get_db)) -> dict:
    return assistant_chat(db, payload.model_dump())
