"""Player-owned fashion houses: brands, teams, follows and collections.

This is the persistence-and-rules layer behind ``routes_fashion``. Brands are
owned by one player, staffed through explicit roles, and publish bounded
seasonal collections. Nothing here invents ownership: every write is scoped to
the signed-in user's role in the brand, and public reads only ever expose
public brands and published collections.

Look documents are stored as validated JSON (item references + display
fields). Embedded data URLs and raw GLB payloads are rejected, matching the
complete-look pipeline.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from ...app import database

MAX_BRANDS_PER_OWNER = 3
MAX_PALETTE = 8
MAX_COLLECTION_LOOKS = 20
MAX_LOOK_ITEMS = 20
MAX_LOOK_BYTES = 32_000
MAX_COLLECTION_BYTES = 128_000
MAX_MEMBERS = 32

PRICE_TIERS = ("high_street", "contemporary", "luxury", "couture")
VISIBILITIES = ("public", "unlisted", "private")
BRAND_ROLES = ("owner", "manager", "designer", "model", "stylist")
COLLECTION_SEASONS = ("spring", "summer", "autumn", "winter", "resort")
COLLECTION_STATUSES = ("draft", "published", "archived")

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_ITEM_KEYS = {
    "kind", "item_id", "name", "category", "color", "fabric", "slot",
    "image_url", "asset_url", "brand", "notes",
}


class FashionError(Exception):
    """A user-correctable fashion error with an HTTP status and message."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _clean_text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug[:60] or "label"


def _unique_slug(db: Session, name: str) -> str:
    base = _slug(name)
    candidate = base
    for index in range(2, 60):
        exists = db.query(database.FashionBrand).filter_by(slug=candidate).first()
        if exists is None:
            return candidate
        candidate = f"{base}-{index}"
    raise FashionError(409, "That label name is too close to too many existing labels; pick another.")


