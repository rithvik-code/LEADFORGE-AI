"""PII masking helpers used in audit logs and structured logs."""
from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"(?<!\d)(\+?\d[\d\s-]{7,}\d)(?!\d)")


def mask_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain}"


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return phone
    digits = re.sub(r"\D", "", phone)
    if len(digits) <= 4:
        return "***"
    return f"***{digits[-4:]}"


def mask_name(name: str | None) -> str | None:
    if not name:
        return name
    parts = name.strip().split()
    return " ".join(p[:1] + "***" for p in parts)


def mask_text(text: str | None, limit: int = 400) -> str | None:
    if text is None:
        return None
    masked = EMAIL_RE.sub(lambda m: mask_email(m.group(0)) or "***", text)
    masked = PHONE_RE.sub(lambda m: "***" + re.sub(r"\D", "", m.group(0))[-4:], masked)
    if len(masked) > limit:
        return masked[:limit] + "…"
    return masked


def mask_input(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy safe for audit storage."""
    safe: dict[str, Any] = {}
    for key, value in (payload or {}).items():
        if key in {"email"}:
            safe[key] = mask_email(str(value)) if value else value
        elif key in {"phone"}:
            safe[key] = mask_phone(str(value)) if value else value
        elif key in {"name"}:
            safe[key] = mask_name(str(value)) if value else value
        elif key in {"message", "original_message"}:
            safe[key] = mask_text(str(value))
        elif key in {"timestamp", "source", "external_id", "platform_user_id", "username", "company"}:
            safe[key] = value
        elif isinstance(value, dict):
            safe[key] = mask_input(value)
        elif isinstance(value, list):
            safe[key] = [mask_text(str(v), 160) if isinstance(v, str) else v for v in value[:20]]
        else:
            safe[key] = value
    return safe
