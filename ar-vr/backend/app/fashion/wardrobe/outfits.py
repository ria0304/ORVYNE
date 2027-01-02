"""Outfit presets: validation, persistence, sharing and wear history."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from ... import database
from ...services import inventory_service
from ..common import (
    LAYER_ORDER,
    MAX_OUTFITS,
    MAX_TAGS,
    OCCASIONS,
    PAIRED_SLOTS,
    SEASONS,
    FashionSystemError,
    clean_text,
    enum_value,
    normalise_items,
    text_list,
    utcnow,
)
from .body import fit_quality, get_body_profile
from .rating import rate_outfit
from .support import ACCESSORY_SLOTS, _iso, _new_id

_CORE_LAYERS = ("base", "top", "bottom", "dress", "outer", "shoes")


_GATEWAY_PREFIXES = ("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:")


_OUTFIT_SORTS = ("recent", "oldest", "name", "most_worn", "favorite")


def _outfit_payload(row: database.FashionOutfitPreset) -> Dict[str, Any]:
    return {
        "outfit_id": row.outfit_id,
        "name": row.name,
        "items": list(row.items or []),
        "layers": dict(row.layers or {}),
        "tags": list(row.tags or []),
        "occasion": row.occasion,
        "season": row.season,
        "favorite": bool(row.favorite),
        "archived": bool(row.archived),
        "shared": bool(row.shared),
        "source_outfit_id": row.source_outfit_id,
        "preview": dict(row.preview or {}),
        "wear_count": int(row.wear_count or 0),
        "last_worn_at": _iso(row.last_worn_at),
        "version": int(row.version or 1),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _outfit_row(db: Session, user_id: str, outfit_id: str) -> database.FashionOutfitPreset:
    row = (
        db.query(database.FashionOutfitPreset)
        .filter_by(user_id=user_id, outfit_id=outfit_id)
        .first()
    )
    if row is None:
        raise FashionSystemError(404, "Outfit not found")
    return row


def layer_map(items: Sequence[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Group item ids by layer in canonical wear order (innermost first)."""
    grouped: Dict[str, List[str]] = {}
    for item in items:
        layer = item.get("layer") or "accessory"
        grouped.setdefault(layer, []).append(item["item_id"])
    ordered: Dict[str, List[str]] = {}
    for layer in LAYER_ORDER:
        if layer in grouped:
            ordered[layer] = grouped.pop(layer)
    ordered.update(grouped)
    return ordered


