"""Wardrobe 2.0: outfits, customisation, body fitting, beauty and style ratings.

This module is the rules layer behind the personal fashion routes:

- **Outfit presets** are first-class documents: layered item references with
  compatibility validation, tags, occasions, seasons, favourites, archives,
  sharing, duplication, wear history and comparison.
- **Wardrobe search** filters the unified inventory (the durable ownership
  record) by category, colour, brand, price, rarity, occasion, season, tags
  and favourites instead of trusting the client to filter a giant list.
- **Customisation designs** are versioned documents over an owned garment;
  every version is kept, costs are computed server-side and ownership is
  validated before a design can be saved.
- **Body profiles** persist proportions and derived measurements so fitting
  is stable across sessions; **fit quality** reuses the deterministic TryOn
  fitting report and adds clipping/penetration risk estimates.
- **Style ratings** are multi-dimensional and transparent: every criterion,
  its weight and its explanation is returned. Price and popularity are
  deliberately not inputs.

Nothing here simulates cloth or renders pixels; it validates, scores and
persists the decisions the 3D client consumes.
"""
from __future__ import annotations

import math
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from ...app import database
from ..services import fitting_service, inventory_service
from .common import ACCESSORY_CATEGORIES, CATEGORY_SLOT, GENDERS, LAYER_ORDER, MAX_DESIGNS, MAX_DESIGN_VERSIONS, MAX_OUTFITS, MAX_TAGS, OCCASIONS, PAIRED_SLOTS, RARITIES, SEASONS, FashionSystemError, average, bounded_float, bounded_int, clamp, clean_text, colour_list, enum_value, hex_colour, normalise_items, text_list, utcnow

ACCESSORY_SLOTS = frozenset({
    "ring", "earrings", "bracelet", "necklace", "head", "eyes", "hands",
    "waist", "neck", "bag", "accessory", "jewellery",
})

_CORE_LAYERS = ("base", "top", "bottom", "dress", "outer", "shoes")

_GATEWAY_PREFIXES = ("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:")

_OUTFIT_SORTS = ("recent", "oldest", "name", "most_worn", "favorite")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


# ── Outfit documents ─────────────────────────────────────────────────────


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


# ── Wardrobe search and organisation ─────────────────────────────────────


def _meta_by_item(db: Session, user_id: str) -> Dict[str, database.WardrobeItemMeta]:
    rows = db.query(database.WardrobeItemMeta).filter_by(user_id=user_id).all()
    return {row.item_id: row for row in rows}


def _wardrobe_entry(row: database.OwnedItems, meta: Optional[database.WardrobeItemMeta]) -> Dict[str, Any]:
    appearance = row.appearance or {}
    details = row.details or {}
    return {
        "item_id": row.item_id,
        "name": row.name,
        "kind": row.kind,
        "source": row.source,
        "quantity": int(row.quantity or 1),
        "category": appearance.get("category") or details.get("category") or "",
        "colour": appearance.get("color") or details.get("color") or "",
        "brand": details.get("brand") or appearance.get("brand") or "",
        "price": bounded_int(details.get("price"), 0, 0, 10_000_000),
        "rarity": details.get("rarity") if details.get("rarity") in RARITIES else "common",
        "favorite": bool(meta.favorite) if meta is not None else False,
        "archived": bool(meta.archived) if meta is not None else False,
        "tags": list(meta.tags or []) if meta is not None else [],
        "occasions": list(meta.occasions or []) if meta is not None else [],
        "seasons": list(meta.seasons or []) if meta is not None else [],
    }


def search_wardrobe(
    db: Session,
    user_id: str,
    *,
    query: str = "",
    category: Optional[str] = None,
    colour: Optional[str] = None,
    brand: Optional[str] = None,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    rarity: Optional[str] = None,
    occasion: Optional[str] = None,
    season: Optional[str] = None,
    tag: Optional[str] = None,
    favorite: Optional[bool] = None,
    archived: Optional[bool] = False,
    sort: str = "recent",
    limit: int = 60,
    offset: int = 0,
) -> Dict[str, Any]:
    owned = inventory_service.list_owned_rows(db, user_id)
    meta = _meta_by_item(db, user_id)
    entries = [_wardrobe_entry(row, meta.get(row.item_id)) for row in owned]

    needle = clean_text(query, 80).lower()
    colour_needle = str(colour or "").strip().lower()
    brand_needle = clean_text(brand, 80).lower()
    category_needle = clean_text(category, 32).lower()
    rarity_needle = clean_text(rarity, 16).lower()
    occasion_needle = clean_text(occasion, 24).lower()
    season_needle = clean_text(season, 16).lower()
    tag_needle = clean_text(tag, 40).lower()

    def _match(entry: Dict[str, Any]) -> bool:
        if archived is not None and entry["archived"] != bool(archived):
            return False
        if favorite is not None and entry["favorite"] != bool(favorite):
            return False
        if category_needle and entry["category"].lower() != category_needle:
            return False
        if colour_needle and entry["colour"].lower() != colour_needle:
            return False
        if brand_needle and brand_needle not in entry["brand"].lower():
            return False
        if rarity_needle and entry["rarity"] != rarity_needle:
            return False
        if min_price is not None and entry["price"] < int(min_price):
            return False
        if max_price is not None and entry["price"] > int(max_price):
            return False
        if occasion_needle and occasion_needle not in {str(item).lower() for item in entry["occasions"]}:
            return False
        if season_needle and season_needle not in {str(item).lower() for item in entry["seasons"]}:
            return False
        if tag_needle and tag_needle not in {str(item).lower() for item in entry["tags"]}:
            return False
        if needle:
            haystack = " ".join([
                entry["name"], entry["item_id"], entry["category"], entry["brand"],
                " ".join(entry["tags"]),
            ]).lower()
            if needle not in haystack:
                return False
        return True

    filtered = [entry for entry in entries if _match(entry)]
    if sort == "name":
        filtered.sort(key=lambda entry: entry["name"].lower())
    elif sort == "price_asc":
        filtered.sort(key=lambda entry: entry["price"])
    elif sort == "price_desc":
        filtered.sort(key=lambda entry: entry["price"], reverse=True)
    elif sort == "rarity":
        filtered.sort(key=lambda entry: RARITIES.index(entry["rarity"]) if entry["rarity"] in RARITIES else 0, reverse=True)
    elif sort == "favorite":
        filtered.sort(key=lambda entry: (entry["favorite"], entry["name"].lower()), reverse=True)
    facets = {
        "categories": _facets(entry["category"] for entry in entries),
        "colours": _facets(entry["colour"] for entry in entries),
        "brands": _facets(entry["brand"] for entry in entries),
        "rarities": _facets(entry["rarity"] for entry in entries),
    }
    total = len(filtered)
    return {
        "items": filtered[offset:offset + max(1, min(limit, 200))],
        "total": total,
        "facets": facets,
        "sort": sort,
    }


