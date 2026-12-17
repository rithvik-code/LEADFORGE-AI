"""Input validation and normalisation into one internal enquiry schema."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class WebsiteWebhookPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=160)
    message: str = Field(min_length=1, max_length=5000)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message must not be blank")
        return v

    @field_validator("name", "company", "phone")
    @classmethod
    def empty_to_none(cls, v: str | None) -> str | None:
        return v.strip() or None if isinstance(v, str) else v


class InstagramWebhookPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    platform_user_id: str = Field(min_length=1, max_length=160)
    username: str | None = Field(default=None, max_length=120)
    message: str = Field(min_length=1, max_length=5000)
    timestamp: datetime | None = None

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message must not be blank")
        return v


@dataclass
class NormalisedEnquiry:
    source: str
    external_id: str | None
    name: str | None
    email: str | None
    phone: str | None
    company: str | None
    message: str
    normalised_message: str
    username: str | None
    received_at: datetime
    payload_hash: str
    idempotency_key: str
    raw_payload: dict[str, Any] = field(default_factory=dict)


def clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = unicodedata.normalize("NFKC", str(value)).replace("\u200b", "").replace("\ufeff", "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None


def normalise_email(email: str | None) -> str | None:
    if not email:
        return None
    cleaned = email.strip().lower()
    return cleaned or None


def normalise_phone(phone: str | None) -> str | None:
    """Digits only. No country code is guessed because guessing can merge different people."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 7 or len(digits) > 15:
        return None
    return digits


def normalise_message(message: str) -> str:
    return clean_text(message) or ""


def normalise_name(name: str | None) -> str | None:
    cleaned = clean_text(name)
    if not cleaned:
        return None
    return " ".join(part.capitalize() for part in cleaned.split(" "))


def normalise_company(company: str | None) -> str | None:
    cleaned = clean_text(company)
    return cleaned or None


def canonical_payload_hash(payload: dict[str, Any]) -> str:
    serialisable = {}
    for key, value in payload.items():
        if isinstance(value, datetime):
            serialisable[key] = value.astimezone(timezone.utc).isoformat()
        else:
            serialisable[key] = value
    encoded = json.dumps(serialisable, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def build_enquiry(source: str, payload: dict[str, Any], idempotency_header: str | None = None) -> NormalisedEnquiry:
    """Validate and normalise either accepted source. Raises ValueError for malformed payloads."""
    if source == "website":
        parsed = WebsiteWebhookPayload.model_validate(payload)
        data = parsed.model_dump(mode="json")
        external_id = idempotency_header.strip() if idempotency_header and idempotency_header.strip() else None
        received_at = datetime.now(timezone.utc)
        name = normalise_name(data.get("name"))
        email = normalise_email(str(data["email"])) if data.get("email") else None
        phone = normalise_phone(data.get("phone"))
        company = normalise_company(data.get("company"))
        username = None
        message = data["message"]
    elif source == "instagram":
        parsed = InstagramWebhookPayload.model_validate(payload)
        data = parsed.model_dump(mode="json")
        external_id = data["platform_user_id"].strip()
        raw_timestamp = data.get("timestamp")
        if raw_timestamp:
            received_at = datetime.fromisoformat(str(raw_timestamp).replace("Z", "+00:00"))
        else:
            received_at = datetime.now(timezone.utc)
        if received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=timezone.utc)
        name = None
        email = None
        phone = None
        company = None
        username = clean_text(data.get("username"))
        message = data["message"]
    else:
        raise ValueError(f"Unsupported source: {source}")

    payload_hash = canonical_payload_hash(data)
    if idempotency_header and idempotency_header.strip():
        idem = f"{source}:header:{idempotency_header.strip()}"
    else:
        idem = f"{source}:hash:{payload_hash}"

    return NormalisedEnquiry(
        source=source,
        external_id=external_id,
        name=name,
        email=email,
        phone=phone,
        company=company,
        message=message,
        normalised_message=normalise_message(message),
        username=username,
        received_at=received_at,
        payload_hash=payload_hash,
        idempotency_key=idem,
        raw_payload=data,
    )