def _ownership_gaps(db: Session, user_id: str, items: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    gaps: List[Dict[str, str]] = []
    for item in items:
        item_id = item["item_id"]
        if item_id.startswith(_GATEWAY_PREFIXES) and not inventory_service.owns(db, user_id, item_id):
            gaps.append({"item_id": item_id, "name": item.get("name") or "That item"})
    return gaps


def validate_outfit(
    db: Session,
    user_id: str,
    items: Any,
) -> Dict[str, Any]:
    """Validate layers, slot conflicts, dress exclusivity and ownership.

    Returns a report instead of raising for compatibility problems so the UI
    can show what is wrong before saving; malformed item documents still raise.
    """
    normalised = normalise_items(items)
    errors: List[str] = []
    warnings: List[str] = []

    seen: Dict[str, int] = {}
    for item in normalised:
        seen[item["item_id"]] = seen.get(item["item_id"], 0) + 1
    for item_id, count in seen.items():
        item = next(entry for entry in normalised if entry["item_id"] == item_id)
        if count > 1 and item["slot"] not in PAIRED_SLOTS:
            errors.append(f"{item['name'] or item_id} is included more than once.")
        elif count > 1:
            sides = [entry.get("side") for entry in normalised if entry["item_id"] == item_id]
            if len(set(sides)) != len(sides) or any(side in ("", "both") for side in sides):
                errors.append(f"{item['name'] or item_id} needs distinct left/right sides to be worn twice.")

    slots: Dict[str, List[Dict[str, Any]]] = {}
    for item in normalised:
        slots.setdefault(item["slot"], []).append(item)
    for slot, entries in slots.items():
        if len(entries) > 1 and slot not in PAIRED_SLOTS:
            errors.append(f"Only one {slot} item can be worn at a time.")
        if slot in PAIRED_SLOTS and len(entries) > 2:
            errors.append(f"A {slot} slot holds at most two items (left and right).")
        if slot in PAIRED_SLOTS and len(entries) == 2:
            sides = [entry.get("side") or "" for entry in entries]
            if len(set(sides)) != 2 or any(side in ("", "both") for side in sides):
                errors.append(f"Two {slot} items need distinct left/right sides.")

    has_dress = "dress" in slots
    if has_dress and ("top" in slots or "bottom" in slots):
        errors.append("A dress cannot be worn with a separate top or bottom.")

    core = [item for item in normalised if item["layer"] in _CORE_LAYERS]
    order_index = {layer: index for index, layer in enumerate(LAYER_ORDER)}
    seen_layers: List[str] = []
    for item in core:
        layer = item["layer"]
        if layer in seen_layers:
            warnings.append(f"Two {layer} layers are stacked; check the order in 3D.")
        elif seen_layers and order_index.get(layer, 0) < order_index.get(seen_layers[-1], 0):
            warnings.append(
                f"{item['name'] or item['item_id']} is layered inside {seen_layers[-1]}; "
                "check that the inner piece should be visible."
            )
        seen_layers.append(layer)

    if not has_dress and not ("top" in slots and "bottom" in slots):
        warnings.append("No complete core outfit yet: add a dress or a top with a bottom.")
    if "shoes" not in slots:
        warnings.append("No footwear selected.")
    accessory_count = sum(len(entries) for slot, entries in slots.items() if slot in ACCESSORY_SLOTS)
    if accessory_count > 6:
        warnings.append("Many accessories at once can clip; consider removing one or two.")

    gaps = _ownership_gaps(db, user_id, normalised)
    for gap in gaps:
        errors.append(f"{gap['name']} is not in your inventory yet. Buy it first to wear it.")

    return {
        "compatible": not errors,
        "errors": errors,
        "warnings": warnings,
        "missing_ownership": gaps,
        "layers": layer_map(normalised),
        "slots": {slot: [entry["item_id"] for entry in entries] for slot, entries in slots.items()},
        "item_count": len(normalised),
    }


def _preview(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    colours = sorted({item["color"] for item in items if item.get("color")})
    fabrics = sorted({item["fabric"] for item in items if item.get("fabric")})
    return {
        "item_count": len(items),
        "categories": sorted({item["category"] for item in items}),
        "colours": colours,
        "fabrics": fabrics,
        "silhouette": "dress" if any(item["slot"] == "dress" for item in items) else "separates",
        "has_outerwear": any(item["layer"] == "outer" for item in items),
    }


def create_outfit(
    db: Session,
    user_id: str,
    *,
    name: Any,
    items: Any,
    tags: Any = None,
    occasion: Any = "everyday",
    season: Any = "all",
) -> Dict[str, Any]:
    count = db.query(database.FashionOutfitPreset).filter_by(user_id=user_id, archived=False).count()
    if count >= MAX_OUTFITS:
        raise FashionSystemError(409, f"Your wardrobe holds at most {MAX_OUTFITS} active outfits.")
    label = clean_text(name, 80)
    if not label:
        raise FashionSystemError(422, "An outfit needs a name.")
    normalised = normalise_items(items)
    if not normalised:
        raise FashionSystemError(422, "An outfit needs at least one item.")
    report = validate_outfit(db, user_id, normalised)
    if not report["compatible"]:
        raise FashionSystemError(422, " ".join(report["errors"]))
    row = database.FashionOutfitPreset(
        outfit_id=_new_id("fit"),
        user_id=user_id,
        name=label,
        items=normalised,
        layers=report["layers"],
        tags=text_list(tags, MAX_TAGS),
        occasion=enum_value(occasion, OCCASIONS, "occasion", "everyday"),
        season=enum_value(season, SEASONS, "season", "all"),
        preview=_preview(normalised),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _outfit_payload(row)


def list_outfits(
    db: Session,
    user_id: str,
    *,
    query: str = "",
    occasion: Optional[str] = None,
    season: Optional[str] = None,
    tag: Optional[str] = None,
    favorite: Optional[bool] = None,
    archived: Optional[bool] = False,
    sort: str = "recent",
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    sort = sort if sort in _OUTFIT_SORTS else "recent"
    q = db.query(database.FashionOutfitPreset).filter_by(user_id=user_id)
    if archived is not None:
        q = q.filter_by(archived=bool(archived))
    if favorite is not None:
        q = q.filter_by(favorite=bool(favorite))
    if occasion:
        q = q.filter_by(occasion=enum_value(occasion, OCCASIONS, "occasion", "everyday"))
    if season:
        q = q.filter_by(season=enum_value(season, SEASONS, "season", "all"))
    if sort == "recent":
        q = q.order_by(database.FashionOutfitPreset.updated_at.desc())
    elif sort == "oldest":
        q = q.order_by(database.FashionOutfitPreset.updated_at.asc())
    elif sort == "name":
        q = q.order_by(database.FashionOutfitPreset.name.asc())
    elif sort == "most_worn":
        q = q.order_by(database.FashionOutfitPreset.wear_count.desc())
    elif sort == "favorite":
        q = q.order_by(database.FashionOutfitPreset.favorite.desc(), database.FashionOutfitPreset.updated_at.desc())
    rows = q.all()

    needle = clean_text(query, 80).lower()
    tag_needle = clean_text(tag, 40).lower()

    def _matches(row: database.FashionOutfitPreset) -> bool:
        if tag_needle and tag_needle not in {str(entry).lower() for entry in (row.tags or [])}:
            return False
        if not needle:
            return True
        haystack = " ".join([row.name, row.occasion, row.season, " ".join(row.tags or [])]).lower()
        haystack += " " + " ".join(str(item.get("name", "")) for item in (row.items or []))
        return needle in haystack

    filtered = [row for row in rows if _matches(row)]
    total = len(filtered)
    page = filtered[offset:offset + max(1, min(limit, 100))]
    return {
        "outfits": [_outfit_payload(row) for row in page],
        "total": total,
        "limit": limit,
        "offset": offset,
        "sort": sort,
    }


def get_outfit(db: Session, user_id: str, outfit_id: str) -> Dict[str, Any]:
    return _outfit_payload(_outfit_row(db, user_id, outfit_id))


def update_outfit(db: Session, user_id: str, outfit_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    row = _outfit_row(db, user_id, outfit_id)
    changed = False
    if "name" in fields and fields["name"] is not None:
        label = clean_text(fields["name"], 80)
        if not label:
            raise FashionSystemError(422, "An outfit needs a name.")
        row.name = label
        changed = True
    if "items" in fields and fields["items"] is not None:
        normalised = normalise_items(fields["items"])
        report = validate_outfit(db, user_id, normalised)
        if not report["compatible"]:
            raise FashionSystemError(422, " ".join(report["errors"]))
        row.items = normalised
        row.layers = report["layers"]
        row.preview = _preview(normalised)
        changed = True
    if "tags" in fields and fields["tags"] is not None:
        row.tags = text_list(fields["tags"], MAX_TAGS)
        changed = True
    if "occasion" in fields and fields["occasion"] is not None:
        row.occasion = enum_value(fields["occasion"], OCCASIONS, "occasion", row.occasion)
        changed = True
    if "season" in fields and fields["season"] is not None:
        row.season = enum_value(fields["season"], SEASONS, "season", row.season)
        changed = True
    for flag in ("favorite", "archived", "shared"):
        if flag in fields and fields[flag] is not None:
            setattr(row, flag, bool(fields[flag]))
            changed = True
    if changed:
        row.version = int(row.version or 1) + 1
        db.commit()
        db.refresh(row)
    return _outfit_payload(row)


def rename_outfit(db: Session, user_id: str, outfit_id: str, name: Any) -> Dict[str, Any]:
    return update_outfit(db, user_id, outfit_id, {"name": name})


def duplicate_outfit(db: Session, user_id: str, outfit_id: str, name: Any = None) -> Dict[str, Any]:
    source = _outfit_row(db, user_id, outfit_id)
    count = db.query(database.FashionOutfitPreset).filter_by(user_id=user_id, archived=False).count()
    if count >= MAX_OUTFITS:
        raise FashionSystemError(409, f"Your wardrobe holds at most {MAX_OUTFITS} active outfits.")
    copy = database.FashionOutfitPreset(
        outfit_id=_new_id("fit"),
        user_id=user_id,
        name=clean_text(name, 80) or f"Copy of {source.name}"[:80],
        items=list(source.items or []),
        layers=dict(source.layers or {}),
        tags=list(source.tags or []),
        occasion=source.occasion,
        season=source.season,
        favorite=False,
        archived=False,
        shared=False,
        source_outfit_id=source.outfit_id,
        preview=dict(source.preview or {}),
    )
    db.add(copy)
    db.commit()
    db.refresh(copy)
    return _outfit_payload(copy)


def share_outfit(db: Session, user_id: str, outfit_id: str, recipient_id: str) -> Dict[str, Any]:
    """Share an outfit as a copy in a friend's presets (originals stay owned)."""
    source = _outfit_row(db, user_id, outfit_id)
    recipient = clean_text(recipient_id, 64)
    if not recipient or recipient == user_id:
        raise FashionSystemError(422, "Choose a friend to share with.")
    account = db.query(database.Account).filter_by(id=recipient).first()
    if account is None:
        raise FashionSystemError(404, "That player does not exist.")
    count = db.query(database.FashionOutfitPreset).filter_by(user_id=recipient, archived=False).count()
    if count >= MAX_OUTFITS:
        raise FashionSystemError(409, "That player's wardrobe is full.")
    copy = database.FashionOutfitPreset(
        outfit_id=_new_id("fit"),
        user_id=recipient,
        name=source.name,
        items=list(source.items or []),
        layers=dict(source.layers or {}),
        tags=list(source.tags or []),
        occasion=source.occasion,
        season=source.season,
        shared=True,
        source_outfit_id=source.outfit_id,
        preview=dict(source.preview or {}),
    )
    source.shared = True
    db.add(copy)
    db.commit()
    db.refresh(copy)
    return {"shared_by": user_id, "outfit": _outfit_payload(copy)}


def delete_outfit(db: Session, user_id: str, outfit_id: str) -> Dict[str, Any]:
    row = _outfit_row(db, user_id, outfit_id)
    db.delete(row)
    db.commit()
    return {"deleted": outfit_id}


def record_outfit_wear(
    db: Session,
    user_id: str,
    outfit_id: str,
    occasion: Any = "",
) -> Dict[str, Any]:
    row = _outfit_row(db, user_id, outfit_id)
    row.wear_count = int(row.wear_count or 0) + 1
    row.last_worn_at = utcnow()
    worn_occasion = clean_text(occasion, 24) or row.occasion
    db.add(database.FashionOutfitWear(
        user_id=user_id,
        outfit_id=row.outfit_id,
        outfit_name=row.name,
        occasion=worn_occasion,
        items=list(row.items or []),
    ))
    db.commit()
    db.refresh(row)
    return _outfit_payload(row)


def recently_worn(db: Session, user_id: str, limit: int = 10) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionOutfitWear)
        .filter_by(user_id=user_id)
        .order_by(database.FashionOutfitWear.worn_at.desc())
        .limit(200)
        .all()
    )
    seen: List[Dict[str, Any]] = []
    ids = set()
    for row in rows:
        if row.outfit_id in ids:
            continue
        ids.add(row.outfit_id)
        seen.append({
            "outfit_id": row.outfit_id,
            "outfit_name": row.outfit_name,
            "occasion": row.occasion,
            "worn_at": _iso(row.worn_at),
        })
        if len(seen) >= max(1, min(limit, 50)):
            break
    return seen


def outfit_history(db: Session, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionOutfitWear)
        .filter_by(user_id=user_id)
        .order_by(database.FashionOutfitWear.worn_at.desc())
        .limit(max(1, min(limit, 200)))
        .all()
    )
    return [
        {
            "outfit_id": row.outfit_id,
            "outfit_name": row.outfit_name,
            "occasion": row.occasion,
            "items": list(row.items or []),
            "worn_at": _iso(row.worn_at),
        }
        for row in rows
    ]


def compare_outfits(db: Session, user_id: str, outfit_ids: Sequence[str]) -> Dict[str, Any]:
    ids = [clean_text(entry, 64) for entry in outfit_ids if clean_text(entry, 64)]
    if len(ids) < 2 or len(ids) > 4:
        raise FashionSystemError(422, "Compare between two and four outfits.")
    outfits = [_outfit_row(db, user_id, outfit_id) for outfit_id in ids]
    payloads = []
    item_sets = []
    for row in outfits:
        items = list(row.items or [])
        item_sets.append({item["item_id"] for item in items})
        payloads.append({
            **_outfit_payload(row),
            "rating": rate_outfit(items),
        })
    shared = set.intersection(*item_sets) if item_sets else set()
    comparisons = []
    for index, row in enumerate(outfits):
        unique = set(item_sets[index])
        for other_index in range(len(outfits)):
            if other_index != index:
                unique -= item_sets[other_index]
        comparisons.append({
            "outfit_id": row.outfit_id,
            "shared_item_ids": sorted(item_sets[index] & shared),
            "unique_item_ids": sorted(unique),
        })
    return {"outfits": payloads, "shared_item_ids": sorted(shared), "comparisons": comparisons}


def outfit_preview(db: Session, user_id: str, outfit_id: str) -> Dict[str, Any]:
    row = _outfit_row(db, user_id, outfit_id)
    items = list(row.items or [])
    report = validate_outfit(db, user_id, items)
    profile = get_body_profile(db, user_id)
    fit_checks = []
    for item in items:
        if item["category"] in ("top", "bottom", "dress", "outerwear", "footwear"):
            check = fit_quality(db, user_id, item, profile=profile)
            fit_checks.append({
                "item_id": item["item_id"], "name": item.get("name", ""),
                "score": check["score"], "verdict": check["verdict"],
                "penetration_risk": check["penetration_risk"],
            })
    return {
        "outfit": _outfit_payload(row),
        "validation": report,
        "rating": rate_outfit(items),
        "fit_checks": fit_checks,
        "ownership_complete": not report["missing_ownership"],
    }
