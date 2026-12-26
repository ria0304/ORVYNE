"""Authoritative destination registry (server side).

The frontend keeps the world catalogue in TypeScript
````ar-vr/frontend/src/lib/worldDestinations.ts`` and
``ar-vr/frontend/src/world/destinationRegistry.ts``). This module mirrors the
registered destination ids, kinds and access rules so server-authoritative
features (for example coordinated party travel) can validate a destination
id before any travel plan is created.

Advanced features:
- Dynamic district states (seasonal events, occupancy, functional status)
- Property ownership tracking per user
- Interior room conditions and furniture states
- District-level economies and resource levels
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

# Advanced: district operational states
DISTRICT_STATES: Dict[str, Dict[str, Any]] = {
    "residential-district": {"occupancy": "medium", "active_events": [], "noise_level": "low"},
    "shopping-district": {"occupancy": "high", "active_events": [], "noise_level": "medium"},
    "jewellery-district": {"occupancy": "low", "active_events": [], "noise_level": "low"},
    "entertainment-district": {"occupancy": "medium", "active_events": [], "noise_level": "high"},
    "cafe-street": {"occupancy": "high", "active_events": [], "noise_level": "medium"},
}

# Advanced: user property ownership
UserProperty = Dict[str, Any]

# Advanced: interior room states
INTERIOR_ROOMS: Dict[str, Dict[str, Any]] = {
    "living-room": {"furniture": [], "occupants": 0, "cleanliness": 1.0},
    "bedroom": {"furniture": [], "occupants": 0, "cleanliness": 1.0},
    "kitchen": {"furniture": [], "occupants": 0, "cleanliness": 1.0},
    "bathroom": {"furniture": [], "occupants": 0, "cleanliness": 1.0},
    "study": {"furniture": [], "occupants": 0, "cleanliness": 1.0},
    "dining-room": {"furniture": [], "occupants": 0, "cleanliness": 1.0},
}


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
    #frontend/src/lib/worldDestinations.ts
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
    # Town districts (Phase 1)
    "residential-district": {"name": "Residential District", "kind": "exterior", "category": "residential"},
    "shopping-district": {"name": "Shopping District", "kind": "exterior", "category": "commercial"},
    "jewellery-district": {"name": "Jewellery District", "kind": "exterior", "category": "commercial"},
    "entertainment-district": {"name": "Entertainment District", "kind": "exterior", "category": "commercial"},
    "central-park": {"name": "Central Park", "kind": "exterior", "category": "recreational"},
    "cafe-street": {"name": "Café and Restaurant Street", "kind": "exterior", "category": "commercial"},
    "community-centre": {"name": "Community Centre", "kind": "interior", "category": "community"},
    # Landmarks (Phase 1)
    "town-square": {"name": "Town Square", "kind": "exterior", "category": "landmark"},
    "clock-tower": {"name": "Clock Tower", "kind": "exterior", "category": "landmark"},
    "fountain-plaza": {"name": "Fountain Plaza", "kind": "exterior", "category": "landmark"},
    "central-plaza": {"name": "Central Plaza", "kind": "exterior", "category": "landmark"},
    "public-garden": {"name": "Public Garden", "kind": "exterior", "category": "landmark"},
    # Enterable buildings (Phase 1)
    "city-hall": {"name": "City Hall", "kind": "interior", "category": "public"},
    "town-library": {"name": "Town Library", "kind": "interior", "category": "public"},
    "community-club": {"name": "Community Club", "kind": "interior", "category": "public"},
    "mayors-office": {"name": "Mayor's Office", "kind": "interior", "category": "public"},
    "post-office": {"name": "Post Office", "kind": "interior", "category": "public"},
    "police-station": {"name": "Police Station", "kind": "interior", "category": "public"},
    "fire-station": {"name": "Fire Station", "kind": "interior", "category": "public"},
    "bank": {"name": "Bank", "kind": "interior", "category": "public"},
    "pharmacy": {"name": "Pharmacy", "kind": "interior", "category": "public"},
    "city-park-pavilion": {"name": "City Park Pavilion", "kind": "interior", "category": "recreational"},
    # Apartment/residential buildings (Phase 1)
    "river-view-apartments": {"name": "River View Apartments", "kind": "interior", "category": "residential"},
    "hillside-villas": {"name": "Hillside Villas", "kind": "interior", "category": "residential"},
    "cottage-estate": {"name": "Cottage Estate", "kind": "interior", "category": "residential"},
    # Discoverable locations (Phase 1)
    "secret-garden": {"name": "Secret Garden", "kind": "exterior", "category": "recreational", "hidden": True},
    "hidden-coffeeshop": {"name": "Hidden Coffee Shop", "kind": "interior", "category": "commercial", "hidden": True},
    "attic-room": {"name": "Attic Room", "kind": "interior", "category": "residential", "hidden": True},
    "rooftop-garden": {"name": "Rooftop Garden", "kind": "exterior", "category": "recreational", "hidden": True},
    # Transportation (Phase 1)
    "bus-stop": {"name": "Bus Stop", "kind": "exterior", "category": "transportation"},
    "taxi-stand": {"name": "Taxi Stand", "kind": "exterior", "category": "transportation"},
    "bicycle-station": {"name": "Bicycle Station", "kind": "exterior", "category": "transportation"},
    # Seasonal/occasional (Phase 1)
    "winter-market": {"name": "Winter Market", "kind": "exterior", "category": "commercial", "seasonal": "winter"},
    "summer-festival-grounds": {"name": "Summer Festival Grounds", "kind": "exterior", "category": "recreational", "seasonal": "summer"},
    "halloween-court": {"name": "Halloween Court", "kind": "exterior", "category": "recreational", "seasonal": "halloween"},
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


def is_district(destination_id: str) -> bool:
    """Check if a destination id belongs to a town district."""
    district_ids = {
        "residential-district",
        "shopping-district",
        "jewellery-district",
        "entertainment-district",
        "cafe-street",
    }
    return destination_id in district_ids


def get_district_state(destination_id: str) -> Dict[str, Any] | None:
    """Get the operational state of a district (occupancy, events, noise)."""
    if is_district(destination_id):
        return DISTRICT_STATES.get(destination_id)
    return None


def set_district_state(destination_id: str, state: Dict[str, Any]) -> None:
    """Set the operational state of a district."""
    if is_district(destination_id):
        DISTRICT_STATES[destination_id] = state


def get_interior_state(destination_id: str, room: str) -> Dict[str, Any] | None:
    """Get the furnishing state of a room inside an enterable building."""
    if is_enterable(destination_id):
        return INTERIOR_ROOMS.get(room)
    return None


def set_interior_state(destination_id: str, room: str, state: Dict[str, Any]) -> None:
    """Set the furnishing state of a room inside an enterable building."""
    if is_enterable(destination_id):
        INTERIOR_ROOMS[room] = state


def list_interior_rooms() -> list[Dict[str, Any]]:
    """List all available interior room templates with current states."""
    return [
        {"room": room, "state": state}
        for room, state in INTERIOR_ROOMS.items()
    ]
    """Check if a destination id is a town landmark."""
    landmark_ids = {
        "town-square",
        "clock-tower",
        "fountain-plaza",
        "central-plaza",
        "public-garden",
    }
    return destination_id in landmark_ids


def is_enterable(destination_id: str) -> bool:
    """Check if a destination represents an enterable building."""
    enterable_ids = {
        "city-hall",
        "town-library",
        "community-club",
        "mayors-office",
        "post-office",
        "police-station",
        "fire-station",
        "bank",
        "pharmacy",
        "city-park-pavilion",
        "river-view-apartments",
        "hillside-villas",
        "cottage-estate",
    }
    return destination_id in enterable_ids


def is_hidden(destination_id: str) -> bool:
    """Check if a destination is a hidden/secret location."""
    hidden_ids = {
        "secret-garden",
        "hidden-coffeeshop",
        "attic-room",
        "rooftop-garden",
    }
    return destination_id in hidden_ids


def get_district(destination_id: str) -> str | None:
    """Get the district name for a destination, if it belongs to one."""
    district_names = {
        "residential-district": "Residential Neighbourhood",
        "shopping-district": "Shopping District",
        "jewellery-district": "Jewellery District",
        "entertainment-district": "Entertainment District",
        "cafe-street": "Café and Restaurant Street",
    }
    return district_names.get(destination_id)


def get_landmark_name(destination_id: str) -> str | None:
    """Get the display name for a landmark destination."""
    landmark_names = {
        "town-square": "Town Square",
        "clock-tower": "Clock Tower",
        "fountain-plaza": "Fountain Plaza",
        "central-plaza": "Central Plaza",
        "public-garden": "Public Garden",
    }
    return landmark_names.get(destination_id)
