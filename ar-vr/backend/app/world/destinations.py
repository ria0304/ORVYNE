"""Authoritative destination registry (server side).

The frontend keeps the world catalogue in TypeScript
(``ar-vr/frontend/src/lib/worldDestinations.ts`` and
``ar-vr/frontend/src/world/destinationRegistry.ts``). This module mirrors the
registered destination ids, kinds and access rules so server-authoritative
features (for example coordinated party travel) can validate a destination
id before any travel plan is created.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict

logger = logging.getLogger(__name__)

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")

# Kinds accepted for a party travel plan (mirrors the frontend DestinationKind).
VALID_KINDS: tuple[str, ...] = ("interior", "exterior", "home")

ACCESS_PUBLIC = "public"
ACCESS_PERSONAL = "personal"


class UnknownDestination(LookupError):
    """Raised when a destination id is not in the registry."""


@dataclass(frozen=True)
class DestinationInfo:
    id: str
    name: str
    kind: str
    category: str
    access: str
    timezone_offset_minutes: int = 0


# Curated from the frontend destination catalogue plus the backend-known ids.
_RAW: Dict[str, Dict[str, Any]] = {
    # frontend/src/lib/worldDestinations.ts
    "luxury-residences": {"name": "Luxury Residential District", "kind": "exterior", "category": "residential"},
    "apartment-towers": {"name": "Modern Apartment Complex", "kind": "interior", "category": "residential"},
    "waterfront-residences": {"name": "Waterfront Residences", "kind": "exterior", "category": "residential"},
    "mountain-retreats": {"name": "Mountain Retreats", "kind": "interior", "category": "residential", "timezone_offset_minutes": -60},
    "countryside-villas": {"name": "Countryside Villas", "kind": "exterior", "category": "residential"},
    "luxury-shopping-avenue": {"name": "Luxury Shopping Avenue", "kind": "exterior", "category": "commercial"},
    "jewellery-district": {"name": "Jewellery District", "kind": "interior", "category": "commercial"},
    "furniture-market": {"name": "Furniture Market", "kind": "interior", "category": "commercial"},
    "technology-centre": {"name": "Technology Centre", "kind": "interior", "category": "commercial"},
    "libraries-bookstores": {"name": "Libraries & Bookstores", "kind": "interior", "category": "commercial"},
    "food-markets": {"name": "Food Markets", "kind": "exterior", "category": "commercial"},
    "entertainment-complex": {"name": "Entertainment Complex", "kind": "interior", "category": "commercial"},
    "orvyne-beach": {"name": "ORVYNE Beach", "kind": "exterior", "category": "recreational", "timezone_offset_minutes": 60},
    "island-getaway": {"name": "Island Getaway", "kind": "exterior", "category": "recreational", "timezone_offset_minutes": 120},
    "botanical-gardens": {"name": "Botanical Gardens", "kind": "exterior", "category": "recreational"},
    "theme-parks": {"name": "Theme & Amusement Parks", "kind": "exterior", "category": "recreational", "timezone_offset_minutes": 30},
    "sports-complex": {"name": "Sports Complex", "kind": "interior", "category": "recreational"},
    "wellness-centre": {"name": "Wellness Centre", "kind": "interior", "category": "recreational"},
    "orvyne-museum": {"name": "ORVYNE Museum", "kind": "interior", "category": "cultural"},
    "art-galleries": {"name": "Art Galleries", "kind": "interior", "category": "cultural"},
    "historical-quarter": {"name": "Historical Quarter", "kind": "exterior", "category": "cultural"},
    "concert-venues": {"name": "Concert Venues", "kind": "interior", "category": "cultural"},
    "theatres": {"name": "Theatres", "kind": "interior", "category": "cultural"},
    "cultural-festivals": {"name": "Cultural Festivals", "kind": "exterior", "category": "cultural"},
    # backend-known ids
    "home": {"name": "Home", "kind": "home", "category": "residential"},
    "orvyne-home": {"name": "ORVYNE Home", "kind": "home", "category": "residential"},
    "orvyne-lane": {"name": "ORVYNE Lane", "kind": "exterior", "category": "commercial"},
    "orvyne-galleria": {"name": "Orvyne Galleria", "kind": "interior", "category": "commercial"},
    "galleria-ground": {"name": "The Galleria (ground floor)", "kind": "interior", "category": "cultural"},
    "galleria-level-1": {"name": "The Galleria (level 1)", "kind": "interior", "category": "cultural"},
    "galleria-level-2": {"name": "The Galleria (level 2)", "kind": "interior", "category": "cultural"},
    "orvyne-fleet": {"name": "ORVYNE Fleet", "kind": "exterior", "category": "recreational"},
    "orvyne-exterior-exit": {"name": "Exterior Exit", "kind": "exterior", "category": "residential"},
}

DESTINATIONS: Dict[str, DestinationInfo] = {
    dest_id: DestinationInfo(
        id=dest_id,
        name=str(raw["name"]),
        kind=str(raw["kind"]),
        category=str(raw["category"]),
        access=ACCESS_PUBLIC,
        timezone_offset_minutes=int(raw.get("timezone_offset_minutes", 0)),
    )
    for dest_id, raw in _RAW.items()
}


def timezone_offset_minutes(destination_id: str | None) -> int:
    """Local-clock offset for a destination, in minutes (0 when unknown)."""
    if not destination_id:
        return 0
    info = DESTINATIONS.get(destination_id)
    return int(info.timezone_offset_minutes) if info is not None else 0


def is_known(destination_id: str) -> bool:
    return destination_id in DESTINATIONS


def require(destination_id: str) -> DestinationInfo:
    info = DESTINATIONS.get(destination_id)
    if info is None:
        raise UnknownDestination(destination_id)
    return info


def list_destinations() -> list[DestinationInfo]:
    return list(DESTINATIONS.values())


def is_valid_kind(kind: str | None) -> bool:
    if not isinstance(kind, str):
        return False
    return kind in VALID_KINDS


def check_access(destination: DestinationInfo, user_id: str | None = None) -> bool:
    """Apply the registry access rules.

    Destinations default to public. Non-public destinations require the user
    to have an active personal presence session in the database.
    """
    if destination is None:
        return False
    if destination.access == ACCESS_PUBLIC:
        return True
    if not user_id:
        return False
    from .. import database

    try:
        db = database.get_db_session()
        try:
            row = (
                db.query(database.PresenceSessions)
                .filter_by(user_id=str(user_id))
                .first()
            )
        finally:
            db.close()
    except Exception:
        logger.debug("Destination access check opened no presence database", exc_info=True)
        return False
    return bool(row is not None and str(row.scope or "").find("personal") >= 0)
