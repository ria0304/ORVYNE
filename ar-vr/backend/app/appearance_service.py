"""Canonical appearance resolver.

One function turns the durable avatar + equipped outfit records into the
single render spec used by the local avatar, remote players and presence.
Consumers must not rebuild appearance from separate wardrobe/catalogue copies.

The resolver is read-only and never invents ownership: gateway-owned items
report their real ownership flag; WYA/custom items are marked ``external``
until the WYA path migrates.
"""
from __future__ import annotations

from typing import Any

from . import database, inventory_service

SLOT_ATTACHMENT = {
    "top": "torso",
    "outer": "torso",
    "dress": "torso",
    "bottom": "legs",
    "shoes": "feet",
    "bag": "hand",
    "necklace": "neck",
    "ring": "finger",
    "earrings": "ears",
    "bracelet": "wrist",
}

_SLOT_ORDER = ("outer", "dress", "top", "bottom", "shoes", "bag",
               "necklace", "ring", "earrings", "bracelet")


def _gateway_item_id(item_id: Any, metadata: Any) -> str | None:
    meta = metadata if isinstance(metadata, dict) else {}
    product_id = str(meta.get("mall_product_id") or "").strip()
    if product_id:
        return f"mall:{product_id}"
    raw = str(item_id or "").strip()
    if raw.startswith("mall:"):
        return raw
    return None


def _resolve_item(db: Any, user_id: str, row: database.AvatarEquippedItems) -> dict[str, Any]:
    metadata = dict(row.detail or {}) if isinstance(row.detail, dict) else {}
    gateway_id = _gateway_item_id(row.item_id, metadata)
    if gateway_id:
        ownership = "gateway"
        owned = inventory_service.owns(db, user_id, gateway_id)
    else:
        ownership = "external"
        owned = None
    return {
        "slot": row.slot,
        "attachment": SLOT_ATTACHMENT.get(str(row.slot), "torso"),
        "source": row.source,
        "item_id": row.item_id,
        "name": row.name,
        "category": row.category,
        "color": row.color,
        "preview_url": row.preview_url,
        "asset_url": row.asset_url,
        "metadata": metadata,
        "ownership": ownership,
        "owned": owned,
    }


def resolve_appearance(db: Any, user_id: str) -> dict[str, Any]:
    """Return the canonical appearance spec for one user.

    Avatar spec stays in ``avatar_profiles`` (the avatar owner); this resolver
    reads it and the equipped rows and emits one consistent render model.
    """
    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    rows = db.query(database.AvatarEquippedItems).filter_by(user_id=user_id).all()
    rows.sort(key=lambda row: (_SLOT_ORDER.index(row.slot) if row.slot in _SLOT_ORDER else len(_SLOT_ORDER), row.id or 0))
    items = [_resolve_item(db, user_id, row) for row in rows]
    return {
        "user_id": user_id,
        "avatar": {
            "display_name": getattr(profile, "display_name", "") or "",
            "avatar_type": getattr(profile, "avatar_type", "human") or "human",
            "primary_color": getattr(profile, "primary_color", "") or "",
            "secondary_color": getattr(profile, "secondary_color", "") or "",
            "model_spec": getattr(profile, "model_spec", None),
            "model_format": getattr(profile, "model_format", None),
        } if profile is not None else None,
        "items": items,
        "slots": {item["slot"]: item for item in items},
        "saved": bool(items),
    }
