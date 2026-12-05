"""Deterministic starter-home fallback and residential lot assignment.

A real BATISSE floor-plan result always wins. This module exists so a newly
registered user receives a usable, spatial home immediately instead of an empty
placeholder. The geometry is clearly labelled as a fallback, not a floor-plan
reconstruction. Lot assignment is deterministic from the account id and is also
persisted in ``house_assignments``.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List

STREET_NAME = "Orvyne Lane"
LOT_COUNT = 12


def _digest(user_id: str) -> bytes:
    return hashlib.sha256(f"orvyne-home:{user_id}".encode("utf-8")).digest()


def assign_lot(user_id: str) -> Dict[str, Any]:
    digest = _digest(user_id)
    lot_index = int.from_bytes(digest[:4], "big") % LOT_COUNT
    house_seed = int.from_bytes(digest[4:8], "big")
    return {
        "street": STREET_NAME,
        "lot_index": lot_index,
        "address": f"{lot_index + 1} {STREET_NAME}",
        "house_seed": house_seed,
        "lot_count": LOT_COUNT,
        "neighbours": [
            {"lot_index": i, "address": f"{i + 1} {STREET_NAME}"}
            for i in range(LOT_COUNT) if i != lot_index
        ],
    }


def _wall(wall_id: str, start: List[float], end: List[float], exterior: bool, room_ids: List[str]) -> Dict[str, Any]:
    length = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
    return {
        "id": wall_id,
        "start": start,
        "end": end,
        "thickness": 0.15,
        "height": 2.7,
        "exterior": exterior,
        "color": None,
        "room_ids": room_ids,
        "source": "starter-fallback",
        "confidence": 1.0,
        "length": round(length, 4),
    }


def _room(room_id: str, name: str, room_type: str, polygon: List[List[float]]) -> Dict[str, Any]:
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    width = max(xs) - min(xs)
    depth = max(ys) - min(ys)
    return {
        "id": room_id,
        "name": name,
        "room_type": room_type,
        "polygon": polygon,
        "source": "starter-fallback",
        "confidence": 1.0,
        "label_text": name,
        "color": None,
        "area": round(width * depth, 2),
        "width": round(width, 2),
        "depth": round(depth, 2),
    }


def starter_geometry(user_id: str) -> Dict[str, Any]:
    """A validated-metres, walkable three-room home for a new account."""
    rooms = [
        _room("living-room", "Living Room", "living", [[0, 0], [8, 0], [8, 5], [0, 5]]),
        _room("bedroom", "Bedroom", "bedroom", [[0, -5], [4, -5], [4, 0], [0, 0]]),
        _room("kitchen", "Kitchen", "kitchen", [[4, -5], [8, -5], [8, 0], [4, 0]]),
    ]
    walls = [
        _wall("front", [0, 5], [8, 5], True, ["living-room"]),
        _wall("back", [0, -5], [8, -5], True, ["bedroom", "kitchen"]),
        _wall("left", [0, -5], [0, 5], True, ["bedroom", "living-room"]),
        _wall("right", [8, -5], [8, 5], True, ["kitchen", "living-room"]),
        _wall("hall", [0, 0], [8, 0], False, ["living-room", "bedroom", "kitchen"]),
        _wall("divider", [4, -5], [4, 0], False, ["bedroom", "kitchen"]),
    ]
    openings = [
        {
            "id": "door-bedroom", "type": "door", "position": [2, 0], "width": 0.9,
            "height": 2.1, "sill_height": 0, "source": "starter-fallback", "confidence": 1.0,
            "needs_review": False, "wall_id": "hall", "offset": 2.0,
        },
        {
            "id": "door-kitchen", "type": "door", "position": [6, 0], "width": 0.9,
            "height": 2.1, "sill_height": 0, "source": "starter-fallback", "confidence": 1.0,
            "needs_review": False, "wall_id": "hall", "offset": 6.0,
        },
        {
            "id": "window-living", "type": "window", "position": [1.5, 5], "width": 1.6,
            "height": 1.2, "sill_height": 0.9, "source": "starter-fallback", "confidence": 1.0,
            "needs_review": False, "wall_id": "front", "offset": 1.5,
        },
        {
            "id": "window-back", "type": "window", "position": [6, -5], "width": 1.4,
            "height": 1.2, "sill_height": 0.9, "source": "starter-fallback", "confidence": 1.0,
            "needs_review": False, "wall_id": "back", "offset": 6.0,
        },
    ]
    return {
        "version": 1,
        "units": "m",
        "source": "starter-fallback",
        "scale": {
            "meters_per_pixel": None, "source": "starter-fallback",
            "confidence": 1.0, "note": "Deterministic starter home; not derived from a floor plan.",
        },
        "image_size": None,
        "floors": [{
            "id": "floor-0",
            "name": "Ground floor",
            "level": 0,
            "elevation": 0.0,
            "wall_height": 2.7,
            "wall_thickness": 0.15,
            "slab_thickness": 0.15,
            "rooms": rooms,
            "walls": walls,
            "openings": openings,
            "footprint": [[0, -5], [8, -5], [8, 5], [0, 5]],
        }],
        "caveat": "Starter home fallback. Upload a floor plan through BATISSE to replace it with a generated home.",
    }
