"""Authoritative shared-vehicle sessions.

The ``personal-cruiser`` is a per-user instance stored in
``UserVehicleSessions``. Every other vehicle id is a shared world object: one
driver may move it, other players may ride as passengers, and the server decides
who holds which seat. That prevents the classic desync where two clients each
believe they are driving the same car.

Rules enforced here
-------------------
- The first entrant on a parked vehicle becomes the driver and controls it.
- Later entrants become passengers until capacity is reached (409 when full).
- Only the driver may update position/yaw; passengers get 403 on movement.
- When the driver leaves, the next occupant is promoted, or the vehicle parks.
- Stale state is repaired on read: a driver who is no longer an occupant is
  cleared, and an empty vehicle is parked.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import database, vehicle_rules

logger = logging.getLogger(__name__)

SHARED_VEHICLE_CAPACITY = 4
DEFAULT_OWNER = "orvyne-fleet"
MAX_SANITY_DISTANCE = 5000.0


class VehicleError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def normalize_vehicle_id(vehicle_id: str) -> str:
    value = "".join(ch for ch in (vehicle_id or "").strip().lower() if ch.isalnum() or ch in "-_")
    if not value:
        raise VehicleError(422, "vehicle_id is required")
    return value[:64]


def _row(db: Session, vehicle_id: str, *, create: bool, owner_user_id: str = DEFAULT_OWNER) -> Optional[database.VehicleSessions]:
    query = db.query(database.VehicleSessions).filter_by(vehicle_id=vehicle_id)
    try:
        query = query.with_for_update()
    except Exception:
        # SQLite and some backends ignore row locks; the unique index still
        # serialises creation.
        logger.warning("unexpected error in %s", "_row", exc_info=True)
        pass
    row = query.first()
    if row is None and create:
        row = database.VehicleSessions(
            vehicle_id=vehicle_id,
            owner_user_id=owner_user_id,
            driver_user_id=None,
            parked=True,
            position={},
            yaw=0.0,
            occupants=[],
            status="parked",
        )
        try:
            # Savepoint so a lost race does not discard the caller's other work.
            with db.begin_nested():
                db.add(row)
        except IntegrityError:
            row = db.query(database.VehicleSessions).filter_by(vehicle_id=vehicle_id).first()
    return row


def _occupants(row: database.VehicleSessions) -> List[str]:
    value = row.occupants if isinstance(row.occupants, list) else []
    seen: List[str] = []
    for user in value:
        if isinstance(user, str) and user and user not in seen:
            seen.append(user)
    return seen


def _repair(row: database.VehicleSessions) -> None:
    occupants = _occupants(row)
    driver = row.driver_user_id
    if driver and driver not in occupants:
        driver = None
    # No occupants or no driver means the vehicle cannot be moving; parking it
    # is the safe, conflict-free state. A live driver always implies in-use.
    row.parked = driver is None
    row.driver_user_id = driver
    row.occupants = occupants
    row.status = "parked" if row.parked else ("full" if len(occupants) >= SHARED_VEHICLE_CAPACITY else "driving")


def _position(value: Any) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    try:
        numbers = [float(value[0]), float(value[1]), float(value[2])]
    except (TypeError, ValueError):
        return None
    # NaN compares False against every bound, so it must be rejected explicitly
    # (inf is caught by the distance bound, NaN is not).
    if any(not math.isfinite(n) for n in numbers):
        return None
    if any(abs(n) > MAX_SANITY_DISTANCE for n in numbers):
        return None
    return numbers


def normalize_yaw(value: Any) -> Optional[float]:
    """Validate a yaw angle (finite number). ``None`` means unchanged.

    Non-finite values are rejected because a persisted NaN/inf would corrupt
    every client transform that reads it back.
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise VehicleError(422, "yaw must be a finite number") from error
    if not math.isfinite(number):
        raise VehicleError(422, "yaw must be a finite number")
    # Preserve in-range values exactly; normalise only out-of-range angles.
    if -math.pi <= number < math.pi:
        return number
    wrapped = (number + math.pi) % (2.0 * math.pi) - math.pi
    return wrapped


