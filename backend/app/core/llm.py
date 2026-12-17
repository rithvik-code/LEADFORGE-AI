"""Configurable OpenAI-compatible LLM adapter with bounded retries and usage tracking.

The deterministic fallback is NOT an LLM. Every response carries its engine_mode so
callers and reports can label fallback output honestly.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging_config import log_event


class LLMError(Exception):
    error_type = "llm_error"


class LLMTimeoutError(LLMError):
    error_type = "llm_timeout"


class LLMProviderError(LLMError):
    error_type = "llm_provider_error"


class LLMInvalidOutputError(LLMError):
    error_type = "llm_invalid_output"


class LLMUnavailableError(LLMError):
    error_type = "llm_unavailable"


@dataclass
class LLMResult:
    content: str
    model_name: str
    engine_mode: str = "live"
    latency_ms: float = 0.0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    estimated_cost: float | None = None
    attempts: int = 1
    provider: str = "openai-compatible"
    extra: dict[str, Any] = field(default_factory=dict)


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from plain text, fenced code blocks, or text with stray prose."""
    if text is None:
        raise LLMInvalidOutputError("Model returned empty content")
    raw = text.strip()
    if not raw:
        raise LLMInvalidOutputError("Model returned empty content")
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start == -1 or end <= start:
            raise LLMInvalidOutputError("Model output did not contain a JSON object")
        try:
            parsed = json.loads(raw[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMInvalidOutputError(f"Model output was not valid JSON: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise LLMInvalidOutputError("Model output must be a JSON object")
    return parsed


def _estimate_cost(prompt_tokens: int | None, completion_tokens: int | None) -> float | None:
    if prompt_tokens is None and completion_tokens is None:
        return None
    if settings.llm_input_cost_per_1m is None or settings.llm_output_cost_per_1m is None:
        return None
    return round(
        (prompt_tokens or 0) / 1_000_000 * settings.llm_input_cost_per_1m
        + (completion_tokens or 0) / 1_000_000 * settings.llm_output_cost_per_1m,
        8,
    )


def chat_completion(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.0,
    max_tokens: int = 1200,
    json_mode: bool = True,
    http_client: httpx.Client | None = None,
) -> LLMResult:
    """Call an OpenAI-compatible /chat/completions endpoint. Retries are bounded and exponential."""
    if not settings.live_llm_available:
        raise LLMUnavailableError("No LLM API key is configured; deterministic fallback must be used")

    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    max_attempts = max(1, settings.llm_max_retries + 1)
    started = time.perf_counter()
    last_error: Exception | None = None
    owns_client = http_client is None

    for attempt in range(1, max_attempts + 1):
        try:
            client = http_client or httpx.Client(timeout=httpx.Timeout(settings.llm_timeout_seconds))
            try:
                response = client.post(url, headers=headers, json=payload)
            finally:
                if owns_client:
                    client.close()

            if response.status_code in {408, 409, 425, 429} or response.status_code >= 500:
                raise LLMProviderError(f"LLM provider returned HTTP {response.status_code}")
            if response.status_code >= 400:
                # Authentication and bad-request errors are not retried.
                detail = response.text[:300]
                raise LLMProviderError(f"LLM provider rejected the request (HTTP {response.status_code}): {detail}")

            try:
                data = response.json()
                content = data["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMProviderError("LLM provider returned an unexpected response shape") from exc
            if not isinstance(content, str):
                raise LLMProviderError("LLM provider returned non-text content")

            usage = data.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens", usage.get("input_tokens"))
            completion_tokens = usage.get("completion_tokens", usage.get("output_tokens"))
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            result = LLMResult(
                content=content,
                model_name=data.get("model") or settings.llm_model,
                engine_mode="live",
                latency_ms=latency_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                estimated_cost=_estimate_cost(prompt_tokens, completion_tokens),
                attempts=attempt,
            )
            log_event(
                "llm_call_completed",
                "LLM call completed",
                status="ok",
                latency_ms=latency_ms,
                model_name=result.model_name,
            )
            return result
        except httpx.TimeoutException as exc:
            last_error = LLMTimeoutError(f"LLM request timed out after {settings.llm_timeout_seconds}s")
            last_error.__cause__ = exc
        except httpx.TransportError as exc:
            last_error = LLMProviderError(f"LLM network error: {type(exc).__name__}")
            last_error.__cause__ = exc
        except LLMError as exc:
            last_error = exc
            if not isinstance(exc, LLMProviderError) or "rejected the request" in str(exc):
                raise

        if attempt < max_attempts:
            backoff = min(0.25 * (2 ** (attempt - 1)), 2.0)
            log_event(
                "llm_retry",
                "Retrying LLM call",
                status="retrying",
                latency_ms=round(backoff * 1000, 2),
                error_type=getattr(last_error, "error_type", "llm_error"),
            )
            time.sleep(backoff)

    assert last_error is not None
    raise last_error


def llm_status() -> dict[str, Any]:
    live = settings.live_llm_available
    return {
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "base_url": settings.llm_base_url,
        "live_configured": live,
        "mode": "live" if live else "deterministic_fallback",
        "fallback_active": not live,
        "fallback_label": (
            "Live OpenAI-compatible model configured"
            if live
            else "Deterministic fallback engine active (rule-based test mode, not an LLM)"
        ),
        "timeout_seconds": settings.llm_timeout_seconds,
        "max_retries": settings.llm_max_retries,
        "pricing_configured": settings.llm_input_cost_per_1m is not None and settings.llm_output_cost_per_1m is not None,
    }
