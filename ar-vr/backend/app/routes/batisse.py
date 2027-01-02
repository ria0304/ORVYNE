"""BATISSE floor-plan, geometry, room editing and home-navigation endpoints extracted from main.py."""
from __future__ import annotations

import logging
import math
import uuid
from typing import Any, Dict

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from .. import database
from ..auth import get_current_user
from ..gateway_helpers import downstream_error
from ..home import generation as home_generation
from ..home import glb_export as home_glb_export
from ..permissions import AuditEvent, log_audit_event
from ..services.batisse_service import get_batisse_service
from ..services.batisse_ownership import (
    link_project as _ownership_link_project,
    linked_project_ids as _ownership_linked_project_ids,
    owns_project as _ownership_owns_project,
    resolve_project_id as _ownership_resolve_project_id,
    select_project as _ownership_select_project,
)
from ..upload_security import validate_upload_file
from .navigation import _player_to_dict
from .social import (
    _active_home_visit_session,
    _home_visit_allowed,
    _is_blocked,
    _require_visit_context,
    _resolve_home_owner,
)

router = APIRouter()

logger = logging.getLogger(__name__)

# ── BATISSE — Floor plan to virtual home ──────────────────────────────────────

def _linked_project_id(user_id: str, project_id: int | None = None) -> int | None:
    db = database.get_db_session()
    try:
        return _ownership_resolve_project_id(db, user_id, project_id)
    finally:
        db.close()


def _linked_project_ids(user_id: str) -> list[int]:
    db = database.get_db_session()
    try:
        return _ownership_linked_project_ids(db, user_id)
    finally:
        db.close()


def _owns_project(user_id: str, project_id: int) -> bool:
    db = database.get_db_session()
    try:
        return _ownership_owns_project(db, user_id, project_id)
    finally:
        db.close()


def _require_project(user_id: str) -> int:
    pid = _linked_project_id(user_id)
    if pid is None:
        raise HTTPException(status_code=404, detail="No BATISSE home yet: upload a floor plan first")
    return pid


def _link_project(user_id: str, project_id: int, *, activate: bool = True) -> None:
    db = database.get_db_session()
    try:
        _ownership_link_project(db, user_id, project_id, activate=activate)
    finally:
        db.close()


MAX_PLAN_BYTES = 25 * 1024 * 1024