def stored_yaw(value: Any) -> float:
    """Read a persisted yaw defensively: non-finite legacy values read as 0."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def payload(row: Optional[database.VehicleSessions], vehicle_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
    if row is None:
        return {
            "vehicle_id": vehicle_id,
            "owner_user_id": None,
            "driver_user_id": None,
            "parked": True,
            "status": "parked",
            "occupants": [],
            "occupant_count": 0,
            "role": None,
            "position": None,
            "yaw": 0.0,
        }
    occupants = _occupants(row)
    role = None
    if user_id in occupants:
        role = "driver" if row.driver_user_id == user_id else "passenger"
    return {
        "vehicle_id": row.vehicle_id,
        "owner_user_id": row.owner_user_id,
        "driver_user_id": row.driver_user_id,
        "parked": bool(row.parked),
        "status": row.status or ("parked" if row.parked else "driving"),
        "occupants": occupants,
        "occupant_count": len(occupants),
        "capacity": SHARED_VEHICLE_CAPACITY,
        "seats": vehicle_rules.seat_assignment(occupants, row.driver_user_id),
        "seat": vehicle_rules.seat_assignment(occupants, row.driver_user_id).get(user_id) if user_id else None,
        "parking_zone": vehicle_rules.parking_zone_at(row.position) if row.position else None,
        "park_valid": vehicle_rules.is_valid_parking(row.position) if row.position else True,
        "role": role,
        "position": row.position or None,
        "yaw": stored_yaw(row.yaw),
        "updated_at": row.updated_at.isoformat() if getattr(row, "updated_at", None) else None,
    }


def get_session(db: Session, vehicle_id: str, user_id: str) -> Dict[str, Any]:
    vid = normalize_vehicle_id(vehicle_id)
    row = _row(db, vid, create=True, owner_user_id=DEFAULT_OWNER)
    _repair(row)
    db.commit()
    db.refresh(row)
    return {"success": True, "session": payload(row, vid, user_id)}


def enter(db: Session, vehicle_id: str, user_id: str, *, position: Any = None, yaw: Optional[float] = None) -> Dict[str, Any]:
    vid = normalize_vehicle_id(vehicle_id)
    row = _row(db, vid, create=True, owner_user_id=user_id)
    _repair(row)
    occupants = _occupants(row)
    if user_id not in occupants:
        if len(occupants) >= SHARED_VEHICLE_CAPACITY:
            raise VehicleError(409, "This vehicle is full")
        occupants.append(user_id)
        if row.driver_user_id is None:
            row.driver_user_id = user_id
            row.parked = False
    # Entering implies sitting in the vehicle; only the driver's reported
    # position is trusted as the vehicle's authoritative transform.
    if row.driver_user_id == user_id:
        safe_yaw = normalize_yaw(yaw)
        if _position(position) is not None:
            row.position = _position(position)
        if safe_yaw is not None:
            row.yaw = safe_yaw
    row.occupants = occupants
    _repair(row)
    db.commit()
    db.refresh(row)
    return {"success": True, "session": payload(row, vid, user_id)}


def heartbeat(db: Session, vehicle_id: str, user_id: str, *, position: Any = None, yaw: Optional[float] = None) -> Dict[str, Any]:
    vid = normalize_vehicle_id(vehicle_id)
    row = _row(db, vid, create=False)
    if row is None:
        raise VehicleError(404, "No active session for that vehicle")
    _repair(row)
    if user_id not in _occupants(row):
        raise VehicleError(403, "You are not in this vehicle")
    if position is not None or yaw is not None:
        if row.driver_user_id != user_id:
            raise VehicleError(403, "Only the driver can move this vehicle")
        safe_position = _position(position)
        if position is not None and safe_position is None:
            raise VehicleError(422, "position must be three finite numbers")
        if safe_position is not None and row.position:
            from datetime import datetime, timezone
            updated = getattr(row, "updated_at", None)
            elapsed = 0.0
            if updated is not None:
                try:
                    aware = updated if updated.tzinfo is not None else updated.replace(tzinfo=timezone.utc)
                    elapsed = max(0.0, (datetime.now(timezone.utc) - aware).total_seconds())
                except Exception:
                    logger.warning("unexpected error in %s", "heartbeat", exc_info=True)
                    elapsed = 0.0
            if vehicle_rules.implies_teleport(row.position, safe_position, elapsed):
                raise VehicleError(422, "position jump implies impossible speed; vehicle movement rejected")
        if safe_position is not None:
            row.position = safe_position
        safe_yaw = normalize_yaw(yaw)
        if safe_yaw is not None:
            row.yaw = safe_yaw
    _repair(row)
    db.commit()
    db.refresh(row)
    return {"success": True, "session": payload(row, vid, user_id)}


def exit_vehicle(
    db: Session, vehicle_id: str, user_id: str, *,
    position: Any = None, yaw: Optional[float] = None, strict: bool = True,
) -> Dict[str, Any]:
    vid = normalize_vehicle_id(vehicle_id)
    row = _row(db, vid, create=False)
    if row is None:
        raise VehicleError(404, "No active session for that vehicle")
    _repair(row)
    occupants = _occupants(row)
    if user_id not in occupants:
        # A non-occupant cannot affect seats or the driver. Idempotent callers
        # (a disconnect after the seat was already swept) just read the state.
        if strict:
            raise VehicleError(403, "You are not in this vehicle")
        return {"success": True, "session": payload(row, vid, user_id)}
    was_driver = row.driver_user_id == user_id
    occupants.remove(user_id)
    if was_driver:
        # Persist the final transform where the driver stopped, then hand the
        # wheel to the next occupant if there is one.
        safe_position = _position(position)
        if safe_position is not None:
            row.position = safe_position
        safe_yaw = normalize_yaw(yaw)
        if safe_yaw is not None:
            row.yaw = safe_yaw
        row.driver_user_id = occupants[0] if occupants else None
        row.parked = not occupants
        if not occupants and row.position:
            # Auto-park: an emptied vehicle rests in a valid parking zone.
            snapped = vehicle_rules.nearest_parking(row.position)
            if snapped is not None:
                row.position = snapped
    row.occupants = occupants
    _repair(row)
    db.commit()
    db.refresh(row)
    return {"success": True, "session": payload(row, vid, user_id)}


def disconnect(db: Session, vehicle_id: str, user_id: str, *, position: Any = None, yaw: Optional[float] = None) -> Dict[str, Any]:
    """Disconnect recovery: same seat rules as a clean exit, but idempotent.

    A reconnect can arrive after the seat was already released (stale sweep or
    a second tab): that must restore the readable state, not raise.
    """
    return exit_vehicle(db, vehicle_id, user_id, position=position, yaw=yaw, strict=False)


def sweep_stale(db: Session, *, stale_seconds: float = vehicle_rules.STALE_HEARTBEAT_SECONDS) -> int:
    """Auto-park vehicles whose heartbeat went stale (driver disconnect/crash).

    A stale unparked row means nobody heartbeated recently: occupants are
    released and the vehicle parks where it stands (snapped to a valid zone).
    Returns how many vehicles were parked.
    """
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    parked_count = 0
    rows = db.query(database.VehicleSessions).filter_by(parked=False).all()
    for row in rows:
        updated = getattr(row, "updated_at", None)
        if updated is None:
            continue
        aware = updated if updated.tzinfo is not None else updated.replace(tzinfo=timezone.utc)
        if (now - aware).total_seconds() < stale_seconds:
            continue
        row.occupants = []
        row.driver_user_id = None
        row.parked = True
        if row.position:
            snapped = vehicle_rules.nearest_parking(row.position)
            if snapped is not None:
                row.position = snapped
        _repair(row)
        parked_count += 1
    if parked_count:
        db.commit()
    return parked_count


def list_shared(db: Session, user_id: str, *, active_only: bool = False) -> Dict[str, Any]:
    query = db.query(database.VehicleSessions)
    if active_only:
        query = query.filter(database.VehicleSessions.parked.is_(False))
    rows = query.order_by(database.VehicleSessions.updated_at.desc()).limit(100).all()
    return {"vehicles": [payload(row, row.vehicle_id, user_id) for row in rows]}
