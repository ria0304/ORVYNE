"""Navigation state endpoints (player position, room, come_home) extracted from main.py."""
from __future__ import annotations

import logging
from typing import Any, Dict

from pydantic import BaseModel, Field

from fastapi import Depends, HTTPException, Request

from . import database, home_generation
from .auth import get_current_user
from .routes_social import _require_visit_context
from .schemas import NavigationBody, Vec3

from fastapi import APIRouter

router = APIRouter()

logger = logging.getLogger(__name__)

# ── Navigation (persisted per user in player_state) ───────────────────────────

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


@router.get("/api/navigation/state", tags=["navigation"], summary="Saved position, rotation and room")
async def get_navigation_state(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, "user_id": auth_user_id, **_load_player(auth_user_id)}


@router.put("/api/navigation/state", tags=["navigation"], summary="Save position, rotation and/or room")
async def put_navigation_state(body: NavigationBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if (request.headers.get("X-Visit-Host-Id") or "").strip():
        # Ignore position saves while client is in visitor mode; don't corrupt host/visitor state.
        return {"success": True, "user_id": auth_user_id, "ignored": True}
    return {"success": True, "user_id": auth_user_id, **_save_player(auth_user_id, body)}


@router.post("/api/luna/come_home", tags=["luna"], summary="Navigate user to their personal home")
async def come_home(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Navigate the user to their assigned home room and reset position to the starter home."""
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
        ps.current_room = "home"
        db.commit()
        db.refresh(ps)

        result = _player_to_dict(ps)
        result["house_assignment"] = {
            "address": ha.address,
            "lot_index": ha.lot_index,
            "street": ha.street,
        }
        return {"success": True, "user_id": auth_user_id, **result}
    except Exception as e:
        db.rollback()
        logger.error("come_home navigation failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Home navigation failed: {str(e)[:200]}") from e
    finally:
        db.close()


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


