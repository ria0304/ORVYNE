"""Vehicle driver-session endpoints extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import Depends, HTTPException

from . import database, vehicle_sessions
from .auth import get_current_user
from .schemas import VehicleSessionBody

from fastapi import APIRouter

router = APIRouter()

def _vehicle_session_payload(row: Any | None, *, vehicle_id: str = "personal-cruiser", user_id: str | None = None) -> Dict[str, Any]:
    if row is None:
        return {"vehicle_id": vehicle_id, "owner_user_id": user_id, "driver_user_id": None, "parked": True}
    return {
        "vehicle_id": row.vehicle_id,
        "owner_user_id": row.user_id,
        "driver_user_id": None if row.parked else row.user_id,
        "parked": bool(row.parked),
        "position": row.position or None,
        "yaw": float(row.yaw or 0.0),
        "updated_at": row.updated_at.isoformat() if getattr(row, "updated_at", None) else None,
    }


def _vehicle_session_for(db: Any, user_id: str, vehicle_id: str) -> Any:
    row = db.query(database.UserVehicleSessions).filter_by(user_id=user_id, vehicle_id=vehicle_id).first()
    if row is None:
        row = database.UserVehicleSessions(user_id=user_id, vehicle_id=vehicle_id, parked=True, position={}, yaw=0.0)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("/api/vehicles/{vehicle_id}/session", tags=["world"], summary="Get vehicle ownership/driver session")
def vehicle_session_get(vehicle_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        vid = vehicle_sessions.normalize_vehicle_id(vehicle_id)
        if vid == "personal-cruiser":
            row = _vehicle_session_for(db, auth_user_id, vid)
            return {"success": True, "session": _vehicle_session_payload(row, vehicle_id=vid, user_id=auth_user_id)}
        return vehicle_sessions.get_session(db, vid, auth_user_id)
    except vehicle_sessions.VehicleError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


@router.post("/api/vehicles/{vehicle_id}/session", tags=["world"], summary="Claim/release a vehicle driver session")
def vehicle_session_post(vehicle_id: str, body: VehicleSessionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        vid = vehicle_sessions.normalize_vehicle_id(vehicle_id)
        if vid != "personal-cruiser":
            if body.action == "enter":
                return vehicle_sessions.enter(db, vid, auth_user_id, position=body.position, yaw=body.yaw)
            if body.action in ("exit", "release"):
                return vehicle_sessions.exit_vehicle(db, vid, auth_user_id, position=body.position, yaw=body.yaw)
            return vehicle_sessions.heartbeat(db, vid, auth_user_id, position=body.position, yaw=body.yaw)
        row = _vehicle_session_for(db, auth_user_id, vid)
        action = body.action
        if action == "enter":
            row.parked = False
        elif action in ("exit", "release"):
            row.parked = True
        elif action == "heartbeat":
            if row.parked:
                raise HTTPException(status_code=403, detail="Not the active driver")
        if body.position and len(body.position) == 3:
            row.position = [float(body.position[0]), float(body.position[1]), float(body.position[2])]
        if body.yaw is not None:
            row.yaw = float(body.yaw)
        db.commit(); db.refresh(row)
        return {"success": True, "session": _vehicle_session_payload(row, vehicle_id=vid, user_id=auth_user_id)}
    except vehicle_sessions.VehicleError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


@router.get("/api/vehicles", tags=["world"], summary="List shared world vehicles and their occupants")
def shared_vehicles_list(active_only: bool = False, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return vehicle_sessions.list_shared(db, auth_user_id, active_only=active_only)
    finally:
        db.close()


