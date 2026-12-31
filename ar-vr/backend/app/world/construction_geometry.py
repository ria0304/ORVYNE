"""Spatial geometry for city construction.

Completed city projects are abstract rows unless they carry a real position and
footprint. This module assigns deterministic, non-overlapping lots around a
district's destination entrance and produces the geometry descriptor consumed by:

  * the navigation graph (``building_metadata.x/z`` -> a door node/connector),
  * the frontend city-building layer (footprint / floors / rotation / asset),
  * collision generation (the same footprint becomes a capsule collider).

Everything is deterministic from the district, building type and sequence so
every gateway computes the same geometry for the same committed building row.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List, Optional, Tuple

from .. import database

# Lot ring radii (metres) around the district anchor and candidate slots.
LOT_RING_RADII = (11.0, 17.0, 24.0, 32.0)
LOT_SLOTS_PER_RING = 8
LOT_GAP = 2.5

# Footprint by building category: (width, depth, floors, height per floor).
FOOTPRINT_BY_TYPE: Dict[str, Tuple[float, float, int, float]] = {
    "residential": (10.0, 9.0, 3, 3.0),
    "commercial": (14.0, 10.0, 2, 3.4),
    "retail": (12.0, 9.0, 1, 4.2),
    "office": (13.0, 11.0, 6, 3.2),
    "industrial": (18.0, 14.0, 1, 5.0),
    "civic": (16.0, 12.0, 2, 4.0),
    "cultural": (15.0, 12.0, 2, 4.2),
    "leisure": (12.0, 10.0, 1, 4.5),
    "hospitality": (11.0, 10.0, 4, 3.2),
}
DEFAULT_FOOTPRINT = (12.0, 10.0, 2, 3.4)


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def footprint_for(building_type: str, level: int = 1) -> Dict[str, Any]:
    width, depth, floors, floor_height = FOOTPRINT_BY_TYPE.get(
        str(building_type or "civic"), DEFAULT_FOOTPRINT,
    )
    # Higher levels grow the footprint/floor count modestly but deterministically.
    level = max(1, int(level or 1))
    extra_floors = max(0, level - 1)
    return {
        "width": round(width + 1.5 * (level - 1), 2),
        "depth": round(depth + 1.0 * (level - 1), 2),
        "floors": int(floors + extra_floors),
        "height": round((floors + extra_floors) * floor_height, 2),
    }


def district_anchor(db: Any, district: Any) -> Tuple[float, float]:
    """Return the district's world anchor (its destination door when known)."""
    metadata = getattr(district, "district_metadata", None) or {}
    if isinstance(metadata, dict):
        point = metadata.get("x"), metadata.get("z")
        if point[0] is not None and point[1] is not None:
            try:
                return float(point[0]), float(point[1])
            except (TypeError, ValueError):
                pass
        nested = metadata.get("position") or metadata.get("entrance")
        if isinstance(nested, dict) and nested.get("x") is not None:
            try:
                return float(nested["x"]), float(nested["z"])
            except (TypeError, ValueError):
                pass

    destination_id = str(getattr(district, "destination_id", "") or "")
    try:
        from .navigation_graph import SITE_ENTRANCES

        entrance = SITE_ENTRANCES.get(destination_id)
        if entrance is not None:
            return float(entrance[0]), float(entrance[1])
    except Exception:  # noqa: BLE001 - nav constants optional in focused tests
        pass

    # Stable fallback spread across the city grid for districts without a site.
    seed = _seed("district-anchor", getattr(district, "district_id", destination_id))
    angle = (seed % 360) * math.pi / 180.0
    radius = 30.0 + (seed >> 8) % 40
    return round(math.cos(angle) * radius, 2), round(math.sin(angle) * radius, 2)


