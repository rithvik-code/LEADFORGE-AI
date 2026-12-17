"""Versioned prompt loader. Prompt text lives in markdown files outside business logic."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from app.core.config import settings

PROMPT_DIR = settings.project_root / "evaluation" / "prompts"


def _parse_prompt_file(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    title_match = re.search(r"^#\s+(.+)$", raw, flags=re.MULTILINE)
    version_match = re.search(r"^-\s*Version:\s*(.+)$", raw, flags=re.MULTILINE)
    body_match = re.search(r"^##\s+Prompt\s*\n(.*?)(?=^##\s+|\Z)", raw, flags=re.MULTILINE | re.DOTALL)
    if not body_match:
        raise ValueError(f"Prompt file {path.name} has no '## Prompt' section")
    return {
        "name": path.stem,
        "title": title_match.group(1).strip() if title_match else path.stem,
        "version": version_match.group(1).strip() if version_match else path.stem.rsplit("_", 1)[-1],
        "text": body_match.group(1).strip(),
        "path": str(path),
    }


@lru_cache(maxsize=32)
def load_prompt(name: str) -> dict:
    path = PROMPT_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return _parse_prompt_file(path)


def qualification_prompt(version: str | None = None) -> dict:
    version = (version or settings.prompt_version or "v2").lower().replace("qualification_", "")
    if version not in {"v1", "v2"}:
        version = "v2"
    return load_prompt(f"qualification_{version}")


def clear_prompt_cache() -> None:
    load_prompt.cache_clear()
