"""Canonical appearance resolver.

One function turns the durable avatar + equipped outfit records into the
single render spec used by the local avatar, remote players and presence.
Consumers must not rebuild appearance from separate wardrobe/catalogue copies.

The resolver is read-only and never invents ownership: inventory-backed
items report their real ownership flag (``owned`` False after a transfer
away, so the item stops rendering as equipped in presence); bare
WYA/custom ids with no inventory row are marked ``external`` with
``owned=None``. Every spec carries a content ``version`` hash that changes
iff the rendered appearance changes.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .. import database
from ..avatar import generation as avatar_generation
from . import inventory_service

SLOT_ATTACHMENT = {
    "base": "torso",
    "top": "torso",
    "outer": "torso",
    "dress": "torso",
    "bottom": "legs",
    "shoes": "feet",
    "bag": "hand",
    "waist": "waist",
    "neck": "neck",
    "necklace": "neck",
    "ring": "finger",
    "earrings": "ears",
    "bracelet": "wrist",
    "watch": "wrist",
    "head": "head",
    "eyes": "face",
    "hands": "hands",
    "accessory": "torso",
}

_SLOT_ORDER = ("base", "outer", "dress", "top", "bottom", "waist", "neck", "hands",
               "head", "eyes", "jewellery", "bag", "necklace", "ring", "earrings",
               "bracelet", "watch", "shoes", "accessory")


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


def _presence_kind(category: Any, slot: Any) -> str:
    """Mirror the client's garmentKind() mapping for presence outfit pieces."""
    text = f"{category or ''} {slot or ''}".lower()
    if any(word in text for word in ("shoe", "sneaker", "boot", "heel", "sandal", "loafer")):
        return "shoes"
    if any(word in text for word in ("bag", "purse", "backpack", "clutch", "tote")):
        return "bag"
    if any(word in text for word in (
        "necklace", "ring", "earring", "watch", "bracelet", "jewel", "accessor",
        "scarf", "belt", "hat", "cap",
    )):
        return "accessory"
    if any(word in text for word in ("dress", "gown", "jumpsuit", "romper")):
        return "dress"
    if "skirt" in text:
        return "skirt"
    if any(word in text for word in (
        "pant", "jean", "trouser", "chino", "short", "legging", "bottom", "jogger",
    )):
        return "bottom"
    if any(word in text for word in (
        "jacket", "coat", "blazer", "outer", "cardigan", "hoodie", "parka",
    )):
        return "outer"
    return "top"


def _color_int(value: Any, default: int) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value & 0xFFFFFF
    text = str(value or "").strip()
    if text.startswith("#") and len(text) == 7:
        try:
            return int(text[1:], 16)
        except ValueError:
            return default
    return default


def presence_avatar(db: Any, user_id: str) -> dict[str, Any]:
    """Project the canonical appearance into the presence wire shape.

    Remote players must see the durable server-side identity — never a
    client-asserted avatar. The result still passes through
    ``presence.sanitize_avatar`` at the hub boundary.
    """
    spec = resolve_appearance(db, user_id)
    avatar = spec["avatar"]
    outfit = []
    for item in spec["items"]:
        # Unowned gateway items are not rendered on the remote rig either.
        if item.get("ownership") == "gateway" and item.get("owned") is False:
            continue
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        piece: dict[str, Any] = {
            "kind": _presence_kind(item.get("category"), item.get("slot")),
            "slot": item.get("slot"),
            "name": item.get("name") or "",
            "color": item.get("color") or "",
            "image_url": item.get("preview_url") or "",
            "asset_url": item.get("asset_url") or "",
        }
        fabric = metadata.get("fabric")
        if fabric:
            piece["fabric"] = fabric
        ease = metadata.get("easeMetres", metadata.get("ease_metres", metadata.get("ease")))
        if isinstance(ease, (int, float)) and not isinstance(ease, bool):
            piece["easeMetres"] = ease
        outfit.append(piece)
    return {
        "type": avatar.get("avatar_type") or "human",
        "primary": _color_int(avatar.get("primary_color"), 0x6C5CE7),
        "secondary": _color_int(avatar.get("secondary_color"), 0xA29BFE),
        "modelSpec": avatar.get("model_spec"),
        "appearanceVersion": spec.get("version"),
        "outfit": outfit,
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
    avatar = _avatar_payload(profile)
    # Content version: changes iff the rendered appearance changes, so
    # clients/presence can cache and invalidate by comparing versions
    # instead of trusting wall-clock timestamps.
    version_material = {
        "avatar": {key: avatar.get(key) for key in (
            "avatar_type", "primary_color", "secondary_color", "model_spec",
        )},
        "items": [
            {key: item.get(key) for key in (
                "slot", "item_id", "source", "category", "color",
                "preview_url", "asset_url", "owned",
            )}
            for item in items
        ],
    }
    digest = hashlib.sha256(
        json.dumps(version_material, sort_keys=True, default=str).encode("utf-8", "ignore")
    ).hexdigest()[:16]
    return {
        "user_id": user_id,
        "avatar": avatar,
        "items": items,
        "slots": {item["slot"]: item for item in items},
        "saved": bool(items),
        "version": digest,
    }
