"""Shared low-level helpers for the wardrobe services."""
from __future__ import annotations

import uuid
from typing import Any, Optional

ACCESSORY_SLOTS = frozenset({
    "ring", "earrings", "bracelet", "necklace", "watch", "head", "eyes", "hands",
    "waist", "neck", "bag", "accessory", "jewellery",
})


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None
