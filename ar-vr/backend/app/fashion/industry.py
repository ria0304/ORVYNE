"""Fashion industry 2.0: catalogue, brands, careers, studio, shows, commerce.

This module implements the professional half of the fashion system on top of
the existing brand/runway tables:

- **Catalogue**: authored world pieces with categories, collections, rarity
  tiers, limited editions and collection completion tracking.
- **Brand lifecycle**: brand profiles, campaigns, loyalty, reputation
  dimensions and ownership acquisition.
- **Careers**: designer, model, stylist, photographer and influencer tracks
  with XP, ranks, portfolios, contracts (briefs, deadlines, revisions,
  feedback, approval, payment) and specialisations.
- **Studio**: equipment, materials, employees, upgrades and manufacturing
  orders with quality control, failures and delays.
- **Shows**: runway sessions with casting, model preparation, seating,
  audience reactions, judging, awards and replays alongside the existing
  ``runway_shows`` flow.
- **Competitions**: scheduled challenges with multi-criteria judging, public
  voting, anti-manipulation rules, rankings and results.
- **Boutiques**: player-owned stores with stock, pricing, staff, NPC/player
  customers, sales, reputation and multiple branches.
- **Marketplace**: resale and design listings, bids, offers, provenance,
  price history, wishlist alerts, counterfeit reports and wallet settlement
  that can never duplicate an item.

Money moves through the existing append-only mall ledger; every spend or
payout is idempotent and bounded. Nothing here creates an item out of thin
air: resale requires the seller to own the piece, and manufacturing consumes
materials first.
"""
from __future__ import annotations

import math
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from ...app import database, mall
from ..services import inventory_service
from .common import CAREER_RANKS, CAREER_ROLES, CATEGORY_SLOT, COMPETITION_KINDS, CONDITIONS, CONTRACT_STATUSES, GENDERS, MAX_BOUTIQUES, MAX_LISTINGS, OCCASIONS, RARITIES, RARITY_PRICE_MULTIPLIER, RARITY_WEIGHT, SEASONS, STYLE_AESTHETICS, TREND_STATES, VISIBILITIES, FashionSystemError, badge_for_rarity, bounded_float, bounded_int, clamp, clean_text, colour_list, enum_value, hex_colour, normalise_items, rank_for_xp, text_list, utcnow
from .wardrobe import rate_outfit

