"""Shared API dependencies."""
from __future__ import annotations

import secrets
from typing import Optional

from fastapi import Header, HTTPException

from app.core.config import settings


def require_admin(x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key")) -> None:
    """Protect administrative endpoints when ADMIN_API_KEY is configured.

    If ADMIN_API_KEY is empty, the local development/demo API is open. Public webhook
    endpoints never require the admin key because external platforms call them.
    """
    expected = settings.admin_api_key
    if not expected:
        return
    if not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="A valid X-Admin-Key header is required for this endpoint.")
