"""Wardrobe backup and restore."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ... import database
from ...services import inventory_service
from ..common import (
    MAX_TAGS,
    OCCASIONS,
    SEASONS,
    FashionSystemError,
    clean_text,
    enum_value,
    normalise_items,
    text_list,
    utcnow,
)
from .beauty import _clean_beauty_section, _clean_text_entries
from .body import _clean_proportions
from .customisation import _clean_design_fields
from .outfits import _outfit_payload, _preview, layer_map
from .search import _meta_by_item
from .support import _iso


def backup_wardrobe(db: Session, user_id: str) -> Dict[str, Any]:
    outfits = (
        db.query(database.FashionOutfitPreset)
        .filter_by(user_id=user_id)
        .order_by(database.FashionOutfitPreset.created_at.asc())
        .all()
    )
    designs = (
        db.query(database.FashionDesign)
        .filter_by(user_id=user_id)
        .order_by(database.FashionDesign.created_at.asc())
        .all()
    )
    design_ids = [row.design_id for row in designs]
    versions = (
        db.query(database.FashionDesignVersion)
        .filter(database.FashionDesignVersion.design_id.in_(design_ids))
        .order_by(database.FashionDesignVersion.design_id, database.FashionDesignVersion.version)
        .all()
        if design_ids else []
    )
    meta = db.query(database.WardrobeItemMeta).filter_by(user_id=user_id).all()
    body = db.query(database.FashionBodyProfile).filter_by(user_id=user_id).first()
    beauty = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    owned = inventory_service.list_owned_rows(db, user_id)
    return {
        "schema": 1,
        "user_id": user_id,
        "created_at": _iso(utcnow()),
        "owned_item_ids": sorted({row.item_id for row in owned}),
        "outfits": [
            {
                key: value for key, value in _outfit_payload(row).items()
                if key not in ("last_worn_at", "created_at", "updated_at")
            }
            for row in outfits
        ],
        "items_meta": [
            {
                "item_id": row.item_id, "favorite": bool(row.favorite),
                "archived": bool(row.archived), "tags": list(row.tags or []),
                "occasions": list(row.occasions or []), "seasons": list(row.seasons or []),
                "notes": row.notes, "customization": dict(row.customization or {}),
            }
            for row in meta
        ],
        "designs": [
            {
                "design_id": row.design_id, "item_id": row.item_id, "name": row.name,
                "fields": dict(row.fields or {}), "status": row.status,
                "version": int(row.version or 1), "parent_design_id": row.parent_design_id,
                "shared": bool(row.shared), "cost": int(row.cost or 0),
            }
            for row in designs
        ],
        "design_versions": [
            {
                "design_id": row.design_id, "version": int(row.version),
                "name": row.name, "fields": dict(row.fields or {}),
            }
            for row in versions
        ],
        "body": (
            {
                "proportions": dict(body.proportions or {}),
                "measurements_cm": dict(body.measurements_cm or {}),
                "shape": body.shape, "avatar_type": body.avatar_type,
                "preset": body.preset, "version": int(body.version or 1),
            } if body is not None else None
        ),
        "beauty": (
            {
                "hair": dict(beauty.hair or {}), "makeup": dict(beauty.makeup or {}),
                "nails": dict(beauty.nails or {}), "piercings": list(beauty.piercings or []),
                "tattoos": list(beauty.tattoos or []), "accessories": dict(beauty.accessories or {}),
                "presets": list(beauty.presets or []),
            } if beauty is not None else None
        ),
    }


def restore_wardrobe(db: Session, user_id: str, backup: Any) -> Dict[str, Any]:
    """Restore a backup idempotently: existing rows are kept, missing ones added."""
    if not isinstance(backup, dict) or backup.get("schema") != 1:
        raise FashionSystemError(422, "Unsupported wardrobe backup format.")
    if clean_text(backup.get("user_id"), 64) != user_id:
        raise FashionSystemError(403, "This backup belongs to another player.")
    restored = {"outfits": 0, "items_meta": 0, "designs": 0, "design_versions": 0, "body": 0, "beauty": 0}

    existing_outfits = {
        row.outfit_id for row in db.query(database.FashionOutfitPreset).filter_by(user_id=user_id).all()
    }
    for entry in backup.get("outfits") or []:
        if not isinstance(entry, dict) or not entry.get("outfit_id"):
            continue
        if entry["outfit_id"] in existing_outfits:
            continue
        items = normalise_items(entry.get("items"))
        db.add(database.FashionOutfitPreset(
            outfit_id=clean_text(entry["outfit_id"], 64),
            user_id=user_id,
            name=clean_text(entry.get("name"), 80) or "Restored outfit",
            items=items,
            layers=layer_map(items),
            tags=text_list(entry.get("tags"), MAX_TAGS),
            occasion=enum_value(entry.get("occasion"), OCCASIONS, "occasion", "everyday"),
            season=enum_value(entry.get("season"), SEASONS, "season", "all"),
            favorite=bool(entry.get("favorite")),
            archived=bool(entry.get("archived")),
            preview=_preview(items),
            version=int(entry.get("version") or 1),
        ))
        existing_outfits.add(entry["outfit_id"])
        restored["outfits"] += 1

    existing_meta = set(_meta_by_item(db, user_id))
    for entry in backup.get("items_meta") or []:
        if not isinstance(entry, dict) or not entry.get("item_id"):
            continue
        item_id = clean_text(entry["item_id"], 255)
        if item_id in existing_meta:
            continue
        db.add(database.WardrobeItemMeta(
            user_id=user_id, item_id=item_id,
            favorite=bool(entry.get("favorite")), archived=bool(entry.get("archived")),
            tags=text_list(entry.get("tags"), MAX_TAGS),
            occasions=text_list(entry.get("occasions"), MAX_TAGS),
            seasons=text_list(entry.get("seasons"), MAX_TAGS),
            notes=clean_text(entry.get("notes"), 500),
            customization=entry.get("customization") if isinstance(entry.get("customization"), dict) else {},
        ))
        existing_meta.add(item_id)
        restored["items_meta"] += 1

    existing_designs = {
        row.design_id for row in db.query(database.FashionDesign).filter_by(user_id=user_id).all()
    }
    for entry in backup.get("designs") or []:
        if not isinstance(entry, dict) or not entry.get("design_id"):
            continue
        if entry["design_id"] in existing_designs:
            continue
        design_id = clean_text(entry["design_id"], 64)
        fields = _clean_design_fields(entry.get("fields") or {})
        db.add(database.FashionDesign(
            design_id=design_id,
            user_id=user_id,
            item_id=clean_text(entry.get("item_id"), 255),
            name=clean_text(entry.get("name"), 80),
            fields=fields,
            status=clean_text(entry.get("status"), 16) or "active",
            version=int(entry.get("version") or 1),
            parent_design_id=clean_text(entry.get("parent_design_id"), 64) or None,
            shared=bool(entry.get("shared")),
            cost=int(entry.get("cost") or 0),
        ))
        existing_designs.add(design_id)
        restored["designs"] += 1

    existing_versions = {
        (row.design_id, int(row.version))
        for row in db.query(database.FashionDesignVersion).all()
    }
    for entry in backup.get("design_versions") or []:
        if not isinstance(entry, dict):
            continue
        design_id = clean_text(entry.get("design_id"), 64)
        version = int(entry.get("version") or 0)
        if design_id not in existing_designs or version <= 0 or (design_id, version) in existing_versions:
            continue
        db.add(database.FashionDesignVersion(
            design_id=design_id, version=version,
            name=clean_text(entry.get("name"), 80),
            fields=_clean_design_fields(entry.get("fields") or {}),
        ))
        existing_versions.add((design_id, version))
        restored["design_versions"] += 1

    body = backup.get("body")
    if isinstance(body, dict) and db.query(database.FashionBodyProfile).filter_by(user_id=user_id).first() is None:
        db.add(database.FashionBodyProfile(
            user_id=user_id,
            proportions=_clean_proportions(body.get("proportions"), {}),
            measurements_cm=body.get("measurements_cm") if isinstance(body.get("measurements_cm"), dict) else {},
            shape=clean_text(body.get("shape"), 24) or "balanced",
            avatar_type=clean_text(body.get("avatar_type"), 24) or "human",
            preset=clean_text(body.get("preset"), 40),
            version=int(body.get("version") or 1),
        ))
        restored["body"] = 1

    beauty = backup.get("beauty")
    if isinstance(beauty, dict) and db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first() is None:
        db.add(database.FashionBeautyProfile(
            user_id=user_id,
            hair=_clean_beauty_section("hair", beauty.get("hair")),
            makeup=_clean_beauty_section("makeup", beauty.get("makeup")),
            nails=_clean_beauty_section("nails", beauty.get("nails")),
            piercings=_clean_text_entries(beauty.get("piercings"), 10, 40),
            tattoos=_clean_text_entries(beauty.get("tattoos"), 20, 80),
            accessories=_clean_beauty_section("accessories", beauty.get("accessories")),
            presets=beauty.get("presets") if isinstance(beauty.get("presets"), list) else [],
        ))
        restored["beauty"] = 1

    db.commit()
    return {"restored": restored}
