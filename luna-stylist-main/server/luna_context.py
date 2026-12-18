"""Luna context build support.

Provides :func:`build_luna_context` and the :class:`LunaContext` dataclass so that
``luna-stylist-main/server/main.py`` can import ``.luna_context`` without requiring
the full ORVYNE backend dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class LunaContext:
    """Context snapshot for Luna — minimal stand‑alone version."""

    schema_version: int = 1
    user: Any = None
    world: Any = None
    activity: Any = None
    home: Any = None
    wardrobe: Any = None
    tryon: Any = None
    jewellery: Any = None
    core: Any = None
    memory: Any = None
    service_status: dict[str, Any] = field(default_factory=dict)
    workflow: dict[str, Any] = field(default_factory=lambda: {"active": None, "history": []})


async def build_luna_context(
    user_id: str,
    db: Any,
    wya_token: Optional[str] = None,
    include: Optional[list[str]] = None,
) -> LunaContext:
    """Build a LunaContext for one user (minimal stub)."""

    return LunaContext()