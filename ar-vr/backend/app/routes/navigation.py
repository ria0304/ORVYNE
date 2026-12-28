"""Navigation state endpoints (player position, room, come_home) extracted from main.py."""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import database
from ..auth import get_current_user
from ..home import generation as home_generation
from .social import _require_visit_context

router = APIRouter()

logger = logging.getLogger(__name__)

# ─── Dynamic obstacle tracking for navigation ──────────────────────────────
# Obstacles that can change during simulation (construction, moving vehicles,
# temporary blocks) are tracked here so paths can be recalculated.

OBSTACLE_TTL_SECONDS = 300  # 5 minutes before obstacle auto-removal

# Obstacle kinds
OBSTACLE_ROAD_WORK = "road_work"
OBSTACLE_BUILDING = "building"
OBSTACLE_VEHICLE = "vehicle"
OBSTACLE_TEMPORARY = "temporary"

# In-memory obstacle registry (per-gateway; durable state in DB recommended for production)
_dynamic_obstacles: Dict[str, Dict[str, Any]] = {}


def _obstacle_key(obstacle_id: str) -> str:
    return f"obstacle:{obstacle_id}"


def add_obstacle(obstacle_id: str, *, x: float, z: float, kind: str, radius: float = 5.0, description: str = "") -> None:
    """Add a dynamic obstacle to the navigation registry."""
    _dynamic_obstacles[obstacle_id] = {
        "id": obstacle_id,
        "x": x,
        "z": z,
        "kind": kind,
        "radius": radius,
        "description": description,
        "created_at": time.time(),
        "last_seen": time.time(),
    }


def remove_obstacle(obstacle_id: str) -> bool:
    """Remove a dynamic obstacle from the navigation registry."""
    if obstacle_id in _dynamic_obstacles:
        del _dynamic_obstacles[obstacle_id]
        return True
    return False


def query_obstacles_in_range(x: float, z: float, radius: float) -> List[Dict[str, Any]]:
    """Return obstacles within the given radius of world position."""
    obstacles: List[Dict[str, Any]] = []
    for obs in _dynamic_obstacles.values():
        dist = abs(obs["x"] - x) + abs(obs["z"] - z)  # Manhattan distance for grid
        if dist <= radius + obs.get("radius", 5.0):
            obstacles.append(obs)
    return obstacles


def clear_stale_obstacles_internal(now: Optional[float] = None) -> int:
    """Remove obstacles older than OBSTACLE_TTL_SECONDS. Returns count removed."""
    if now is None:
        now = time.time()
    removed = 0
    to_remove = [
        oid for oid, obs in _dynamic_obstacles.items()
        if now - obs.get("last_seen", obs.get("created_at", 0)) > OBSTACLE_TTL_SECONDS
    ]
    for oid in to_remove:
        del _dynamic_obstacles[oid]
        removed += 1
    return removed


# Backwards-compatible helper names (safe now that route handlers are uniquely named).
get_obstacles_in_range = query_obstacles_in_range
clear_stale_obstacles = clear_stale_obstacles_internal


# ── Navigation state (persisted per user in player_state) ───────────────────

class Vec3(BaseModel):
    x: float
    y: float
    z: float


class Quat(BaseModel):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    w: float = 1.0


class NavigationBody(BaseModel):
    position: Vec3 | None = None
    rotation: Quat | None = None
    room_id: str | None = Field(default=None, max_length=255)


def _finite(*vals: float) -> bool:
    return all(isinstance(v, (int, float)) and v == v and abs(v) != float("inf") for v in vals)


