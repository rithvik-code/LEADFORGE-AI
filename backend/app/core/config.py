"""Environment-driven configuration. No secrets are ever sent to the browser."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env", override=False)
load_dotenv(PROJECT_ROOT / "backend" / ".env", override=False)


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _float_or_none(name: str) -> float | None:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return None
    try:
        return float(raw)
    except ValueError:
        return None


@dataclass
class Settings:
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./leadforge.db"))
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "auto").lower())
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_base_url: str = field(default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini"))
    llm_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SECONDS", "30")))
    llm_max_retries: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_RETRIES", "2")))
    llm_input_cost_per_1m: float | None = field(default_factory=lambda: _float_or_none("LLM_INPUT_COST_PER_1M"))
    llm_output_cost_per_1m: float | None = field(default_factory=lambda: _float_or_none("LLM_OUTPUT_COST_PER_1M"))
    prompt_version: str = field(default_factory=lambda: os.getenv("PROMPT_VERSION", "v2"))
    low_confidence_threshold: float = field(default_factory=lambda: float(os.getenv("LOW_CONFIDENCE_THRESHOLD", "0.58")))
    min_budget_inr: float = field(default_factory=lambda: float(os.getenv("MIN_BUDGET_INR", "25000")))
    auto_send_followups: bool = field(default_factory=lambda: _bool("AUTO_SEND_FOLLOWUPS", True))
    max_automated_messages: int = field(default_factory=lambda: int(os.getenv("MAX_AUTOMATED_MESSAGES", "3")))
    max_error_retries: int = field(default_factory=lambda: int(os.getenv("MAX_ERROR_RETRIES", "3")))
    booking_url: str = field(default_factory=lambda: os.getenv("BOOKING_URL", "https://meet.example.com/leadforge-consultation"))
    admin_api_key: str = field(default_factory=lambda: os.getenv("ADMIN_API_KEY", ""))
    cors_origins: str = field(default_factory=lambda: os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"))
    langfuse_public_key: str = field(default_factory=lambda: os.getenv("LANGFUSE_PUBLIC_KEY", ""))
    langfuse_secret_key: str = field(default_factory=lambda: os.getenv("LANGFUSE_SECRET_KEY", ""))
    langfuse_host: str = field(default_factory=lambda: os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com"))
    project_root: Path = field(default_factory=lambda: PROJECT_ROOT)

    @property
    def effective_database_url(self) -> str:
        url = self.database_url
        # SQLAlchemy needs an explicit psycopg driver; Supabase and Heroku style URLs omit it.
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://"):]
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @property
    def live_llm_available(self) -> bool:
        return self.llm_provider != "deterministic" and bool(self.llm_api_key.strip())

    @property
    def active_mode(self) -> str:
        if self.live_llm_available:
            return "live"
        if self.llm_provider == "deterministic":
            return "deterministic_fallback"
        return "deterministic_fallback"

    def public_config(self) -> dict:
        return {
            "app_env": self.app_env,
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "llm_base_url": self.llm_base_url,
            "live_llm_configured": self.live_llm_available,
            "active_mode": self.active_mode,
            "prompt_version": self.prompt_version,
            "low_confidence_threshold": self.low_confidence_threshold,
            "min_budget_inr": self.min_budget_inr,
            "auto_send_followups": self.auto_send_followups,
            "max_automated_messages": self.max_automated_messages,
            "max_error_retries": self.max_error_retries,
            "booking_url": self.booking_url,
            "admin_key_required": bool(self.admin_api_key),
            "pricing_configured": self.llm_input_cost_per_1m is not None and self.llm_output_cost_per_1m is not None,
            "langfuse_configured": bool(self.langfuse_public_key and self.langfuse_secret_key),
            "database_backend": "postgresql" if self.effective_database_url.startswith("postgres") else "sqlite",
        }


settings = Settings()