def _existing_lots(db: Any, district_id: str) -> List[Tuple[float, float, float]]:
    """Existing (x, z, collision_radius) lots in the district."""
    lots: List[Tuple[float, float, float]] = []
    if db is None:
        return lots
    try:
        rows = db.query(database.CityBuilding).filter_by(district_id=district_id).all()
    except Exception:  # noqa: BLE001 - table optional in unit tests
        return lots
    for row in rows:
        metadata = getattr(row, "building_metadata", None) or {}
        if not isinstance(metadata, dict) or metadata.get("x") is None:
            continue
        try:
            x, z = float(metadata["x"]), float(metadata["z"])
        except (TypeError, ValueError):
            continue
        footprint = metadata.get("footprint") or {}
        radius = float(footprint.get("collision_radius") or 6.0)
        lots.append((x, z, radius))
    return lots


def _candidate_slots(anchor_x: float, anchor_z: float, seed_key: int) -> List[Tuple[float, float, float]]:
    slots: List[Tuple[float, float, float]] = []
    for ring_index, radius in enumerate(LOT_RING_RADII):
        offset = (seed_key + ring_index * 3) % LOT_SLOTS_PER_RING
        for slot in range(LOT_SLOTS_PER_RING):
            angle = 2.0 * math.pi * ((slot + offset) % LOT_SLOTS_PER_RING) / LOT_SLOTS_PER_RING
            slots.append((
                round(anchor_x + math.cos(angle) * radius, 2),
                round(anchor_z + math.sin(angle) * radius, 2),
                radius,
            ))
    return slots


def allocate_lot(
    db: Any,
    district: Any,
    *,
    building_type: str,
    level: int,
    seed_key: str,
) -> Dict[str, Any]:
    """Choose a non-overlapping lot and return the full geometry descriptor."""
    anchor_x, anchor_z = district_anchor(db, district)
    footprint = footprint_for(building_type, level)
    collision_radius = round(
        0.5 * math.hypot(footprint["width"], footprint["depth"]) + LOT_GAP * 0.5, 2,
    )
    existing = _existing_lots(db, str(getattr(district, "district_id", "")))
    seed_int = _seed("lot", seed_key, building_type, level)

    chosen: Optional[Tuple[float, float]] = None
    for x, z, _ring in _candidate_slots(anchor_x, anchor_z, seed_int):
        if all(math.hypot(x - ex, z - ez) > collision_radius + er + LOT_GAP for ex, ez, er in existing):
            chosen = (x, z)
            break
    if chosen is None:
        # Dense district: extend outward on a deterministic larger ring.
        angle = (seed_int % 360) * math.pi / 180.0
        radius = LOT_RING_RADII[-1] + 12.0 + (seed_int >> 12) % 24
        chosen = (
            round(anchor_x + math.cos(angle) * radius, 2),
            round(anchor_z + math.sin(angle) * radius, 2),
        )

    rotation = round(float((seed_int >> 4) % 4) * (math.pi / 2.0), 4)
    return {
        "x": chosen[0],
        "z": chosen[1],
        "rotation": rotation,
        "footprint": {**footprint, "collision_radius": collision_radius},
        "asset_key": f"{str(building_type or 'civic')}-{footprint['floors']}f",
        "geometry_revision": 1,
        "anchor": {"x": anchor_x, "z": anchor_z},
    }


def assign_building_geometry(
    db: Any,
    building: Any,
    district: Any,
    *,
    day: int,
) -> Dict[str, Any]:
    """Attach a deterministic lot/footprint to a building row's metadata."""
    geometry = allocate_lot(
        db,
        district,
        building_type=str(getattr(building, "building_type", "civic") or "civic"),
        level=int(getattr(building, "level", 1) or 1),
        seed_key=str(getattr(building, "building_id", "") or id(building)),
    )
    metadata = dict(getattr(building, "building_metadata", None) or {})
    metadata.update({
        "x": geometry["x"],
        "z": geometry["z"],
        "rotation": geometry["rotation"],
        "footprint": geometry["footprint"],
        "asset_key": geometry["asset_key"],
        "geometry_revision": geometry["geometry_revision"],
        "geometry_day": int(day),
    })
    building.building_metadata = metadata
    return geometry


__all__ = [
    "assign_building_geometry",
    "allocate_lot",
    "district_anchor",
    "footprint_for",
]
