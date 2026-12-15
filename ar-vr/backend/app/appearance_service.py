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

from . import avatar_generation, database, inventory_service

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


_PREFIXED_OWNERSHIP = ("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:")


def _gateway_item_id(item_id: Any, metadata: Any) -> str | None:
    meta = metadata if isinstance(metadata, dict) else {}
    raw = str(item_id or "").strip()
    if raw.startswith(_PREFIXED_OWNERSHIP):
        return raw
    product_id = str(meta.get("mall_product_id") or meta.get("product_id") or "").strip()
    if product_id:
        return product_id if product_id.startswith(_PREFIXED_OWNERSHIP) else f"mall:{product_id}"
    return None


def _resolve_item(db: Any, user_id: str, row: database.AvatarEquippedItems) -> dict[str, Any]:
    metadata = dict(row.detail or {}) if isinstance(row.detail, dict) else {}
    gateway_id = _gateway_item_id(row.item_id, metadata)
    if gateway_id:
        ownership = "gateway"
        owned = inventory_service.owns(db, user_id, gateway_id)
    elif str(row.item_id or "").strip() and inventory_service.owns(db, user_id, str(row.item_id).strip()):
        # Bare ids the adapters mirrored (e.g. WYA scans) still resolve
        # against the unified record instead of staying "external".
        ownership = "gateway"
        owned = True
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


def _avatar_payload(profile: database.AvatarProfiles | None) -> dict[str, Any]:
    """Same shape as ``GET /api/identity/avatar`` so the client parses one way."""
    if profile is None:
        return {
            "saved": False, "display_name": "", "avatar_type": "human",
            "primary_color": "#6c5ce7", "secondary_color": "#a29bfe",
            "full_body_image": None, "has_full_body_image": False,
            "model_spec": None, "generation_status": "none",
            "model_format": avatar_generation.MODEL_FORMAT, "generated_at": None,
        }
    spec = avatar_generation.normalize_spec(profile.model_spec)
    return {
        "saved": True,
        "display_name": profile.display_name,
        "avatar_type": profile.avatar_type,
        "primary_color": profile.primary_color,
        "secondary_color": profile.secondary_color,
        "full_body_image": profile.full_body_image,
        "has_full_body_image": bool(profile.full_body_image),
        "model_spec": spec,
        "generation_status": profile.generation_status or ("ready" if spec else "none"),
        "model_format": profile.model_format or avatar_generation.MODEL_FORMAT,
        "generated_at": profile.generated_at.isoformat() if getattr(profile, "generated_at", None) else None,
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
        "avatar": _avatar_payload(profile),
        "items": items,
        "slots": {item["slot"]: item for item in items},
        "saved": bool(items),
    }
