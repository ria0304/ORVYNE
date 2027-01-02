"""Fashion destination registry."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from ..common import FashionSystemError, clean_text

FASHION_LOCATIONS: Tuple[Dict[str, Any], ...] = (
    {"location_id": "luxury-shopping-avenue", "name": "Luxury Shopping Avenue", "kind": "shopping_district", "destination_id": "luxury-shopping-avenue", "activities": ["browse-boutiques", "inspect-a-window-display", "attend-a-design-talk"]},
    {"location_id": "orvyne-galleria", "name": "Orvyne Galleria", "kind": "department_store", "destination_id": "orvyne-galleria", "activities": ["shop-departments", "personal-shopping", "pop-up-events"]},
    {"location_id": "jewellery-district", "name": "Jewellery District", "kind": "boutique", "destination_id": "jewellery-district", "activities": ["visit-the-velaris-atelier", "inspect-a-gem-display", "custom-order"]},
    {"location_id": "fashion-studio", "name": "The Atelier", "kind": "studio", "destination_id": "", "activities": ["design", "produce", "fit"]},
    {"location_id": "design-academy", "name": "Design Academy", "kind": "school", "destination_id": "", "activities": ["study", "portfolio-review", "graduate-show"]},
    {"location_id": "runway-hall", "name": "Runway Hall", "kind": "runway", "destination_id": "", "activities": ["host-show", "cast-models", "attend-runway"]},
    {"location_id": "exhibition-hall", "name": "Exhibition Hall", "kind": "exhibition", "destination_id": "", "activities": ["visit-exhibition", "submit-piece"]},
    {"location_id": "photo-studio", "name": "Photo Studio", "kind": "photography", "destination_id": "", "activities": ["photoshoot", "edit-editorial"]},
    {"location_id": "modelling-agency", "name": "Modelling Agency", "kind": "agency", "destination_id": "", "activities": ["audition", "sign-contract", "casting"]},
    {"location_id": "fashion-hq", "name": "Fashion Headquarters", "kind": "headquarters", "destination_id": "", "activities": ["run-brand", "hire-team"]},
    {"location_id": "tailor-shop", "name": "Tailor Shop", "kind": "tailoring", "destination_id": "", "activities": ["alterations", "repairs", "bespoke-order"]},
    {"location_id": "garment-works", "name": "Garment Works", "kind": "manufacturing", "destination_id": "", "activities": ["manufacture", "quality-control"]},
    {"location_id": "vintage-store", "name": "Vintage Store", "kind": "vintage", "destination_id": "", "activities": ["thrift", "consign", "restore"]},
    {"location_id": "fashion-museum", "name": "Fashion Museum", "kind": "museum", "destination_id": "", "activities": ["view-archive", "loan-piece"]},
    {"location_id": "event-space", "name": "Event Space", "kind": "events", "destination_id": "", "activities": ["host-event", "attend-event"]},
    {"location_id": "vip-fashion-club", "name": "VIP Fashion Club", "kind": "club", "destination_id": "", "activities": ["network", "after-party"]},
    {"location_id": "fashion-cafe", "name": "Fashion Café", "kind": "meeting_space", "destination_id": "", "activities": ["meet", "discuss", "collaborate"]},
)


def list_fashion_locations(kind: Optional[str] = None) -> List[Dict[str, Any]]:
    if kind:
        key = clean_text(kind, 40)
        return [dict(entry) for entry in FASHION_LOCATIONS if entry["kind"] == key]
    return [dict(entry) for entry in FASHION_LOCATIONS]


def get_fashion_location(location_id: str) -> Dict[str, Any]:
    key = clean_text(location_id, 80)
    for entry in FASHION_LOCATIONS:
        if entry["location_id"] == key:
            return dict(entry)
    raise FashionSystemError(404, "Fashion location not found")
