"""Wardrobe search, facets, organisation and per-item metadata."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ...services import inventory_service
from ..common import (
    MAX_TAGS,
    OCCASIONS,
    RARITIES,
    SEASONS,
    FashionSystemError,
    bounded_int,
    clean_text,
    enum_value,
    text_list,
)
from .support import _iso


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


def _meta_payload(row: database.WardrobeItemMeta) -> Dict[str, Any]:
    return {
        "item_id": row.item_id,
        "favorite": bool(row.favorite),
        "archived": bool(row.archived),
        "tags": list(row.tags or []),
        "occasions": list(row.occasions or []),
        "seasons": list(row.seasons or []),
        "notes": row.notes,
        "customization": dict(row.customization or {}),
        "updated_at": _iso(row.updated_at),
    }


def _meta_enum_list(raw: Any, allowed: Iterable[str], field: str) -> List[str]:
    return [enum_value(entry, allowed, field, "") for entry in text_list(raw, MAX_TAGS)]


def update_item_meta(
    db: Session,
    user_id: str,
    item_id: Any,
    *,
    favorite: Any = None,
    archived: Any = None,
    tags: Any = None,
    occasions: Any = None,
    seasons: Any = None,
    notes: Any = None,
) -> Dict[str, Any]:
    """Favourite, archive or tag one owned piece (the meta search reads)."""
    item = clean_text(item_id, 255)
    if not item:
        raise FashionSystemError(422, "Choose a wardrobe item.")
    if not inventory_service.owns(db, user_id, item):
        raise FashionSystemError(409, "You do not own that piece.")
    row = db.query(database.WardrobeItemMeta).filter_by(user_id=user_id, item_id=item).first()
    if row is None:
        row = database.WardrobeItemMeta(user_id=user_id, item_id=item)
        db.add(row)
    if favorite is not None:
        row.favorite = bool(favorite)
    if archived is not None:
        row.archived = bool(archived)
    if tags is not None:
        row.tags = text_list(tags, MAX_TAGS)
    if occasions is not None:
        row.occasions = _meta_enum_list(occasions, OCCASIONS, "occasions")
    if seasons is not None:
        row.seasons = _meta_enum_list(seasons, SEASONS, "seasons")
    if notes is not None:
        row.notes = clean_text(notes, 500)
    db.commit()
    db.refresh(row)
    return _meta_payload(row)
