"""Create tables for local development/demo. Production can use Alembic migrations."""
from __future__ import annotations

from sqlalchemy.engine import Engine

from app.database.base import Base
from app.database.session import engine
from app.core.logging_config import log_event


def init_db(target_engine: Engine | None = None) -> None:
    import app.models.entities  # noqa: F401  Ensure models are registered.

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    log_event("database_initialised", "Database tables ready", status="ok")