def _facets(values: Any) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for value in values:
        text = str(value or "").strip()
        if text:
            counts[text] = counts.get(text, 0) + 1
    return dict(sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:24])


def organise_wardrobe(db: Session, user_id: str) -> Dict[str, Any]:
    """Group the wardrobe into shelves the player can act on."""
    result = search_wardrobe(db, user_id, archived=None, limit=200)
    items = result["items"]
    shelves: Dict[str, List[str]] = {}
    for entry in items:
        key = entry["category"] or "other"
        shelves.setdefault(key, []).append(entry["item_id"])
    return {
        "total": result["total"],
        "shelves": shelves,
        "favorites": [entry["item_id"] for entry in items if entry["favorite"]],
        "archived": [entry["item_id"] for entry in items if entry["archived"]],
        "occasions": _facets(
            occasion for entry in items for occasion in entry["occasions"]
        ),
        "seasons": _facets(
            season for entry in items for season in entry["seasons"]
        ),
        "suggestion": (
            "Tag unseen pieces with an occasion and season so filters and "
            "recommendations can use them."
            if any(not entry["occasions"] for entry in items) else
            "Your wardrobe is fully organised by occasion."
        ),
    }


# ── Backup and recovery ─────────────────────────────────────────────────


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


# ── Design customisation ────────────────────────────────────────────────

_DESIGN_TEXT_FIELDS: Dict[str, int] = {
    "material": 40, "texture": 40, "pattern": 40, "finish": 40, "print": 60,
    "embroidery": 60, "patch": 60, "logo": 40, "decal": 60,
    "graphic_placement": 40, "sleeve": 24, "collar": 24, "neckline": 24,
    "length": 24, "fit": 24, "trouser_length": 24, "skirt_length": 24,
    "accessory_placement": 40, "layering": 24, "stitching": 32,
    "buttons": 32, "distressing": 24, "wear": 24, "name": 80,
}
_DESIGN_COLOUR_FIELDS = ("color", "palette")
_FIELD_COST = {
    "color": 5, "palette": 5, "material": 15, "texture": 10, "pattern": 10,
    "finish": 8, "print": 12, "embroidery": 14, "patch": 10, "logo": 8,
    "decal": 10, "graphic_placement": 6, "sleeve": 8, "collar": 8,
    "neckline": 8, "length": 6, "fit": 6, "trouser_length": 6,
    "skirt_length": 6, "accessory_placement": 4, "layering": 4,
    "stitching": 6, "buttons": 4, "distressing": 6, "wear": 4, "name": 0,
}


def _clean_design_fields(raw: Any) -> Dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise FashionSystemError(422, "customisation fields must be an object")
    cleaned: Dict[str, Any] = {}
    for key, value in raw.items():
        if key in _DESIGN_COLOUR_FIELDS:
            cleaned[key] = colour_list(value, key) if key == "palette" else hex_colour(value, key)
        elif key in _DESIGN_TEXT_FIELDS:
            text = clean_text(value, _DESIGN_TEXT_FIELDS[key])
            if text:
                cleaned[key] = text
        else:
            raise FashionSystemError(422, f"Unknown customisation field: {clean_text(key, 40)}")
    return cleaned


def _design_payload(row: database.FashionDesign) -> Dict[str, Any]:
    return {
        "design_id": row.design_id,
        "item_id": row.item_id,
        "name": row.name,
        "fields": dict(row.fields or {}),
        "status": row.status,
        "version": int(row.version or 1),
        "parent_design_id": row.parent_design_id,
        "shared": bool(row.shared),
        "cost": int(row.cost or 0),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _design_row(db: Session, user_id: str, design_id: str) -> database.FashionDesign:
    row = db.query(database.FashionDesign).filter_by(user_id=user_id, design_id=design_id).first()
    if row is None:
        raise FashionSystemError(404, "Design not found")
    return row


def customisation_cost(fields: Dict[str, Any]) -> int:
    total = 20
    for key in fields:
        total += _FIELD_COST.get(key, 6)
    return min(total, 500)


def validate_customisation(
    db: Session,
    user_id: str,
    item_id: str,
    fields: Any,
) -> Dict[str, Any]:
    item = clean_text(item_id, 255)
    if not item:
        raise FashionSystemError(422, "Choose a garment to customise.")
    cleaned = _clean_design_fields(fields)
    owned = inventory_service.owns(db, user_id, item)
    unverified = not item.startswith(_GATEWAY_PREFIXES)
    errors: List[str] = []
    warnings: List[str] = []
    if not owned and not unverified:
        errors.append("You do not own that item yet.")
    if unverified:
        warnings.append("Ownership is verified by the wardrobe service for this item source.")
    if "print" in cleaned and "embroidery" in cleaned:
        warnings.append("A print and embroidery on the same panel can compete; check the preview.")
    if "logo" in cleaned:
        warnings.append("Logos are only allowed where licensing permits.")
    if cleaned.get("fit") and cleaned.get("layering"):
        warnings.append("Changing both fit and layering may affect garment collision.")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "owned": owned,
        "fields": cleaned,
        "cost": customisation_cost(cleaned),
    }


