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

    def to_dict(self) -> dict[str, Any]:
        """Plain-dict view of the snapshot (mirrors the gateway LunaContext)."""
        def _plain(value: Any) -> Any:
            return value.to_dict() if hasattr(value, "to_dict") else value
        return {
            "schema_version": self.schema_version,
            "user": _plain(self.user),
            "world": _plain(self.world),
            "activity": _plain(self.activity),
            "home": _plain(self.home),
            "wardrobe": _plain(self.wardrobe),
            "tryon": _plain(self.tryon),
            "jewellery": _plain(self.jewellery),
            "core": _plain(self.core),
            "memory": _plain(self.memory),
            "service_status": self.service_status,
            "workflow": self.workflow,
        }


async def build_luna_context(
    user_id: str,
    db: Any,
    wya_token: Optional[str] = None,
    include: Optional[list[str]] = None,
) -> LunaContext:
    """Build a LunaContext for one user (minimal stub)."""

    return LunaContext()