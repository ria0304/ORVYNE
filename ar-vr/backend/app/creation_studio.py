"""ORVYNE creator studio, world-editor persistence and experience marketplace.

Users build environments, buildings and decorative objects from ORVYNE's own
asset catalogue. The stored document is a validated *scene description* (asset
ids plus transforms, lighting and materials) - ORVYNE does not accept arbitrary
uploaded 3D models here.

Every saved edit creates an immutable version, access is granted explicitly to
collaborators, and marketplace ownership is recorded per buyer. Listings are
paid with the existing virtual Orvyne-credit wallet (never real money), and all
public content passes through the existing moderation queue before it is
listed.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import database, mall
from .services import inventory_service

CREATION_KINDS = (
    "environment",
    "building",
    "object",
    "home-design",
    "fashion-collection",
    "jewellery",
    "artwork",
    "photography",
    "experience",
)

MARKETPLACE_CATEGORIES = {
    "home-designs": "Home designs",
    "interior-design": "Interior design collections",
    "fashion": "Fashion collections",
    "jewellery": "Jewellery designs",
    "furniture": "Furniture",
    "decorations": "Decorations",
    "public-environments": "Public environments",
    "event-experiences": "Event experiences",
    "photography": "Photography collections",
    "artwork": "Artwork",
    "accessories": "Custom accessories",
}

VISIBILITIES = ("private", "unlisted", "public")
LISTING_STATUSES = ("pending_review", "active", "delisted", "rejected")
MAX_DATA_BYTES = 256_000
MAX_OBJECTS = 300
MAX_VERSIONS = 50
MAX_PRICE = 100_000
MAX_TITLE = 120
MAX_DESCRIPTION = 1000
REFUND_WINDOW_DAYS = 7

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")
_ASSET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_ALLOWED_TOP_LEVEL = {
    "theme", "terrain", "lighting", "objects", "materials", "vegetation",
    "decorations", "rooms", "floors", "description", "tags", "preview",
}
_ALLOWED_OBJECT_KEYS = {"id", "asset_id", "position", "rotation", "scale", "group", "material", "color", "label", "snap"}


class StudioError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _clean_text(value: str, limit: int) -> str:
    return " ".join((value or "").split())[:limit]


def _json_size(value: Any) -> int:
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _finite_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StudioError(422, f"{field} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise StudioError(422, f"{field} must be finite")
    return number


def _vec3(value: Any, field: str) -> Dict[str, float]:
    if not isinstance(value, dict):
        raise StudioError(422, f"{field} must be an object with x, y, z")
    return {axis: _finite_number(value.get(axis, 0), f"{field}.{axis}") for axis in ("x", "y", "z")}


def _contains_data_uri(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower().startswith("data:")
    if isinstance(value, dict):
        return any(_contains_data_uri(v) for v in value.values())
    if isinstance(value, list):
        return any(_contains_data_uri(v) for v in value)
    return False


def validate_scene(data: Any) -> Dict[str, Any]:
    """Validate a scene document: predefined assets, bounded transforms, no uploads."""
    if not isinstance(data, dict):
        raise StudioError(422, "Creation data must be an object")
    if _json_size(data) > MAX_DATA_BYTES:
        raise StudioError(422, f"Creation data exceeds {MAX_DATA_BYTES} bytes")
    if _contains_data_uri(data):
        raise StudioError(422, "Embedded data URLs are not allowed; use ORVYNE asset ids")
    unknown = set(data) - _ALLOWED_TOP_LEVEL
    if unknown:
        raise StudioError(422, f"Unsupported creation fields: {', '.join(sorted(unknown))}")

    cleaned: Dict[str, Any] = {}
    theme = data.get("theme")
    if theme is not None:
        if not isinstance(theme, str) or not _ASSET_RE.match(theme):
            raise StudioError(422, "theme must be an ORVYNE theme id")
        cleaned["theme"] = theme
    terrain = data.get("terrain")
    if terrain is not None:
        if not isinstance(terrain, dict):
            raise StudioError(422, "terrain must be an object")
        cleaned["terrain"] = {
            "type": str(terrain.get("type") or "flat")[:32],
            "height": _finite_number(terrain.get("height", 0), "terrain.height"),
        }
    lighting = data.get("lighting")
    if lighting is not None:
        if not isinstance(lighting, dict):
            raise StudioError(422, "lighting must be an object")
        preset = str(lighting.get("preset") or "day")[:32]
        intensity = _finite_number(lighting.get("intensity", 1), "lighting.intensity")
        cleaned["lighting"] = {"preset": preset, "intensity": max(0.0, min(4.0, intensity))}
    materials = data.get("materials")
    if materials is not None:
        if not isinstance(materials, dict) or len(materials) > 40:
            raise StudioError(422, "materials must be an object with at most 40 entries")
        cleaned_materials: Dict[str, str] = {}
        for key, value in materials.items():
            if not isinstance(key, str) or not _ASSET_RE.match(key):
                raise StudioError(422, "material ids must be asset ids")
            if not isinstance(value, str) or not _HEX_RE.match(value):
                raise StudioError(422, "material values must be #rrggbb colours")
            cleaned_materials[key[:64]] = value.lower()
        cleaned["materials"] = cleaned_materials
    objects = data.get("objects", [])
    if not isinstance(objects, list) or len(objects) > MAX_OBJECTS:
        raise StudioError(422, f"objects must be a list of at most {MAX_OBJECTS} entries")
    cleaned_objects = []
    seen_object_ids: set[str] = set()
    for index, item in enumerate(objects):
        if not isinstance(item, dict):
            raise StudioError(422, f"objects[{index}] must be an object")
        unknown_object = set(item) - _ALLOWED_OBJECT_KEYS
        if unknown_object:
            raise StudioError(422, f"objects[{index}] has unsupported fields: {', '.join(sorted(unknown_object))}")
        asset_id = str(item.get("asset_id") or "")
        if not _ASSET_RE.match(asset_id):
            raise StudioError(422, f"objects[{index}].asset_id must be an ORVYNE asset id")
        # Stable ids anchor live co-editing transforms and three-way merges
        # (asset_id alone is not unique — a room can hold two sofas).
        object_id = item.get("id")
        if object_id is not None:
            if not isinstance(object_id, str) or not _ID_RE.match(object_id):
                raise StudioError(422, f"objects[{index}].id must be a valid stable id")
            if object_id in seen_object_ids:
                raise StudioError(422, f"objects[{index}].id duplicates an earlier object id")
            seen_object_ids.add(object_id)
        entry: Dict[str, Any] = {
            **({"id": object_id} if object_id is not None else {}),
            "asset_id": asset_id,
            "position": _vec3(item.get("position", {}), f"objects[{index}].position"),
            "rotation": _vec3(item.get("rotation", {}), f"objects[{index}].rotation"),
            "scale": _vec3(item.get("scale", {"x": 1, "y": 1, "z": 1}), f"objects[{index}].scale"),
        }
        for axis in ("x", "y", "z"):
            if not (0.05 <= entry["scale"][axis] <= 20):
                raise StudioError(422, f"objects[{index}].scale.{axis} must be between 0.05 and 20")
        group = item.get("group")
        if group is not None:
            if not isinstance(group, str) or not _ID_RE.match(group):
                raise StudioError(422, f"objects[{index}].group must be a valid group id")
            entry["group"] = group
        material = item.get("material")
        if material is not None:
            if not isinstance(material, str) or not _ASSET_RE.match(material):
                raise StudioError(422, f"objects[{index}].material must be an asset id")
            entry["material"] = material
        color = item.get("color")
        if color is not None:
            if not isinstance(color, str) or not _HEX_RE.match(color):
                raise StudioError(422, f"objects[{index}].color must be #rrggbb")
            entry["color"] = color.lower()
        label = item.get("label")
        if label is not None:
            entry["label"] = _clean_text(str(label), 80)
        if "snap" in item:
            entry["snap"] = bool(item["snap"])
        cleaned_objects.append(entry)
    cleaned["objects"] = cleaned_objects
    for key in ("vegetation", "decorations", "rooms", "floors"):
        if key in data:
            value = data[key]
            if not isinstance(value, list) or len(value) > MAX_OBJECTS:
                raise StudioError(422, f"{key} must be a list of at most {MAX_OBJECTS} entries")
            cleaned[key] = [str(entry)[:120] for entry in value]
    if "tags" in data:
        tags = data["tags"]
        if not isinstance(tags, list) or len(tags) > 12:
            raise StudioError(422, "tags must be a list of at most 12 entries")
        cleaned["tags"] = [_clean_text(str(tag), 32) for tag in tags if _clean_text(str(tag), 32)]
    if "description" in data:
        cleaned["description"] = _clean_text(str(data["description"]), 500)
    if "preview" in data:
        preview = data["preview"]
        if not isinstance(preview, dict):
            raise StudioError(422, "preview must be an object")
        cleaned["preview"] = {
            "theme": str(preview.get("theme") or "")[:32],
            "thumbnail_asset": str(preview.get("thumbnail_asset") or "")[:64],
        }
    return cleaned


def _visibility(value: str) -> str:
    candidate = (value or "private").strip().lower()
    if candidate not in VISIBILITIES:
        raise StudioError(422, f"visibility must be one of {', '.join(VISIBILITIES)}")
    return candidate


def _creation_row(db: Session, creation_id: str) -> database.Creations:
    row = db.query(database.Creations).filter_by(creation_id=creation_id, deleted_at=None).first()
    if row is None:
        raise StudioError(404, "Creation not found")
    return row


def _purchase_for(db: Session, creation_id: str, user_id: str) -> Optional[database.MarketplacePurchases]:
    return db.query(database.MarketplacePurchases).filter_by(creation_id=creation_id, buyer_id=user_id).first()


def _blocked_between(db: Session, a: str, b: str) -> bool:
    return db.query(database.UserBlock).filter(
        ((database.UserBlock.blocker_id == a) & (database.UserBlock.blocked_id == b)) |
        ((database.UserBlock.blocker_id == b) & (database.UserBlock.blocked_id == a))
    ).first() is not None


def _role(db: Session, row: database.Creations, user_id: str) -> Optional[str]:
    if row.creator_id == user_id:
        return "owner"
    collaborator = db.query(database.CreationCollaborators).filter_by(creation_id=row.creation_id, user_id=user_id).first()
    if collaborator is not None:
        return collaborator.role
    if _purchase_for(db, row.creation_id, user_id) is not None:
        return "viewer"
    if row.visibility == "public" and row.moderation_status == "approved":
        return "viewer"
    return None


def _require_role(db: Session, row: database.Creations, user_id: str, allowed: Iterable[str]) -> str:
    role = _role(db, row, user_id)
    if role is None or role not in set(allowed):
        raise StudioError(403, "You do not have permission to access this creation")
    return role


def _version_row(db: Session, row: database.Creations, version: int) -> database.CreationVersions:
    entry = db.query(database.CreationVersions).filter_by(creation_id=row.creation_id, version=version).first()
    if entry is None:
        raise StudioError(404, "Creation version not found")
    return entry


def _creation_payload(db: Session, row: database.Creations, include_data: bool = True) -> Dict[str, Any]:
    listings = db.query(database.MarketplaceListings).filter_by(creation_id=row.creation_id).all()
    payload = {
        "creation_id": row.creation_id,
        "creator_id": row.creator_id,
        "venue_id": row.venue_id,
        "kind": row.kind,
        "title": row.title,
        "description": row.description,
        "visibility": row.visibility,
        "moderation_status": row.moderation_status,
        "current_version": row.current_version,
        "attribution": row.attribution,
        "license": row.license,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "listing_ids": [listing.listing_id for listing in listings],
    }
    if include_data:
        payload["data"] = dict(row.data or {})
    return payload


def create_creation(
    db: Session,
    user_id: str,
    *,
    kind: str,
    title: str,
    description: str = "",
    data: Any = None,
    visibility: str = "private",
    attribution: str = "",
    license: str = "ORVYNE-community",
    venue_id: Optional[str] = None,
) -> Dict[str, Any]:
    kind = (kind or "").strip().lower()
    if kind not in CREATION_KINDS:
        raise StudioError(422, f"Unsupported creation kind: {kind or '(missing)'}")
    cleaned_title = _clean_text(title, MAX_TITLE)
    if not cleaned_title:
        raise StudioError(422, "title must contain at least one visible character")
    scene = validate_scene(data or {"objects": []})
    row = database.Creations(
        creation_id=f"cr_{uuid.uuid4().hex[:16]}",
        creator_id=user_id,
        venue_id=_clean_text(venue_id or "", 80) or None,
        kind=kind,
        title=cleaned_title,
        description=_clean_text(description, MAX_DESCRIPTION),
        data=scene,
        visibility=_visibility(visibility),
        moderation_status="unreviewed",
        current_version=1,
        attribution=_clean_text(attribution, 160),
        license=_clean_text(license, 80) or "ORVYNE-community",
    )
    db.add(row)
    db.flush()
    db.add(database.CreationVersions(
        creation_id=row.creation_id, version=1, data=scene, note="Initial version", created_by=user_id,
    ))
    db.commit()
    db.refresh(row)
    return _creation_payload(db, row)


def list_creations(
    db: Session,
    user_id: str,
    *,
    kind: Optional[str] = None,
    include_shared: bool = True,
    include_public: bool = False,
    venue_id: Optional[str] = None,
) -> list[Dict[str, Any]]:
    query = db.query(database.Creations).filter(database.Creations.deleted_at.is_(None))
    owned = query.filter_by(creator_id=user_id)
    if kind:
        owned = owned.filter_by(kind=kind)
    if venue_id:
        owned = owned.filter_by(venue_id=venue_id)
    rows = owned.order_by(database.Creations.updated_at.desc()).all()
    seen = {row.creation_id for row in rows}
    if include_shared:
        shared_ids = [
            item.creation_id for item in
            db.query(database.CreationCollaborators).filter_by(user_id=user_id).all()
        ]
        if shared_ids:
            shared = db.query(database.Creations).filter(
                database.Creations.creation_id.in_(shared_ids),
                database.Creations.deleted_at.is_(None),
            )
            if kind:
                shared = shared.filter_by(kind=kind)
            for row in shared.order_by(database.Creations.updated_at.desc()).all():
                if row.creation_id not in seen:
                    rows.append(row)
                    seen.add(row.creation_id)
    if include_public:
        public = db.query(database.Creations).filter_by(
            visibility="public", moderation_status="approved", deleted_at=None,
        )
        if kind:
            public = public.filter_by(kind=kind)
        for row in public.order_by(database.Creations.updated_at.desc()).limit(50).all():
            if row.creation_id not in seen:
                rows.append(row)
                seen.add(row.creation_id)
    payloads = []
    for row in rows:
        payload = _creation_payload(db, row, include_data=False)
        # The caller's own role lets the UI distinguish an owned layout from a
        # shared one and decide whether it may be edited.
        payload["role"] = _role(db, row, user_id)
        payloads.append(payload)
    return payloads


def get_creation(db: Session, user_id: str, creation_id: str) -> Dict[str, Any]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner", "editor", "viewer"))
    return _creation_payload(db, row)


def scene_preview(db: Session, user_id: str, creation_id: str) -> Dict[str, Any]:
    """A lightweight, renderable preview of a creation's scene.

    Returns the scene's structure (theme, lighting, palette, object transforms)
    without any binary assets, so the studio and the in-world viewer can show a
    faithful preview while the controlled ORVYNE asset pipeline stays the only
    source of geometry.
    """
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner", "editor", "viewer"))
    scene = row.data if isinstance(row.data, dict) else {}
    objects = scene.get("objects") if isinstance(scene.get("objects"), list) else []
    materials = scene.get("materials") if isinstance(scene.get("materials"), dict) else {}
    preview = scene.get("preview") if isinstance(scene.get("preview"), dict) else {}
    palette = sorted({str(value) for value in materials.values() if isinstance(value, str)})[:12]
    return {
        "creation_id": row.creation_id,
        "title": row.title,
        "kind": row.kind,
        "venue_id": row.venue_id,
        "version": row.current_version,
        "theme": scene.get("theme") or preview.get("theme") or "",
        "lighting": scene.get("lighting") or {},
        "terrain": scene.get("terrain") or {},
        "thumbnail_asset": preview.get("thumbnail_asset") or "",
        "palette": palette,
        "object_count": len(objects),
        "room_count": len(scene.get("rooms") or []),
        "tags": scene.get("tags") or [],
        "objects": [
            {
                "id": item.get("id"),
                "asset_id": item.get("asset_id"),
                "position": item.get("position"),
                "rotation": item.get("rotation"),
                "scale": item.get("scale"),
                "color": item.get("color"),
                "material": item.get("material"),
                "label": item.get("label"),
            }
            for item in objects[:60]
            if isinstance(item, dict)
        ],
    }


def integrate_creation(db: Session, user_id: str, creation_id: str, destination_id: str) -> Dict[str, Any]:
    """Attach a published creation to a city destination (or detach it).

    Only the owner may integrate, and only approved public creations may
    appear in the city: unmoderated content never leaks into a shared space.
    """
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner",))
    destination = _clean_text(destination_id or "", 80)
    if destination and (row.visibility != "public" or row.moderation_status != "approved"):
        raise StudioError(409, "Publish the creation and wait for approval before integrating it into a destination")
    row.venue_id = destination or None
    db.commit()
    db.refresh(row)
    return _creation_payload(db, row)


def destination_creations(db: Session, user_id: str, destination_id: str, limit: int = 20) -> list[Dict[str, Any]]:
    """Approved public creations integrated into one city destination."""
    venue = _clean_text(destination_id or "", 80)
    if not venue:
        raise StudioError(422, "destination_id is required")
    rows = (
        db.query(database.Creations)
        .filter(
            database.Creations.venue_id == venue,
            database.Creations.visibility == "public",
            database.Creations.moderation_status == "approved",
            database.Creations.deleted_at.is_(None),
        )
        .order_by(database.Creations.updated_at.desc())
        .limit(max(1, min(int(limit or 20), 50)))
        .all()
    )
    return [
        _discover_payload(db, row, user_id, _creation_stats(db, row.creation_id))
        for row in rows
    ]


# ── Discovery, publishing and content moderation ────────────────────────────

DISCOVER_SORTS = ("recent", "featured", "popular")


def _creator_name(db: Session, user_id: str) -> str:
    profile = db.query(database.CreatorProfiles).filter_by(user_id=user_id).first()
    if profile is None:
        return ""
    return profile.display_name or profile.attribution_name or ""


def _creation_stats(db: Session, creation_id: str) -> Dict[str, Any]:
    listings = db.query(database.MarketplaceListings).filter_by(creation_id=creation_id).all()
    listing_ids = [listing.listing_id for listing in listings]
    rating: Optional[float] = None
    review_count = 0
    if listing_ids:
        average, count = db.query(
            func.avg(database.MarketplaceReviews.rating), func.count(database.MarketplaceReviews.id),
        ).filter(database.MarketplaceReviews.listing_id.in_(listing_ids)).one()
        rating = round(float(average), 2) if average is not None else None
        review_count = int(count or 0)
    return {
        "listing_count": len(listings),
        "active_listing_count": sum(1 for listing in listings if listing.status == "active"),
        "purchase_count": sum(int(listing.purchase_count or 0) for listing in listings),
        "rating": rating,
        "review_count": review_count,
    }


def _discover_payload(db: Session, row: database.Creations, user_id: str, stats: Dict[str, Any]) -> Dict[str, Any]:
    payload = _creation_payload(db, row, include_data=False)
    payload.update(stats)
    payload["creator_name"] = _creator_name(db, row.creator_id)
    payload["role"] = _role(db, row, user_id)
    return payload


def discover_creations(
    db: Session,
    user_id: str,
    *,
    query: str = "",
    kind: Optional[str] = None,
    venue_id: Optional[str] = None,
    sort: str = "recent",
    limit: int = 20,
    offset: int = 0,
) -> Dict[str, Any]:
    """Catalogue of approved public destinations, searchable and sortable.

    Only ``public`` + ``approved`` creations are discoverable, so unpublished
    or rejected content never leaks into Explore. ``featured`` surfaces places
    with an active listing or a rating; ``popular`` orders by purchases first.
    """
    if sort not in DISCOVER_SORTS:
        raise StudioError(422, f"sort must be one of {', '.join(DISCOVER_SORTS)}")
    query = _clean_text(query or "", 80)
    filters = [
        database.Creations.visibility == "public",
        database.Creations.moderation_status == "approved",
        database.Creations.deleted_at.is_(None),
    ]
    if kind:
        filters.append(database.Creations.kind == kind)
    if venue_id:
        filters.append(database.Creations.venue_id == _clean_text(venue_id, 80))
    if query:
        like = f"%{query}%"
        filters.append(or_(
            database.Creations.title.ilike(like),
            database.Creations.description.ilike(like),
        ))
    base = db.query(database.Creations).filter(*filters)
    total = base.count()
    # Over-fetch a bounded window so popularity/featured ranking can be done in
    # Python without a brittle many-table join, then slice the requested page.
    cap = min(500, max(limit + offset, 60))
    rows = base.order_by(database.Creations.updated_at.desc()).limit(cap).all()
    ranked = []
    for row in rows:
        stats = _creation_stats(db, row.creation_id)
        ranked.append((row, stats))
    if sort == "popular":
        ranked.sort(
            key=lambda item: (
                item[1]["purchase_count"], item[1]["rating"] or 0,
                item[0].updated_at.timestamp() if item[0].updated_at else 0,
            ),
            reverse=True,
        )
    elif sort == "featured":
        ranked.sort(
            key=lambda item: (
                item[1]["active_listing_count"] > 0, item[1]["rating"] or 0,
                item[0].updated_at.timestamp() if item[0].updated_at else 0,
            ),
            reverse=True,
        )
    window = ranked[offset:offset + limit]
    return {
        "creations": [_discover_payload(db, row, user_id, stats) for row, stats in window],
        "total": total,
        "sort": sort,
        "query": query,
        "limit": limit,
        "offset": offset,
    }


def publish_creation(db: Session, user_id: str, creation_id: str) -> Dict[str, Any]:
    """Validate and submit a creation for public discovery/moderation.

    A destination must contain at least one placeable object or room: an empty
    shell would appear in Explore but give visitors nothing to do. Publishing
    sets it public and (re)enters moderation; it becomes discoverable only once
    an admin approves it.
    """
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner",))
    scene = validate_scene(dict(row.data or {}))
    placeables = len(scene.get("objects") or []) + len(scene.get("rooms") or [])
    if placeables == 0:
        raise StudioError(422, "Add at least one object or room before publishing")
    row.data = scene
    row.visibility = "public"
    if row.moderation_status != "approved":
        row.moderation_status = "unreviewed"
    row.current_version = int(row.current_version or 1) + 1
    db.add(database.CreationVersions(
        creation_id=row.creation_id,
        version=row.current_version,
        data=dict(row.data or {}),
        note="Submitted for publication",
        created_by=user_id,
    ))
    _prune_versions(db, row.creation_id)
    db.commit()
    db.refresh(row)
    return _creation_payload(db, row)


def moderate_creation(
    db: Session,
    admin_id: str,
    creation_id: str,
    decision: str,
    reason: str = "",
) -> Dict[str, Any]:
    if decision not in ("approve", "reject"):
        raise StudioError(422, "decision must be approve or reject")
    row = _creation_row(db, creation_id)
    if decision == "approve":
        if not (row.data or {}).get("objects") and not (row.data or {}).get("rooms"):
            raise StudioError(422, "Creation has no objects or rooms to approve")
        row.moderation_status = "approved"
        row.visibility = "public"
    else:
        row.moderation_status = "rejected"
        row.visibility = "private"
    db.commit()
    db.refresh(row)
    payload = _creation_payload(db, row)
    payload["moderation_note"] = _clean_text(reason or "", 240)
    payload["moderated_by"] = admin_id
    return payload


def update_creation(
    db: Session,
    user_id: str,
    creation_id: str,
    *,
    title: Optional[str] = None,
    description: Optional[str] = None,
    data: Any = None,
    visibility: Optional[str] = None,
    note: str = "",
    venue_id: Optional[str] = None,
    base_version: Optional[int] = None,
) -> Dict[str, Any]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner", "editor"))
    if base_version is not None and int(base_version) != int(row.current_version or 1):
        raise StudioError(409, f"Creation was updated by someone else (now version {row.current_version}); reload before saving")
    changed = False
    if venue_id is not None:
        row.venue_id = _clean_text(venue_id, 80) or None
        changed = True
    if title is not None:
        cleaned = _clean_text(title, MAX_TITLE)
        if not cleaned:
            raise StudioError(422, "title must contain at least one visible character")
        row.title = cleaned
        changed = True
    if description is not None:
        row.description = _clean_text(description, MAX_DESCRIPTION)
        changed = True
    if visibility is not None:
        row.visibility = _visibility(visibility)
        if row.visibility == "public" and row.moderation_status == "approved":
            pass
        elif row.visibility != "private":
            row.moderation_status = "unreviewed"
        changed = True
    if data is not None:
        row.data = validate_scene(data)
        row.moderation_status = "unreviewed"
        changed = True
    if not changed:
        raise StudioError(422, "No changes were supplied")
    # Every successful save is a version, so version history is complete and
    # optimistic-concurrency checks cover title/visibility edits too.
    row.current_version = int(row.current_version or 1) + 1
    db.add(database.CreationVersions(
        creation_id=row.creation_id,
        version=row.current_version,
        data=dict(row.data or {}),
        note=_clean_text(note, 240) or "Saved edit",
        created_by=user_id,
    ))
    _prune_versions(db, row.creation_id)
    db.commit()
    db.refresh(row)
    return _creation_payload(db, row)


def _prune_versions(db: Session, creation_id: str) -> None:
    rows = (
        db.query(database.CreationVersions)
        .filter_by(creation_id=creation_id)
        .order_by(database.CreationVersions.version.desc())
        .all()
    )
    for stale in rows[MAX_VERSIONS:]:
        db.delete(stale)


def delete_creation(db: Session, user_id: str, creation_id: str) -> Dict[str, Any]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner",))
    active = db.query(database.MarketplaceListings).filter_by(creation_id=creation_id, status="active").count()
    if active:
        raise StudioError(409, "Delist the creation before deleting it")
    row.deleted_at = func.now()
    db.commit()
    return {"deleted": True, "creation_id": creation_id}


def list_versions(db: Session, user_id: str, creation_id: str) -> list[Dict[str, Any]]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner", "editor", "viewer"))
    entries = db.query(database.CreationVersions).filter_by(creation_id=creation_id).order_by(database.CreationVersions.version.desc()).all()
    return [
        {
            "version": entry.version,
            "note": entry.note,
            "created_by": entry.created_by,
            "created_at": entry.created_at.isoformat() if entry.created_at else None,
        }
        for entry in entries
    ]


def restore_version(db: Session, user_id: str, creation_id: str, version: int) -> Dict[str, Any]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner", "editor"))
    entry = _version_row(db, row, version)
    row.data = dict(entry.data or {})
    row.current_version = int(row.current_version or 1) + 1
    db.add(database.CreationVersions(
        creation_id=row.creation_id, version=row.current_version, data=row.data,
        note=f"Restored version {version}", created_by=user_id,
    ))
    db.commit()
    db.refresh(row)
    return _creation_payload(db, row)


def add_collaborator(db: Session, user_id: str, creation_id: str, collaborator_id: str, role: str = "editor") -> Dict[str, Any]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner",))
    target = (collaborator_id or "").strip()
    if not target or target == user_id or len(target) > 64:
        raise StudioError(422, "A valid collaborator user id is required")
    role = (role or "editor").lower()
    if role not in ("viewer", "editor"):
        raise StudioError(422, "Collaborator role must be viewer or editor")
    existing = db.query(database.CreationCollaborators).filter_by(creation_id=creation_id, user_id=target).first()
    if existing is not None:
        existing.role = role
    else:
        db.add(database.CreationCollaborators(
            creation_id=creation_id, user_id=target, role=role, invited_by=user_id,
        ))
    db.commit()
    return {"creation_id": creation_id, "user_id": target, "role": role}


def remove_collaborator(db: Session, user_id: str, creation_id: str, collaborator_id: str) -> Dict[str, Any]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner",))
    entry = db.query(database.CreationCollaborators).filter_by(creation_id=creation_id, user_id=collaborator_id).first()
    if entry is None:
        raise StudioError(404, "Collaborator not found")
    db.delete(entry)
    db.commit()
    return {"removed": True, "creation_id": creation_id, "user_id": collaborator_id}


def list_collaborators(db: Session, user_id: str, creation_id: str) -> list[Dict[str, Any]]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner", "editor", "viewer"))
    entries = db.query(database.CreationCollaborators).filter_by(creation_id=creation_id).all()
    return [{"user_id": entry.user_id, "role": entry.role, "invited_by": entry.invited_by} for entry in entries]


# ── Marketplace ──────────────────────────────────────────────────────────────

def _listing_row(db: Session, listing_id: str) -> database.MarketplaceListings:
    row = db.query(database.MarketplaceListings).filter_by(listing_id=listing_id).first()
    if row is None:
        raise StudioError(404, "Listing not found")
    return row


def _rating_summary(db: Session, listing_id: str) -> Dict[str, Any]:
    average, count = (
        db.query(func.avg(database.MarketplaceReviews.rating), func.count(database.MarketplaceReviews.id))
        .filter_by(listing_id=listing_id)
        .one()
    )
    return {"rating": round(float(average), 2) if average is not None else None, "review_count": int(count or 0)}


def _listing_payload(db: Session, row: database.MarketplaceListings, user_id: Optional[str] = None) -> Dict[str, Any]:
    stats = _rating_summary(db, row.listing_id)
    wishlisted = False
    purchased = False
    if user_id:
        wishlisted = db.query(database.MarketplaceWishlists).filter_by(user_id=user_id, listing_id=row.listing_id).first() is not None
        purchased = db.query(database.MarketplacePurchases).filter_by(listing_id=row.listing_id, buyer_id=user_id).first() is not None
    return {
        "listing_id": row.listing_id,
        "creation_id": row.creation_id,
        "seller_id": row.seller_id,
        "mine": bool(user_id and row.seller_id == user_id),
        "category": row.category,
        "title": row.title,
        "description": row.description,
        "price_credits": row.price_credits,
        "currency": "ORV",
        "status": row.status,
        "preview": dict(row.preview or {}),
        "version": row.version,
        "purchase_count": row.purchase_count,
        "rating": stats["rating"],
        "review_count": stats["review_count"],
        "wishlisted": wishlisted,
        "purchased": purchased,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def publish_listing(
    db: Session,
    user_id: str,
    *,
    creation_id: str,
    category: str,
    title: str = "",
    description: str = "",
    price_credits: int = 10,
) -> Dict[str, Any]:
    row = _creation_row(db, creation_id)
    _require_role(db, row, user_id, ("owner",))
    category = (category or "").strip().lower()
    if category not in MARKETPLACE_CATEGORIES:
        raise StudioError(422, f"Unsupported marketplace category: {category or '(missing)'}")
    if not isinstance(price_credits, int) or isinstance(price_credits, bool) or not (1 <= price_credits <= MAX_PRICE):
        raise StudioError(422, f"price_credits must be an integer between 1 and {MAX_PRICE}")
    existing = db.query(database.MarketplaceListings).filter_by(creation_id=creation_id).filter(
        database.MarketplaceListings.status.in_(("pending_review", "active")),
    ).first()
    if existing is not None:
        raise StudioError(409, "This creation already has an active or pending listing")
    listing = database.MarketplaceListings(
        listing_id=f"lst_{uuid.uuid4().hex[:16]}",
        creation_id=creation_id,
        seller_id=user_id,
        category=category,
        title=_clean_text(title, MAX_TITLE) or row.title,
        description=_clean_text(description, MAX_DESCRIPTION) or row.description,
        price_credits=price_credits,
        status="pending_review",
        preview={"theme": (row.data or {}).get("theme", ""), "kind": row.kind},
        version=row.current_version,
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return _listing_payload(db, listing, user_id)


def moderate_listing(db: Session, admin_id: str, listing_id: str, decision: str, reason: str = "") -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    decision = (decision or "").strip().lower()
    if decision not in ("approve", "reject", "delist"):
        raise StudioError(422, "decision must be approve, reject or delist")
    if decision == "approve":
        row.status = "active"
        creation = _creation_row(db, row.creation_id)
        creation.moderation_status = "approved"
        if creation.visibility == "private":
            creation.visibility = "unlisted"
    elif decision == "reject":
        row.status = "rejected"
        _creation_row(db, row.creation_id).moderation_status = "rejected"
    else:
        row.status = "delisted"
    db.commit()
    db.refresh(row)
    payload = _listing_payload(db, row)
    payload["moderated_by"] = admin_id
    payload["reason"] = _clean_text(reason, 240)
    return payload


def delist_listing(db: Session, user_id: str, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.seller_id != user_id:
        raise StudioError(403, "Only the seller can delist this listing")
    if row.status != "active":
        raise StudioError(409, "Only an active listing can be delisted")
    row.status = "delisted"
    db.commit()
    db.refresh(row)
    return _listing_payload(db, row, user_id)


def update_listing(
    db: Session,
    user_id: str,
    listing_id: str,
    *,
    title: Optional[str] = None,
    description: Optional[str] = None,
    price_credits: Optional[int] = None,
    category: Optional[str] = None,
) -> Dict[str, Any]:
    """Edit an owned listing's sale terms before or while it is on sale."""
    row = _listing_row(db, listing_id)
    if row.seller_id != user_id:
        raise StudioError(403, "Only the seller can edit this listing")
    if row.status not in ("active", "pending_review"):
        raise StudioError(409, "Only an active or pending listing can be edited")
    changed = False
    if title is not None:
        cleaned = _clean_text(title, MAX_TITLE)
        if not cleaned:
            raise StudioError(422, "title must contain at least one visible character")
        row.title = cleaned
        changed = True
    if description is not None:
        row.description = _clean_text(description, MAX_DESCRIPTION)
        changed = True
    if price_credits is not None:
        if isinstance(price_credits, bool) or not isinstance(price_credits, int) or not (1 <= price_credits <= MAX_PRICE):
            raise StudioError(422, f"price_credits must be an integer between 1 and {MAX_PRICE}")
        row.price_credits = price_credits
        changed = True
    if category is not None:
        cleaned_category = category.strip().lower()
        if cleaned_category not in MARKETPLACE_CATEGORIES:
            raise StudioError(422, f"Unsupported marketplace category: {cleaned_category or '(missing)'}")
        row.category = cleaned_category
        changed = True
    if not changed:
        raise StudioError(422, "No changes were supplied")
    db.commit()
    db.refresh(row)
    return _listing_payload(db, row, user_id)


