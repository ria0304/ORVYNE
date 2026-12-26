"""Catalogue of fashion items, collections and rarity summaries."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

from ... import database
from ...services import inventory_service
from ..common import (
    GENDERS,
    OCCASIONS,
    RARITIES,
    RARITY_WEIGHT,
    SEASONS,
    FashionSystemError,
    badge_for_rarity,
    bounded_int,
    clean_text,
    colour_list,
    enum_value,
    text_list,
)
from ..wardrobe import fit_quality, rate_outfit
from .economy import price_breakdown
from .support import _new_id

CATALOGUE_COLLECTIONS: Tuple[str, ...] = (
    "Everyday Atelier", "Runway Archive", "Vintage Vault", "Avant Gallery",
    "Wedding Atelier", "Street Lab", "Sport Line", "Couture Salon",
)


CATALOGUE_SEED: Tuple[Dict[str, Any], ...] = (
    {"item_id": "look-linen-shirt", "name": "Relaxed linen shirt", "category": "top", "subcategory": "shirt", "gender": "unisex", "collection": "Everyday Atelier", "rarity": "common", "price": 90, "colors": ["#f2ead8"], "materials": ["linen"], "tags": ["minimal", "breathable"], "season": "summer", "occasion": "everyday", "stock": 50},
    {"item_id": "look-wide-trousers", "name": "Wide-leg trousers", "category": "bottom", "subcategory": "trousers", "gender": "unisex", "collection": "Everyday Atelier", "rarity": "common", "price": 110, "colors": ["#2b2b2b"], "materials": ["cotton"], "tags": ["tailored", "comfort"], "season": "all", "occasion": "work", "stock": 40},
    {"item_id": "look-slip-dress", "name": "Bias-cut slip dress", "category": "dress", "subcategory": "evening", "gender": "women", "collection": "Runway Archive", "rarity": "rare", "price": 320, "colors": ["#7a1f2b"], "materials": ["silk"], "tags": ["evening", "drape"], "season": "summer", "occasion": "evening", "stock": 8},
    {"item_id": "look-trench-coat", "name": "Classic trench", "category": "outerwear", "subcategory": "coat", "gender": "unisex", "collection": "Everyday Atelier", "rarity": "uncommon", "price": 260, "colors": ["#c8b28a"], "materials": ["cotton", "gabardine"], "tags": ["rain", "classic"], "season": "autumn", "occasion": "everyday", "stock": 20},
    {"item_id": "look-court-sneaker", "name": "Court sneaker", "category": "footwear", "subcategory": "sneakers", "gender": "unisex", "collection": "Street Lab", "rarity": "common", "price": 120, "colors": ["#ffffff"], "materials": ["leather"], "tags": ["street", "comfort"], "season": "all", "occasion": "street", "stock": 60},
    {"item_id": "look-stiletto-heel", "name": "Sculpted stiletto", "category": "footwear", "subcategory": "heels", "gender": "women", "collection": "Couture Salon", "rarity": "epic", "price": 540, "colors": ["#111111"], "materials": ["satin"], "tags": ["evening", "sculpted"], "season": "all", "occasion": "formal", "stock": 5},
    {"item_id": "look-oversized-blazer", "name": "Oversized blazer", "category": "outerwear", "subcategory": "blazer", "gender": "unisex", "collection": "Runway Archive", "rarity": "uncommon", "price": 230, "colors": ["#3a3f4a"], "materials": ["wool"], "tags": ["tailored", "power"], "season": "autumn", "occasion": "work", "stock": 15},
    {"item_id": "look-pearl-necklace", "name": "Baroque pearl necklace", "category": "jewellery", "subcategory": "necklace", "gender": "unisex", "collection": "Wedding Atelier", "rarity": "rare", "price": 300, "colors": ["#f7f1e3"], "materials": ["pearl", "gold"], "tags": ["bridal", "heirloom"], "season": "all", "occasion": "wedding", "stock": 10},
    {"item_id": "look-structured-bag", "name": "Structured top-handle bag", "category": "bag", "subcategory": "handbag", "gender": "unisex", "collection": "Couture Salon", "rarity": "rare", "price": 420, "colors": ["#4b2e2e"], "materials": ["leather"], "tags": ["luxury", "work"], "season": "all", "occasion": "work", "stock": 12},
    {"item_id": "look-aviator-sunglasses", "name": "Aviator sunglasses", "category": "eyewear", "subcategory": "sunglasses", "gender": "unisex", "collection": "Street Lab", "rarity": "uncommon", "price": 140, "colors": ["#b08d57"], "materials": ["metal"], "tags": ["summer", "street"], "season": "summer", "occasion": "everyday", "stock": 30},
    {"item_id": "look-cashmere-scarf", "name": "Cashmere scarf", "category": "scarf", "subcategory": "scarf", "gender": "unisex", "collection": "Everyday Atelier", "rarity": "uncommon", "price": 130, "colors": ["#8b6f5a"], "materials": ["cashmere"], "tags": ["warm", "gift"], "season": "winter", "occasion": "everyday", "stock": 25},
    {"item_id": "look-leather-belt", "name": "Leather belt", "category": "belt", "subcategory": "belt", "gender": "unisex", "collection": "Everyday Atelier", "rarity": "common", "price": 70, "colors": ["#1f1a17"], "materials": ["leather"], "tags": ["basic"], "season": "all", "occasion": "work", "stock": 45},
    {"item_id": "look-silk-gloves", "name": "Silk evening gloves", "category": "gloves", "subcategory": "gloves", "gender": "women", "collection": "Couture Salon", "rarity": "epic", "price": 210, "colors": ["#f5e6d3"], "materials": ["silk"], "tags": ["evening", "opera"], "season": "winter", "occasion": "evening", "stock": 6},
    {"item_id": "look-wedding-gown", "name": "Hand-beaded wedding gown", "category": "dress", "subcategory": "wedding", "gender": "women", "collection": "Wedding Atelier", "rarity": "legendary", "price": 1800, "colors": ["#fffaf0"], "materials": ["silk", "lace"], "tags": ["bridal", "beaded"], "season": "spring", "occasion": "wedding", "limited": True, "edition_size": 3, "stock": 3},
    {"item_id": "look-avant-garde-cape", "name": "Sculptural avant-garde cape", "category": "outerwear", "subcategory": "cape", "gender": "unisex", "collection": "Avant Gallery", "rarity": "legendary", "price": 1500, "colors": ["#101010"], "materials": ["wool", "mesh"], "tags": ["avant-garde", "art"], "season": "autumn", "occasion": "evening", "limited": True, "edition_size": 5, "stock": 5},
    {"item_id": "look-vintage-denim-jacket", "name": "Vintage 70s denim jacket", "category": "outerwear", "subcategory": "jacket", "gender": "unisex", "collection": "Vintage Vault", "rarity": "rare", "price": 180, "colors": ["#5b7fa3"], "materials": ["denim"], "tags": ["vintage", "retro"], "season": "spring", "occasion": "street", "stock": 4},
    {"item_id": "look-yoga-set", "name": "Seamless yoga set", "category": "top", "subcategory": "activewear", "gender": "unisex", "collection": "Sport Line", "rarity": "common", "price": 85, "colors": ["#7d8c6b"], "materials": ["knit"], "tags": ["sport", "stretch"], "season": "all", "occasion": "sport", "stock": 60},
)


def _catalogue_payload(row: database.FashionCatalogueItem, owned: bool = False) -> Dict[str, Any]:
    return {
        "item_id": row.item_id,
        "name": row.name,
        "category": row.category,
        "subcategory": row.subcategory,
        "gender": row.gender,
        "brand_id": row.brand_id,
        "designer_id": row.designer_id,
        "collection": row.collection,
        "rarity": row.rarity,
        "rarity_badge": badge_for_rarity(row.rarity),
        "price": int(row.price or 0),
        "colors": list(row.colors or []),
        "materials": list(row.materials or []),
        "tags": list(row.tags or []),
        "season": row.season,
        "occasion": row.occasion,
        "limited": bool(row.limited),
        "edition_size": int(row.edition_size or 0),
        "stock": int(row.stock or 0),
        "status": row.status,
        "owned": owned,
        "metadata": dict(row.metadata_json or {}),
    }


def ensure_catalogue(db: Session) -> int:
    """Seed the authored catalogue once (idempotent). Returns rows added."""
    added = 0
    existing = {
        row.item_id for row in db.query(database.FashionCatalogueItem).all()
    }
    for entry in CATALOGUE_SEED:
        if entry["item_id"] in existing:
            continue
        db.add(database.FashionCatalogueItem(
            item_id=entry["item_id"],
            name=entry["name"],
            category=entry["category"],
            subcategory=entry.get("subcategory", ""),
            gender=entry.get("gender", "unisex"),
            collection=entry.get("collection", ""),
            rarity=entry.get("rarity", "common"),
            price=int(entry.get("price", 0)),
            colors=list(entry.get("colors") or []),
            materials=list(entry.get("materials") or []),
            tags=list(entry.get("tags") or []),
            season=entry.get("season", "all"),
            occasion=entry.get("occasion", "everyday"),
            limited=bool(entry.get("limited")),
            edition_size=int(entry.get("edition_size", 0)),
            stock=int(entry.get("stock", 0)),
            metadata_json={"seed": True},
        ))
        existing.add(entry["item_id"])
        added += 1
    if added:
        db.commit()
    return added


def register_catalogue_item(
    db: Session,
    *,
    name: Any,
    category: Any,
    designer_id: Optional[str] = None,
    brand_id: Optional[str] = None,
    subcategory: Any = "",
    gender: Any = "unisex",
    collection: Any = "",
    rarity: Any = "common",
    price: Any = 0,
    colors: Any = None,
    materials: Any = None,
    tags: Any = None,
    season: Any = "all",
    occasion: Any = "everyday",
    limited: bool = False,
    edition_size: Any = 0,
    stock: Any = 0,
    metadata: Any = None,
) -> Dict[str, Any]:
    label = clean_text(name, 120)
    if not label:
        raise FashionSystemError(422, "A catalogue piece needs a name.")
    category_value = clean_text(category, 32).lower()
    if not category_value:
        raise FashionSystemError(422, "A catalogue piece needs a category.")
    rarity_value = enum_value(rarity, RARITIES, "rarity", "common")
    item_id = _new_id("look")
    row = database.FashionCatalogueItem(
        item_id=item_id,
        name=label,
        category=category_value,
        subcategory=clean_text(subcategory, 40),
        gender=enum_value(gender, GENDERS, "gender", "unisex"),
        brand_id=clean_text(brand_id, 64) or None,
        designer_id=clean_text(designer_id, 64) or None,
        collection=clean_text(collection, 80),
        rarity=rarity_value,
        price=bounded_int(price, 0, 0, 10_000_000),
        colors=colour_list(colors),
        materials=text_list(materials, 8, 40),
        tags=text_list(tags, 12),
        season=enum_value(season, SEASONS, "season", "all"),
        occasion=enum_value(occasion, OCCASIONS, "occasion", "everyday"),
        limited=bool(limited),
        edition_size=bounded_int(edition_size, 0, 0, 100_000),
        stock=bounded_int(stock, 0, 0, 1_000_000),
        metadata_json=metadata if isinstance(metadata, dict) else {},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _catalogue_payload(row)


def list_catalogue(
    db: Session,
    *,
    query: str = "",
    category: Optional[str] = None,
    gender: Optional[str] = None,
    rarity: Optional[str] = None,
    collection: Optional[str] = None,
    brand_id: Optional[str] = None,
    designer_id: Optional[str] = None,
    season: Optional[str] = None,
    occasion: Optional[str] = None,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    sort: str = "curated",
    limit: int = 60,
    offset: int = 0,
) -> Dict[str, Any]:
    ensure_catalogue(db)
    q = db.query(database.FashionCatalogueItem).filter_by(status="published")
    if category:
        q = q.filter_by(category=clean_text(category, 32).lower())
    if gender:
        q = q.filter_by(gender=clean_text(gender, 16).lower())
    if rarity:
        q = q.filter_by(rarity=clean_text(rarity, 16).lower())
    if collection:
        q = q.filter_by(collection=clean_text(collection, 80))
    if brand_id:
        q = q.filter_by(brand_id=clean_text(brand_id, 64))
    if designer_id:
        q = q.filter_by(designer_id=clean_text(designer_id, 64))
    if season:
        q = q.filter_by(season=clean_text(season, 16).lower())
    if occasion:
        q = q.filter_by(occasion=clean_text(occasion, 24).lower())
    if min_price is not None:
        q = q.filter(database.FashionCatalogueItem.price >= int(min_price))
    if max_price is not None:
        q = q.filter(database.FashionCatalogueItem.price <= int(max_price))
    if sort == "price_asc":
        q = q.order_by(database.FashionCatalogueItem.price.asc())
    elif sort == "price_desc":
        q = q.order_by(database.FashionCatalogueItem.price.desc())
    elif sort == "name":
        q = q.order_by(database.FashionCatalogueItem.name.asc())
    else:
        q = q.order_by(database.FashionCatalogueItem.id.asc())
    rows = q.all()
    needle = clean_text(query, 80).lower()
    if needle:
        rows = [
            row for row in rows
            if needle in " ".join([
                row.name, row.category, row.subcategory, row.collection,
                " ".join(row.tags or []), " ".join(row.materials or []),
            ]).lower()
        ]
    total = len(rows)
    page = rows[offset:offset + max(1, min(limit, 200))]
    return {
        "items": [_catalogue_payload(row) for row in page],
        "total": total,
        "collections": list(CATALOGUE_COLLECTIONS),
        "rarities": list(RARITIES),
        "sort": sort,
    }


def get_catalogue_item(db: Session, user_id: str, item_id: str) -> Dict[str, Any]:
    ensure_catalogue(db)
    row = db.query(database.FashionCatalogueItem).filter_by(item_id=clean_text(item_id, 80)).first()
    if row is None:
        raise FashionSystemError(404, "Catalogue piece not found")
    payload = _catalogue_payload(row, owned=inventory_service.owns(db, user_id, row.item_id))
    payload["collection_progress"] = collection_progress(db, user_id, row.collection) if row.collection else None
    return payload


def preview_catalogue_item(db: Session, user_id: str, item_id: str) -> Dict[str, Any]:
    """Try a catalogue piece on before buying it: fit, style rating and price."""
    ensure_catalogue(db)
    row = db.query(database.FashionCatalogueItem).filter_by(item_id=clean_text(item_id, 80)).first()
    if row is None:
        raise FashionSystemError(404, "Catalogue piece not found")
    garment = {
        "item_id": row.item_id, "name": row.name, "category": row.category,
        "color": (row.colors or [""])[0], "fabric": (row.materials or [""])[0],
        "brand": row.brand_id or "",
    }
    return {
        "item": _catalogue_payload(row, owned=inventory_service.owns(db, user_id, row.item_id)),
        "fit": fit_quality(db, user_id, {"category": row.category, "size": "M"}),
        "rating": rate_outfit([garment], {"occasion": row.occasion, "season": row.season}),
        "pricing": price_breakdown(row.price, rarity=row.rarity, limited=bool(row.limited)),
        "note": "Preview only: nothing is purchased or reserved.",
    }


def collection_progress(db: Session, user_id: str, collection: str) -> Dict[str, Any]:
    ensure_catalogue(db)
    rows = (
        db.query(database.FashionCatalogueItem)
        .filter_by(collection=clean_text(collection, 80), status="published")
        .all()
    )
    owned = [row.item_id for row in rows if inventory_service.owns(db, user_id, row.item_id)]
    return {
        "collection": clean_text(collection, 80),
        "total": len(rows),
        "owned": len(owned),
        "owned_item_ids": owned,
        "missing_item_ids": [row.item_id for row in rows if row.item_id not in owned],
        "completion": round(len(owned) / len(rows), 3) if rows else 0.0,
        "complete": bool(rows) and len(owned) == len(rows),
    }


def rarity_summary(db: Session, user_id: str) -> Dict[str, Any]:
    ensure_catalogue(db)
    rows = db.query(database.FashionCatalogueItem).all()
    owned_rows = {row.item_id for row in inventory_service.list_owned_rows(db, user_id)}
    tiers: Dict[str, Dict[str, int]] = {tier: {"total": 0, "owned": 0} for tier in RARITIES}
    for row in rows:
        tier = row.rarity if row.rarity in tiers else "common"
        tiers[tier]["total"] += 1
        if row.item_id in owned_rows:
            tiers[tier]["owned"] += 1
    return {
        "tiers": tiers,
        "score": sum(RARITY_WEIGHT[tier] * counts["owned"] for tier, counts in tiers.items()),
        "limited_editions_owned": sum(
            1 for row in rows if row.limited and row.item_id in owned_rows
        ),
    }
