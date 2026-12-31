"""Navigation state endpoints (player position, room, come_home) extracted from main.py."""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from .. import database
from ..auth import get_current_user
from ..metrics import record_audit_event
from ..permissions import user_is_admin, AuditEvent, log_audit_event
from ..rate_limiter import limiter
from ..world import navigation_graph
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

_dynamic_obstacles: Dict[str, Dict[str, Any]] = {}


def _obstacle_key(obstacle_id: str) -> str:
    return f"obstacle:{obstacle_id}"


def add_obstacle(
    obstacle_id: str,
    *,
    x: float,
    z: float,
    kind: str,
    radius: float = 5.0,
    description: str = "",
    durable: bool = False,
    source: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Add a shared durable obstacle and mirror it for legacy in-process callers."""
    db = database.get_db_session()
    try:
        payload = navigation_graph.upsert_obstacle(
            db, obstacle_id, x=x, z=z, kind=kind, radius=radius,
            description=description, durable=durable, source=source, details=details,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    _dynamic_obstacles[obstacle_id] = {
        "id": obstacle_id,
        "x": x,
        "z": z,
        "kind": kind,
        "radius": radius,
        "description": description,
        "created_at": time.time(),
        "last_seen": payload["last_seen"],
    }


def remove_obstacle(obstacle_id: str) -> bool:
    """Remove a shared obstacle across all gateways."""
    db = database.get_db_session()
    try:
        removed = navigation_graph.remove_obstacle(db, obstacle_id)
        if removed:
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    if obstacle_id in _dynamic_obstacles:
        del _dynamic_obstacles[obstacle_id]
        removed = True
    return removed


def query_obstacles_in_range(x: float, z: float, radius: float) -> List[Dict[str, Any]]:
    """Return shared obstacles within the given radius of world position."""
    db = database.get_db_session()
    try:
        obstacles = navigation_graph.active_obstacles(db, x=x, z=z, radius=radius)
    finally:
        db.close()
    by_id = {item["id"]: item for item in obstacles}
    for oid, obs in _dynamic_obstacles.items():
        if oid in by_id:
            continue
        dist = abs(obs["x"] - x) + abs(obs["z"] - z)
        if dist <= radius + obs.get("radius", 5.0):
            by_id[oid] = dict(obs)
    return [by_id[oid] for oid in sorted(by_id)]


def clear_stale_obstacles_internal(now: Optional[float] = None) -> int:
    """Expire stale obstacles in the shared store and legacy mirror."""
    timestamp = time.time() if now is None else float(now)
    db = database.get_db_session()
    try:
        removed = navigation_graph.clear_stale_obstacles(db, now=timestamp)
        to_remove = [
            oid for oid, obs in _dynamic_obstacles.items()
            if timestamp - float(obs.get("last_seen", obs.get("created_at", 0))) > OBSTACLE_TTL_SECONDS
        ]
        for oid in to_remove:
            if navigation_graph.remove_obstacle(db, oid):
                removed += 1
        if removed:
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    for oid in to_remove:
        del _dynamic_obstacles[oid]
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
@limiter.limit("10/minute")
async def add_navigation_obstacle(
    obstacle_id: str,
    x: float,
    z: float,
    kind: str,
    radius: float = 5.0,
    description: str = "",
    request: Request = ...,
    response: Response = ...,
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Add a shared obstacle and recalculate affected navigation routes."""
    if not user_is_admin(database.get_db_session(), auth_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required to add navigation obstacles")
    db = database.get_db_session()
    try:
        audit_event = AuditEvent(
            event_type="admin_action",
            user_id=auth_user,
            resource_type="navigation_obstacle",
            resource_id=obstacle_id,
            details={"action": "add", "x": x, "z": z, "kind": kind},
            outcome="success",
        )
        add_obstacle(obstacle_id, x=x, z=z, kind=kind, radius=radius, description=description)
        manifest = navigation_graph.sync_navigation_graph(db)
        db.commit()
        audit_event.outcome = "success"
        log_audit_event(audit_event, db=db)
    except Exception:
        db.rollback()
        audit_event.outcome = "error"
        log_audit_event(audit_event, db=db)
        raise
    finally:
        db.close()
    return {"success": True, "obstacle_id": obstacle_id, "revision": manifest["revision"], "message": "Obstacle added for navigation"}


@router.post("/api/navigation/obstacle/remove", tags=["navigation"], summary="Remove a dynamic navigation obstacle")
@limiter.limit("10/minute")
async def remove_navigation_obstacle(
    obstacle_id: str,
    request: Request = ...,
    response: Response = ...,
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Remove a shared obstacle and recalculate affected routes."""
    db = database.get_db_session()
    try:
        if not user_is_admin(db, auth_user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required to remove navigation obstacles")
        audit_event = AuditEvent(
            event_type="admin_action",
            user_id=auth_user,
            resource_type="navigation_obstacle",
            resource_id=obstacle_id,
            details={"action": "remove"},
            outcome="success",
        )
        if remove_obstacle(obstacle_id):
            manifest = navigation_graph.sync_navigation_graph(db)
            db.commit()
            audit_event.outcome = "success"
            log_audit_event(audit_event, db=db)
            return {"success": True, "obstacle_id": obstacle_id, "revision": manifest["revision"], "message": "Obstacle removed"}
        else:
            audit_event.outcome = "not_found"
            log_audit_event(audit_event, db=db)
            return {"success": False, "obstacle_id": obstacle_id, "message": "Obstacle not found"}
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        audit_event = AuditEvent(
            event_type="admin_action",
            user_id=auth_user,
            resource_type="navigation_obstacle",
            resource_id=obstacle_id,
            details={"action": "remove"},
            outcome="error",
        )
        log_audit_event(audit_event, db=db)
        raise
    finally:
        db.close()


@router.post("/api/navigation/obstacles/clear-stale", tags=["navigation"], summary="Clear stale navigation obstacles")
@limiter.limit("5/minute")
async def clear_stale_navigation_obstacles(
    request: Request = ...,
    response: Response = ...,
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Remove obstacles older than the TTL and refresh the graph."""
    db = database.get_db_session()
    try:
        if not user_is_admin(db, auth_user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required to clear stale navigation obstacles")
        audit_event = AuditEvent(
            event_type="admin_action",
            user_id=auth_user,
            resource_type="navigation_obstacle",
            details={"action": "clear_stale"},
            outcome="success",
        )
        count = clear_stale_obstacles_internal()
        manifest = navigation_graph.sync_navigation_graph(db)
        db.commit()
        audit_event.outcome = "success"
        log_audit_event(audit_event, db=db)
        return {"success": True, "removed_count": count, "revision": manifest["revision"], "message": f"Removed {count} stale obstacles"}
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        audit_event = AuditEvent(
            event_type="admin_action",
            user_id=auth_user,
            resource_type="navigation_obstacle",
            details={"action": "clear_stale"},
            outcome="error",
        )
        log_audit_event(audit_event, db=db)
        raise
    finally:
        db.close()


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


@router.get("/api/navigation/graph", tags=["navigation"], summary="Shared navigation graph revision and manifest")
async def get_navigation_graph(
    include_geometry: bool = False,
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        manifest = navigation_graph.gateway_snapshot(db) if include_geometry else navigation_graph.navigation_manifest(db)
        db.commit()
        return {"success": True, **manifest}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/navigation/graph/sync", tags=["navigation"], summary="Rebuild the shared navigation graph")
async def sync_navigation_graph_endpoint(
    day: int = 0,
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = navigation_graph.sync_navigation_graph(db, day=day, force=True)
        db.commit()
        return {"success": True, **result}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/api/navigation/route", tags=["navigation"], summary="Plan a route over the shared world navigation graph")
async def get_world_route(
    start: str,
    destination: str,
    mode: str = "walk",
    snap_distance: Optional[float] = None,
    avoid: str = "",
    auth_user: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if mode not in ("walk", "drive"):
        raise HTTPException(status_code=422, detail="mode must be 'walk' or 'drive'")
    avoid_nodes = tuple(item.strip() for item in avoid.split(",") if item.strip())
    snap = float(snap_distance) if snap_distance is not None else navigation_graph.CITY_SNAP_DISTANCE
    db = database.get_db_session()
    try:
        route = navigation_graph.plan_world_route(
            db, start, destination, mode=mode, avoid=avoid_nodes, snap_distance=snap,
        )
        db.commit()
        return {"success": True, **route}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