def list_my_listings(db: Session, user_id: str) -> list[Dict[str, Any]]:
    """Every listing owned by this seller, in every moderation state."""
    rows = (
        db.query(database.MarketplaceListings)
        .filter_by(seller_id=user_id)
        .order_by(database.MarketplaceListings.created_at.desc())
        .all()
    )
    return [_listing_payload(db, row, user_id) for row in rows]


def search_listings(
    db: Session,
    user_id: str,
    *,
    query: str = "",
    category: Optional[str] = None,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    sort: str = "newest",
    limit: int = 20,
    offset: int = 0,
) -> Dict[str, Any]:
    q = db.query(database.MarketplaceListings).filter_by(status="active")
    blocked = {
        row.blocked_id for row in db.query(database.UserBlock.blocked_id).filter_by(blocker_id=user_id).all()
    } | {
        row.blocker_id for row in db.query(database.UserBlock.blocker_id).filter_by(blocked_id=user_id).all()
    }
    if blocked:
        q = q.filter(~database.MarketplaceListings.seller_id.in_(blocked))
    if category:
        if category not in MARKETPLACE_CATEGORIES:
            raise StudioError(422, f"Unsupported marketplace category: {category}")
        q = q.filter_by(category=category)
    text = _clean_text(query, 80)
    if text:
        like = f"%{text}%"
        q = q.filter(database.MarketplaceListings.title.ilike(like) | database.MarketplaceListings.description.ilike(like))
    if min_price is not None:
        q = q.filter(database.MarketplaceListings.price_credits >= int(min_price))
    if max_price is not None:
        q = q.filter(database.MarketplaceListings.price_credits <= int(max_price))
    total = q.count()
    if sort == "price_asc":
        q = q.order_by(database.MarketplaceListings.price_credits.asc())
    elif sort == "price_desc":
        q = q.order_by(database.MarketplaceListings.price_credits.desc())
    elif sort == "popular":
        q = q.order_by(database.MarketplaceListings.purchase_count.desc())
    else:
        q = q.order_by(database.MarketplaceListings.created_at.desc())
    rows = q.offset(max(0, offset)).limit(max(1, min(50, limit))).all()
    return {
        "listings": [_listing_payload(db, row, user_id) for row in rows],
        "total": total,
        "categories": MARKETPLACE_CATEGORIES,
    }


