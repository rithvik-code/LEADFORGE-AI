"""Shared pytest setup. Uses an isolated SQLite database and the deterministic engine."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Make backend/app importable when pytest is run from the project root.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Configure the environment BEFORE importing application modules.
_TMP_DIR = Path(tempfile.mkdtemp(prefix="leadforge_tests_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'test_leadforge.db').as_posix()}"
os.environ["LLM_PROVIDER"] = "deterministic"
os.environ["LLM_API_KEY"] = ""
os.environ["ADMIN_API_KEY"] = ""
os.environ["AUTO_SEND_FOLLOWUPS"] = "true"
os.environ["MAX_AUTOMATED_MESSAGES"] = "3"
os.environ["MAX_ERROR_RETRIES"] = "3"
os.environ["LOW_CONFIDENCE_THRESHOLD"] = "0.58"
os.environ["PROMPT_VERSION"] = "v2"
os.environ["BOOKING_URL"] = "https://meet.example.com/leadforge-consultation"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import Lead  # noqa: E402


@pytest.fixture(autouse=True)
def reset_state():
    """Fresh schema and default settings for every test."""
    settings.llm_provider = "deterministic"
    settings.llm_api_key = ""
    settings.llm_model = "gpt-4o-mini"
    settings.llm_max_retries = 2
    settings.llm_timeout_seconds = 30.0
    settings.llm_input_cost_per_1m = 0.15
    settings.llm_output_cost_per_1m = 0.60
    settings.admin_api_key = ""
    settings.auto_send_followups = True
    settings.max_automated_messages = 3
    settings.max_error_retries = 3
    settings.low_confidence_threshold = 0.58
    settings.prompt_version = "v2"
    settings.booking_url = "https://meet.example.com/leadforge-consultation"
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    app.dependency_overrides.clear()


@pytest.fixture()
def client():
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def sample_website_payload():
    return {
        "name": "Rahul Sharma",
        "email": "rahul.sharma@example.com",
        "phone": "+91 90000 00001",
        "company": "TechNova Demo",
        "message": "We need an AI chatbot for our business. Our budget is around 80000 and we want it within two weeks. I am the founder of TechNova Demo.",
    }


def lead_count(db) -> int:
    return db.query(Lead).count()
