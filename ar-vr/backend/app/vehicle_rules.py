"""Vehicle rules shared by server validation and (mirrored) frontend logic.

Parking zones are rectangles in world XZ space covering the Lane curb bays
and the venue forecourts. They deliberately mirror the frontend constants in
``src/lib/parkingZones.ts`` — keep the two in sync. A position is a *valid*
park when it lies inside any zone; auto-park snaps an invalid stop to the
nearest zone centre instead of silently accepting a car in a doorway.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

MAX_SPEED_MPS = 22.0          # frontend integrator caps well below this
TELEPORT_TOLERANCE_MPS = 30.0  # heartbeat jump rejection threshold
STALE_HEARTBEAT_SECONDS = 90.0

# (name, minX, maxX, minZ, maxZ) in world XZ metres.
PARKING_ZONES: List[Dict[str, Any]] = [
    {"name": "lane-curb-west", "min_x": -60.0, "max_x": -40.0, "min_z": -40.0, "max_z": 40.0},
    {"name": "lane-curb-east", "min_x": 40.0, "max_x": 60.0, "min_z": -40.0, "max_z": 40.0},
    {"name": "plaza-bay", "min_x": -12.0, "max_x": 12.0, "min_z": 18.0, "max_z": 30.0},
    {"name": "cafe-forecourt", "min_x": -30.0, "max_x": -14.0, "min_z": 14.0, "max_z": 26.0},
    {"name": "market-bay", "min_x": 14.0, "max_x": 30.0, "min_z": 14.0, "max_z": 26.0},
    {"name": "home-dock", "min_x": -8.0, "max_x": 8.0, "min_z": -30.0, "max_z": -18.0},
    {"name": "cruiser-home", "min_x": 0.0, "max_x": 8.0, "min_z": -10.0, "max_z": -4.0},
    # Fallback road network: outdoor Lane streets are parkable; named bays above win by order.
    {"name": "lane-streets", "min_x": -58.0, "max_x": 58.0, "min_z": -58.0, "max_z": 58.0},
    # Avenue stretch of the seamless street network (CITY_BOUNDS extends to
    # z=-96): parking on the avenues between the Lane and the city must not
    # snap back into the Lane square.
    {"name": "avenues", "min_x": -62.0, "max_x": 62.0, "min_z": -96.0, "max_z": 21.5},
]


def _xy(position: Any) -> Optional[Tuple[float, float]]:
    if not isinstance(position, (list, tuple)) or len(position) != 3:
        return None
    try:
        x, z = float(position[0]), float(position[2])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(x) and math.isfinite(z)):
        return None
    return x, z


def parking_zone_at(position: Any) -> Optional[str]:
    pt = _xy(position)
    if pt is None:
        return None
    x, z = pt
    for zone in PARKING_ZONES:
        if zone["min_x"] <= x <= zone["max_x"] and zone["min_z"] <= z <= zone["max_z"]:
            return str(zone["name"])
    return None


def is_valid_parking(position: Any) -> bool:
    return parking_zone_at(position) is not None


def nearest_parking(position: Any) -> Optional[List[float]]:
    """Clamp a position into the nearest parking zone (auto-park target)."""
    pt = _xy(position)
    if pt is None:
        return None
    x, z = pt
    if is_valid_parking(position):
        return [x, float(position[1]) if len(position) > 1 else 0.0, z]
    best: Optional[Tuple[float, List[float]]] = None
    for zone in PARKING_ZONES:
        cx = max(zone["min_x"], min(zone["max_x"], x))
        cz = max(zone["min_z"], min(zone["max_z"], z))
        dist = math.hypot(cx - x, cz - z)
        if best is None or dist < best[0]:
            best = (dist, [cx, 0.0, cz])
    return best[1] if best else None


def implies_teleport(previous: Any, current: Any, elapsed_seconds: float) -> bool:
    """True when a heartbeat jump is physically impossible at road speeds."""
    a, b = _xy(previous), _xy(current)
    if a is None or b is None:
        return False
    dt = max(2.0, float(elapsed_seconds or 0.0))  # floor: heartbeat cadence ~5s, clock skew safe
    dist = math.hypot(b[0] - a[0], b[1] - a[1])
    return dist / dt > TELEPORT_TOLERANCE_MPS


def seat_assignment(occupants: Sequence[str], driver_user_id: Optional[str]) -> Dict[str, int]:
    """Deterministic seats: driver 0, passengers 1..3 in occupant order."""
    seats: Dict[str, int] = {}
    if driver_user_id and driver_user_id in occupants:
        seats[driver_user_id] = 0
    nxt = 1
    for user in occupants:
        if user not in seats:
            seats[user] = nxt
            nxt += 1
    return seats


def pedestrian_clear(position: Any, pedestrians: Sequence[Any], radius: float = 2.0) -> bool:
    """True when no pedestrian (xz dict/list) is inside ``radius`` of the vehicle."""
    pt = _xy(position)
    if pt is None:
        return True
    for ped in pedestrians or []:
        if isinstance(ped, dict):
            px, pz = ped.get("x"), ped.get("z")
        elif isinstance(ped, (list, tuple)) and len(ped) >= 2:
            px, pz = ped[-2], ped[-1]
        else:
            continue
        try:
            if math.hypot(float(px) - pt[0], float(pz) - pt[1]) < radius:
                return False
        except (TypeError, ValueError):
            continue
    return True