# ── Shared helpers ──────────────────────────────────────────────────────


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _day(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


# ── Catalogue ──────────────────────────────────────────────────────────

CATALOGUE_COLLECTIONS: Tuple[str, ...] = (
    "Everyday Atelier", "Runway Archive", "Vintage Vault", "Avant Gallery",
    "Wedding Atelier", "Street Lab", "Sport Line", "Couture Salon",
)

# Authored seed pieces: enough to exercise every category, rarity and
# collection without shipping any external asset.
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


# ── Brand lifecycle ────────────────────────────────────────────────────

BRAND_TIERS = ("high_street", "contemporary", "luxury", "couture")
CAMPAIGN_KINDS = ("launch", "seasonal", "collab", "editorial", "influencer")


def _brand_row(db: Session, brand_id: str) -> database.FashionBrand:
    row = db.query(database.FashionBrand).filter_by(brand_id=clean_text(brand_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Fashion label not found")
    return row


def _require_brand_manager(db: Session, user_id: str, brand: database.FashionBrand) -> None:
    if brand.owner_id == user_id:
        return
    member = db.query(database.FashionBrandMember).filter_by(brand_id=brand.brand_id, user_id=user_id).first()
    if member is None or member.role not in ("owner", "manager"):
        raise FashionSystemError(403, "Only the label's owner or a manager can do that.")


def _brand_profile(db: Session, brand_id: str) -> database.FashionBrandProfile:
    row = db.query(database.FashionBrandProfile).filter_by(brand_id=brand_id).first()
    if row is None:
        row = database.FashionBrandProfile(brand_id=brand_id)
        db.add(row)
        db.flush()
    return row


def brand_profile(db: Session, brand_id: str) -> Dict[str, Any]:
    brand = _brand_row(db, brand_id)
    profile = db.query(database.FashionBrandProfile).filter_by(brand_id=brand.brand_id).first()
    collections = db.query(database.FashionCollection).filter_by(brand_id=brand.brand_id).count()
    published = (
        db.query(database.FashionCollection)
        .filter_by(brand_id=brand.brand_id, status="published")
        .count()
    )
    return {
        "brand": {
            "brand_id": brand.brand_id, "name": brand.name, "tagline": brand.tagline,
            "description": brand.description, "aesthetic": brand.aesthetic,
            "price_tier": brand.price_tier, "palette": list(brand.palette or []),
            "logo": dict(brand.logo or {}), "visibility": brand.visibility,
            "reputation": int(brand.reputation or 0), "followers": int(brand.followers or 0),
            "status": brand.status, "owner_id": brand.owner_id,
        },
        "history": list(profile.history or []) if profile else [],
        "campaigns": list(profile.campaigns or []) if profile else [],
        "exclusivity": profile.exclusivity if profile else "open",
        "loyalty": dict(profile.loyalty or {}) if profile else {},
        "reputation_dimensions": dict(profile.reputation or {}) if profile else {},
        "acquired_from": profile.acquired_from if profile else None,
        "collections": collections,
        "published_collections": published,
        "rarity_of_house": (
            "legendary" if published >= 12 else "epic" if published >= 6
            else "rare" if published >= 3 else "uncommon" if published >= 1 else "common"
        ),
    }


def update_brand_identity(db: Session, user_id: str, brand_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    brand = _brand_row(db, brand_id)
    _require_brand_manager(db, user_id, brand)
    profile = _brand_profile(db, brand.brand_id)
    changed: List[str] = []
    if "exclusivity" in patch and patch["exclusivity"] is not None:
        profile.exclusivity = enum_value(
            patch["exclusivity"], ("open", "invitation", "limited", "members"), "exclusivity", "open",
        )
        changed.append("exclusivity")
    if "loyalty" in patch and isinstance(patch["loyalty"], dict):
        loyalty = dict(profile.loyalty or {})
        for key in ("programme", "tiers", "benefits"):
            if key in patch["loyalty"]:
                loyalty[key] = patch["loyalty"][key]
        profile.loyalty = loyalty
        changed.append("loyalty")
    if "reputation" in patch and isinstance(patch["reputation"], dict):
        dimensions = dict(profile.reputation or {})
        for key in ("craft", "buzz", "consistency", "ethics", "accessibility"):
            if key in patch["reputation"]:
                dimensions[key] = bounded_int(patch["reputation"][key], 0, 0, 100)
        profile.reputation = dimensions
        changed.append("reputation")
    if changed:
        history = list(profile.history or [])
        history.append({"at": _iso(utcnow()), "by": user_id, "changed": changed})
        profile.history = history[-100:]
        db.commit()
    return brand_profile(db, brand.brand_id)


def launch_campaign(
    db: Session,
    user_id: str,
    brand_id: str,
    *,
    title: Any,
    kind: Any = "launch",
    budget: Any = 0,
    starts_day: Any = 0,
    ends_day: Any = 0,
    description: Any = "",
) -> Dict[str, Any]:
    brand = _brand_row(db, brand_id)
    _require_brand_manager(db, user_id, brand)
    profile = _brand_profile(db, brand.brand_id)
    campaign = {
        "campaign_id": _new_id("camp"),
        "title": clean_text(title, 120) or "Untitled campaign",
        "kind": enum_value(kind, CAMPAIGN_KINDS, "kind", "launch"),
        "budget": bounded_int(budget, 0, 0, 1_000_000),
        "starts_day": _day(starts_day),
        "ends_day": _day(ends_day),
        "description": clean_text(description, 500),
        "status": "planned",
        "created_by": user_id,
        "created_at": _iso(utcnow()),
    }
    campaigns = list(profile.campaigns or [])
    if len(campaigns) >= 50:
        raise FashionSystemError(409, "This label already has 50 campaigns; finish or archive one.")
    campaigns.append(campaign)
    profile.campaigns = campaigns
    history = list(profile.history or [])
    history.append({"at": _iso(utcnow()), "by": user_id, "changed": ["campaign"], "campaign_id": campaign["campaign_id"]})
    profile.history = history[-100:]
    db.commit()
    return campaign


def list_campaigns(db: Session, brand_id: str) -> List[Dict[str, Any]]:
    _brand_row(db, brand_id)
    profile = db.query(database.FashionBrandProfile).filter_by(brand_id=brand_id).first()
    return list(profile.campaigns or []) if profile else []


def acquire_brand(db: Session, buyer_id: str, brand_id: str, price: Any = 0) -> Dict[str, Any]:
    """Transfer a label to a new owner, settling the price through the ledger."""
    brand = _brand_row(db, brand_id)
    if brand.owner_id == buyer_id:
        raise FashionSystemError(422, "You already own this label.")
    amount = bounded_int(price, 0, 0, 10_000_000)
    profile = _brand_profile(db, brand.brand_id)
    previous = brand.owner_id
    if amount > 0:
        try:
            mall.transfer_credits(
                db,
                sender_id=buyer_id,
                receiver_id=previous,
                amount=amount,
                kind="fashion_brand_acquisition",
                description=f"Acquired {brand.name}",
                idempotency_key=f"fashion-brand-acquire:{brand.brand_id}:{buyer_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    brand.owner_id = buyer_id
    profile.acquired_from = previous
    profile.acquired_at = utcnow()
    history = list(profile.history or [])
    history.append({"at": _iso(utcnow()), "kind": "acquisition", "from": previous, "to": buyer_id, "price": amount})
    profile.history = history[-100:]
    db.commit()
    return brand_profile(db, brand.brand_id)


# ── Careers ────────────────────────────────────────────────────────────

CAREER_SPECIALISATIONS: Dict[str, Tuple[str, ...]] = {
    "designer": ("couture", "streetwear", "bridal", "sustainable", "knitwear", "accessories"),
    "model": ("runway", "editorial", "commercial", "catalogue", "campaign"),
    "stylist": ("celebrity", "editorial", "runway", "personal", "wardrobe"),
    "photographer": ("editorial", "campaign", "portrait", "runway", "product"),
    "influencer": ("fashion", "beauty", "lifestyle", "sustainable", "luxury"),
}

_SALARY_BASE = {"designer": 60, "model": 40, "stylist": 35, "photographer": 45, "influencer": 30}
_RANK_MULTIPLIER = {"aspirant": 1.0, "professional": 1.6, "elite": 2.4, "icon": 3.5}


def salary_for(role: str, rank: str) -> int:
    role_key = role if role in _SALARY_BASE else "designer"
    rank_key = rank if rank in _RANK_MULTIPLIER else "aspirant"
    return int(round(_SALARY_BASE[role_key] * _RANK_MULTIPLIER[rank_key]))


def _career_payload(row: database.FashionCareer) -> Dict[str, Any]:
    from .common import CAREER_RANK_XP

    rank = rank_for_xp(int(row.xp or 0))
    next_rank = None
    for candidate in CAREER_RANKS:
        if CAREER_RANK_XP[candidate] > int(row.xp or 0):
            next_rank = candidate
            break
    threshold = CAREER_RANK_XP.get(next_rank, CAREER_RANK_XP["icon"]) if next_rank else CAREER_RANK_XP["icon"]
    floor = CAREER_RANK_XP[rank]
    progress = clamp((int(row.xp or 0) - floor) / max(1, threshold - floor))
    return {
        "role": row.role, "xp": int(row.xp or 0), "rank": rank,
        "next_rank": next_rank, "xp_to_next": max(0, threshold - int(row.xp or 0)),
        "progress": round(progress, 3), "reputation": int(row.reputation or 0),
        "specialisation": row.specialisation, "portfolio": list(row.portfolio or []),
        "income": int(row.income or 0), "royalties": int(row.royalties or 0),
        "achievements": list(row.achievements or []), "milestones": list(row.milestones or []),
        "salary": salary_for(row.role, rank),
        "updated_at": _iso(row.updated_at),
    }


def _career_row(db: Session, user_id: str, role: str) -> database.FashionCareer:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    row = db.query(database.FashionCareer).filter_by(user_id=user_id, role=role_value).first()
    if row is None:
        row = database.FashionCareer(user_id=user_id, role=role_value)
        db.add(row)
        db.flush()
    return row


def get_career(db: Session, user_id: str, role: str) -> Dict[str, Any]:
    row = _career_row(db, user_id, role)
    db.commit()
    return {
        **_career_payload(row),
        "specialisations": list(CAREER_SPECIALISATIONS.get(row.role, ())),
        "contracts": list_contracts(db, user_id, role=row.role, limit=5),
    }


def _progress_row(db: Session, user_id: str) -> database.FashionProgress:
    row = db.query(database.FashionProgress).filter_by(user_id=user_id).first()
    if row is None:
        row = database.FashionProgress(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def get_progress(db: Session, user_id: str) -> Dict[str, Any]:
    row = _progress_row(db, user_id)
    db.commit()
    return {
        "xp": dict(row.xp or {}), "reputation": dict(row.reputation or {}),
        "achievements": list(row.achievements or []), "milestones": list(row.milestones or []),
        "history": list(row.history or []),
    }


def award_career_xp(
    db: Session,
    user_id: str,
    role: str,
    amount: Any,
    reason: Any = "",
    achievement: Optional[str] = None,
) -> Dict[str, Any]:
    gained = bounded_int(amount, 0, 0, 10_000)
    if gained <= 0:
        raise FashionSystemError(422, "XP amount must be positive.")
    row = _career_row(db, user_id, role)
    before_rank = rank_for_xp(int(row.xp or 0))
    row.xp = int(row.xp or 0) + gained
    after_rank = rank_for_xp(int(row.xp))
    row.rank = after_rank
    levelled = after_rank != before_rank
    if levelled:
        milestones = list(row.milestones or [])
        milestones.append({"kind": "rank", "rank": after_rank, "at": _iso(utcnow()), "reason": clean_text(reason, 120)})
        row.milestones = milestones[-50:]
        achievements = list(row.achievements or [])
        label = f"Reached {after_rank} as a {row.role}"
        if label not in achievements:
            achievements.append(label)
        row.achievements = achievements[-100:]
    progress = _progress_row(db, user_id)
    xp_map = dict(progress.xp or {})
    xp_map[row.role] = int(xp_map.get(row.role, 0)) + gained
    progress.xp = xp_map
    if achievement:
        achievements = list(progress.achievements or [])
        if achievement not in achievements:
            achievements.append(achievement)
        progress.achievements = achievements[-200:]
    history = list(progress.history or [])
    history.append({"at": _iso(utcnow()), "role": row.role, "xp": gained, "reason": clean_text(reason, 120)})
    progress.history = history[-100:]
    db.commit()
    db.refresh(row)
    return {"career": _career_payload(row), "levelled_up": levelled, "rank": after_rank}


def career_leaderboard(db: Session, role: str, limit: int = 10) -> List[Dict[str, Any]]:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    rows = (
        db.query(database.FashionCareer)
        .filter_by(role=role_value)
        .order_by(database.FashionCareer.xp.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    return [
        {"user_id": row.user_id, "xp": int(row.xp or 0), "rank": rank_for_xp(int(row.xp or 0)), "reputation": int(row.reputation or 0)}
        for row in rows
    ]


def add_portfolio_entry(
    db: Session,
    user_id: str,
    role: str,
    *,
    title: Any,
    kind: Any = "work",
    ref_id: Any = "",
    description: Any = "",
) -> Dict[str, Any]:
    row = _career_row(db, user_id, role)
    portfolio = list(row.portfolio or [])
    if len(portfolio) >= 100:
        raise FashionSystemError(409, "The portfolio is full; archive an older entry first.")
    entry = {
        "title": clean_text(title, 120) or "Untitled",
        "kind": clean_text(kind, 24) or "work",
        "ref_id": clean_text(ref_id, 80),
        "description": clean_text(description, 300),
        "at": _iso(utcnow()),
    }
    portfolio.append(entry)
    row.portfolio = portfolio
    db.commit()
    return entry


# ── Contracts (designer briefs, model bookings, styling, shoots, campaigns) ──


def _contract_payload(row: database.FashionContract) -> Dict[str, Any]:
    return {
        "contract_id": row.contract_id, "role": row.role,
        "counterpart_kind": row.counterpart_kind, "counterpart_id": row.counterpart_id,
        "kind": row.kind, "title": row.title, "brief": dict(row.brief or {}),
        "budget": int(row.budget or 0), "deadline_day": int(row.deadline_day or 0),
        "status": row.status, "revisions": int(row.revisions or 0),
        "feedback": list(row.feedback or []), "deliverable": dict(row.deliverable or {}),
        "rating": int(row.rating or 0),
        "created_at": _iso(row.created_at), "updated_at": _iso(row.updated_at),
    }


def _contract_row(db: Session, user_id: str, contract_id: str) -> database.FashionContract:
    row = db.query(database.FashionContract).filter_by(user_id=user_id, contract_id=contract_id).first()
    if row is None:
        raise FashionSystemError(404, "Contract not found")
    return row


def offer_contract(
    db: Session,
    user_id: str,
    *,
    role: Any = "designer",
    counterpart_kind: Any = "brand",
    counterpart_id: Any = "",
    kind: Any = "commission",
    title: Any = "",
    brief: Any = None,
    budget: Any = 0,
    deadline_day: Any = 0,
) -> Dict[str, Any]:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    brief_data = brief if isinstance(brief, dict) else {}
    row = database.FashionContract(
        contract_id=_new_id("ctr"),
        user_id=user_id,
        role=role_value,
        counterpart_kind=clean_text(counterpart_kind, 16) or "brand",
        counterpart_id=clean_text(counterpart_id, 80),
        kind=clean_text(kind, 24) or "commission",
        title=clean_text(title, 120) or "Fashion brief",
        brief=brief_data,
        budget=bounded_int(budget, 0, 0, 1_000_000),
        deadline_day=_day(deadline_day),
        status="offered",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def list_contracts(
    db: Session,
    user_id: str,
    *,
    role: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    q = db.query(database.FashionContract).filter_by(user_id=user_id)
    if role:
        q = q.filter_by(role=enum_value(role, CAREER_ROLES, "role", "designer"))
    if status:
        q = q.filter_by(status=clean_text(status, 16))
    rows = q.order_by(database.FashionContract.created_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_contract_payload(row) for row in rows]


def accept_contract(db: Session, user_id: str, contract_id: str) -> Dict[str, Any]:
    row = _contract_row(db, user_id, contract_id)
    if row.status != "offered":
        raise FashionSystemError(409, "That contract is not waiting for acceptance.")
    row.status = "active"
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def submit_contract(
    db: Session,
    user_id: str,
    contract_id: str,
    *,
    deliverable: Any = None,
    day: Any = 0,
) -> Dict[str, Any]:
    row = _contract_row(db, user_id, contract_id)
    if row.status not in ("active", "revision"):
        raise FashionSystemError(409, "That contract is not active.")
    today = _day(day)
    late = today > int(row.deadline_day or 0) and int(row.deadline_day or 0) > 0
    payload = deliverable if isinstance(deliverable, dict) else {"note": clean_text(deliverable, 300)}
    payload["submitted_day"] = today
    payload["late"] = late
    row.deliverable = payload
    row.status = "submitted"
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def review_contract(
    db: Session,
    user_id: str,
    contract_id: str,
    *,
    approve: bool = True,
    feedback: Any = "",
    rating: Any = 0,
) -> Dict[str, Any]:
    row = _contract_row(db, user_id, contract_id)
    if row.status != "submitted":
        raise FashionSystemError(409, "Nothing has been submitted for review.")
    feedback_list = list(row.feedback or [])
    feedback_list.append({"at": _iso(utcnow()), "text": clean_text(feedback, 300), "approved": bool(approve)})
    row.feedback = feedback_list[-20:]
    if approve:
        row.status = "approved"
        row.rating = bounded_int(rating, 3, 0, 5)
    else:
        row.revisions = int(row.revisions or 0) + 1
        row.status = "revision" if row.revisions < 3 else "declined"
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def claim_contract_reward(db: Session, user_id: str, contract_id: str) -> Dict[str, Any]:
    row = _contract_row(db, user_id, contract_id)
    if row.status != "approved":
        raise FashionSystemError(409, "Only approved contracts pay out.")
    if (row.deliverable or {}).get("paid"):
        raise FashionSystemError(409, "That contract has already been paid.")
    penalty = 0
    if (row.deliverable or {}).get("late"):
        penalty = min(int(row.budget or 0), 10 * max(0, int(row.deliverable.get("submitted_day", 0)) - int(row.deadline_day or 0)))
    payout = max(0, int(row.budget or 0) - penalty)
    if payout > 0:
        try:
            mall.apply_credit_delta(
                db, user_id, amount=payout, kind="fashion_contract_income",
                description=f"Fashion contract: {row.title}",
                idempotency_key=f"fashion-contract:{row.contract_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    deliverable = dict(row.deliverable or {})
    deliverable["paid"] = True
    deliverable["payout"] = payout
    row.deliverable = deliverable
    career = _career_row(db, user_id, row.role)
    career.income = int(career.income or 0) + payout
    if row.rating:
        career.reputation = int(career.reputation or 0) + row.rating
    db.commit()
    db.refresh(row)
    return {"contract": _contract_payload(row), "paid": payout, "penalty": penalty}


# ── Studio and production ─────────────────────────────────────────────

DEFAULT_STUDIO_MATERIALS = {"fabric": 20, "thread": 20, "trim": 5}
MATERIAL_COST = {"fabric": 12, "thread": 4, "trim": 9}
PRODUCTION_MATERIALS = {"fabric": 2, "thread": 1}


def _studio_payload(row: database.FashionStudio) -> Dict[str, Any]:
    return {
        "level": int(row.level or 1), "capacity": int(row.capacity or 2),
        "equipment": list(row.equipment or []), "materials": dict(row.materials or {}),
        "employees": list(row.employees or []), "quality_bonus": int(row.quality_bonus or 0),
        "upgrade_cost": {
            "fabric": 5 * int(row.level or 1),
            "thread": 3 * int(row.level or 1),
        },
    }


def get_studio(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if row is None:
        row = database.FashionStudio(
            user_id=user_id,
            equipment=["sewing-machine"],
            materials=dict(DEFAULT_STUDIO_MATERIALS),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return _studio_payload(row)


def upgrade_studio(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if row is None:
        get_studio(db, user_id)
        row = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    if int(row.level or 1) >= 10:
        raise FashionSystemError(409, "The studio is already at its maximum level.")
    cost = {"fabric": 5 * int(row.level), "thread": 3 * int(row.level)}
    materials = dict(row.materials or {})
    for material, amount in cost.items():
        if int(materials.get(material, 0)) < amount:
            raise FashionSystemError(409, f"Not enough {material} to upgrade the studio.")
    for material, amount in cost.items():
        materials[material] = int(materials.get(material, 0)) - amount
    row.materials = materials
    row.level = int(row.level or 1) + 1
    row.capacity = int(row.capacity or 2) + 1
    row.quality_bonus = int(row.quality_bonus or 0) + 2
    equipment = list(row.equipment or [])
    for candidate in ("overlocker", "embroidery-frame", "industrial-press", "dress-form", "cutting-table"):
        if len(equipment) < int(row.level) + 1 and candidate not in equipment:
            equipment.append(candidate)
    row.equipment = equipment
    db.commit()
    db.refresh(row)
    return _studio_payload(row)


def buy_studio_material(db: Session, user_id: str, material: Any, quantity: Any = 1) -> Dict[str, Any]:
    key = str(material or "").strip().lower()
    if key not in MATERIAL_COST:
        raise FashionSystemError(422, f"material must be one of: {', '.join(MATERIAL_COST)}")
    amount = bounded_int(quantity, 1, 1, 100)
    cost = MATERIAL_COST[key] * amount
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if studio is None:
        get_studio(db, user_id)
        studio = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    try:
        mall.apply_credit_delta(
            db, user_id, amount=-cost, kind="fashion_material",
            description=f"Bought {amount} {key}",
            idempotency_key=f"fashion-material:{user_id}:{key}:{uuid.uuid4().hex}",
            commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        raise FashionSystemError(exc.status_code, exc.detail) from exc
    materials = dict(studio.materials or {})
    materials[key] = int(materials.get(key, 0)) + amount
    studio.materials = materials
    db.commit()
    return {"studio": _studio_payload(studio), "spent": cost}


def hire_studio_employee(
    db: Session,
    user_id: str,
    *,
    name: Any,
    role: Any = "tailor",
    salary: Any = 0,
) -> Dict[str, Any]:
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if studio is None:
        get_studio(db, user_id)
        studio = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    employees = list(studio.employees or [])
    if len(employees) >= int(studio.capacity or 2) * 2:
        raise FashionSystemError(409, "No more desks in the studio; upgrade it first.")
    employee = {
        "employee_id": _new_id("emp"), "name": clean_text(name, 80) or "Studio assistant",
        "role": enum_value(role, ("tailor", "designer", "pattern-cutter", "publicist", "model"), "role", "tailor"),
        "salary": bounded_int(salary, 0, 0, 100_000), "hired_at": _iso(utcnow()),
    }
    employees.append(employee)
    studio.employees = employees
    if employee["role"] == "tailor":
        studio.quality_bonus = int(studio.quality_bonus or 0) + 3
    db.commit()
    return {"studio": _studio_payload(studio), "employee": employee}


def _production_payload(row: database.FashionProductionOrder) -> Dict[str, Any]:
    return {
        "order_id": row.order_id, "design_id": row.design_id,
        "collection_id": row.collection_id, "item_name": row.item_name,
        "category": row.category, "quantity": int(row.quantity or 1),
        "quality": int(row.quality or 0), "cost": int(row.cost or 0),
        "status": row.status, "progress": int(row.progress or 0),
        "due_day": int(row.due_day or 0), "failures": int(row.failures or 0),
        "started_day": int(row.started_day or 0), "materials": dict(row.materials or {}),
        "created_at": _iso(row.created_at),
    }


def start_production(
    db: Session,
    user_id: str,
    *,
    item_name: Any,
    category: Any = "top",
    quantity: Any = 1,
    design_id: Any = "",
    collection_id: Optional[str] = None,
    day: Any = 0,
) -> Dict[str, Any]:
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if studio is None:
        get_studio(db, user_id)
        studio = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    running = (
        db.query(database.FashionProductionOrder)
        .filter_by(user_id=user_id, status="running")
        .count()
    )
    if running >= int(studio.capacity or 2):
        raise FashionSystemError(409, "All production lines are busy; wait or upgrade the studio.")
    count = bounded_int(quantity, 1, 1, 20)
    needed = {material: amount * count for material, amount in PRODUCTION_MATERIALS.items()}
    materials = dict(studio.materials or {})
    for material, amount in needed.items():
        if int(materials.get(material, 0)) < amount:
            raise FashionSystemError(409, f"Not enough {material} for {count} piece(s).")
    for material, amount in needed.items():
        materials[material] = int(materials.get(material, 0)) - amount
    studio.materials = materials
    quality = clamp(
        45 + int(studio.level or 1) * 5 + int(studio.quality_bonus or 0) - (5 if count > 5 else 0),
        10, 99,
    )
    today = _day(day)
    row = database.FashionProductionOrder(
        order_id=_new_id("prod"),
        user_id=user_id,
        design_id=clean_text(design_id, 64),
        collection_id=clean_text(collection_id, 64) or None,
        item_name=clean_text(item_name, 120) or "Atelier piece",
        category=clean_text(category, 32) or "top",
        quantity=count,
        quality=int(quality),
        cost=sum(MATERIAL_COST.get(material, 0) * amount for material, amount in needed.items()),
        due_day=today + max(1, math.ceil(count / 2)),
        started_day=today,
        materials=needed,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _production_payload(row)


def advance_production(
    db: Session,
    user_id: str,
    order_id: str,
    *,
    days: Any = 1,
) -> Dict[str, Any]:
    row = db.query(database.FashionProductionOrder).filter_by(user_id=user_id, order_id=order_id).first()
    if row is None:
        raise FashionSystemError(404, "Production order not found")
    if row.status != "running":
        raise FashionSystemError(409, "That production order is already finished.")
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    step = 20 + (int(studio.level or 1) * 10 if studio is not None else 10)
    row.progress = min(100, int(row.progress or 0) + step * bounded_int(days, 1, 1, 10))
    if row.progress >= 100:
        if int(row.quality or 0) < 40:
            row.status = "failed"
            row.failures = int(row.failures or 0) + 1
        else:
            row.status = "completed"
            produced_id = f"atelier:{row.order_id}"
            inventory_service.grant(
                db, user_id, item_id=produced_id, source="craft", kind="garment",
                name=row.item_name, quantity=int(row.quantity or 1),
                appearance={"category": row.category, "quality": int(row.quality or 0)},
                details={"design_id": row.design_id, "order_id": row.order_id, "atelier": True},
                transaction_id=f"production:{row.order_id}", commit=False,
            )
            existing = db.query(database.FashionCatalogueItem).filter_by(item_id=produced_id).first()
            if existing is None:
                tier = (
                    "legendary" if row.quality >= 90 else "epic" if row.quality >= 75
                    else "rare" if row.quality >= 60 else "uncommon" if row.quality >= 45 else "common"
                )
                db.add(database.FashionCatalogueItem(
                    item_id=produced_id, name=row.item_name, category=row.category,
                    designer_id=user_id, collection="Atelier Production", rarity=tier,
                    price=int(row.quality or 0) * 4, stock=int(row.quantity or 1),
                    metadata_json={"order_id": row.order_id, "quality": int(row.quality or 0)},
                ))
    db.commit()
    db.refresh(row)
    return _production_payload(row)


def list_production_orders(db: Session, user_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionProductionOrder)
        .filter_by(user_id=user_id)
        .order_by(database.FashionProductionOrder.created_at.desc())
        .all()
    )
    return [_production_payload(row) for row in rows]


# ── Runway show sessions ──────────────────────────────────────────────

REACTIONS = ("applause", "cheer", "gasp", "critique")
WALK_STYLES = ("editorial", "fierce", "soft", "commercial", "couture")


def _show_payload(row: database.FashionShowSession) -> Dict[str, Any]:
    return {
        "show_id": row.show_id, "venue_id": row.venue_id,
        "stage": dict(row.stage or {}), "schedule_day": int(row.schedule_day or 0),
        "soundtrack": row.soundtrack, "lighting": row.lighting,
        "seating": dict(row.seating or {}), "judges": list(row.judges or []),
        "audience": list(row.audience or []), "reactions": dict(row.reactions or {}),
        "awards": list(row.awards or []), "replay": dict(row.replay or {}),
        "status": row.status, "created_at": _iso(row.created_at),
    }


def _show_row(db: Session, show_id: str) -> database.FashionShowSession:
    row = db.query(database.FashionShowSession).filter_by(show_id=clean_text(show_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Show session not found")
    return row


def open_show_session(
    db: Session,
    user_id: str,
    *,
    title: Any,
    venue_id: Any = "",
    stage: Any = None,
    soundtrack: Any = "",
    lighting: Any = "spotlight",
    judges: Any = None,
    schedule_day: Any = 0,
    show_id: Optional[str] = None,
    kind: Any = "public",
) -> Dict[str, Any]:
    target_show = clean_text(show_id, 64)
    if target_show:
        show = db.query(database.FashionRunwayShow).filter_by(show_id=target_show).first()
        if show is None:
            raise FashionSystemError(404, "Runway show not found")
        if show.host_user_id != user_id:
            brand = db.query(database.FashionBrand).filter_by(brand_id=show.brand_id).first() if show.brand_id else None
            if brand is None or brand.owner_id != user_id:
                raise FashionSystemError(403, "Only the host or the label's owner can open this show.")
    else:
        target_show = _new_id("show")
    existing = db.query(database.FashionShowSession).filter_by(show_id=target_show).first()
    if existing is not None:
        return _show_payload(existing)
    judge_entries = []
    for raw in (judges or [])[:5]:
        entry = raw if isinstance(raw, dict) else {"user_id": raw}
        judge_id = clean_text(entry.get("user_id"), 64)
        if judge_id and judge_id != user_id and judge_id not in {item["user_id"] for item in judge_entries}:
            judge_entries.append({"user_id": judge_id, "role": clean_text(entry.get("role"), 24) or "judge"})
    stage_doc = stage if isinstance(stage, dict) else {}
    stage_doc = {
        "title": clean_text(title, 120) or "Fashion show",
        "kind": enum_value(kind, ("public", "private", "brand", "seasonal", "themed"), "kind", "public"),
        "cast": [],
        "prepared": [],
        "runway": stage_doc.get("runway") if isinstance(stage_doc.get("runway"), dict) else {"length_m": 18, "theme": clean_text(stage_doc.get("theme"), 80)},
    }
    row = database.FashionShowSession(
        show_id=target_show,
        host_id=user_id,
        venue_id=clean_text(venue_id, 80),
        stage=stage_doc,
        schedule_day=_day(schedule_day),
        soundtrack=clean_text(soundtrack, 120),
        lighting=enum_value(lighting, ("spotlight", "wash", "candle", "neon", "daylight"), "lighting", "spotlight"),
        seating={"vip": 10, "front_row": 20, "general": 60},
        judges=judge_entries,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def cast_show_models(db: Session, user_id: str, show_id: str, models: Any) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the show's host can cast models.")
    stage = dict(row.stage or {})
    cast = list(stage.get("cast") or [])
    if not isinstance(models, list) or not models:
        raise FashionSystemError(422, "Provide at least one model to cast.")
    for raw in models[:20]:
        entry = raw if isinstance(raw, dict) else {"user_id": raw}
        model_id = clean_text(entry.get("user_id"), 64)
        if not model_id or model_id in {item.get("user_id") for item in cast}:
            continue
        look = normalise_items(entry.get("look")) if entry.get("look") else []
        cast.append({"user_id": model_id, "look": look, "walk_style": "editorial"})
    stage["cast"] = cast[:20]
    row.stage = stage
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def prepare_show_model(
    db: Session,
    user_id: str,
    show_id: str,
    model_user_id: str,
    walk_style: Any = "editorial",
) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the show's host can prepare models.")
    stage = dict(row.stage or {})
    cast = list(stage.get("cast") or [])
    target = next((entry for entry in cast if entry.get("user_id") == model_user_id), None)
    if target is None:
        raise FashionSystemError(404, "That model has not been cast.")
    target["walk_style"] = enum_value(walk_style, WALK_STYLES, "walk_style", "editorial")
    prepared = [entry for entry in (stage.get("prepared") or []) if entry.get("user_id") != model_user_id]
    prepared.append({"user_id": model_user_id, "walk_style": target["walk_style"], "at": _iso(utcnow())})
    stage["cast"] = cast
    stage["prepared"] = prepared
    row.stage = stage
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def join_show_audience(db: Session, user_id: str, show_id: str, seat: Any = "general") -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id == user_id:
        raise FashionSystemError(422, "The host is backstage, not in the audience.")
    seat_key = enum_value(seat, ("vip", "front_row", "general"), "seat", "general")
    seating = dict(row.seating or {})
    audience = list(row.audience or [])
    audience = [entry for entry in audience if entry.get("user_id") != user_id]
    occupied = sum(1 for entry in audience if entry.get("seat") == seat_key)
    if occupied >= int(seating.get(seat_key, 0)):
        raise FashionSystemError(409, "That seating section is full.")
    audience.append({"user_id": user_id, "seat": seat_key, "joined_at": _iso(utcnow())})
    row.audience = audience
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def react_to_show(db: Session, user_id: str, show_id: str, reaction: Any) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if user_id not in {entry.get("user_id") for entry in (row.audience or [])}:
        raise FashionSystemError(403, "Join the audience before reacting.")
    kind = enum_value(reaction, REACTIONS, "reaction", "applause")
    reactions = dict(row.reactions or {})
    counts = dict(reactions.get("counts") or {})
    counts[kind] = int(counts.get(kind, 0)) + 1
    recent = list(reactions.get("recent") or [])
    recent.append({"user_id": user_id, "reaction": kind, "at": _iso(utcnow())})
    row.reactions = {"counts": counts, "recent": recent[-50:]}
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def run_show(db: Session, user_id: str, show_id: str) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the show's host can run it.")
    if row.status not in ("preparing", "open"):
        raise FashionSystemError(409, "That show has already run.")
    stage = dict(row.stage or {})
    cast = list(stage.get("cast") or [])
    if not cast:
        raise FashionSystemError(409, "Cast at least one model before running the show.")
    prepared = {entry.get("user_id"): entry for entry in (stage.get("prepared") or [])}
    rankings = []
    for entry in cast:
        look = entry.get("look") or []
        rating = rate_outfit(look, {"occasion": "evening", "theme": stage.get("title", "")})
        readiness = 1.0 if entry["user_id"] in prepared else 0.85
        score = round(rating["total"] * 100 * readiness, 2)
        rankings.append({
            "user_id": entry["user_id"], "score": score,
            "walk_style": (prepared.get(entry["user_id"]) or {}).get("walk_style", entry.get("walk_style", "editorial")),
            "stars": rating["stars"],
        })
    rankings.sort(key=lambda item: (-item["score"], item["user_id"]))
    awards = [
        {"place": index + 1, **entry}
        for index, entry in enumerate(rankings[:3])
    ]
    reaction_counts = dict((row.reactions or {}).get("counts") or {})
    row.awards = awards
    row.replay = {
        "generated_at": _iso(utcnow()),
        "rankings": rankings,
        "awards": awards,
        "audience": len(row.audience or []),
        "reactions": reaction_counts,
        "deterministic": True,
        "note": "Scores come from the transparent multi-criteria outfit rating; audience reactions are recorded separately.",
    }
    row.status = "completed"
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def show_replay(db: Session, show_id: str) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if not row.replay:
        raise FashionSystemError(404, "That show has no replay yet.")
    return {"show_id": row.show_id, **dict(row.replay)}


# ── Competitions ──────────────────────────────────────────────────────

DEFAULT_CRITERIA = {
    "originality": 0.2, "theme_adherence": 0.2, "colour_harmony": 0.15,
    "coordination": 0.15, "presentation": 0.15, "craft": 0.15,
}


def _competition_payload(row: database.FashionCompetition) -> Dict[str, Any]:
    return {
        "competition_id": row.competition_id, "kind": row.kind, "title": row.title,
        "theme": row.theme, "criteria": dict(row.criteria or {}),
        "starts_day": int(row.starts_day or 0), "ends_day": int(row.ends_day or 0),
        "status": row.status, "entry_fee": int(row.entry_fee or 0),
        "rewards": dict(row.rewards or {}), "judges": list(row.judges or []),
        "results": dict(row.results or {}), "created_at": _iso(row.created_at),
    }


def _entry_payload(row: database.FashionCompetitionEntry) -> Dict[str, Any]:
    return {
        "competition_id": row.competition_id, "user_id": row.user_id,
        "look": dict(row.look or {}), "scores": dict(row.scores or {}),
        "total": round(float(row.total or 0), 3), "votes": int(row.votes or 0),
        "submitted_at": _iso(row.created_at),
    }


def _competition_row(db: Session, competition_id: str) -> database.FashionCompetition:
    row = db.query(database.FashionCompetition).filter_by(competition_id=clean_text(competition_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Competition not found")
    return row


def create_competition(
    db: Session,
    user_id: str,
    *,
    title: Any,
    kind: Any = "styling",
    theme: Any = "",
    criteria: Any = None,
    starts_day: Any = 0,
    ends_day: Any = 7,
    entry_fee: Any = 0,
    rewards: Any = None,
    judges: Any = None,
) -> Dict[str, Any]:
    criteria_doc = dict(DEFAULT_CRITERIA)
    if isinstance(criteria, dict) and criteria:
        criteria_doc = {
            clean_text(key, 32): bounded_float(value, 0.1, 0.0, 1.0)
            for key, value in criteria.items()
            if clean_text(key, 32)
        }
        total = sum(criteria_doc.values())
        if total <= 0:
            raise FashionSystemError(422, "Criteria weights must add up to more than zero.")
        criteria_doc = {key: round(value / total, 3) for key, value in criteria_doc.items()}
    judge_list = [
        clean_text(entry if isinstance(entry, str) else entry.get("user_id"), 64)
        for entry in (judges or [])
    ]
    judge_list = [entry for entry in judge_list if entry and entry != user_id][:5]
    row = database.FashionCompetition(
        competition_id=_new_id("comp"),
        kind=enum_value(kind, COMPETITION_KINDS, "kind", "styling"),
        title=clean_text(title, 120) or "Fashion challenge",
        theme=clean_text(theme, 120),
        criteria=criteria_doc,
        starts_day=_day(starts_day),
        ends_day=max(_day(starts_day) + 1, _day(ends_day)),
        entry_fee=bounded_int(entry_fee, 0, 0, 100_000),
        rewards=rewards if isinstance(rewards, dict) else {},
        judges=judge_list,
        host_id=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _competition_payload(row)


def list_competitions(db: Session, *, status: Optional[str] = None, kind: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
    q = db.query(database.FashionCompetition)
    if status:
        q = q.filter_by(status=clean_text(status, 16))
    if kind:
        q = q.filter_by(kind=clean_text(kind, 24))
    rows = q.order_by(database.FashionCompetition.created_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_competition_payload(row) for row in rows]


def enter_competition(
    db: Session,
    user_id: str,
    competition_id: str,
    *,
    look: Any,
    day: Any = 0,
) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    if row.status != "open":
        raise FashionSystemError(409, "That competition is not open for entries.")
    today = _day(day)
    if today < int(row.starts_day or 0) or today > int(row.ends_day or 0):
        raise FashionSystemError(409, "That competition is outside its entry window.")
    existing = db.query(database.FashionCompetitionEntry).filter_by(
        competition_id=row.competition_id, user_id=user_id,
    ).first()
    if existing is not None:
        raise FashionSystemError(409, "You already entered this competition.")
    items = normalise_items(look.get("items") if isinstance(look, dict) else look)
    if not items:
        raise FashionSystemError(422, "Submit at least one item.")
    if int(row.entry_fee or 0) > 0:
        try:
            mall.apply_credit_delta(
                db, user_id, amount=-int(row.entry_fee), kind="fashion_competition_fee",
                description=f"Entry fee: {row.title}",
                idempotency_key=f"fashion-competition-fee:{row.competition_id}:{user_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    entry = database.FashionCompetitionEntry(
        competition_id=row.competition_id,
        user_id=user_id,
        look={"items": items, "caption": clean_text(look.get("caption") if isinstance(look, dict) else "", 200)},
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _entry_payload(entry)


def vote_competition(db: Session, user_id: str, competition_id: str, entry_user_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    if row.status != "open":
        raise FashionSystemError(409, "Voting is closed.")
    entry = db.query(database.FashionCompetitionEntry).filter_by(
        competition_id=row.competition_id, user_id=clean_text(entry_user_id, 64),
    ).first()
    if entry is None:
        raise FashionSystemError(404, "That entry does not exist.")
    if entry.user_id == user_id:
        raise FashionSystemError(422, "You cannot vote for your own entry.")
    existing = db.query(database.FashionCompetitionVote).filter_by(
        competition_id=row.competition_id, voter_id=user_id,
    ).first()
    if existing is not None:
        raise FashionSystemError(409, "You already voted in this competition.")
    db.add(database.FashionCompetitionVote(
        competition_id=row.competition_id, voter_id=user_id, entry_user_id=entry.user_id,
    ))
    entry.votes = int(entry.votes or 0) + 1
    db.commit()
    return _entry_payload(entry)


def _score_competition_entries(db: Session, row: database.FashionCompetition) -> None:
    entries = db.query(database.FashionCompetitionEntry).filter_by(competition_id=row.competition_id).all()
    if not entries:
        raise FashionSystemError(409, "There are no entries to judge.")
    total_votes = max(1, sum(int(entry.votes or 0) for entry in entries))
    criteria = dict(row.criteria or DEFAULT_CRITERIA)
    for entry in entries:
        rating = rate_outfit(
            (entry.look or {}).get("items"),
            {"occasion": "evening", "theme": row.theme},
        )
        dimensions = {dimension["key"]: dimension["score"] for dimension in rating["dimensions"]}
        scores = {
            "originality": dimensions.get("originality", 0.5),
            "theme_adherence": dimensions.get("theme_match", 0.5),
            "colour_harmony": dimensions.get("colour_harmony", 0.5),
            "coordination": dimensions.get("accessory_coordination", 0.5),
            "presentation": dimensions.get("silhouette", 0.5),
            "craft": dimensions.get("material_coordination", 0.5),
        }
        judge_score = sum(scores.get(key, 0.5) * weight for key, weight in criteria.items())
        vote_share = int(entry.votes or 0) / total_votes
        entry.scores = {
            "criteria": {key: round(value, 3) for key, value in scores.items()},
            "judge": round(judge_score, 3),
            "vote_share": round(vote_share, 3),
        }
        entry.total = round(judge_score * 0.7 + vote_share * 0.3, 3)
    row.status = "judged"
    db.flush()


def judge_competition(db: Session, user_id: str, competition_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    judge_ids = {entry if isinstance(entry, str) else entry.get("user_id") for entry in (row.judges or [])}
    if user_id != row.host_id and user_id not in judge_ids:
        raise FashionSystemError(403, "Only the host or an invited judge can judge this competition.")
    _score_competition_entries(db, row)
    db.commit()
    return competition_leaderboard(db, row.competition_id)


def competition_leaderboard(db: Session, competition_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    entries = (
        db.query(database.FashionCompetitionEntry)
        .filter_by(competition_id=row.competition_id)
        .order_by(database.FashionCompetitionEntry.total.desc(), database.FashionCompetitionEntry.votes.desc())
        .all()
    )
    return {
        "competition": _competition_payload(row),
        "entries": [_entry_payload(entry) for entry in entries],
        "ranked": len(entries) > 0 and any(entry.total for entry in entries),
    }


def close_competition(db: Session, user_id: str, competition_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    if user_id != row.host_id:
        raise FashionSystemError(403, "Only the host can close this competition.")
    entries = (
        db.query(database.FashionCompetitionEntry)
        .filter_by(competition_id=row.competition_id)
        .order_by(database.FashionCompetitionEntry.total.desc())
        .all()
    )
    if not entries:
        raise FashionSystemError(409, "There is nothing to close.")
    if not any(entry.total for entry in entries):
        _score_competition_entries(db, row)
        entries = (
            db.query(database.FashionCompetitionEntry)
            .filter_by(competition_id=row.competition_id)
            .order_by(database.FashionCompetitionEntry.total.desc())
            .all()
        )
    ranking = [
        {"place": index + 1, "user_id": entry.user_id, "total": round(float(entry.total or 0), 3), "votes": int(entry.votes or 0)}
        for index, entry in enumerate(entries)
    ]
    row.status = "closed"
    row.results = {
        "winner": ranking[0]["user_id"],
        "ranking": ranking,
        "closed_at": _iso(utcnow()),
        "criteria": dict(row.criteria or {}),
    }
    winner = db.query(database.FashionCareer).filter_by(user_id=ranking[0]["user_id"], role="stylist").first()
    if winner is not None:
        winner.reputation = int(winner.reputation or 0) + 10
    db.commit()
    return {"competition": _competition_payload(row), "ranking": ranking}


# ── Boutiques ─────────────────────────────────────────────────────────

BOUTIQUE_KINDS = ("clothing", "luxury", "shoes", "accessories", "designer_outlet")


def _boutique_payload(row: database.FashionBoutique) -> Dict[str, Any]:
    stock = list(row.stock or [])
    return {
        "boutique_id": row.boutique_id, "owner_id": row.owner_id, "name": row.name,
        "kind": row.kind, "destination_id": row.destination_id,
        "interior": dict(row.interior or {}), "stock": stock,
        "stock_units": sum(int(entry.get("qty", 0)) for entry in stock),
        "price_multiplier": round(float(row.price_multiplier or 1.0), 2),
        "hours": dict(row.hours or {}), "reputation": int(row.reputation or 0),
        "loyalty": dict(row.loyalty or {}), "employees": list(row.employees or []),
        "reviews": list(row.reviews or []), "revenue": int(row.revenue or 0),
        "rent_due": int(row.rent_due or 0), "status": row.status,
        "branch_of": row.branch_of,
    }


def _boutique_row(db: Session, boutique_id: str) -> database.FashionBoutique:
    row = db.query(database.FashionBoutique).filter_by(boutique_id=clean_text(boutique_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Boutique not found")
    return row


def open_boutique(
    db: Session,
    user_id: str,
    *,
    name: Any,
    kind: Any = "clothing",
    destination_id: Any = "",
    interior: Any = None,
    branch_of: Optional[str] = None,
) -> Dict[str, Any]:
    owned = db.query(database.FashionBoutique).filter_by(owner_id=user_id, status="open").count()
    if owned >= MAX_BOUTIQUES:
        raise FashionSystemError(409, f"You can run at most {MAX_BOUTIQUES} boutiques.")
    if branch_of:
        parent = _boutique_row(db, branch_of)
        if parent.owner_id != user_id:
            raise FashionSystemError(403, "You can only branch from your own boutique.")
    row = database.FashionBoutique(
        boutique_id=_new_id("btq"),
        owner_id=user_id,
        name=clean_text(name, 80) or "Untitled boutique",
        kind=enum_value(kind, BOUTIQUE_KINDS, "kind", "clothing"),
        destination_id=clean_text(destination_id, 80),
        interior=interior if isinstance(interior, dict) else {"mannequins": 2, "dressing_rooms": 1, "displays": 3, "level": 1},
        hours={"open": 9, "close": 20},
        rent_due=50,
        branch_of=clean_text(branch_of, 64) or None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def list_boutiques(db: Session, *, owner_id: Optional[str] = None, destination_id: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
    q = db.query(database.FashionBoutique)
    if owner_id:
        q = q.filter_by(owner_id=owner_id)
    if destination_id:
        q = q.filter_by(destination_id=clean_text(destination_id, 80))
    rows = q.order_by(database.FashionBoutique.reputation.desc()).limit(max(1, min(limit, 100))).all()
    return [_boutique_payload(row) for row in rows]


def get_boutique(db: Session, boutique_id: str) -> Dict[str, Any]:
    return _boutique_payload(_boutique_row(db, boutique_id))


def stock_boutique(
    db: Session,
    user_id: str,
    boutique_id: str,
    *,
    item_id: Any,
    name: Any = "",
    price: Any = 0,
    qty: Any = 1,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can stock this boutique.")
    cleaned_item = clean_text(item_id, 80)
    if not cleaned_item:
        raise FashionSystemError(422, "Choose an item to stock.")
    if cleaned_item.startswith(("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:", "atelier:")):
        if not inventory_service.owns(db, user_id, cleaned_item):
            raise FashionSystemError(409, "You must own an item before you can sell it.")
    stock = list(row.stock or [])
    existing = next((entry for entry in stock if entry.get("item_id") == cleaned_item), None)
    amount = bounded_int(qty, 1, 1, 99)
    if existing is not None:
        existing["qty"] = int(existing.get("qty", 0)) + amount
        existing["price"] = bounded_int(price, existing.get("price", 0), 0, 10_000_000)
    else:
        if len(stock) >= 200:
            raise FashionSystemError(409, "The boutique stock list is full.")
        stock.append({
            "item_id": cleaned_item,
            "name": clean_text(name, 120) or cleaned_item,
            "price": bounded_int(price, 0, 0, 10_000_000),
            "qty": amount,
        })
    row.stock = stock
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def set_boutique_pricing(
    db: Session,
    user_id: str,
    boutique_id: str,
    multiplier: Any,
    hours: Any = None,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can set prices.")
    row.price_multiplier = bounded_float(multiplier, float(row.price_multiplier or 1.0), 0.5, 3.0)
    if isinstance(hours, dict):
        row.hours = {
            "open": bounded_int(hours.get("open"), 9, 0, 23),
            "close": bounded_int(hours.get("close"), 20, 1, 24),
        }
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def hire_boutique_staff(
    db: Session,
    user_id: str,
    boutique_id: str,
    *,
    name: Any,
    role: Any = "assistant",
    salary: Any = 0,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can hire staff.")
    employees = list(row.employees or [])
    if len(employees) >= 10:
        raise FashionSystemError(409, "The staff roster is full.")
    employee = {
        "employee_id": _new_id("emp"), "name": clean_text(name, 80) or "Assistant",
        "role": enum_value(role, ("assistant", "stylist", "manager", "tailor", "security"), "role", "assistant"),
        "salary": bounded_int(salary, 0, 0, 100_000), "hired_at": _iso(utcnow()),
    }
    employees.append(employee)
    row.employees = employees
    db.commit()
    return {"boutique": _boutique_payload(row), "employee": employee}


def _settle_credits(db: Session, buyer_id: str, seller_id: str, amount: int, description: str, key: str) -> Dict[str, Any]:
    try:
        return mall.transfer_credits(
            db, sender_id=buyer_id, receiver_id=seller_id, amount=amount,
            kind="fashion_retail", description=description[:255],
            idempotency_key=key, commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        raise FashionSystemError(exc.status_code, exc.detail) from exc


def boutique_sale(
    db: Session,
    buyer_id: str,
    boutique_id: str,
    item_id: Any,
    qty: Any = 1,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.status != "open":
        raise FashionSystemError(409, "That boutique is closed.")
    if row.owner_id == buyer_id:
        raise FashionSystemError(422, "You cannot buy from your own boutique.")
    cleaned_item = clean_text(item_id, 80)
    stock = list(row.stock or [])
    entry = next((item for item in stock if item.get("item_id") == cleaned_item), None)
    if entry is None:
        raise FashionSystemError(404, "That piece is not in stock.")
    amount = bounded_int(qty, 1, 1, int(entry.get("qty", 0)))
    if amount < 1:
        raise FashionSystemError(409, "That piece is sold out.")
    price = int(round(int(entry.get("price", 0)) * float(row.price_multiplier or 1.0) * amount))
    if price > 0:
        _settle_credits(db, buyer_id, row.owner_id, price, f"Bought {entry.get('name')} at {row.name}", f"fashion-boutique:{row.boutique_id}:{cleaned_item}:{buyer_id}:{uuid.uuid4().hex}")
    if cleaned_item.startswith(("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:", "atelier:")):
        if not inventory_service.debit(db, row.owner_id, cleaned_item, amount):
            db.rollback()
            raise FashionSystemError(409, "The boutique no longer holds that piece.")
        inventory_service.grant(
            db, buyer_id, item_id=cleaned_item, source="trade", kind="garment",
            name=entry.get("name", ""), quantity=amount,
            transaction_id=f"boutique:{row.boutique_id}:{uuid.uuid4().hex}", commit=False,
        )
    entry["qty"] = int(entry.get("qty", 0)) - amount
    row.stock = [item for item in stock if int(item.get("qty", 0)) > 0]
    row.revenue = int(row.revenue or 0) + price
    row.reputation = int(row.reputation or 0) + 1
    db.add(database.FashionBoutiqueSale(
        boutique_id=row.boutique_id, buyer_id=buyer_id, item_id=cleaned_item,
        name=entry.get("name", ""), price=price, qty=amount,
    ))
    db.commit()
    return {"boutique": _boutique_payload(row), "paid": price, "quantity": amount}


def boutique_report(db: Session, boutique_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    sales = (
        db.query(database.FashionBoutiqueSale)
        .filter_by(boutique_id=row.boutique_id)
        .order_by(database.FashionBoutiqueSale.created_at.desc())
        .limit(100)
        .all()
    )
    top: Dict[str, int] = {}
    for sale in sales:
        top[sale.item_id] = top.get(sale.item_id, 0) + int(sale.qty or 1)
    return {
        "boutique": _boutique_payload(row),
        "sales": [
            {"item_id": sale.item_id, "name": sale.name, "price": int(sale.price), "qty": int(sale.qty), "at": _iso(sale.created_at)}
            for sale in sales
        ],
        "units_sold": sum(int(sale.qty or 1) for sale in sales),
        "revenue": sum(int(sale.price or 0) for sale in sales),
        "best_sellers": sorted(top.items(), key=lambda pair: -pair[1])[:5],
        "profit_estimate": sum(int(sale.price or 0) for sale in sales) - int(row.rent_due or 0),
    }


def upgrade_boutique(db: Session, user_id: str, boutique_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can upgrade this boutique.")
    interior = dict(row.interior or {})
    level = int(interior.get("level", 1))
    if level >= 5:
        raise FashionSystemError(409, "This boutique is already fully upgraded.")
    cost = 250 * level
    try:
        mall.apply_credit_delta(
            db, user_id, amount=-cost, kind="fashion_boutique_upgrade",
            description=f"Upgraded {row.name}", idempotency_key=f"fashion-boutique-upgrade:{boutique_id}:{level}",
            commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        raise FashionSystemError(exc.status_code, exc.detail) from exc
    interior["level"] = level + 1
    interior["mannequins"] = int(interior.get("mannequins", 2)) + 1
    interior["dressing_rooms"] = int(interior.get("dressing_rooms", 1)) + 1
    interior["displays"] = int(interior.get("displays", 3)) + 2
    row.interior = interior
    row.rent_due = int(row.rent_due or 0) + 25
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def close_boutique(db: Session, user_id: str, boutique_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can close this boutique.")
    row.status = "closed"
    db.commit()
    return _boutique_payload(row)


def transfer_boutique(db: Session, user_id: str, boutique_id: str, recipient_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can transfer this boutique.")
    recipient = clean_text(recipient_id, 64)
    if not recipient or recipient == user_id:
        raise FashionSystemError(422, "Choose another player.")
    if db.query(database.Account).filter_by(id=recipient).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    row.owner_id = recipient
    db.commit()
    return _boutique_payload(row)


# ── Marketplace ──────────────────────────────────────────────────────


def _listing_payload(row: database.FashionMarketListing) -> Dict[str, Any]:
    return {
        "listing_id": row.listing_id, "seller_id": row.seller_id, "kind": row.kind,
        "ref_id": row.ref_id, "title": row.title, "description": row.description,
        "price": int(row.price or 0), "condition": row.condition, "rarity": row.rarity,
        "status": row.status, "expires_day": int(row.expires_day or 0),
        "views": int(row.views or 0), "sold_to": row.sold_to, "sold_at": _iso(row.sold_at),
        "permissions": dict(row.permissions or {}), "provenance": list(row.provenance or []),
        "created_at": _iso(row.created_at),
    }


def _listing_row(db: Session, listing_id: str) -> database.FashionMarketListing:
    row = db.query(database.FashionMarketListing).filter_by(listing_id=clean_text(listing_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Listing not found")
    return row


def create_listing(
    db: Session,
    user_id: str,
    *,
    kind: Any = "item",
    ref_id: Any,
    title: Any = "",
    description: Any = "",
    price: Any = 0,
    condition: Any = "new",
    rarity: Any = "common",
    permissions: Any = None,
    day: Any = 0,
) -> Dict[str, Any]:
    kind_value = enum_value(kind, ("item", "design"), "kind", "item")
    reference = clean_text(ref_id, 80)
    if not reference:
        raise FashionSystemError(422, "Choose what you are listing.")
    active = db.query(database.FashionMarketListing).filter_by(seller_id=user_id, status="active").count()
    if active >= MAX_LISTINGS:
        raise FashionSystemError(409, f"You can have at most {MAX_LISTINGS} active listings.")
    if kind_value == "item":
        if db.query(database.FashionMarketListing).filter_by(
            seller_id=user_id, ref_id=reference, status="active",
        ).first() is not None:
            raise FashionSystemError(409, "That piece is already listed.")
        if reference.startswith(("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:", "atelier:")):
            if not inventory_service.owns(db, user_id, reference):
                raise FashionSystemError(409, "You must own a piece before reselling it.")
    else:
        design = db.query(database.FashionDesign).filter_by(user_id=user_id, design_id=reference).first()
        if design is None:
            raise FashionSystemError(404, "Design not found")
    permission_doc = {
        "resale": True, "gift": False, "trade": True, "auction": False,
    }
    if isinstance(permissions, dict):
        for key in ("resale", "gift", "trade", "auction"):
            if key in permissions:
                permission_doc[key] = bool(permissions[key])
    row = database.FashionMarketListing(
        listing_id=_new_id("lst"),
        seller_id=user_id,
        kind=kind_value,
        ref_id=reference,
        title=clean_text(title, 120) or reference,
        description=clean_text(description, 500),
        price=bounded_int(price, 0, 0, 10_000_000),
        condition=enum_value(condition, CONDITIONS, "condition", "new"),
        rarity=enum_value(rarity, RARITIES, "rarity", "common"),
        expires_day=_day(day) + 14,
        permissions=permission_doc,
        provenance=[{"owner": user_id, "at": _iso(utcnow()), "event": "listed"}],
    )
    db.add(row)
    db.add(database.FashionPriceHistory(ref_id=reference, kind=kind_value, price=int(row.price), source="listing"))
    db.commit()
    db.refresh(row)
    return _listing_payload(row)


def list_market(
    db: Session,
    *,
    query: str = "",
    kind: Optional[str] = None,
    rarity: Optional[str] = None,
    condition: Optional[str] = None,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    sort: str = "recent",
    limit: int = 40,
    offset: int = 0,
) -> Dict[str, Any]:
    q = db.query(database.FashionMarketListing).filter_by(status="active")
    if kind:
        q = q.filter_by(kind=clean_text(kind, 16))
    if rarity:
        q = q.filter_by(rarity=clean_text(rarity, 16))
    if condition:
        q = q.filter_by(condition=clean_text(condition, 16))
    if min_price is not None:
        q = q.filter(database.FashionMarketListing.price >= int(min_price))
    if max_price is not None:
        q = q.filter(database.FashionMarketListing.price <= int(max_price))
    if sort == "price_asc":
        q = q.order_by(database.FashionMarketListing.price.asc())
    elif sort == "price_desc":
        q = q.order_by(database.FashionMarketListing.price.desc())
    elif sort == "rarity":
        q = q.order_by(database.FashionMarketListing.rarity.desc())
    else:
        q = q.order_by(database.FashionMarketListing.created_at.desc())
    rows = q.all()
    needle = clean_text(query, 80).lower()
    if needle:
        rows = [
            row for row in rows
            if needle in f"{row.title} {row.description} {row.ref_id} {row.rarity}".lower()
        ]
    total = len(rows)
    return {
        "listings": [_listing_payload(row) for row in rows[offset:offset + max(1, min(limit, 100))]],
        "total": total,
        "sort": sort,
    }


def get_listing(db: Session, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    row.views = int(row.views or 0) + 1
    db.commit()
    return _listing_payload(row)


def place_market_bid(
    db: Session,
    user_id: str,
    listing_id: str,
    amount: Any,
    kind: Any = "bid",
) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.status != "active":
        raise FashionSystemError(409, "That listing is not active.")
    if row.seller_id == user_id:
        raise FashionSystemError(422, "You cannot bid on your own listing.")
    offer_kind = enum_value(kind, ("bid", "offer"), "kind", "bid")
    value = bounded_int(amount, 0, 1, 10_000_000)
    if value <= 0:
        raise FashionSystemError(422, "An offer needs a positive amount.")
    highest = (
        db.query(database.FashionMarketOffer)
        .filter_by(listing_id=row.listing_id, kind="bid", status="open")
        .order_by(database.FashionMarketOffer.amount.desc())
        .first()
    )
    if offer_kind == "bid" and highest is not None and value <= int(highest.amount or 0):
        raise FashionSystemError(409, f"The current bid is {int(highest.amount or 0)}; bid higher.")
    existing = db.query(database.FashionMarketOffer).filter_by(
        listing_id=row.listing_id, user_id=user_id, kind=offer_kind,
    ).first()
    if existing is not None:
        if int(existing.amount or 0) >= value and offer_kind == "bid":
            raise FashionSystemError(409, "You already have a higher bid.")
        existing.amount = value
        existing.status = "open"
    else:
        existing = database.FashionMarketOffer(
            listing_id=row.listing_id, user_id=user_id, amount=value, kind=offer_kind,
        )
        db.add(existing)
    db.commit()
    db.refresh(existing)
    return {
        "listing_id": row.listing_id, "user_id": user_id, "amount": int(existing.amount),
        "kind": existing.kind, "status": existing.status,
    }


def buy_listing(db: Session, buyer_id: str, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.status == "sold":
        if row.sold_to == buyer_id:
            return {"replayed": True, "listing": _listing_payload(row)}
        raise FashionSystemError(409, "That listing was sold to someone else.")
    if row.status != "active":
        raise FashionSystemError(409, "That listing is not active.")
    if row.seller_id == buyer_id:
        raise FashionSystemError(422, "You cannot buy your own listing.")
    price = int(row.price or 0)
    commission = marketplace_commission(price)
    seller_receives = max(0, price - commission)
    if row.kind == "item" and not inventory_service.owns(db, row.seller_id, row.ref_id):
        raise FashionSystemError(409, "The seller no longer owns that piece.")
    transfer = _settle_credits(
        db, buyer_id, row.seller_id, price,
        f"Fashion marketplace: {row.title}",
        f"fashion-market:{row.listing_id}:{buyer_id}",
    )
    if commission > 0:
        try:
            mall.apply_credit_delta(
                db, row.seller_id, amount=-commission, kind="fashion_marketplace_commission",
                description=f"Marketplace commission: {row.title}",
                idempotency_key=f"fashion-market-commission:{row.listing_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    if row.kind == "item":
        if not inventory_service.debit(db, row.seller_id, row.ref_id, 1):
            db.rollback()
            raise FashionSystemError(409, "The seller no longer owns that piece.")
        inventory_service.grant(
            db, buyer_id, item_id=row.ref_id, source="trade", kind="garment",
            name=row.title, transaction_id=f"market:{row.listing_id}:{buyer_id}", commit=False,
        )
    else:
        source = db.query(database.FashionDesign).filter_by(design_id=row.ref_id).first()
        if source is None:
            db.rollback()
            raise FashionSystemError(404, "The design has been deleted.")
        db.add(database.FashionDesign(
            design_id=_new_id("dsg"), user_id=buyer_id, item_id=source.item_id,
            name=source.name, fields=dict(source.fields or {}),
            parent_design_id=source.design_id, cost=int(source.cost or 0),
        ))
    row.status = "sold"
    row.sold_to = buyer_id
    row.sold_at = utcnow()
    provenance = list(row.provenance or [])
    provenance.append({"owner": buyer_id, "at": _iso(utcnow()), "event": "sold", "price": price, "commission": commission})
    row.provenance = provenance
    db.add(database.FashionPriceHistory(ref_id=row.ref_id, kind=row.kind, price=price, source="sale"))
    db.commit()
    db.refresh(row)
    return {
        "listing": _listing_payload(row), "paid": price,
        "commission": commission, "seller_received": seller_receives,
        "wallet": transfer.get("sender_wallet"),
    }


def accept_market_offer(db: Session, seller_id: str, listing_id: str, bidder_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.seller_id != seller_id:
        raise FashionSystemError(403, "Only the seller can accept an offer.")
    buyer = clean_text(bidder_id, 64)
    offer = (
        db.query(database.FashionMarketOffer)
        .filter_by(listing_id=row.listing_id, user_id=buyer, status="open")
        .order_by(database.FashionMarketOffer.amount.desc())
        .first()
    )
    if offer is None:
        raise FashionSystemError(404, "No open offer from that player.")
    row.price = int(offer.amount)
    offer.status = "accepted"
    db.flush()
    try:
        return buy_listing(db, buyer, row.listing_id)
    except Exception:  # noqa: BLE001 - rollback then re-raise the original error
        db.rollback()
        raise


def cancel_listing(db: Session, user_id: str, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.seller_id != user_id:
        raise FashionSystemError(403, "Only the seller can cancel this listing.")
    if row.status != "active":
        raise FashionSystemError(409, "That listing is already closed.")
    row.status = "cancelled"
    db.commit()
    return _listing_payload(row)


def price_history(db: Session, ref_id: str, kind: Optional[str] = None) -> Dict[str, Any]:
    q = db.query(database.FashionPriceHistory).filter_by(ref_id=clean_text(ref_id, 80))
    if kind:
        q = q.filter_by(kind=clean_text(kind, 16))
    rows = q.order_by(database.FashionPriceHistory.created_at.asc()).all()
    prices = [int(row.price) for row in rows]
    return {
        "ref_id": clean_text(ref_id, 80),
        "points": [
            {"price": int(row.price), "source": row.source, "at": _iso(row.created_at)}
            for row in rows
        ],
        "count": len(prices),
        "low": min(prices) if prices else 0,
        "high": max(prices) if prices else 0,
        "average": round(sum(prices) / len(prices), 1) if prices else 0,
    }


def add_wishlist(db: Session, user_id: str, ref_id: str, kind: Any = "item", alert_price: Any = 0) -> Dict[str, Any]:
    reference = clean_text(ref_id, 80)
    if not reference:
        raise FashionSystemError(422, "Choose something to watch.")
    kind_value = enum_value(kind, ("item", "design"), "kind", "item")
    row = db.query(database.FashionWishlist).filter_by(user_id=user_id, ref_id=reference, kind=kind_value).first()
    if row is None:
        row = database.FashionWishlist(
            user_id=user_id, ref_id=reference, kind=kind_value,
            alert_price=bounded_int(alert_price, 0, 0, 10_000_000),
        )
        db.add(row)
    else:
        row.alert_price = bounded_int(alert_price, row.alert_price, 0, 10_000_000)
    db.commit()
    db.refresh(row)
    return {"ref_id": row.ref_id, "kind": row.kind, "alert_price": int(row.alert_price)}


def list_wishlist(db: Session, user_id: str) -> Dict[str, Any]:
    rows = db.query(database.FashionWishlist).filter_by(user_id=user_id).all()
    alerts = []
    for row in rows:
        cheapest = (
            db.query(database.FashionMarketListing)
            .filter_by(ref_id=row.ref_id, status="active")
            .order_by(database.FashionMarketListing.price.asc())
            .first()
        )
        if cheapest is not None and int(row.alert_price or 0) > 0 and int(cheapest.price) <= int(row.alert_price):
            alerts.append({"ref_id": row.ref_id, "listing_id": cheapest.listing_id, "price": int(cheapest.price)})
    return {
        "entries": [
            {"ref_id": row.ref_id, "kind": row.kind, "alert_price": int(row.alert_price), "added_at": _iso(row.created_at)}
            for row in rows
        ],
        "alerts": alerts,
    }


def remove_wishlist(db: Session, user_id: str, ref_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionWishlist).filter_by(user_id=user_id, ref_id=clean_text(ref_id, 80)).first()
    if row is None:
        raise FashionSystemError(404, "Not on your wishlist.")
    db.delete(row)
    db.commit()
    return {"removed": ref_id}


def report_counterfeit(
    db: Session,
    user_id: str,
    *,
    target_kind: Any = "listing",
    target_id: Any,
    reason: Any = "counterfeit",
    details: Any = None,
) -> Dict[str, Any]:
    target = clean_text(target_id, 80)
    if not target:
        raise FashionSystemError(422, "Choose what you are reporting.")
    duplicate = db.query(database.FashionReport).filter_by(
        reporter_id=user_id, target_id=target, status="open",
    ).first()
    if duplicate is not None:
        raise FashionSystemError(409, "You already reported that; moderation will review it.")
    row = database.FashionReport(
        report_id=_new_id("rep"),
        reporter_id=user_id,
        target_kind=enum_value(target_kind, ("listing", "design", "item", "post", "brand"), "target_kind", "listing"),
        target_id=target,
        reason=enum_value(reason, ("counterfeit", "stolen", "ip", "inappropriate", "fraud"), "reason", "counterfeit"),
        details=details if isinstance(details, dict) else {},
    )
    db.add(row)
    db.commit()
    return {"report_id": row.report_id, "target_id": row.target_id, "status": row.status}


# ── Economy and balancing ────────────────────────────────────────────


def marketplace_commission(price: int) -> int:
    value = max(0, int(price or 0))
    return min(value, max(1, int(round(value * 0.05)))) if value else 0


def price_breakdown(
    base_price: Any,
    *,
    rarity: Any = "common",
    brand_tier: Any = "contemporary",
    limited: bool = False,
    demand: Any = 1.0,
) -> Dict[str, Any]:
    base = bounded_int(base_price, 0, 0, 10_000_000)
    rarity_key = rarity if rarity in RARITIES else "common"
    tier_multiplier = {"high_street": 0.8, "contemporary": 1.0, "luxury": 1.7, "couture": 2.6}.get(brand_tier, 1.0)
    demand_value = bounded_float(demand, 1.0, 0.5, 2.0)
    scarcity = 1.35 if limited else 1.0
    retail = int(round(base * RARITY_PRICE_MULTIPLIER[rarity_key] * tier_multiplier * demand_value * scarcity))
    manufacturing = int(round(retail * 0.32))
    royalty = int(round(retail * 0.10))
    commission = marketplace_commission(retail)
    boutique_margin = int(round(retail * 0.28))
    return {
        "base_price": base, "rarity": rarity_key, "brand_tier": brand_tier,
        "limited": bool(limited), "demand": round(demand_value, 2),
        "retail": retail, "manufacturing_cost": manufacturing,
        "designer_royalty": royalty, "marketplace_commission": commission,
        "boutique_margin": boutique_margin,
        "designer_net": retail - manufacturing - commission,
        "rules": [
            "rarity multiplies the base price",
            "brand tier multiplies the base price",
            "limited editions add a scarcity premium",
            "demand is clamped between 0.5x and 2.0x",
        ],
    }


def inflation_guard(prices: Any, *, max_ratio: float = 3.0) -> Dict[str, Any]:
    if not isinstance(prices, list) or not prices:
        return {"median": 0, "outliers": [], "adjusted": [], "capped": False}
    values = [bounded_int(value, 0, 0, 10_000_000) for value in prices]
    ordered = sorted(values)
    median = ordered[len(ordered) // 2]
    ceiling = int(round(median * max_ratio))
    adjusted = [min(value, ceiling) for value in values]
    return {
        "median": median,
        "ceiling": ceiling,
        "outliers": [value for value in values if value > ceiling],
        "adjusted": adjusted,
        "capped": adjusted != values,
        "note": f"Prices above {ceiling} ({max_ratio}x median) are treated as manipulation.",
    }


def royalty_split(price: Any, *, designer_share: float = 0.10, brand_share: float = 0.15, platform_share: float = 0.05) -> Dict[str, int]:
    value = max(0, int(price or 0))
    designer = int(round(value * clamp(designer_share, 0, 1)))
    brand = int(round(value * clamp(brand_share, 0, 1)))
    platform = int(round(value * clamp(platform_share, 0, 1)))
    return {
        "total": value, "designer": designer, "brand": brand,
        "platform": platform, "creator": value - designer - brand - platform,
    }


__all__ = [
    "CATALOGUE_COLLECTIONS", "CATALOGUE_SEED", "ensure_catalogue",
    "register_catalogue_item", "list_catalogue", "get_catalogue_item",
    "collection_progress", "rarity_summary", "brand_profile",
    "update_brand_identity", "launch_campaign", "list_campaigns",
    "acquire_brand", "CAREER_SPECIALISATIONS", "salary_for", "get_career",
    "get_progress", "award_career_xp", "career_leaderboard",
    "add_portfolio_entry", "offer_contract", "list_contracts",
    "accept_contract", "submit_contract", "review_contract",
    "claim_contract_reward", "get_studio", "upgrade_studio",
    "buy_studio_material", "hire_studio_employee", "start_production",
    "advance_production", "list_production_orders", "open_show_session",
    "cast_show_models", "prepare_show_model", "join_show_audience",
    "react_to_show", "run_show", "show_replay", "create_competition",
    "list_competitions", "enter_competition", "vote_competition",
    "judge_competition", "competition_leaderboard", "close_competition",
    "open_boutique", "list_boutiques", "get_boutique", "stock_boutique",
    "set_boutique_pricing", "hire_boutique_staff", "boutique_sale",
    "boutique_report", "upgrade_boutique", "close_boutique",
    "transfer_boutique", "create_listing", "list_market", "get_listing",
    "place_market_bid", "buy_listing", "accept_market_offer",
    "cancel_listing", "price_history", "add_wishlist", "list_wishlist",
    "remove_wishlist", "report_counterfeit", "marketplace_commission",
    "price_breakdown", "inflation_guard", "royalty_split",
]