def save_design(
    db: Session,
    user_id: str,
    *,
    item_id: Any,
    fields: Any,
    name: Any = "",
    design_id: Optional[str] = None,
) -> Dict[str, Any]:
    report = validate_customisation(db, user_id, str(item_id or ""), fields)
    if not report["valid"]:
        raise FashionSystemError(409, " ".join(report["errors"]))
    if design_id:
        row = _design_row(db, user_id, design_id)
        if row.item_id != clean_text(item_id, 255):
            raise FashionSystemError(409, "A design cannot move to a different garment.")
        row.fields = report["fields"]
        row.name = clean_text(name, 80) or row.name
        row.version = int(row.version or 1) + 1
        row.cost = report["cost"]
    else:
        count = db.query(database.FashionDesign).filter_by(user_id=user_id).count()
        if count >= MAX_DESIGNS:
            raise FashionSystemError(409, f"You can keep at most {MAX_DESIGNS} designs.")
        row = database.FashionDesign(
            design_id=_new_id("dsg"),
            user_id=user_id,
            item_id=clean_text(item_id, 255),
            name=clean_text(name, 80) or "Untitled design",
            fields=report["fields"],
            cost=report["cost"],
        )
        db.add(row)
        db.flush()
    db.add(database.FashionDesignVersion(
        design_id=row.design_id,
        version=int(row.version),
        name=row.name,
        fields=dict(row.fields or {}),
    ))
    _trim_design_versions(db, row.design_id)
    db.commit()
    db.refresh(row)
    return _design_payload(row)


def _trim_design_versions(db: Session, design_id: str) -> None:
    rows = (
        db.query(database.FashionDesignVersion)
        .filter_by(design_id=design_id)
        .order_by(database.FashionDesignVersion.version.desc())
        .all()
    )
    for row in rows[MAX_DESIGN_VERSIONS:]:
        db.delete(row)