def _player_to_dict(ps) -> Dict[str, Any]:
    if ps is None:
        return {"position": {"x": 0.0, "y": 1.6, "z": 0.0}, "rotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                "room_id": None, "saved": False}
    return {"position": {"x": ps.pos_x, "y": ps.pos_y, "z": ps.pos_z},
            "rotation": {"x": ps.rot_x, "y": ps.rot_y, "z": ps.rot_z, "w": ps.rot_w},
            "room_id": ps.current_room, "saved": True}


def _save_player(user_id: str, body: NavigationBody) -> Dict[str, Any]:
    if body.position and not _finite(body.position.x, body.position.y, body.position.z):
        raise HTTPException(status_code=422, detail="position must be finite numbers")
    if body.rotation and not _finite(body.rotation.x, body.rotation.y, body.rotation.z, body.rotation.w):
        raise HTTPException(status_code=422, detail="rotation must be finite numbers")
    db = database.get_db_session()
    try:
        ps = db.query(database.PlayerState).filter_by(user_id=user_id).first()
        if ps is None:
            ps = database.PlayerState(user_id=user_id)
            db.add(ps)
        if body.position:
            ps.pos_x, ps.pos_y, ps.pos_z = body.position.x, body.position.y, body.position.z
        if body.rotation:
            ps.rot_x, ps.rot_y, ps.rot_z, ps.rot_w = body.rotation.x, body.rotation.y, body.rotation.z, body.rotation.w
        if body.room_id is not None:
            ps.current_room = body.room_id
        db.commit()
        db.refresh(ps)
        return _player_to_dict(ps)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _load_player(user_id: str) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _player_to_dict(db.query(database.PlayerState).filter_by(user_id=user_id).first())
    finally:
        db.close()


# ── Navigation endpoints ────────────────────────────────────────────────────

@router.get("/api/navigation/state", tags=["navigation"], summary="Saved position, rotation and room")
async def get_navigation_state(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, "user_id": auth_user_id, **_load_player(auth_user_id)}


@router.put("/api/navigation/state", tags=["navigation"], summary="Save position, rotation and/or room")
async def put_navigation_state(body: NavigationBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if (request.headers.get("X-Visit-Host-Id") or "").strip():
        # Ignore position saves while client is in visitor mode; don't corrupt host/visitor state.
        return {"success": True, "user_id": auth_user_id, "ignored": True}
    return {"success": True, "user_id": auth_user_id, **_save_player(auth_user_id, body)}


# Legacy path-style routes. The {user_id} segment is ignored: the signed-in
# user (from the token) is always the owner.

@router.post("/api/navigation/set-position/{user_id}", tags=["navigation"], summary="Set position (legacy path)")
async def set_navigation_position(user_id: str, position: Vec3, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        return {"success": True, "user_id": auth_user_id, "ignored": True}
    return {"success": True, "user_id": auth_user_id, **_save_player(auth_user_id, NavigationBody(position=position))}


@router.post("/api/navigation/set-room/{user_id}/{room_id}", tags=["navigation"], summary="Set current room (legacy path)")
async def set_current_room(user_id: str, room_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        return {"success": True, "user_id": auth_user_id, "ignored": True}
    return {"success": True, "user_id": auth_user_id, **_save_player(auth_user_id, NavigationBody(room_id=room_id))}


@router.get("/api/navigation/get-position/{user_id}", tags=["navigation"], summary="Get position (legacy path)")
async def get_navigation_position(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, "user_id": auth_user_id, **_load_player(auth_user_id)}


# ─── Dynamic obstacle management ───────────────────────────────────────────

@router.post("/api/navigation/obstacle/add", tags=["navigation"], summary="Add a dynamic navigation obstacle")
async def add_navigation_obstacle(
    obstacle_id: str,
    x: float,
    z: float,
    kind: str,
    radius: float = 5.0,
    description: str = "",
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Add a dynamic obstacle for navigation path recalculation."""
    add_obstacle(obstacle_id, x=x, z=z, kind=kind, radius=radius, description=description)
    return {"success": True, "obstacle_id": obstacle_id, "message": "Obstacle added for navigation"}


@router.post("/api/navigation/obstacle/remove", tags=["navigation"], summary="Remove a dynamic navigation obstacle")
async def remove_navigation_obstacle(
    obstacle_id: str,
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Remove a dynamic obstacle."""
    if remove_obstacle(obstacle_id):
        return {"success": True, "obstacle_id": obstacle_id, "message": "Obstacle removed"}
    return {"success": False, "obstacle_id": obstacle_id, "message": "Obstacle not found"}


@router.post("/api/navigation/obstacles/clear-stale", tags=["navigation"], summary="Clear stale navigation obstacles")
async def clear_stale_navigation_obstacles(auth_user: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Remove obstacles older than the TTL."""
    count = clear_stale_obstacles_internal()
    return {"success": True, "removed_count": count, "message": f"Removed {count} stale obstacles"}


@router.get("/api/navigation/obstacles/in-range", tags=["navigation"], summary="Get obstacles near a position")
async def get_nearby_navigation_obstacles(
    x: float,
    z: float,
    radius: float = 50.0,
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Get dynamic obstacles within radius of world position."""
    obstacles = query_obstacles_in_range(x, z, radius)
    return {"success": True, "obstacles": obstacles}
