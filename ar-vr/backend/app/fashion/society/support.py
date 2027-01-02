"""Shared low-level helpers for the society services."""
from __future__ import annotations

import hashlib
import uuid
from typing import Any, Optional


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _day(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _digest(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)