def _bounded_int(value: Any, default: int, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return max(low, min(value, high))


def _enum(value: Any, allowed: Iterable[str], field: str, default: str) -> str:
    text = str(value or default).strip().lower()
    if text not in allowed:
        raise FashionError(422, f"{field} must be one of: {', '.join(allowed)}")
    return text


def _palette(raw: Any) -> List[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_PALETTE:
        raise FashionError(422, f"palette must be a list of at most {MAX_PALETTE} hex colours")
    colours: List[str] = []
    for colour in raw:
        text = str(colour or "").strip()
        if not _HEX_RE.match(text):
            raise FashionError(422, "palette entries must be #RRGGBB colours")
        if text.lower() not in {entry.lower() for entry in colours}:
            colours.append(text)
    return colours


def _logo(raw: Any) -> Dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise FashionError(422, "logo must be an object with text, colour and shape")
    logo: Dict[str, str] = {}
    text = _clean_text(raw.get("text"), 8)
    if text:
        logo["text"] = text
    colour = str(raw.get("color") or "").strip()
    if colour:
        if not _HEX_RE.match(colour):
            raise FashionError(422, "logo colour must be #RRGGBB")
        logo["color"] = colour
    shape = _clean_text(raw.get("shape"), 16)
    if shape:
        logo["shape"] = shape
    return logo


def _contains_data_uri(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower().startswith("data:")
    if isinstance(value, dict):
        return any(_contains_data_uri(nested) for nested in value.values())
    if isinstance(value, list):
        return any(_contains_data_uri(nested) for nested in value)
    return False


def _clean_look_item(raw: Any, path: str) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise FashionError(422, f"{path} must be an object")
    if _contains_data_uri(raw):
        raise FashionError(422, f"{path} must not embed data URLs")
    cleaned: Dict[str, Any] = {}
    for key, value in raw.items():
        if key not in _ITEM_KEYS:
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            cleaned[key] = value
        elif isinstance(value, str):
            cleaned[key] = value[:400]
    return cleaned


def _clean_looks(raw: Any) -> List[Dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_COLLECTION_LOOKS:
        raise FashionError(422, f"looks must be a list of at most {MAX_COLLECTION_LOOKS}")
    looks: List[Dict[str, Any]] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise FashionError(422, f"looks[{index}] must be an object")
        items = entry.get("items")
        if items is None:
            items = []
        if not isinstance(items, list) or len(items) > MAX_LOOK_ITEMS:
            raise FashionError(422, f"looks[{index}].items must be a list of at most {MAX_LOOK_ITEMS}")
        look = {
            "name": _clean_text(entry.get("name"), 80) or f"Look {index + 1}",
            "note": _clean_text(entry.get("note"), 240),
            "items": [
                _clean_look_item(item, f"looks[{index}].items[{item_index}]")
                for item_index, item in enumerate(items)
            ],
        }
        if len(json.dumps(look, separators=(",", ":"))) > MAX_LOOK_BYTES:
            raise FashionError(422, f"looks[{index}] is too large")
        looks.append(look)
    return looks


def clean_look(raw: Any) -> Dict[str, Any]:
    """Validate one bounded look document (shared with runway submissions)."""
    return _clean_looks([raw])[0]


def require_brand_role(
    db: Session, brand_id: str, user_id: str, allowed: Iterable[str] = ("owner", "manager"),
) -> str:
    """Raise unless the player holds one of ``allowed`` roles in the brand."""
    return _require_role(db, brand_id, user_id, allowed)


def _brand_row(db: Session, brand_id: str) -> database.FashionBrand:
    row = db.query(database.FashionBrand).filter_by(brand_id=str(brand_id or "").strip()).first()
    if row is None:
        raise FashionError(404, "Fashion label not found")
    return row


def _collection_row(db: Session, collection_id: str) -> database.FashionCollection:
    row = db.query(database.FashionCollection).filter_by(collection_id=str(collection_id or "").strip()).first()
    if row is None:
        raise FashionError(404, "Collection not found")
    return row


def _role(db: Session, brand_id: str, user_id: str) -> Optional[str]:
    row = (
        db.query(database.FashionBrandMember)
        .filter_by(brand_id=brand_id, user_id=user_id)
        .first()
    )
    return row.role if row else None


def _require_role(db: Session, brand_id: str, user_id: str, allowed: Iterable[str]) -> str:
    role = _role(db, brand_id, user_id)
    if role is None:
        raise FashionError(403, "You are not a member of this fashion label")
    if role not in tuple(allowed):
        raise FashionError(403, f"This action needs one of: {', '.join(allowed)}")
    return role


def _brand_payload(db: Session, row: database.FashionBrand, viewer_id: str) -> Dict[str, Any]:
    following = (
        db.query(database.FashionBrandFollow)
        .filter_by(brand_id=row.brand_id, user_id=viewer_id)
        .first()
        is not None
    )
    members = (
        db.query(database.FashionBrandMember)
        .filter_by(brand_id=row.brand_id)
        .order_by(database.FashionBrandMember.created_at.asc())
        .all()
    )
    collections = db.query(database.FashionCollection).filter_by(brand_id=row.brand_id)
    if row.owner_id != viewer_id:
        collections = collections.filter_by(status="published")
    return {
        "brand_id": row.brand_id,
        "owner_id": row.owner_id,
        "name": row.name,
        "slug": row.slug,
        "tagline": row.tagline,
        "description": row.description,
        "aesthetic": row.aesthetic,
        "price_tier": row.price_tier,
        "palette": list(row.palette or []),
        "logo": dict(row.logo or {}),
        "visibility": row.visibility,
        "reputation": int(row.reputation or 0),
        "followers": int(row.followers or 0),
        "following": following,
        "status": row.status,
        "my_role": _role(db, row.brand_id, viewer_id),
        "members": [
            {"user_id": member.user_id, "role": member.role}
            for member in members
        ],
        "collection_count": collections.count(),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _collection_payload(row: database.FashionCollection) -> Dict[str, Any]:
    return {
        "collection_id": row.collection_id,
        "brand_id": row.brand_id,
        "title": row.title,
        "season": row.season,
        "year": int(row.year or 0),
        "theme": row.theme,
        "description": row.description,
        "status": row.status,
        "looks": list(row.looks or []),
        "tags": list(row.tags or []),
        "cover": dict(row.cover or {}),
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _recompute(db: Session, brand: database.FashionBrand) -> None:
    followers = db.query(database.FashionBrandFollow).filter_by(brand_id=brand.brand_id).count()
    published = (
        db.query(database.FashionCollection)
        .filter_by(brand_id=brand.brand_id, status="published")
        .count()
    )
    members = db.query(database.FashionBrandMember).filter_by(brand_id=brand.brand_id).count()
    brand.followers = followers
    brand.reputation = min(100_000, followers * 2 + published * 10 + members * 3)


def create_brand(
    db: Session,
    user_id: str,
    *,
    name: str,
    tagline: str = "",
    description: str = "",
    aesthetic: str = "",
    price_tier: str = "contemporary",
    palette: Any = None,
    logo: Any = None,
    visibility: str = "public",
) -> Dict[str, Any]:
    cleaned_name = _clean_text(name, 80)
    if len(cleaned_name) < 2:
        raise FashionError(422, "A label name needs at least two visible characters")
    owned = (
        db.query(database.FashionBrand)
        .filter_by(owner_id=user_id, status="active")
        .count()
    )
    if owned >= MAX_BRANDS_PER_OWNER:
        raise FashionError(409, f"You already own {MAX_BRANDS_PER_OWNER} active labels; close one before starting another")
    row = database.FashionBrand(
        brand_id=f"brand_{uuid.uuid4().hex[:12]}",
        owner_id=user_id,
        name=cleaned_name,
        slug=_unique_slug(db, cleaned_name),
        tagline=_clean_text(tagline, 160),
        description=_clean_text(description, 1000),
        aesthetic=_clean_text(aesthetic, 80),
        price_tier=_enum(price_tier, PRICE_TIERS, "price_tier", "contemporary"),
        palette=_palette(palette),
        logo=_logo(logo),
        visibility=_enum(visibility, VISIBILITIES, "visibility", "public"),
    )
    db.add(row)
    db.flush()
    db.add(database.FashionBrandMember(
        brand_id=row.brand_id, user_id=user_id, role="owner", invited_by=user_id,
    ))
    _recompute(db, row)
    db.commit()
    db.refresh(row)
    return _brand_payload(db, row, user_id)


def update_brand(db: Session, user_id: str, brand_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    row = _brand_row(db, brand_id)
    if row.owner_id != user_id:
        raise FashionError(403, "Only the owner can change this label")
    if row.status != "active":
        raise FashionError(409, "This label is closed")
    if patch.get("name") is not None:
        name = _clean_text(patch["name"], 80)
        if len(name) < 2:
            raise FashionError(422, "A label name needs at least two visible characters")
        if name != row.name:
            row.name = name
            row.slug = _unique_slug(db, name)
    if patch.get("tagline") is not None:
        row.tagline = _clean_text(patch["tagline"], 160)
    if patch.get("description") is not None:
        row.description = _clean_text(patch["description"], 1000)
    if patch.get("aesthetic") is not None:
        row.aesthetic = _clean_text(patch["aesthetic"], 80)
    if patch.get("price_tier") is not None:
        row.price_tier = _enum(patch["price_tier"], PRICE_TIERS, "price_tier", row.price_tier)
    if patch.get("palette") is not None:
        row.palette = _palette(patch["palette"])
    if patch.get("logo") is not None:
        row.logo = _logo(patch["logo"])
    if patch.get("visibility") is not None:
        row.visibility = _enum(patch["visibility"], VISIBILITIES, "visibility", row.visibility)
    if patch.get("status") is not None:
        status = _enum(patch["status"], ("active", "closed"), "status", row.status)
        row.status = status
    db.commit()
    db.refresh(row)
    return _brand_payload(db, row, user_id)


def get_brand(db: Session, user_id: str, brand_id: str) -> Dict[str, Any]:
    row = _brand_row(db, brand_id)
    is_member = _role(db, row.brand_id, user_id) is not None
    if row.visibility == "private" and not is_member:
        raise FashionError(404, "Fashion label not found")
    if row.visibility == "unlisted" and not is_member and row.owner_id != user_id:
        raise FashionError(404, "Fashion label not found")
    return _brand_payload(db, row, user_id)


def list_brands(
    db: Session,
    user_id: str,
    *,
    query: str = "",
    mine: bool = False,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    limit = _bounded_int(limit, 20, 1, 50)
    rows = db.query(database.FashionBrand).filter_by(status="active")
    if mine:
        rows = rows.filter_by(owner_id=user_id)
    else:
        rows = rows.filter(database.FashionBrand.visibility == "public")
    text = _clean_text(query, 80)
    if text:
        like = f"%{text}%"
        rows = rows.filter(
            database.FashionBrand.name.ilike(like)
            | database.FashionBrand.aesthetic.ilike(like)
            | database.FashionBrand.tagline.ilike(like)
        )
    ordered = rows.order_by(
        database.FashionBrand.reputation.desc(),
        database.FashionBrand.updated_at.desc(),
    ).limit(limit).all()
    return [_brand_payload(db, row, user_id) for row in ordered]


def follow_brand(db: Session, user_id: str, brand_id: str) -> Dict[str, Any]:
    row = _brand_row(db, brand_id)
    if row.status != "active":
        raise FashionError(409, "This label is closed")
    existing = (
        db.query(database.FashionBrandFollow)
        .filter_by(brand_id=row.brand_id, user_id=user_id)
        .first()
    )
    if existing is None:
        db.add(database.FashionBrandFollow(brand_id=row.brand_id, user_id=user_id))
        db.flush()
        _recompute(db, row)
        db.commit()
        db.refresh(row)
    return _brand_payload(db, row, user_id)


def unfollow_brand(db: Session, user_id: str, brand_id: str) -> Dict[str, Any]:
    row = _brand_row(db, brand_id)
    removed = (
        db.query(database.FashionBrandFollow)
        .filter_by(brand_id=row.brand_id, user_id=user_id)
        .delete(synchronize_session=False)
    )
    if removed:
        _recompute(db, row)
        db.commit()
        db.refresh(row)
    return _brand_payload(db, row, user_id)


def add_member(db: Session, user_id: str, brand_id: str, *, target_user_id: str, role: str) -> Dict[str, Any]:
    row = _brand_row(db, brand_id)
    _require_role(db, row.brand_id, user_id, ("owner",))
    target = str(target_user_id or "").strip()
    if not target:
        raise FashionError(422, "target_user_id is required")
    if target == user_id:
        raise FashionError(422, "You already own this label")
    if db.query(database.Account).filter_by(id=target).first() is None:
        raise FashionError(404, "Target user not found")
    if role == "owner":
        raise FashionError(422, "Ownership transfer is not supported here")
    role = _enum(role, BRAND_ROLES, "role", "designer")
    count = db.query(database.FashionBrandMember).filter_by(brand_id=row.brand_id).count()
    if count >= MAX_MEMBERS:
        raise FashionError(409, f"This label already has {MAX_MEMBERS} members")
    existing = (
        db.query(database.FashionBrandMember)
        .filter_by(brand_id=row.brand_id, user_id=target)
        .first()
    )
    if existing is not None:
        existing.role = role
    else:
        db.add(database.FashionBrandMember(
            brand_id=row.brand_id, user_id=target, role=role, invited_by=user_id,
        ))
    db.flush()
    _recompute(db, row)
    db.commit()
    db.refresh(row)
    return _brand_payload(db, row, user_id)


def remove_member(db: Session, user_id: str, brand_id: str, target_user_id: str) -> Dict[str, Any]:
    row = _brand_row(db, brand_id)
    _require_role(db, row.brand_id, user_id, ("owner",))
    if target_user_id == row.owner_id:
        raise FashionError(422, "The owner cannot be removed from their own label")
    removed = (
        db.query(database.FashionBrandMember)
        .filter_by(brand_id=row.brand_id, user_id=target_user_id)
        .delete(synchronize_session=False)
    )
    if not removed:
        raise FashionError(404, "That player is not a member of this label")
    _recompute(db, row)
    db.commit()
    db.refresh(row)
    return _brand_payload(db, row, user_id)


def create_collection(
    db: Session,
    user_id: str,
    brand_id: str,
    *,
    title: str,
    season: str = "spring",
    year: int = 2026,
    theme: str = "",
    description: str = "",
    looks: Any = None,
    tags: Any = None,
) -> Dict[str, Any]:
    brand = _brand_row(db, brand_id)
    _require_role(db, brand.brand_id, user_id, ("owner", "manager", "designer"))
    cleaned_title = _clean_text(title, 120)
    if not cleaned_title:
        raise FashionError(422, "A collection needs a title")
    cleaned_looks = _clean_looks(looks)
    if len(json.dumps(cleaned_looks, separators=(",", ":"))) > MAX_COLLECTION_BYTES:
        raise FashionError(422, "Collection looks are too large")
    tag_list = [
        _clean_text(tag, 40) for tag in (tags or []) if _clean_text(tag, 40)
    ][:12] if isinstance(tags, list) else []
    row = database.FashionCollection(
        collection_id=f"col_{uuid.uuid4().hex[:12]}",
        brand_id=brand.brand_id,
        title=cleaned_title,
        season=_enum(season, COLLECTION_SEASONS, "season", "spring"),
        year=_bounded_int(year, 2026, 1900, 2200),
        theme=_clean_text(theme, 120),
        description=_clean_text(description, 1000),
        looks=cleaned_looks,
        tags=tag_list,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _collection_payload(row)


def update_collection(db: Session, user_id: str, collection_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    row = _collection_row(db, collection_id)
    _require_role(db, row.brand_id, user_id, ("owner", "manager", "designer"))
    if row.status == "archived":
        raise FashionError(409, "Archived collections cannot be edited")
    if patch.get("title") is not None:
        title = _clean_text(patch["title"], 120)
        if not title:
            raise FashionError(422, "A collection needs a title")
        row.title = title
    if patch.get("season") is not None:
        row.season = _enum(patch["season"], COLLECTION_SEASONS, "season", row.season)
    if patch.get("year") is not None:
        row.year = _bounded_int(patch["year"], row.year, 1900, 2200)
    if patch.get("theme") is not None:
        row.theme = _clean_text(patch["theme"], 120)
    if patch.get("description") is not None:
        row.description = _clean_text(patch["description"], 1000)
    if patch.get("looks") is not None:
        row.looks = _clean_looks(patch["looks"])
    if patch.get("tags") is not None and isinstance(patch["tags"], list):
        row.tags = [_clean_text(tag, 40) for tag in patch["tags"] if _clean_text(tag, 40)][:12]
    db.commit()
    db.refresh(row)
    return _collection_payload(row)


def set_collection_status(db: Session, user_id: str, collection_id: str, status: str) -> Dict[str, Any]:
    row = _collection_row(db, collection_id)
    _require_role(db, row.brand_id, user_id, ("owner", "manager", "designer"))
    status = _enum(status, COLLECTION_STATUSES, "status", row.status)
    if status == "published" and not (row.looks or []):
        raise FashionError(422, "Add at least one look before publishing")
    row.status = status
    row.published_at = datetime.now(timezone.utc) if status == "published" and row.published_at is None else row.published_at
    brand = _brand_row(db, row.brand_id)
    _recompute(db, brand)
    db.commit()
    db.refresh(row)
    return _collection_payload(row)


def get_collection(db: Session, user_id: str, collection_id: str) -> Dict[str, Any]:
    row = _collection_row(db, collection_id)
    brand = _brand_row(db, row.brand_id)
    is_member = _role(db, brand.brand_id, user_id) is not None
    if row.status != "published" and not is_member:
        raise FashionError(404, "Collection not found")
    if brand.visibility != "public" and not is_member:
        raise FashionError(404, "Collection not found")
    return _collection_payload(row)


def list_collections(
    db: Session,
    user_id: str,
    brand_id: str,
    *,
    include_drafts: bool = False,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    brand = _brand_row(db, brand_id)
    is_member = _role(db, brand.brand_id, user_id) is not None
    if brand.visibility != "public" and not is_member:
        raise FashionError(404, "Fashion label not found")
    query = db.query(database.FashionCollection).filter_by(brand_id=brand.brand_id)
    if not (include_drafts and is_member):
        query = query.filter_by(status="published")
    rows = query.order_by(
        database.FashionCollection.published_at.desc(),
        database.FashionCollection.updated_at.desc(),
    ).limit(_bounded_int(limit, 20, 1, 50)).all()
    return [_collection_payload(row) for row in rows]