@router.post("/api/batisse/upload", tags=["batisse"], summary="Upload a floor plan and generate the user's home")
async def batisse_upload(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(""),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Create (or reuse) the user's BATISSE project, upload the plan image/PDF and run detection."""
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot upload floor plans while visiting a host home")
    # Validate the uploaded floor plan file
    try:
        validated = validate_upload_file(
            file,
            max_bytes=MAX_PLAN_BYTES,
            allowed_mime={
                "image/jpeg",
                "image/png",
                "image/gif",
                "image/webp",
                "image/svg+xml",
                "application/pdf",
            },
            allowed_extensions={".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf"},
            field_name="floor_plan",
        )
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.warning("Floor plan upload validation error: %s", e, exc_info=True)
        raise HTTPException(status_code=400, detail=f"Floor plan validation error: {e}") from e

    # Audit the upload event
    log_audit_event(
        AuditEvent(
            event_type="file_upload",
            user_id=auth_user_id,
            resource_type="batisse_floor_plan",
            resource_id=validated["filename"],
            details={"filename": validated["filename"], "size": validated["size"]},
            outcome="success",
        )
    )

    content = await file.read(validated["size"] + 1)
    if not content:
        raise HTTPException(status_code=422, detail="The uploaded file is empty")
    if len(content) > MAX_PLAN_BYTES:
        raise HTTPException(status_code=413, detail="Floor plan exceeds the 25 MB limit")
    svc = get_batisse_service()
    try:
        project_id = _linked_project_id(auth_user_id)
        if project_id is None:
            project = await svc.create_project(name.strip() or "My ORVYNE home")
            project_id = project["id"]
            _link_project(auth_user_id, project_id)
        upload = await svc.upload_plan(project_id, validated["filename"], content, file.content_type or "")
        processed = await svc.process_plan(project_id, upload["id"], replace_existing=True)
    except Exception as e:
        logger.error("BATISSE upload failed: %s", e, exc_info=True)
        # Audit the failure
        log_audit_event(
            AuditEvent(
                event_type="file_upload",
                user_id=auth_user_id,
                resource_type="batisse_floor_plan",
                resource_id=validated["filename"],
                details={"filename": validated["filename"], "error": str(e)},
                outcome="failed",
            )
        )
        raise downstream_error("BATISSE", e) from e
    geometry = processed.get("geometry", {})   # BATISSE returns the FloorPlanGeometry itself
    return {
        "success": True,
        "project_id": project_id,
        "upload_id": upload["id"],
        "units": geometry.get("units"),
        # 3D needs real-world metres; pixel geometry still needs a scale (see /api/batisse/scale-from-longest-wall)
        "ready_for_3d": geometry.get("units") == "m",
        "room_count": sum(len(f.get("rooms", [])) for f in geometry.get("floors", [])),
        # The game client builds its draft rooms from this geometry
        # (floors[].rooms polygons); without it the upload could never
        # produce a usable home in the client.
        "geometry": geometry,
    }


@router.get("/api/batisse/geometry", tags=["batisse"], summary="Validated geometry of the signed-in user's home (or visited host)")
async def batisse_get_geometry_default(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    owner_id, visit = _resolve_home_owner(request, auth_user_id)
    project_id = _linked_project_id(owner_id)
    if project_id is None:
        if visit:
            raise HTTPException(status_code=404, detail="Host has no BATISSE home yet")
        raise HTTPException(status_code=404, detail="No BATISSE home yet: upload a floor plan first")
    try:
        geom = await get_batisse_service().get_geometry(project_id)
        if visit and isinstance(geom, dict):
            geom = dict(geom)
            geom["visiting_host_id"] = visit.host_user_id
        return geom
    except Exception as e:
        raise downstream_error("BATISSE", e) from e


@router.get("/api/home/batisse-geometry/{host_user_id}", tags=["home"], summary="View a host's BATISSE geometry if allowed")
async def home_batisse_geometry_for_host(request: Request, host_user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if host_user_id == auth_user_id:
        return await batisse_get_geometry_default(request, auth_user_id)
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host_user_id) or _is_blocked(db, host_user_id, auth_user_id):
            raise HTTPException(status_code=403, detail="Access denied")
        has_active = _active_home_visit_session(db, host_user_id, auth_user_id) is not None
        prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
        policy = (prof.home_visit_policy if prof else "friends") or "friends"
        allowed = has_active if policy == "invite" else _home_visit_allowed(db, host_user_id, auth_user_id, has_accepted_invite=has_active)
        if not allowed:
            raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
        project_id = _linked_project_id(host_user_id)
        if project_id is None:
            raise HTTPException(status_code=404, detail="Host has no BATISSE home yet")
    finally:
        db.close()
    try:
        geom = await get_batisse_service().get_geometry(project_id)
        geom = dict(geom) if isinstance(geom, dict) else {"geometry": geom}
        geom["visiting_host_id"] = host_user_id
        return geom
    except HTTPException:
        raise
    except Exception as e:
        raise downstream_error("BATISSE", e) from e


@router.get("/api/batisse/projects/{project_id}/geometry", tags=["batisse"],
         summary="Geometry for a project (only the user's own)")
async def batisse_get_geometry(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if not _owns_project(auth_user_id, project_id):
        raise HTTPException(status_code=403, detail="That BATISSE project does not belong to you")
    try:
        return await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e) from e


@router.get("/api/batisse/projects", tags=["batisse"], summary="List the signed-in user's linked BATISSE projects")
async def batisse_list_projects(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    active = _linked_project_id(auth_user_id)
    return {
        "success": True,
        "projects": _linked_project_ids(auth_user_id),
        "active_project_id": active,
    }


@router.post("/api/batisse/projects/{project_id}/select", tags=["batisse"],
             summary="Select an owned BATISSE project as the active home")
async def batisse_select_project(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        selected = _ownership_select_project(db, auth_user_id, project_id)
    finally:
        db.close()
    if not selected:
        raise HTTPException(status_code=403, detail="That BATISSE project does not belong to you")
    return {"success": True, "active_project_id": project_id}


@router.post("/api/batisse/projects/{project_id}/link", tags=["batisse"],
             summary="Link an existing BATISSE project to the signed-in user")
async def batisse_link_project(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if project_id <= 0:
        raise HTTPException(status_code=422, detail="project_id must be positive")
    _link_project(auth_user_id, project_id)
    return {"success": True, "projects": _linked_project_ids(auth_user_id), "active_project_id": project_id}


class ScaleReferenceBody(BaseModel):
    p1: list[float] = Field(min_length=2, max_length=2)
    p2: list[float] = Field(min_length=2, max_length=2)
    length: float = Field(gt=0)
    unit: str = "m"


@router.post("/api/batisse/scale-reference", tags=["batisse"], summary="Set the real-world scale of the user's plan")
async def batisse_set_scale_reference(body: ScaleReferenceBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify home scale while visiting another home")
    project_id = _require_project(auth_user_id)
    try:
        return await get_batisse_service().set_scale_reference(project_id, body.p1, body.p2, body.length, body.unit)
    except Exception as e:
        raise downstream_error("BATISSE", e) from e


class ScaleFromWallBody(BaseModel):
    length: float = Field(gt=0, le=1000)
    unit: str = "m"


@router.post("/api/batisse/scale-from-longest-wall", tags=["batisse"],
          summary="Set scale by giving the real length of the plan's longest wall")
async def batisse_scale_from_longest_wall(body: ScaleFromWallBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify home scale while visiting another home")
    project_id = _require_project(auth_user_id)
    svc = get_batisse_service()
    try:
        current = await svc.get_geometry(project_id)
        floors = current.get("geometry", {}).get("floors", [])
        walls = [w for f in floors for w in f.get("walls", [])]
        if not walls:
            raise HTTPException(status_code=422, detail="No walls were detected in your floor plan")
        longest = max(walls, key=lambda w: ((w["end"][0] - w["start"][0]) ** 2 + (w["end"][1] - w["start"][1]) ** 2))
        await svc.set_scale_reference(project_id, longest["start"], longest["end"], body.length, body.unit)
        return await svc.get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e) from e


# ── Room-level permissions and editing ──────────────────────────────────────

class RoomUpdateBody(BaseModel):
    room_id: str = Field(..., max_length=255)
    function: str | None = None
    name: str | None = None


_BATISSE_ROOM_TYPES = {
    "living", "bedroom", "kitchen", "bathroom", "dining", "hallway",
    "balcony", "utility", "storage", "other",
}


async def _batisse_load_geometry(auth_user_id: str) -> tuple[int, Dict[str, Any]]:
    project_id = _require_project(auth_user_id)
    try:
        raw = await get_batisse_service().get_geometry(project_id)
    except httpx.HTTPStatusError as exc:
        raise downstream_error("BATISSE", exc) from exc
    except Exception as exc:
        raise downstream_error("BATISSE", exc) from exc
    geometry = raw.get("geometry") if isinstance(raw, dict) else None
    if not isinstance(geometry, dict) or not isinstance(geometry.get("floors"), list):
        raise HTTPException(status_code=502, detail="BATISSE returned geometry without floors")
    return project_id, geometry


async def _batisse_save_geometry(project_id: int, geometry: Dict[str, Any]) -> Dict[str, Any]:
    try:
        raw = await get_batisse_service().put_geometry(project_id, geometry)
    except httpx.HTTPStatusError as exc:
        raise downstream_error("BATISSE", exc) from exc
    except Exception as exc:
        raise downstream_error("BATISSE", exc) from exc
    saved = raw.get("geometry") if isinstance(raw, dict) else None
    return saved if isinstance(saved, dict) else geometry


def _batisse_find_room(geometry: Dict[str, Any], room_id: str) -> tuple[Dict[str, Any] | None, Dict[str, Any] | None]:
    for floor in geometry.get("floors", []):
        for room in floor.get("rooms", []):
            if room.get("id") == room_id:
                return floor, room
    return None, None


def _batisse_room_centroid(room: Dict[str, Any]) -> tuple[float, float]:
    points = [p for p in (room.get("polygon") or []) if isinstance(p, (list, tuple)) and len(p) == 2]
    if not points:
        return 0.0, 0.0
    return (
        sum(float(p[0]) for p in points) / len(points),
        sum(float(p[1]) for p in points) / len(points),
    )


@router.post("/api/batisse/rooms/{room_id}/function", tags=["batisse"], summary="Set room function for navigation")
async def batisse_set_room_function(room_id: str, body: RoomUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    _floor, room = _batisse_find_room(geometry, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if body.name:
        room["name"] = body.name
    # BATISSE rooms carry room_type (no free-form function): map known values.
    function = str(body.function or "").strip().lower()
    if function:
        room["room_type"] = function if function in _BATISSE_ROOM_TYPES else "other"
        room["function"] = function
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_room = _batisse_find_room(saved, room_id)
    return {
        "success": True, "room_id": room_id,
        "function": (saved_room or {}).get("room_type") or function or None,
        "name": (saved_room or {}).get("name"),
        "room": saved_room,
    }


# ── Enhanced home navigation with room awareness ────────────────────────────

class HomeNavigationBody(BaseModel):
    """Body for Luna 'come home' navigation with room specification."""
    target_room: str | None = None


@router.post("/api/luna/come_home", tags=["luna"], summary="Navigate user to their personal home with room")
async def come_home_with_room(auth_user_id: str = Depends(get_current_user), body: HomeNavigationBody = ...) -> Dict[str, Any]:
    """Navigate the user to their assigned home room, optionally targeting a specific room."""
    db = database.get_db_session()
    try:
        # Ensure the user has a house assignment; create starter home if not
        ha = db.query(database.HouseAssignments).filter_by(user_id=auth_user_id).first()
        if ha is None:
            # Assign deterministic starter home
            lot = home_generation.assign_lot(auth_user_id)
            ha = database.HouseAssignments(
                user_id=auth_user_id,
                lot_index=lot["lot_index"],
                street=lot["street"],
                address=lot["address"],
                house_seed=lot["house_seed"],
                source="starter",
                detail={},
            )
            db.add(ha)
            db.commit()
            db.refresh(ha)

        # Set player state to the home position (centre of the starter home lot)
        home_pos_x = 4.0  # centre of 8m wide home
        home_pos_z = 0.0  # centre of 5m deep home
        home_rot_y = 0.0  # face positive z

        ps = db.query(database.PlayerState).filter_by(user_id=auth_user_id).first()
        if ps is None:
            ps = database.PlayerState(user_id=auth_user_id)
            db.add(ps)
        ps.pos_x = home_pos_x
        ps.pos_y = 1.6  # eye level
        ps.pos_z = home_pos_z
        ps.rot_y = home_rot_y
        ps.current_room = body.target_room or "home"
        db.commit()
        db.refresh(ps)

        result = _player_to_dict(ps)
        result["house_assignment"] = {
            "address": ha.address,
            "lot_index": ha.lot_index,
            "street": ha.street,
        }
        if body.target_room:
            result["target_room"] = body.target_room
        return {"success": True, "user_id": auth_user_id, **result}
    except Exception as e:
        db.rollback()
        logger.error("come_home navigation failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Home navigation failed: {str(e)[:200]}") from e
    finally:
        db.close()




_NOT_IMPLEMENTED_GLB = ("BATISSE has no server-side GLB export (its viewer exports in the browser). "
                        "Build the scene from GET /api/batisse/geometry instead.")


def _glb_response(glb: bytes, report: Dict[str, Any]) -> Response:
    return Response(
        content=glb,
        media_type="model/gltf-binary",
        headers={
            "Content-Disposition": 'attachment; filename="orvyne-home.glb"',
            "X-Export-Walls": str(report.get("walls", 0)),
            "X-Export-Floor-Slabs": str(report.get("floor_slabs", 0)),
            "X-Export-Floors": str(report.get("floors", 0)),
        },
    )


@router.post("/api/batisse/export-glb", tags=["batisse"], summary="Export the signed-in user's home geometry as GLB")
async def batisse_export_glb_default(request: Request, auth_user_id: str = Depends(get_current_user)) -> Response:
    owner_id, _visit = _resolve_home_owner(request, auth_user_id)
    project_id = _linked_project_id(owner_id)
    if project_id is None:
        raise HTTPException(status_code=404, detail="No BATISSE home yet: upload a floor plan first")
    try:
        geometry = await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e) from e
    try:
        glb, report = home_glb_export.geometry_to_glb(geometry)
    except home_glb_export.ExportError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return _glb_response(glb, report)


@router.post("/api/batisse/projects/{project_id}/geometry/export-glb", tags=["batisse"], summary="Export a project's geometry as GLB")
async def batisse_export_glb(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Response:
    if not _owns_project(auth_user_id, project_id):
        raise HTTPException(status_code=403, detail="That BATISSE project does not belong to you")
    try:
        geometry = await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e) from e
    try:
        glb, report = home_glb_export.geometry_to_glb(geometry)
    except home_glb_export.ExportError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return _glb_response(glb, report)


class RoomCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, max_length=120)
    room_type: str | None = Field(default=None, max_length=32)
    polygon: list[list[float]] = Field(..., min_length=3, max_length=64)


class RoomDimensionsBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    width: float | None = Field(default=None, gt=0, le=1000)
    depth: float | None = Field(default=None, gt=0, le=1000)
    polygon: list[list[float]] | None = Field(default=None, min_length=3, max_length=64)


class RoomConnectBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    room_a_id: str | None = Field(default=None, max_length=255)
    room_b_id: str | None = Field(default=None, max_length=255)
    from_room_id: str | None = Field(default=None, max_length=255)
    to_room_id: str | None = Field(default=None, max_length=255)
    a: str | None = Field(default=None, max_length=255)
    b: str | None = Field(default=None, max_length=255)


def _batisse_valid_polygon(raw: Any) -> list[list[float]]:
    points: list[list[float]] = []
    for point in raw or []:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise HTTPException(status_code=422, detail="Polygon points must be [x, y] pairs")
        x, y = float(point[0]), float(point[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise HTTPException(status_code=422, detail="Polygon coordinates must be finite")
        points.append([x, y])
    if len(points) < 3:
        raise HTTPException(status_code=422, detail="A room polygon needs at least 3 points")
    return points


@router.post("/api/batisse/rooms", tags=["batisse"], summary="Add a room to the first floor of the linked plan")
async def batisse_create_room(body: RoomCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    floors = geometry.setdefault("floors", [])
    if not floors:
        floors.append({"id": "floor-0", "name": "Ground floor", "rooms": [], "walls": [], "openings": []})
    floor = floors[0]
    room_id = f"room-{uuid.uuid4().hex[:8]}"
    room_type = str(body.room_type or "").strip().lower()
    room = {
        "id": room_id,
        "name": (body.name or "Room").strip() or "Room",
        "room_type": room_type if room_type in _BATISSE_ROOM_TYPES else "other",
        "polygon": _batisse_valid_polygon(body.polygon),
        "source": "manual",
        "confidence": 1.0,
    }
    floor.setdefault("rooms", []).append(room)
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_room = _batisse_find_room(saved, room_id)
    # Mirror the edit into the playable home model so the player sees it in
    # their house, not only in the plan viewer. Best-effort by design.
    try:
        from ..home import build as home_build
        home_mirror = home_build.mirror_batisse_room(
            auth_user_id, room_id=room_id, label=str((saved_room or room).get("name") or room_id),
            polygon=(saved_room or room).get("polygon"), floor_id=str(floor.get("id") or ""),
        )
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE room create %s: %s", room_id, exc, exc_info=True)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "room_id": room_id, "room": saved_room or room, "home": home_mirror}


@router.delete("/api/batisse/rooms/{room_id}", tags=["batisse"], summary="Remove a room from the linked plan")
async def batisse_delete_room(room_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    floor, room = _batisse_find_room(geometry, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    floor["rooms"] = [r for r in floor.get("rooms", []) if r.get("id") != room_id]
    # Prune door/window openings that sat inside the deleted room: the
    # builder would otherwise snap them onto unrelated walls.
    polygon = [p for p in (room.get("polygon") or []) if isinstance(p, (list, tuple)) and len(p) == 2]

    def _inside(px: float, py: float) -> bool:
        inside = False
        count = len(polygon)
        for i in range(count):
            x1, y1 = float(polygon[i][0]), float(polygon[i][1])
            x2, y2 = float(polygon[(i + 1) % count][0]), float(polygon[(i + 1) % count][1])
            if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
                inside = not inside
        return inside

    pruned_openings = 0
    kept_openings = []
    for opening in floor.get("openings", []):
        pos = opening.get("position") if isinstance(opening, dict) else None
        if isinstance(pos, (list, tuple)) and len(pos) == 2 and polygon and _inside(float(pos[0]), float(pos[1])):
            pruned_openings += 1
            continue
        kept_openings.append(opening)
    floor["openings"] = kept_openings
    await _batisse_save_geometry(project_id, geometry)
    try:
        from ..home import build as home_build
        home_mirror = home_build.forget_batisse_room(auth_user_id, room_id)
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE room delete %s: %s", room_id, exc, exc_info=True)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "room_id": room_id, "deleted": True, "pruned_openings": pruned_openings, "home": home_mirror}


@router.put("/api/batisse/rooms/{room_id}/dimensions", tags=["batisse"], summary="Resize a room (polygon or width/depth scaling)")
async def batisse_update_room_dimensions(room_id: str, body: RoomDimensionsBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    _floor, room = _batisse_find_room(geometry, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if body.polygon is not None:
        room["polygon"] = _batisse_valid_polygon(body.polygon)
    else:
        if body.width is None and body.depth is None:
            raise HTTPException(status_code=422, detail="Provide polygon, width, or depth")
        points = _batisse_valid_polygon(room.get("polygon"))
        xs = [p[0] for p in points]
        zs = [p[1] for p in points]
        cur_w = max(xs) - min(xs)
        cur_d = max(zs) - min(zs)
        if cur_w <= 0 or cur_d <= 0:
            raise HTTPException(status_code=422, detail="Current room has no measurable width/depth")
        cx, cz = _batisse_room_centroid(room)
        fx = (body.width / cur_w) if body.width else 1.0
        fz = (body.depth / cur_d) if body.depth else 1.0
        room["polygon"] = [[cx + (x - cx) * fx, cz + (y - cz) * fz] for x, y in points]
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_room = _batisse_find_room(saved, room_id)
    try:
        from ..home import build as home_build
        home_mirror = home_build.mirror_batisse_room(
            auth_user_id, room_id=room_id,
            label=str((saved_room or room).get("name") or room_id),
            polygon=(saved_room or room).get("polygon"),
        )
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE room resize %s: %s", room_id, exc, exc_info=True)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "room_id": room_id, "room": saved_room, "home": home_mirror}


@router.post("/api/batisse/rooms/connect", tags=["batisse"], summary="Open a doorway between two rooms")
async def batisse_connect_rooms(body: RoomConnectBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    room_a_id = body.room_a_id or body.from_room_id or body.a or ""
    room_b_id = body.room_b_id or body.to_room_id or body.b or ""
    if not room_a_id or not room_b_id:
        raise HTTPException(status_code=422, detail="Two room ids are required (room_a_id and room_b_id)")
    if room_a_id == room_b_id:
        raise HTTPException(status_code=422, detail="Cannot connect a room to itself")
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    floor_a, room_a = _batisse_find_room(geometry, room_a_id)
    _floor_b, room_b = _batisse_find_room(geometry, room_b_id)
    if room_a is None or room_b is None:
        raise HTTPException(status_code=404, detail="Room not found")
    ax, ay = _batisse_room_centroid(room_a)
    bx, by = _batisse_room_centroid(room_b)
    opening = {
        "id": f"door-{uuid.uuid4().hex[:8]}",
        "type": "door",
        "position": [(ax + bx) / 2, (ay + by) / 2],
        # Opening width is in plan units: ~0.9 m, or ~90 px on pixel plans.
        "width": 0.9 if geometry.get("units") == "m" else 90.0,
        "height": 2.1,
        "source": "manual",
        "confidence": 1.0,
    }
    floor_a.setdefault("openings", []).append(opening)
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_floor = _batisse_find_room(saved, room_a_id)
    saved_opening = opening
    if saved_floor is not None:
        for candidate in saved_floor.get("openings", []):
            if candidate.get("id") == opening["id"]:
                saved_opening = candidate
                break
    # The doorway must exist in the home the player lives in, not just the
    # linked plan: record it as a floor opening on the gateway home model.
    # Plan extents normalise the position into the playable 10x8 plan.
    xs: list[float] = []
    zs: list[float] = []
    for plan_floor in geometry.get("floors", []):
        for plan_room in plan_floor.get("rooms", []):
            for point in plan_room.get("polygon") or []:
                if isinstance(point, (list, tuple)) and len(point) == 2:
                    try:
                        xs.append(float(point[0]))
                        zs.append(float(point[1]))
                    except (TypeError, ValueError):
                        continue
    source_bounds = (min(xs), min(zs), max(xs), max(zs)) if xs and zs else None
    try:
        from ..home import build as home_build
        home_mirror = home_build.mirror_batisse_opening(
            auth_user_id, opening=saved_opening,
            floor_id=str((floor_a or {}).get("id") or ""),
            source_bounds=source_bounds,
        )
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE doorway %s: %s", opening["id"], exc, exc_info=True)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "opening": saved_opening, "room_a_id": room_a_id, "room_b_id": room_b_id, "home": home_mirror}


