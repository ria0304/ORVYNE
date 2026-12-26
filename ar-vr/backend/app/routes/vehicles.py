"""Vehicle driver-session endpoints extracted from main.py."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from .. import database, vehicle_rules, vehicle_sessions
from ..auth import get_current_user
from ..schemas import VehicleSessionBody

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
        "yaw": vehicle_sessions.stored_yaw(row.yaw),
        "updated_at": row.updated_at.isoformat() if getattr(row, "updated_at", None) else None,
    }


def _vehicle_session_for(db: Any, user_id: str, vehicle_id: str) -> Any:
    row = db.query(database.UserVehicleSessions).filter_by(user_id=user_id, vehicle_id=vehicle_id).first()
    if row is None:
        row = database.UserVehicleSessions(user_id=user_id, vehicle_id=vehicle_id, parked=True, position={}, yaw=0.0)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            # A concurrent first request (GET + POST on load) created it.
            db.rollback()
            return db.query(database.UserVehicleSessions).filter_by(user_id=user_id, vehicle_id=vehicle_id).one()
        db.refresh(row)
    return row


def _personal_position(position: Any) -> list[float] | None:
    if position is None:
        return None
    if not isinstance(position, (list, tuple)) or len(position) != 3:
        raise HTTPException(status_code=422, detail="position must be three finite numbers")
    try:
        numbers = [float(position[0]), float(position[1]), float(position[2])]
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="position must be three finite numbers") from exc
    if any(not math.isfinite(n) for n in numbers):
        raise HTTPException(status_code=422, detail="position must be three finite numbers")
    if any(abs(n) > 5000 for n in numbers):
        raise HTTPException(status_code=422, detail="position out of bounds")
    return numbers


def _personal_yaw(yaw: Any) -> float | None:
    if yaw is None:
        return None
    try:
        # Shared helper: finite check plus the canonical [-pi, pi) range, so
        # personal and shared vehicles normalise identically.
        return vehicle_sessions.normalize_yaw(yaw)
    except vehicle_sessions.VehicleError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _apply_personal_vehicle_motion(row: Any, *, position: Any, yaw: float | None, allow_parked: bool, check_teleport: bool = True) -> None:
    if row.parked and not allow_parked:
        raise HTTPException(status_code=403, detail="Not the active driver")
    safe_position = _personal_position(position)
    safe_yaw = _personal_yaw(yaw)
    if check_teleport and safe_position is not None and row.position and not row.parked:
        updated = getattr(row, "updated_at", None)
        elapsed = 0.0
        if updated is not None:
            try:
                aware = updated if updated.tzinfo is not None else updated.replace(tzinfo=timezone.utc)
                elapsed = max(0.0, (datetime.now(timezone.utc) - aware).total_seconds())
            except (AttributeError, OverflowError, TypeError, ValueError):
                elapsed = 0.0
        if vehicle_rules.implies_teleport(row.position, safe_position, elapsed):
            raise HTTPException(status_code=422, detail="position jump implies impossible speed; vehicle movement rejected")
    if safe_position is not None:
        row.position = safe_position
    if safe_yaw is not None:
        row.yaw = safe_yaw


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
            # Entering from parked allows initial placement (no teleport check).
            parked_before = bool(row.parked)
            _apply_personal_vehicle_motion(row, position=body.position, yaw=body.yaw, allow_parked=True, check_teleport=not parked_before)
            row.parked = False
        elif action in ("exit", "release"):
            # Exit records the final stop/parking position; do not apply the
            # in-motion teleport guard (same intent as shared-vehicle exit).
            _apply_personal_vehicle_motion(row, position=body.position, yaw=body.yaw, allow_parked=True, check_teleport=False)
            row.parked = True
        elif action == "heartbeat":
            _apply_personal_vehicle_motion(row, position=body.position, yaw=body.yaw, allow_parked=False, check_teleport=True)
        else:
            raise HTTPException(status_code=422, detail="Unsupported vehicle action")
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


VEHICLE_MODELS = ("cruiser", "coupe", "scooter", "shuttle")


class GarageAcquireBody(BaseModel):
    vehicle_id: str = Field(..., min_length=2, max_length=64)
    nickname: str = Field(default="", max_length=64)
    model_type: str = Field(default="coupe", max_length=32)
    primary_color: str = Field(default="#38bdf8", max_length=16)
    trim_color: str = Field(default="#0f172a", max_length=16)


class VehicleCustomiseBody(BaseModel):
    nickname: Optional[str] = Field(default=None, max_length=64)
    primary_color: Optional[str] = Field(default=None, max_length=16)
    trim_color: Optional[str] = Field(default=None, max_length=16)
    is_active: Optional[bool] = None


def _garage_payload(row: database.VehicleGarageItem) -> Dict[str, Any]:
    return {
        "vehicle_id": row.vehicle_id,
        "nickname": row.nickname,
        "model_type": row.model_type,
        "primary_color": row.primary_color,
        "trim_color": row.trim_color,
        "is_active": bool(row.is_active),
    }


def _ensure_default_garage(db: Any, user_id: str) -> None:
    existing = db.query(database.VehicleGarageItem).filter_by(user_id=user_id, vehicle_id="personal-cruiser").first()
    if existing is None:
        db.add(
            database.VehicleGarageItem(
                user_id=user_id,
                vehicle_id="personal-cruiser",
                nickname="Personal Cruiser",
                model_type="cruiser",
                primary_color="#38bdf8",
                trim_color="#0f172a",
                is_active=True,
            )
        )
        db.commit()


@router.get("/api/vehicles/garage", tags=["world"], summary="List player-owned vehicles and customisations")
def vehicle_garage_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        _ensure_default_garage(db, auth_user_id)
        rows = db.query(database.VehicleGarageItem).filter_by(user_id=auth_user_id).order_by(database.VehicleGarageItem.id.asc()).all()
        return {"vehicles": [_garage_payload(r) for r in rows]}
    finally:
        db.close()


@router.post("/api/vehicles/garage", status_code=201, tags=["world"], summary="Add a vehicle to your garage")
def vehicle_garage_acquire(body: GarageAcquireBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        _ensure_default_garage(db, auth_user_id)
        vid = vehicle_sessions.normalize_vehicle_id(body.vehicle_id)
        model = (body.model_type or "coupe").strip().lower()
        if model not in VEHICLE_MODELS:
            raise HTTPException(status_code=422, detail=f"model_type must be one of: {', '.join(VEHICLE_MODELS)}")
        existing = db.query(database.VehicleGarageItem).filter_by(user_id=auth_user_id, vehicle_id=vid).first()
        if existing is not None:
            raise HTTPException(status_code=409, detail="Vehicle already in your garage")
        row = database.VehicleGarageItem(
            user_id=auth_user_id,
            vehicle_id=vid,
            nickname=(" ".join(body.nickname.split())[:64]) or vid.replace("-", " ").title(),
            model_type=model,
            primary_color=(body.primary_color or "#38bdf8").strip()[:16],
            trim_color=(body.trim_color or "#0f172a").strip()[:16],
            is_active=False,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return {"vehicle": _garage_payload(row)}
    except vehicle_sessions.VehicleError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


@router.put("/api/vehicles/{vehicle_id}/customise", tags=["world"], summary="Customise an owned vehicle")
def vehicle_customise(vehicle_id: str, body: VehicleCustomiseBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        _ensure_default_garage(db, auth_user_id)
        vid = vehicle_sessions.normalize_vehicle_id(vehicle_id)
        row = db.query(database.VehicleGarageItem).filter_by(user_id=auth_user_id, vehicle_id=vid).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Vehicle not found in your garage")
        if body.nickname is not None:
            clean = " ".join(body.nickname.split())[:64]
            if clean:
                row.nickname = clean
        if body.primary_color is not None:
            row.primary_color = body.primary_color.strip()[:16] or row.primary_color
        if body.trim_color is not None:
            row.trim_color = body.trim_color.strip()[:16] or row.trim_color
        if body.is_active is True:
            db.query(database.VehicleGarageItem).filter_by(user_id=auth_user_id).update({"is_active": False})
            row.is_active = True
        elif body.is_active is False:
            row.is_active = False
        db.commit()
        db.refresh(row)
        return {"vehicle": _garage_payload(row)}
    except vehicle_sessions.VehicleError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