def list_designs(db: Session, user_id: str, item_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q = db.query(database.FashionDesign).filter_by(user_id=user_id)
    if item_id:
        q = q.filter_by(item_id=clean_text(item_id, 255))
    rows = q.order_by(database.FashionDesign.updated_at.desc()).all()
    return [_design_payload(row) for row in rows]


def get_design(db: Session, user_id: str, design_id: str) -> Dict[str, Any]:
    return _design_payload(_design_row(db, user_id, design_id))


def design_versions(db: Session, user_id: str, design_id: str) -> List[Dict[str, Any]]:
    _design_row(db, user_id, design_id)
    rows = (
        db.query(database.FashionDesignVersion)
        .filter_by(design_id=design_id)
        .order_by(database.FashionDesignVersion.version.desc())
        .all()
    )
    return [
        {
            "version": int(row.version), "name": row.name,
            "fields": dict(row.fields or {}), "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


def restore_design_version(db: Session, user_id: str, design_id: str, version: int) -> Dict[str, Any]:
    row = _design_row(db, user_id, design_id)
    snapshot = (
        db.query(database.FashionDesignVersion)
        .filter_by(design_id=design_id, version=int(version))
        .first()
    )
    if snapshot is None:
        raise FashionSystemError(404, "That design version does not exist.")
    row.fields = dict(snapshot.fields or {})
    row.name = snapshot.name
    row.version = int(row.version or 1) + 1
    row.cost = customisation_cost(row.fields)
    db.add(database.FashionDesignVersion(
        design_id=design_id, version=int(row.version), name=row.name, fields=dict(row.fields or {}),
    ))
    _trim_design_versions(db, design_id)
    db.commit()
    db.refresh(row)
    return _design_payload(row)


def duplicate_design(db: Session, user_id: str, design_id: str, name: Any = None) -> Dict[str, Any]:
    source = _design_row(db, user_id, design_id)
    count = db.query(database.FashionDesign).filter_by(user_id=user_id).count()
    if count >= MAX_DESIGNS:
        raise FashionSystemError(409, f"You can keep at most {MAX_DESIGNS} designs.")
    copy = database.FashionDesign(
        design_id=_new_id("dsg"),
        user_id=user_id,
        item_id=source.item_id,
        name=clean_text(name, 80) or f"Copy of {source.name}"[:80],
        fields=dict(source.fields or {}),
        parent_design_id=source.design_id,
        cost=int(source.cost or 0),
    )
    db.add(copy)
    db.flush()
    db.add(database.FashionDesignVersion(
        design_id=copy.design_id, version=1, name=copy.name, fields=dict(copy.fields or {}),
    ))
    db.commit()
    db.refresh(copy)
    return _design_payload(copy)


def share_design(db: Session, user_id: str, design_id: str, recipient_id: str) -> Dict[str, Any]:
    source = _design_row(db, user_id, design_id)
    recipient = clean_text(recipient_id, 64)
    if not recipient or recipient == user_id:
        raise FashionSystemError(422, "Choose a friend to share with.")
    if db.query(database.Account).filter_by(id=recipient).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    count = db.query(database.FashionDesign).filter_by(user_id=recipient).count()
    if count >= MAX_DESIGNS:
        raise FashionSystemError(409, "That player's design book is full.")
    copy = database.FashionDesign(
        design_id=_new_id("dsg"),
        user_id=recipient,
        item_id=source.item_id,
        name=source.name,
        fields=dict(source.fields or {}),
        parent_design_id=source.design_id,
        shared=True,
        cost=int(source.cost or 0),
    )
    source.shared = True
    db.add(copy)
    db.flush()
    db.add(database.FashionDesignVersion(
        design_id=copy.design_id, version=1, name=copy.name, fields=dict(copy.fields or {}),
    ))
    db.commit()
    db.refresh(copy)
    return {"shared_by": user_id, "design": _design_payload(copy)}


# ── Body proportions and fitting ─────────────────────────────────────────

PROPORTION_RANGES: Dict[str, Tuple[float, float]] = {
    "height_cm": (120.0, 230.0),
    "shoulder_width": (0.70, 1.40),
    "torso_length": (0.75, 1.30),
    "arm_length": (0.75, 1.30),
    "leg_length": (0.75, 1.35),
    "waist": (0.65, 1.45),
    "hips": (0.70, 1.55),
    "bust": (0.70, 1.55),
    "build": (0.60, 1.60),
}

BODY_PRESETS: Dict[str, Dict[str, float]] = {
    "petite": {"height_cm": 155.0, "shoulder_width": 0.86, "torso_length": 0.92, "arm_length": 0.9, "leg_length": 0.9, "waist": 0.9, "hips": 0.95, "bust": 0.9, "build": 0.85},
    "athletic": {"height_cm": 172.0, "shoulder_width": 1.18, "torso_length": 1.0, "arm_length": 1.04, "leg_length": 1.05, "waist": 0.9, "hips": 1.0, "bust": 1.05, "build": 1.15},
    "curvy": {"height_cm": 168.0, "shoulder_width": 1.0, "torso_length": 1.0, "arm_length": 1.0, "leg_length": 1.0, "waist": 1.1, "hips": 1.3, "bust": 1.25, "build": 1.3},
    "tall": {"height_cm": 192.0, "shoulder_width": 1.1, "torso_length": 1.08, "arm_length": 1.1, "leg_length": 1.18, "waist": 0.98, "hips": 1.0, "bust": 1.0, "build": 1.0},
    "willow": {"height_cm": 176.0, "shoulder_width": 0.9, "torso_length": 1.05, "arm_length": 1.08, "leg_length": 1.12, "waist": 0.85, "hips": 0.9, "bust": 0.9, "build": 0.75},
    "broad": {"height_cm": 178.0, "shoulder_width": 1.32, "torso_length": 1.02, "arm_length": 1.02, "leg_length": 1.0, "waist": 1.15, "hips": 1.1, "bust": 1.15, "build": 1.4},
}

_BASE_PROPORTIONS = {
    "height_cm": 170.0, "shoulder_width": 1.0, "torso_length": 1.0,
    "arm_length": 1.0, "leg_length": 1.0, "waist": 1.0, "hips": 1.0,
    "bust": 1.0, "build": 1.0,
}


def body_presets() -> List[Dict[str, Any]]:
    return [
        {"name": name, "proportions": dict(values)}
        for name, values in BODY_PRESETS.items()
    ]


def _clean_proportions(raw: Any, base: Dict[str, Any]) -> Dict[str, float]:
    merged = {key: float(base.get(key, _BASE_PROPORTIONS[key])) for key in PROPORTION_RANGES}
    if raw is None:
        return merged
    if not isinstance(raw, dict):
        raise FashionSystemError(422, "proportions must be an object")
    for key, (low, high) in PROPORTION_RANGES.items():
        if key in raw:
            merged[key] = bounded_float(raw[key], merged[key], low, high)
    return merged


def derive_measurements(proportions: Dict[str, Any]) -> Dict[str, float]:
    clean = _clean_proportions(proportions, _BASE_PROPORTIONS)
    scale = clean["height_cm"] / 170.0
    bust = clamp(86.0 * clean["bust"] * scale * (0.85 + 0.15 * clean["build"]), 40.0, 220.0)
    waist = clamp(68.0 * clean["waist"] * scale, 40.0, 220.0)
    hip = clamp(92.0 * clean["hips"] * scale, 40.0, 220.0)
    return {
        "height_cm": round(clean["height_cm"], 1),
        "bust": round(bust, 1),
        "waist": round(waist, 1),
        "hip": round(hip, 1),
        "shoulder": round(clamp(38.0 * clean["shoulder_width"] * scale, 25.0, 80.0), 1),
        "inseam": round(clamp(78.0 * clean["leg_length"] * scale, 40.0, 120.0), 1),
        "torso": round(clamp(62.0 * clean["torso_length"] * scale, 35.0, 100.0), 1),
        "arm": round(clamp(60.0 * clean["arm_length"] * scale, 35.0, 100.0), 1),
    }


def classify_shape(measurements: Dict[str, float]) -> str:
    bust = measurements["bust"]
    waist = measurements["waist"]
    hip = measurements["hip"]
    if abs(bust - hip) <= 5 and (bust - waist) >= 18:
        return "hourglass"
    if hip > bust + 5:
        return "pear"
    if bust > hip + 5:
        return "inverted_triangle"
    if waist >= min(bust, hip) - 4:
        return "apple"
    return "rectangle"


def _body_payload(row: database.FashionBodyProfile) -> Dict[str, Any]:
    return {
        "proportions": dict(row.proportions or {}),
        "measurements_cm": dict(row.measurements_cm or {}),
        "shape": row.shape,
        "avatar_type": row.avatar_type,
        "preset": row.preset,
        "version": int(row.version or 1),
        "updated_at": _iso(row.updated_at),
    }


def get_body_profile(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionBodyProfile).filter_by(user_id=user_id).first()
    if row is None:
        proportions = dict(_BASE_PROPORTIONS)
        measurements = derive_measurements(proportions)
        return {
            "proportions": proportions,
            "measurements_cm": measurements,
            "shape": classify_shape(measurements),
            "avatar_type": "human",
            "preset": "default",
            "version": 1,
            "updated_at": None,
        }
    return _body_payload(row)


def update_body_profile(
    db: Session,
    user_id: str,
    *,
    proportions: Any = None,
    measurements_cm: Any = None,
    avatar_type: Any = None,
    preset: Any = None,
) -> Dict[str, Any]:
    row = db.query(database.FashionBodyProfile).filter_by(user_id=user_id).first()
    current = dict(row.proportions or {}) if row is not None else dict(_BASE_PROPORTIONS)
    if preset:
        preset_name = clean_text(preset, 40).lower()
        if preset_name not in BODY_PRESETS:
            raise FashionSystemError(422, f"Unknown body preset: {preset_name}")
        current.update(BODY_PRESETS[preset_name])
    merged = _clean_proportions(proportions, current)
    measurements = derive_measurements(merged)
    if isinstance(measurements_cm, dict):
        for zone in ("bust", "waist", "hip"):
            if zone in measurements_cm:
                measurements[zone] = round(bounded_float(measurements_cm[zone], measurements[zone], 40.0, 220.0), 1)
    shape = classify_shape(measurements)
    if row is None:
        row = database.FashionBodyProfile(user_id=user_id)
        db.add(row)
    row.proportions = merged
    row.measurements_cm = measurements
    row.shape = shape
    if avatar_type:
        row.avatar_type = clean_text(avatar_type, 24) or "human"
    if preset:
        row.preset = clean_text(preset, 40).lower()
    row.version = int(row.version or 0) + 1
    db.commit()
    db.refresh(row)
    return _body_payload(row)


def blend_bodies(first: Any, second: Any, weight: float = 0.5) -> Dict[str, float]:
    """Blend two proportion documents (0 = first, 1 = second)."""
    ratio = clamp(float(weight), 0.0, 1.0)
    a = _clean_proportions(first, _BASE_PROPORTIONS)
    b = _clean_proportions(second, _BASE_PROPORTIONS)
    return {
        key: round(a[key] * (1 - ratio) + b[key] * ratio, 2)
        for key in PROPORTION_RANGES
    }


def fit_quality(
    db: Session,
    user_id: str,
    garment: Any,
    profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not isinstance(garment, dict):
        raise FashionSystemError(422, "garment must be an object")
    body = profile or get_body_profile(db, user_id)
    report = fitting_service.fit_report(
        garment,
        {"measurements_cm": body.get("measurements_cm") or {}},
    )
    verdict_scores = {"tight": 40, "close": 65, "regular": 100, "relaxed": 85, "oversized": 60}
    score = verdict_scores.get(report["verdict"], 70)
    score -= 5 * len(report.get("warnings") or [])
    shoulder_ratio = float((body.get("proportions") or {}).get("shoulder_width", 1.0))
    penetration = "high" if report["verdict"] == "tight" else ("medium" if report["verdict"] == "close" else "low")
    accessory_clip = "low"
    if garment.get("collar") in ("high", "turtleneck") and garment.get("necklace"):
        accessory_clip = "high"
    elif shoulder_ratio > 1.2 and garment.get("category") in ("outerwear", "top"):
        accessory_clip = "medium"
    if garment.get("hat") and garment.get("hair_style"):
        accessory_clip = "medium"
    return {
        "score": max(0, min(100, score)),
        "verdict": report["verdict"],
        "zone_verdicts": report["zone_verdicts"],
        "ease_cm": report["ease_cm"],
        "suggested_size": report["suggested_size"],
        "warnings": list(report.get("warnings") or []),
        "penetration_risk": penetration,
        "accessory_clip_risk": accessory_clip,
        "hair_clip_risk": "medium" if garment.get("hat") else "low",
        "fabric": report.get("fabric") or {},
        "cloth": report.get("cloth") or {},
        "body_shape": body.get("shape"),
        "measurement_source": report["measurements"]["body_source"],
        "physically_accurate": False,
        "note": "Estimate from parametric fitting; cloth movement is simulated by the 3D client.",
    }


# ── Beauty and appearance ───────────────────────────────────────────────

_BEAUTY_SECTIONS: Dict[str, Tuple[str, ...]] = {
    "hair": ("style", "color", "highlights", "length"),
    "makeup": ("eyeshadow", "lipstick", "blush", "eyeliner", "foundation"),
    "nails": ("polish", "art", "shape"),
    "accessories": ("glasses", "sunglasses", "contacts", "jewellery"),
}
_BEAUTY_HEX = {"hair": ("color", "highlights"), "makeup": ("eyeshadow", "lipstick", "blush"), "nails": ("polish",)}


def _clean_beauty_section(section: str, raw: Any) -> Dict[str, str]:
    allowed = _BEAUTY_SECTIONS[section]
    if not isinstance(raw, dict):
        return {}
    cleaned: Dict[str, str] = {}
    for key, value in raw.items():
        if key not in allowed:
            continue
        if key in _BEAUTY_HEX.get(section, ()):
            text = str(value or "").strip()
            if text:
                cleaned[key] = hex_colour(text, f"{section}.{key}")
        else:
            text = clean_text(value, 60)
            if text:
                cleaned[key] = text
    return cleaned


def _clean_text_entries(raw: Any, limit: int, item_limit: int) -> List[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise FashionSystemError(422, "expected a list")
    return text_list(raw, limit, item_limit)


def _beauty_payload(row: Optional[database.FashionBeautyProfile]) -> Dict[str, Any]:
    if row is None:
        return {
            "hair": {}, "makeup": {}, "nails": {}, "piercings": [], "tattoos": [],
            "accessories": {}, "presets": [], "history": [],
        }
    return {
        "hair": dict(row.hair or {}), "makeup": dict(row.makeup or {}),
        "nails": dict(row.nails or {}), "piercings": list(row.piercings or []),
        "tattoos": list(row.tattoos or []), "accessories": dict(row.accessories or {}),
        "presets": list(row.presets or []), "history": list(row.history or []),
    }


def get_beauty_profile(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    return _beauty_payload(row)


def update_beauty_profile(db: Session, user_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(patch, dict):
        raise FashionSystemError(422, "beauty update must be an object")
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    if row is None:
        row = database.FashionBeautyProfile(user_id=user_id)
        db.add(row)
        db.flush()
    changed: List[str] = []
    for section in _BEAUTY_SECTIONS:
        if section in patch and patch[section] is not None:
            current = dict(getattr(row, section) or {})
            current.update(_clean_beauty_section(section, patch[section]))
            setattr(row, section, current)
            changed.append(section)
    if "piercings" in patch and patch["piercings"] is not None:
        row.piercings = _clean_text_entries(patch["piercings"], 10, 40)
        changed.append("piercings")
    if "tattoos" in patch and patch["tattoos"] is not None:
        row.tattoos = _clean_text_entries(patch["tattoos"], 20, 80)
        changed.append("tattoos")
    if changed:
        history = list(row.history or [])
        history.append({"at": _iso(utcnow()), "changed": changed})
        row.history = history[-50:]
        db.commit()
        db.refresh(row)
    return _beauty_payload(row)


def save_beauty_preset(db: Session, user_id: str, name: Any) -> Dict[str, Any]:
    label = clean_text(name, 40)
    if not label:
        raise FashionSystemError(422, "Name the beauty look first.")
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    if row is None:
        raise FashionSystemError(404, "No beauty look to save yet.")
    preset = {
        "name": label, "hair": dict(row.hair or {}), "makeup": dict(row.makeup or {}),
        "nails": dict(row.nails or {}), "accessories": dict(row.accessories or {}),
    }
    presets = [entry for entry in (row.presets or []) if entry.get("name") != label]
    presets.append(preset)
    row.presets = presets[-30:]
    db.commit()
    return {"presets": list(row.presets or [])}


def apply_beauty_preset(db: Session, user_id: str, name: Any) -> Dict[str, Any]:
    label = clean_text(name, 40)
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    preset = next((entry for entry in (row.presets or []) if entry.get("name") == label), None) if row else None
    if preset is None:
        raise FashionSystemError(404, "That saved look does not exist.")
    return update_beauty_profile(db, user_id, {
        "hair": preset.get("hair"), "makeup": preset.get("makeup"),
        "nails": preset.get("nails"), "accessories": preset.get("accessories"),
    })


def salon_service(db: Session, user_id: str, service: Any, style: Any, colour: Any = None) -> Dict[str, Any]:
    """Apply a salon/barber service and remember it (no currency is created)."""
    kind = enum_value(service, ("haircut", "hair_colour", "highlights", "makeup", "nails", "piercing", "tattoo"), "service", "haircut")
    patch: Dict[str, Any] = {}
    if kind in ("haircut", "hair_colour", "highlights"):
        hair = {"style": clean_text(style, 60)}
        if colour:
            hair["color"] = hex_colour(colour, "colour")
        patch["hair"] = hair
    elif kind == "makeup":
        patch["makeup"] = {"lipstick": hex_colour(colour, "colour")} if colour else {"eyeliner": clean_text(style, 60)}
    elif kind == "nails":
        nails = {"art": clean_text(style, 60)}
        if colour:
            nails["polish"] = hex_colour(colour, "colour")
        patch["nails"] = nails
    elif kind == "piercing":
        patch["piercings"] = [clean_text(style, 40) or "ear"]
    elif kind == "tattoo":
        patch["tattoos"] = [clean_text(style, 80) or "small motif"]
    result = update_beauty_profile(db, user_id, patch)
    return {"service": kind, "profile": result, "suggested_price": 20 + min(80, len(str(style or "")) * 2)}


# ── Multi-dimensional style rating ──────────────────────────────────────

_OCCASION_RULES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "everyday": {"good": ("top", "bottom", "shoes", "outer"), "avoid": ("evening",)},
    "work": {"good": ("top", "bottom", "outer", "shoes"), "avoid": ("beach",)},
    "formal": {"good": ("dress", "shoes", "jewellery", "outer"), "avoid": ("sport",)},
    "evening": {"good": ("dress", "jewellery", "shoes"), "avoid": ("sport",)},
    "party": {"good": ("dress", "jewellery", "accessory"), "avoid": ()},
    "wedding": {"good": ("dress", "jewellery", "headwear"), "avoid": ("sport",)},
    "sport": {"good": ("top", "bottom", "footwear"), "avoid": ("jewellery",)},
    "beach": {"good": ("top", "bottom", "footwear"), "avoid": ("outerwear",)},
    "street": {"good": ("top", "bottom", "outerwear", "footwear"), "avoid": ()},
    "interview": {"good": ("top", "bottom", "outer", "shoes"), "avoid": ("beach",)},
}

_SEASON_RULES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "spring": {"good": ("outerwear", "top", "accessory"), "avoid": ("outerwear_heavy",)},
    "summer": {"good": ("dress", "top", "footwear", "eyewear"), "avoid": ("outerwear",)},
    "autumn": {"good": ("outerwear", "bottom", "boots"), "avoid": ()},
    "winter": {"good": ("outerwear", "boots", "scarf", "gloves"), "avoid": ("beach",)},
}

_IMPROVEMENTS: Dict[str, str] = {
    "completeness": "Add the missing core pieces (a dress or top+bottom, and shoes).",
    "colour_harmony": "Reduce the number of strong colour families, or repeat one colour.",
    "silhouette": "Balance volume: one structured piece with softer ones reads cleaner.",
    "proportion": "Balance upper and lower body pieces so the silhouette is not top- or bottom-heavy.",
    "accessory_coordination": "Aim for two to four accessories that share a metal or colour.",
    "material_coordination": "Keep fabrics to three families or fewer.",
    "occasion_suitability": "Match the pieces to the occasion (formal shoes for formal, sportswear for sport).",
    "seasonal_suitability": "Add or remove outerwear for the season.",
    "personal_style": "Bring in colours from your personal palette.",
    "theme_match": "Name or tag the pieces with the challenge theme so the look reads on-theme.",
    "originality": "Try a less obvious colour combination or an unexpected accessory.",
}


def _hsl(colour: str) -> Tuple[float, float, float]:
    text = str(colour or "").strip().lstrip("#")
    if len(text) != 6:
        return (0.0, 0.0, 0.5)
    try:
        r, g, b = (int(text[index:index + 2], 16) / 255.0 for index in (0, 2, 4))
    except ValueError:
        return (0.0, 0.0, 0.5)
    high, low = max(r, g, b), min(r, g, b)
    lightness = (high + low) / 2
    if high == low:
        return (0.0, 0.0, lightness)
    delta = high - low
    saturation = delta / (2 - high - low) if lightness > 0.5 else delta / (high + low)
    if high == r:
        hue = ((g - b) / delta) % 6
    elif high == g:
        hue = (b - r) / delta + 2
    else:
        hue = (r - g) / delta + 4
    return (hue * 60.0, saturation, lightness)


def _hue_distance(first: float, second: float) -> float:
    delta = abs(first - second) % 360
    return min(delta, 360 - delta)


def colour_harmony(colours: Sequence[str]) -> Tuple[float, List[str]]:
    parsed = [(colour, _hsl(colour)) for colour in colours if colour]
    chromatic = [(colour, hue, sat) for colour, (hue, sat, light) in parsed if sat >= 0.18 and 0.12 <= light <= 0.92]
    neutral_count = len(parsed) - len(chromatic)
    if not chromatic:
        return (0.7 if parsed else 0.5, ["A neutral palette: safe and clean."])
    families: List[List[Tuple[str, float, float]]] = []
    for entry in chromatic:
        for family in families:
            if _hue_distance(family[0][1], entry[1]) <= 30:
                family.append(entry)
                break
        else:
            families.append([entry])
    count = len(families)
    notes: List[str] = []
    if count == 1:
        score = 0.92
        notes.append("A monochromatic palette with one hue family.")
    elif count == 2:
        delta = _hue_distance(families[0][0][1], families[1][0][1])
        if delta <= 60:
            score = 0.95
            notes.append("Analogous colours: harmonious neighbours.")
        elif delta >= 150:
            score = 0.9
            notes.append("Complementary colours: deliberate contrast.")
        else:
            score = 0.72
            notes.append("Two hues that are neither analogous nor complementary.")
    elif count == 3:
        hues = sorted(family[0][1] for family in families)
        spread = [_hue_distance(hues[0], hues[1]), _hue_distance(hues[1], hues[2]), _hue_distance(hues[2], hues[0])]
        score = 0.82 if max(spread) - min(spread) <= 35 else 0.62
        notes.append("Three colour families." if score < 0.8 else "A balanced triadic palette.")
    else:
        score = max(0.3, 0.6 - 0.08 * (count - 3))
        notes.append(f"{count} competing hue families.")
    if neutral_count:
        score = min(1.0, score + 0.03 * min(neutral_count, 3))
        notes.append("Neutrals support the palette.")
    strong = [entry for entry in chromatic if entry[2] > 0.8]
    if len(strong) > 2:
        score -= 0.1
        notes.append("Several very saturated colours compete for attention.")
    return (round(clamp(score), 3), notes)


def _occasion_suitability(categories: Sequence[str], occasion: str) -> Tuple[float, List[str]]:
    key = str(occasion or "everyday").lower()
    rule = _OCCASION_RULES.get(key)
    if rule is None:
        return (0.6, ["No specific rules for that occasion; judged on coherence."])
    good = sum(1 for category in categories if category in rule["good"])
    avoid = sum(1 for category in categories if category in rule["avoid"])
    score = clamp(0.45 + 0.12 * good - 0.2 * avoid)
    notes = []
    if avoid:
        notes.append(f"{avoid} piece(s) fight a {key} occasion.")
    if good:
        notes.append(f"{good} piece(s) suit {key}.")
    return (round(score, 3), notes)


def _seasonal_suitability(categories: Sequence[str], season: str) -> Tuple[float, List[str]]:
    key = str(season or "all").lower()
    if key in ("all", ""):
        return (0.7, ["No season constraint."])
    rule = _SEASON_RULES.get(key)
    if rule is None:
        return (0.6, [])
    good = sum(1 for category in categories if category in rule["good"])
    avoid = sum(1 for category in categories if category in rule["avoid"])
    score = clamp(0.5 + 0.12 * good - 0.18 * avoid)
    return (round(score, 3), [f"{good} piece(s) suit {key}."] if good else [])


def _theme_match(items: Sequence[Dict[str, Any]], theme: str) -> Tuple[float, List[str]]:
    tokens = [token for token in str(theme or "").lower().split() if len(token) > 2]
    if not tokens:
        return (0.5, ["No theme given."])
    haystack = " ".join(
        f"{item.get('name', '')} {item.get('category', '')} {item.get('fabric', '')} {item.get('brand', '')}"
        for item in items
    ).lower()
    hits = sum(1 for token in tokens if token in haystack)
    return (round(clamp(hits / len(tokens)), 3), [f"{hits}/{len(tokens)} theme words matched."])


def _personal_style_match(items: Sequence[Dict[str, Any]], palette: Sequence[str]) -> Tuple[float, List[str]]:
    if not palette:
        return (0.5, ["No personal palette yet."])
    item_colours = [item.get("color") for item in items if item.get("color")]
    if not item_colours:
        return (0.4, ["No colours to compare with your palette."])
    palette_hues = [_hsl(colour)[0] for colour in palette]
    matches = 0.0
    for colour in item_colours:
        hue = _hsl(colour)[0]
        matches += max((1 - _hue_distance(hue, target) / 180 for target in palette_hues), default=0)
    return (round(clamp(matches / len(item_colours)), 3), [f"{len(palette)} palette colours considered."])


def rate_outfit(items: Any, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Score an outfit across eleven transparent dimensions.

    Price, rarity and popularity are intentionally not inputs: two looks with
    the same colours, structure and occasion fit score the same regardless of
    what they cost or who wore them.
    """
    normalised = normalise_items(items)
    ctx = context if isinstance(context, dict) else {}
    occasion = clean_text(ctx.get("occasion"), 24) or "everyday"
    season = clean_text(ctx.get("season"), 16) or "all"
    theme = clean_text(ctx.get("theme"), 120)
    palette = ctx.get("personal_palette") if isinstance(ctx.get("personal_palette"), list) else []
    palette = [colour for colour in palette if isinstance(colour, str) and colour.startswith("#")]

    categories = [item["category"] for item in normalised]
    slots = [item["slot"] for item in normalised]
    colours = [item["color"] for item in normalised if item.get("color")]
    fabrics = [item["fabric"] for item in normalised if item.get("fabric")]

    has_core = "dress" in slots or ("top" in slots and "bottom" in slots)
    has_shoes = "shoes" in slots or "footwear" in categories
    completeness = 1.0 if has_core and has_shoes else (0.6 if has_core else 0.3)
    if len(normalised) > 16:
        completeness = max(0.2, completeness - 0.1)

    harmony, harmony_notes = colour_harmony(colours)

    outer_count = sum(1 for item in normalised if item["layer"] == "outer")
    silhouette = 0.7
    if has_core:
        silhouette = 0.85
    if outer_count == 1:
        silhouette = min(1.0, silhouette + 0.1)
    if outer_count > 1:
        silhouette -= 0.15 * (outer_count - 1)
    if any(item["slot"] == "dress" for item in normalised) and outer_count == 1:
        silhouette = min(1.0, silhouette + 0.03)
    silhouette = clamp(silhouette)

    upper = sum(1 for item in normalised if item["layer"] in ("top", "outer", "head", "neck"))
    lower = sum(1 for item in normalised if item["layer"] in ("bottom", "shoes"))
    proportion = 0.9 if "dress" in slots else clamp(1 - 0.12 * abs(upper - lower))

    accessory_items = [item for item in normalised if item["slot"] in ACCESSORY_SLOTS]
    count = len(accessory_items)
    accessory = 1.0 if 2 <= count <= 4 else (0.75 if count in (1, 5) else (0.5 if count == 0 else 0.4))
    if count >= 2:
        jewellery_colours = [item["color"] for item in accessory_items if item["color"]]
        if len({round(_hsl(colour)[0] / 30) for colour in jewellery_colours}) > 2:
            accessory -= 0.15
    accessory = clamp(accessory)

    distinct_fabrics = len(set(fabrics))
    material = {0: 0.85, 1: 0.9, 2: 1.0, 3: 0.8, 4: 0.6}.get(distinct_fabrics, 0.4)

    occasion_score, occasion_notes = _occasion_suitability(categories, occasion)
    season_score, season_notes = _seasonal_suitability(categories, season)
    personal, personal_notes = _personal_style_match(normalised, palette)
    theme_score, theme_notes = _theme_match(normalised, theme)

    distinct_colours = len(set(colours))
    accessory_types = len({item["slot"] for item in accessory_items})
    originality = clamp(0.35 + 0.08 * distinct_colours + 0.06 * accessory_types + 0.05 * int(outer_count > 0))

    dimensions: List[Dict[str, Any]] = [
        {"key": "completeness", "label": "Completeness", "score": round(completeness, 3), "weight": 0.18, "explanation": "Core outfit plus footwear." if has_core and has_shoes else "Missing core pieces or shoes."},
        {"key": "colour_harmony", "label": "Colour harmony", "score": harmony, "weight": 0.16, "explanation": " ".join(harmony_notes)},
        {"key": "silhouette", "label": "Silhouette", "score": round(silhouette, 3), "weight": 0.10, "explanation": "Volume and layering balance."},
        {"key": "proportion", "label": "Proportion", "score": round(proportion, 3), "weight": 0.08, "explanation": "Upper/lower body balance."},
        {"key": "accessory_coordination", "label": "Accessory coordination", "score": round(accessory, 3), "weight": 0.08, "explanation": f"{count} accessory piece(s)."},
        {"key": "material_coordination", "label": "Material coordination", "score": round(material, 3), "weight": 0.08, "explanation": f"{distinct_fabrics} fabric family/families."},
        {"key": "occasion_suitability", "label": "Occasion suitability", "score": occasion_score, "weight": 0.12, "explanation": " ".join(occasion_notes) or f"Judged for {occasion}."},
        {"key": "seasonal_suitability", "label": "Seasonal suitability", "score": season_score, "weight": 0.06, "explanation": " ".join(season_notes) or f"Judged for {season}."},
        {"key": "personal_style", "label": "Personal style match", "score": personal, "weight": 0.05, "explanation": " ".join(personal_notes)},
        {"key": "theme_match", "label": "Theme match", "score": theme_score, "weight": 0.05, "explanation": " ".join(theme_notes)},
        {"key": "originality", "label": "Originality", "score": round(originality, 3), "weight": 0.04, "explanation": "Variety of colours and accessory types, not price or popularity."},
    ]
    total = sum(dimension["score"] * dimension["weight"] for dimension in dimensions)
    stars = 5 if total >= 0.9 else 4 if total >= 0.75 else 3 if total >= 0.6 else 2 if total >= 0.45 else 1
    improvements = [
        _IMPROVEMENTS[dimension["key"]]
        for dimension in sorted(dimensions, key=lambda entry: entry["score"])
        if dimension["score"] < 0.6
    ][:4]
    return {
        "total": round(total, 3),
        "percent": round(total * 100),
        "stars": stars,
        "dimensions": dimensions,
        "colour_notes": harmony_notes,
        "improvements": improvements,
        "bias_guards": ["price is not an input", "rarity is not an input", "popularity is not an input"],
        "context": {"occasion": occasion, "season": season, "theme": theme},
        "item_count": len(normalised),
        "materials": sorted(set(fabrics)),
        "categories": sorted(set(categories)),
    }


# ── Outfit recommendations ──────────────────────────────────────────────


def recommend_outfits(
    db: Session,
    user_id: str,
    *,
    occasion: str = "everyday",
    season: str = "all",
    limit: int = 3,
) -> List[Dict[str, Any]]:
    owned = search_wardrobe(db, user_id, archived=False, limit=200)["items"]
    if not owned:
        return []
    by_slot: Dict[str, List[Dict[str, Any]]] = {}
    for entry in owned:
        slot = CATEGORY_SLOT.get(entry["category"], "accessory")
        by_slot.setdefault(slot, []).append(entry)

    def _pick(slot: str, index: int = 0) -> Optional[Dict[str, Any]]:
        entries = by_slot.get(slot) or []
        return entries[index % len(entries)] if entries else None

    templates: List[List[Optional[Dict[str, Any]]]] = [
        [_pick("dress", 0), _pick("shoes", 0), _pick("jewellery", 0), _pick("bag", 0)],
        [_pick("top", 0), _pick("bottom", 0), _pick("shoes", 0), _pick("accessory", 0)],
        [_pick("top", 1), _pick("bottom", 1), _pick("outer", 0), _pick("shoes", 1)],
        [_pick("dress", 1), _pick("outer", 0), _pick("shoes", 0)],
        [_pick("top", 0), _pick("bottom", 0), _pick("jewellery", 0)],
    ]
    style = db.query(database.StyleProfiles).filter_by(user_id=user_id).first()
    palette = []
    if style is not None and style.season_scores:
        from ..style.core import SEASON_PALETTES  # local import avoids a cycle

        season_key = style.colour_season
        palette = list(SEASON_PALETTES.get(season_key, []) or [])[:6] if season_key else []

    results: List[Dict[str, Any]] = []
    seen = set()
    for template in templates:
        entries = [entry for entry in template if entry is not None]
        if not entries:
            continue
        key = tuple(entry["item_id"] for entry in entries)
        if key in seen:
            continue
        seen.add(key)
        items = [
            {
                "item_id": entry["item_id"], "name": entry["name"],
                "category": entry["category"],
                "slot": CATEGORY_SLOT.get(entry["category"], "accessory"),
                "color": entry["colour"], "fabric": "",
            }
            for entry in entries
        ]
        rating = rate_outfit(items, {
            "occasion": occasion, "season": season, "personal_palette": palette,
        })
        results.append({
            "items": items,
            "rating": rating,
            "explanation": (
                f"{rating['stars']}-star {occasion} look: "
                f"colour harmony {rating['dimensions'][1]['score']:.2f}, "
                f"occasion fit {rating['dimensions'][6]['score']:.2f}."
            ),
        })
    results.sort(key=lambda entry: entry["rating"]["total"], reverse=True)
    return results[:max(1, min(limit, 10))]


__all__ = [
    "layer_map", "validate_outfit", "create_outfit", "list_outfits", "get_outfit",
    "update_outfit", "rename_outfit", "duplicate_outfit", "share_outfit",
    "delete_outfit", "record_outfit_wear", "recently_worn", "outfit_history",
    "compare_outfits", "outfit_preview", "search_wardrobe", "organise_wardrobe",
    "backup_wardrobe", "restore_wardrobe", "customisation_cost",
    "validate_customisation", "save_design", "list_designs", "get_design",
    "design_versions", "restore_design_version", "duplicate_design",
    "share_design", "PROPORTION_RANGES", "BODY_PRESETS", "body_presets",
    "derive_measurements", "classify_shape", "get_body_profile",
    "update_body_profile", "blend_bodies", "fit_quality", "get_beauty_profile",
    "update_beauty_profile", "save_beauty_preset", "apply_beauty_preset",
    "salon_service", "colour_harmony", "rate_outfit", "recommend_outfits",
]