def get_listing(db: Session, user_id: str, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.status not in ("active",) and row.seller_id != user_id:
        raise StudioError(404, "Listing not found")
    if row.seller_id != user_id and _blocked_between(db, user_id, row.seller_id):
        raise StudioError(404, "Listing not found")
    payload = _listing_payload(db, row, user_id)
    reviews = db.query(database.MarketplaceReviews).filter_by(listing_id=listing_id).order_by(database.MarketplaceReviews.created_at.desc()).limit(20).all()
    payload["reviews"] = [
        {"reviewer_id": review.reviewer_id, "rating": review.rating, "body": review.body, "created_at": review.created_at.isoformat() if review.created_at else None}
        for review in reviews
    ]
    return payload


def _purchase_payload(db: Session, purchase: database.MarketplacePurchases) -> Dict[str, Any]:
    buyer_wallet = mall.get_wallet(db, purchase.buyer_id)
    seller_wallet = mall.get_wallet(db, purchase.seller_id)
    return {
        "purchase_id": purchase.purchase_id,
        "listing_id": purchase.listing_id,
        "creation_id": purchase.creation_id,
        "buyer_id": purchase.buyer_id,
        "seller_id": purchase.seller_id,
        "price_credits": purchase.price_credits,
        "currency": "ORV",
        "wallet": buyer_wallet,
        "seller_wallet": seller_wallet,
        "created_at": purchase.created_at.isoformat() if purchase.created_at else None,
    }


def purchase_listing(db: Session, user_id: str, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.status != "active":
        raise StudioError(409, "This listing is not available for purchase")
    if row.seller_id == user_id:
        raise StudioError(409, "You cannot purchase your own listing")
    if _blocked_between(db, user_id, row.seller_id):
        raise StudioError(403, "You cannot purchase from this creator")
    existing = db.query(database.MarketplacePurchases).filter_by(listing_id=listing_id, buyer_id=user_id).first()
    if existing is not None:
        raise StudioError(409, "You already own this creation")
    # Each purchase cycle gets its own ledger key: after a refund the same
    # buyer may buy the listing again and must be charged again. A retry of
    # the same purchase still replays the same key (no double charge).
    refunded_count = int(db.query(func.count(database.MarketplaceRefunds.id)).filter_by(
        listing_id=row.listing_id, buyer_id=user_id, status="approved",
    ).scalar() or 0)
    idem_key = f"marketplace:{row.listing_id}:{user_id}:{refunded_count}"
    try:
        mall.get_wallet(db, user_id)
        mall.get_wallet(db, row.seller_id)
        mall._begin_write_transaction(db)
        row = db.query(database.MarketplaceListings).filter_by(listing_id=listing_id).with_for_update().one_or_none()
        if row is None:
            db.rollback()
            raise StudioError(404, "Listing not found")
        if row.status != "active":
            db.rollback()
            raise StudioError(409, "This listing is not available for purchase")
        existing = db.query(database.MarketplacePurchases).filter_by(listing_id=listing_id, buyer_id=user_id).first()
        if existing is not None:
            db.rollback()
            raise StudioError(409, "You already own this creation")
        transfer = mall.transfer_credits(
            db,
            sender_id=user_id,
            receiver_id=row.seller_id,
            amount=int(row.price_credits),
            kind="marketplace_purchase",
            description=f"ORVYNE marketplace purchase {row.listing_id}",
            idempotency_key=idem_key,
            details={"listing_id": row.listing_id, "creation_id": row.creation_id},
            commit=False,
        )
        # Replay-safe recovery: if transfer already happened but purchase row was
        # not fully recorded, complete the ownership record in this transaction.
        existing = db.query(database.MarketplacePurchases).filter_by(listing_id=listing_id, buyer_id=user_id).first()
        if existing is not None:
            inventory_service.record_marketplace_purchase(db, user_id, existing, row)
            db.commit()
            return _purchase_payload(db, existing)
        purchase = database.MarketplacePurchases(
            purchase_id=f"buy_{uuid.uuid4().hex[:16]}",
            listing_id=row.listing_id,
            buyer_id=user_id,
            seller_id=row.seller_id,
            creation_id=row.creation_id,
            price_credits=int(row.price_credits),
            transaction_id=transfer.get("transaction_id"),
        )
        db.add(purchase)
        db.flush()
        inventory_service.record_marketplace_purchase(db, user_id, purchase, row)
        row.purchase_count = int(row.purchase_count or 0) + 1
        db.commit()
        db.refresh(purchase)
        return _purchase_payload(db, purchase)
    except mall.MallError as error:
        db.rollback()
        raise StudioError(error.status_code, error.detail) from error
    except StudioError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def list_owned(db: Session, user_id: str) -> list[Dict[str, Any]]:
    rows = db.query(database.MarketplacePurchases).filter_by(buyer_id=user_id).order_by(database.MarketplacePurchases.created_at.desc()).all()
    return [
        {
            "purchase_id": row.purchase_id,
            "listing_id": row.listing_id,
            "creation_id": row.creation_id,
            "price_credits": row.price_credits,
            "currency": "ORV",
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def review_listing(db: Session, user_id: str, listing_id: str, rating: int, body: str = "") -> Dict[str, Any]:
    _listing_row(db, listing_id)
    if not isinstance(rating, int) or isinstance(rating, bool) or not (1 <= rating <= 5):
        raise StudioError(422, "rating must be an integer between 1 and 5")
    if db.query(database.MarketplacePurchases).filter_by(listing_id=listing_id, buyer_id=user_id).first() is None:
        raise StudioError(403, "Only buyers can review a listing")
    existing = db.query(database.MarketplaceReviews).filter_by(listing_id=listing_id, reviewer_id=user_id).first()
    if existing is None:
        existing = database.MarketplaceReviews(listing_id=listing_id, reviewer_id=user_id, rating=rating, body=_clean_text(body, 1000))
        db.add(existing)
    else:
        existing.rating = rating
        existing.body = _clean_text(body, 1000)
    db.commit()
    stats = _rating_summary(db, listing_id)
    return {"listing_id": listing_id, "rating": rating, "body": existing.body, **stats}


def wishlist_add(db: Session, user_id: str, listing_id: str) -> Dict[str, Any]:
    _listing_row(db, listing_id)
    if db.query(database.MarketplaceWishlists).filter_by(user_id=user_id, listing_id=listing_id).first() is None:
        db.add(database.MarketplaceWishlists(user_id=user_id, listing_id=listing_id))
        db.commit()
    return {"listing_id": listing_id, "wishlisted": True}


def wishlist_remove(db: Session, user_id: str, listing_id: str) -> Dict[str, Any]:
    row = db.query(database.MarketplaceWishlists).filter_by(user_id=user_id, listing_id=listing_id).first()
    if row is not None:
        db.delete(row)
        db.commit()
    return {"listing_id": listing_id, "wishlisted": False}


def wishlist_list(db: Session, user_id: str) -> list[Dict[str, Any]]:
    rows = db.query(database.MarketplaceWishlists).filter_by(user_id=user_id).order_by(database.MarketplaceWishlists.created_at.desc()).all()
    listings = []
    for row in rows:
        listing = db.query(database.MarketplaceListings).filter_by(listing_id=row.listing_id).first()
        if listing is not None and listing.status == "active":
            listings.append(_listing_payload(db, listing, user_id))
    return listings


def get_profile(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.CreatorProfiles).filter_by(user_id=user_id).first()
    creation_count = db.query(database.Creations).filter_by(creator_id=user_id, deleted_at=None).count()
    sales = db.query(database.MarketplacePurchases).filter_by(seller_id=user_id).count()
    return {
        "user_id": user_id,
        "display_name": row.display_name if row else "",
        "bio": row.bio if row else "",
        "attribution_name": row.attribution_name if row else "",
        "creation_count": creation_count,
        "sales": sales,
        "total_creations": int(row.total_creations or 0) if row else 0,
        "total_sales": int(row.total_sales or 0) if row else 0,
        "total_likes": int(row.total_likes or 0) if row else 0,
        "creative_fields": list(row.creative_fields or []) if row else [],
        "joined_at": row.joined_at.isoformat() if row and row.joined_at else None,
    }


def creator_reputation(db: Session, user_id: str) -> Dict[str, Any]:
    """Public creator reputation: published work, sales, reviews and community engagement."""
    profile = get_profile(db, user_id)
    published = db.query(database.Creations).filter_by(
        creator_id=user_id, visibility="public", moderation_status="approved",
    ).filter(database.Creations.deleted_at.is_(None)).count()
    listings = db.query(database.MarketplaceListings).filter_by(seller_id=user_id).all()
    listing_ids = [listing.listing_id for listing in listings]
    rating: Optional[float] = None
    review_count = 0
    if listing_ids:
        average, count = db.query(
            func.avg(database.MarketplaceReviews.rating), func.count(database.MarketplaceReviews.id),
        ).filter(database.MarketplaceReviews.listing_id.in_(listing_ids)).one()
        rating = round(float(average), 2) if average is not None else None
        review_count = int(count or 0)
    sales = int(profile.get("total_sales") or 0)
    # Community engagement metrics
    total_creations = int(profile.get("total_creations") or 0)
    total_likes = int(profile.get("total_likes") or 0)
    # A comprehensive, explainable score:
    #   published work (3 pts each),
    #   sales (5 pts each - actual marketplace transactions),
    #   reviews (1 pt per rating point, capped at 20 reviews),
    #   community likes (1 pt each),
    #   portfolio diversity bonus (1 pt per creative field, up to 5)
    rating_points = int(round((rating or 0) * 10)) if rating is not None else 0
    portfolio_bonus = min(5, len(profile.get("creative_fields") or []))
    score = published * 3 + sales * 5 + rating_points * min(review_count, 20) + total_likes + portfolio_bonus
    # Tier thresholds
    tier = "newcomer"
    for threshold, name in ((200, "luminary"), (120, "featured"), (80, "trusted"), (20, "emerging")):
        if score >= threshold:
            tier = name
            break
    # Enhance profile with reputation data
    enhanced = dict(profile)
    enhanced.update({
        "published_creations": published,
        "active_listings": sum(1 for listing in listings if listing.status == "active"),
        "rating": rating,
        "review_count": review_count,
        "reputation_score": score,
        "tier": tier,
        "total_creations": total_creations,
        "total_likes": total_likes,
    })
    return enhanced


# ── Refunds and disputes ────────────────────────────────────────────────────

def _refund_payload(row: database.MarketplaceRefunds) -> Dict[str, Any]:
    return {
        "refund_id": row.refund_id,
        "purchase_id": row.purchase_id,
        "listing_id": row.listing_id,
        "creation_id": row.creation_id,
        "buyer_id": row.buyer_id,
        "seller_id": row.seller_id,
        "amount": int(row.amount or 0),
        "currency": "ORV",
        "reason": row.reason or "",
        "status": row.status,
        "resolution_reason": row.resolution_reason or "",
        "resolved_by": row.resolved_by,
        "refund_transaction_id": row.refund_transaction_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
    }


def request_refund(db: Session, user_id: str, purchase_id: str, reason: str = "") -> Dict[str, Any]:
    """Open a refund request for one of the caller's marketplace purchases."""
    purchase = db.query(database.MarketplacePurchases).filter_by(purchase_id=purchase_id).first()
    if purchase is None or purchase.buyer_id != user_id:
        raise StudioError(404, "Purchase not found")
    pending = db.query(database.MarketplaceRefunds).filter_by(
        purchase_id=purchase_id, status="pending",
    ).first()
    if pending is not None:
        raise StudioError(409, "A refund request for this purchase is already pending") from None
    created = purchase.created_at
    if created is not None:
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - created > timedelta(days=REFUND_WINDOW_DAYS):
            raise StudioError(409, "The refund window for this purchase has closed")
    from sqlalchemy.exc import IntegrityError

    row = database.MarketplaceRefunds(
        refund_id=f"ref_{uuid.uuid4().hex[:16]}",
        purchase_id=purchase.purchase_id,
        listing_id=purchase.listing_id,
        creation_id=purchase.creation_id,
        buyer_id=purchase.buyer_id,
        seller_id=purchase.seller_id,
        amount=int(purchase.price_credits),
        reason=_clean_text(reason, 500),
        status="pending",
    )
    try:
        db.add(row)
        db.commit()
    except IntegrityError:
        # Another concurrent request created the pending refund first.
        db.rollback()
        raise StudioError(409, "A refund request for this purchase is already pending") from None
    db.refresh(row)
    return _refund_payload(row)


def list_refunds(db: Session, user_id: str) -> list[Dict[str, Any]]:
    """The caller's own refund requests, newest first."""
    rows = db.query(database.MarketplaceRefunds).filter_by(buyer_id=user_id).order_by(
        database.MarketplaceRefunds.created_at.desc(),
    ).all()
    return [_refund_payload(row) for row in rows]


def resolve_refund(db: Session, admin_id: str, refund_id: str, decision: str, reason: str = "") -> Dict[str, Any]:
    """Approve or reject a refund request (admin only; enforced by the route).

    Approval returns the credits from the seller to the buyer through the
    ledger and revokes the buyer's ownership so the creation is no longer
    accessible (and can be purchased again). The transfer is idempotent per
    purchase, and a resolved request can never be resolved twice.
    """
    if decision not in ("approve", "reject"):
        raise StudioError(422, "decision must be approve or reject")
    row = db.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).first()
    if row is None:
        raise StudioError(404, "Refund request not found")
    if row.status != "pending":
        raise StudioError(409, "This refund request was already resolved")
    if decision == "reject":
        # Re-check under the write lock: a concurrent approve must not be
        # overwritten by a stale reject decision.
        try:
            mall._begin_write_transaction(db)
            row = db.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).with_for_update().one_or_none()
            if row is None:
                db.rollback()
                raise StudioError(404, "Refund request not found")
            if row.status != "pending":
                db.rollback()
                raise StudioError(409, "This refund request was already resolved")
            row.status = "rejected"
            row.resolution_reason = _clean_text(reason, 500)
            row.resolved_by = admin_id
            row.resolved_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(row)
            return _refund_payload(row)
        except StudioError:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise

    key = f"marketplace-refund:{row.purchase_id}"
    try:
        mall.get_wallet(db, row.seller_id)
        mall.get_wallet(db, row.buyer_id)
        mall._begin_write_transaction(db)
        row = db.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).with_for_update().one_or_none()
        if row is None:
            db.rollback()
            raise StudioError(404, "Refund request not found")
        if row.status != "pending":
            db.rollback()
            raise StudioError(409, "This refund request was already resolved")
        purchase = db.query(database.MarketplacePurchases).filter_by(purchase_id=row.purchase_id).first()
        if purchase is not None and (
            purchase.buyer_id != row.buyer_id
            or purchase.seller_id != row.seller_id
            or purchase.creation_id != row.creation_id
            or purchase.listing_id != row.listing_id
            or int(purchase.price_credits) != int(row.amount)
        ):
            db.rollback()
            raise StudioError(409, "Refund does not match the purchase")
        transfer = mall.transfer_credits(
            db,
            sender_id=row.seller_id,
            receiver_id=row.buyer_id,
            amount=int(row.amount),
            kind="marketplace_refund",
            description=f"ORVYNE marketplace refund {row.listing_id}",
            idempotency_key=key,
            details={"listing_id": row.listing_id, "creation_id": row.creation_id, "refund_id": row.refund_id},
            commit=False,
        )
        tx = db.query(database.MallTransactions).filter_by(user_id=row.seller_id, idempotency_key=key).first()
        if purchase is None:
            # Recovery: transfer may have committed in a previous crashed attempt.
            if tx is None:
                db.rollback()
                raise StudioError(409, "This purchase has already been refunded")
            inventory_service.revoke_marketplace_purchase(db, row.buyer_id, row.creation_id)
        else:
            inventory_service.revoke_marketplace_purchase(db, row.buyer_id, row.creation_id)
            db.delete(purchase)
            listing = db.query(database.MarketplaceListings).filter_by(listing_id=row.listing_id).first()
            if listing is not None and int(listing.purchase_count or 0) > 0:
                listing.purchase_count = int(listing.purchase_count) - 1
        row.status = "approved"
        row.resolution_reason = _clean_text(reason, 500)
        row.resolved_by = admin_id
        row.resolved_at = datetime.now(timezone.utc)
        row.refund_transaction_id = int(tx.id) if tx is not None else None
        db.commit()
        db.refresh(row)
        payload = _refund_payload(row)
        payload["wallet"] = transfer.get("receiver_wallet")
        payload["seller_wallet"] = transfer.get("sender_wallet")
        return payload
    except mall.MallError as error:
        db.rollback()
        raise StudioError(error.status_code, error.detail) from error
    except StudioError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def update_profile(db: Session, user_id: str, *, display_name: Optional[str] = None, bio: Optional[str] = None, attribution_name: Optional[str] = None, website: Optional[str] = None, location: Optional[str] = None, portfolio_type: Optional[str] = None, creative_fields: Optional[List[str]] = None, social_links: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    row = db.query(database.CreatorProfiles).filter_by(user_id=user_id).first()
    if row is None:
        row = database.CreatorProfiles(user_id=user_id)
        db.add(row)
    if display_name is not None:
        row.display_name = _clean_text(display_name, 80)
    if bio is not None:
        row.bio = _clean_text(bio, 500)
    if attribution_name is not None:
        row.attribution_name = _clean_text(attribution_name, 80)
    if website is not None:
        row.website = website
    if location is not None:
        row.location = location
    if portfolio_type is not None:
        row.portfolio_type = portfolio_type
    if creative_fields is not None:
        row.creative_fields = creative_fields
    if social_links is not None:
        row.social_links = social_links
    db.commit()
    return get_profile(db, user_id)


def record_creation_like(db: Session, user_id: str, creation_id: str) -> bool:
    """Record an idempotent like on a creation and increment the creator's total_likes.

    Returns True if the like is recorded (including an already-existing like),
    False if the creation does not exist or the creator tries to like their own work.
    """
    row = db.query(database.Creations).filter_by(creation_id=creation_id, deleted_at=None).first()
    if row is None:
        return False
    if str(row.creator_id) == str(user_id):
        return False
    existing = db.query(database.CreationLikes).filter_by(creation_id=creation_id, user_id=user_id).first()
    if existing is not None:
        return True
    try:
        db.add(database.CreationLikes(creation_id=creation_id, user_id=user_id))
        profile = db.query(database.CreatorProfiles).filter_by(user_id=row.creator_id).first()
        if profile is None:
            profile = database.CreatorProfiles(user_id=row.creator_id)
            db.add(profile)
            db.flush()
        profile.total_likes = int(profile.total_likes or 0) + 1
        db.commit()
    except IntegrityError:
        db.rollback()
        return True
    return True


def record_creation_sale(db: Session, seller_id: str, buyer_id: str, creation_id: str, price_credits: int) -> bool:
    """Record that a creation was sold, incrementing the seller's total_sales."""
    if str(seller_id) == str(buyer_id) or int(price_credits) < 0:
        return False
    row = db.query(database.Creations).filter_by(creation_id=creation_id, deleted_at=None).first()
    if row is None or str(row.creator_id) != str(seller_id):
        return False
    profile = db.query(database.CreatorProfiles).filter_by(user_id=seller_id).first()
    if profile is None:
        profile = database.CreatorProfiles(user_id=seller_id)
        db.add(profile)
        db.flush()
    profile.total_sales = int(profile.total_sales or 0) + 1
    db.commit()
    return True
