"""Room interaction endpoints (doors, windows) extracted from main.py."""
from __future__ import annotations

import math
from typing import Any, Dict

from fastapi import Depends, HTTPException, Request

from . import database
from .auth import get_current_user
from .routes_social import _require_visit_context

from fastapi import APIRouter

router = APIRouter()

# ── Room interactions (persisted per user) ────────────────────────────────────

def _world_row(db: Any, user_id: str) -> Any:
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if row is None:
        row = database.WorldStates(user_id=user_id, visited_rooms=[], weather="clear")
        db.add(row)
    return row


def _bool_map(value: Any) -> Dict[str, bool]:
    if not isinstance(value, dict):
        return {}
    return {
        str(key): bool(item) for key, item in value.items()
        if isinstance(key, str) and len(key) <= 120 and isinstance(item, bool)
    }


def _npc_destinations(value: Any) -> Dict[str, str]:
    """Normalise the persisted npc_id -> venue posting map."""
    if not isinstance(value, dict):
        return {}
    clean: Dict[str, str] = {}
    for npc_id, destination_id in value.items():
        key = str(npc_id).strip()
        venue = str(destination_id).strip()
        if not key or not venue or len(key) > 80 or len(venue) > 80:
            continue
        clean[key] = venue
        if len(clean) >= 40:
            break
    return clean


def _venue_npc_state(value: Any) -> Dict[str, Any]:
    """Normalise per-user venue NPC snapshots: destination:npc -> agent state."""
    if not isinstance(value, dict):
        return {}
    clean: Dict[str, Any] = {}

    def _num(raw: Any) -> float | None:
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return None
        out = float(raw)
        return round(out, 3) if math.isfinite(out) and abs(out) <= 10_000 else None

    for key, entry in value.items():
        key_text = str(key).strip()
        if not key_text or len(key_text) > 120 or not isinstance(entry, dict):
            continue
        x_val, z_val = _num(entry.get("x")), _num(entry.get("z"))
        if x_val is None or z_val is None:
            continue
        target_raw = entry.get("target")
        target = None
        if isinstance(target_raw, (list, tuple)) and len(target_raw) == 2:
            tx, tz = _num(target_raw[0]), _num(target_raw[1])
            if tx is not None and tz is not None:
                target = [tx, tz]
        memories_raw = entry.get("memories") if isinstance(entry.get("memories"), list) else []
        memories = [str(m)[:160] for m in memories_raw[:6]]
        clean[key_text] = {
            "x": x_val, "z": z_val, "target": target,
            "greeted": bool(entry.get("greeted")), "memories": memories,
        }
        if len(clean) >= 200:
            break
    return clean


def _vehicle_state_payload(value: Any) -> Dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    raw_pos = value.get("position")
    if not isinstance(raw_pos, (list, tuple)) or len(raw_pos) != 3:
        return None
    try:
        pos = [round(float(raw_pos[0]), 4), round(float(raw_pos[1]), 4), round(float(raw_pos[2]), 4)]
        yaw = round(float(value.get("yaw", 0.0)), 6)
        speed = round(float(value.get("speed", 0.0)), 4)
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(n) or abs(n) > 5000 for n in [*pos, yaw, speed]):
        return None
    # The personal cruiser is user-owned; clamp to a safe world envelope and recover to dock when invalid.
    if abs(pos[0]) > 500 or abs(pos[2]) > 500:
        pos = [0.0, 0.0, 0.0]
        yaw = 0.0
        speed = 0.0
    vehicle_id = "personal-cruiser"
    parked = bool(value.get("parked", True))
    return {
        "vehicle_id": vehicle_id,
        "position": pos,
        "yaw": max(-math.pi * 4, min(math.pi * 4, yaw)),
        "speed": 0.0 if parked else max(-30.0, min(30.0, speed)),
        "parked": parked,
        "owner_scope": "user",
    }


def _mutate_world_map(user_id: str, field: str, key: str, action: str) -> Dict[str, Any]:
    if action not in ("open", "close", "toggle", "inspect"):
        raise HTTPException(status_code=422, detail="action must be open, close, toggle or inspect")
    db = database.get_db_session()
    try:
        row = _world_row(db, user_id)
        states = _bool_map(getattr(row, field, None))
        if action != "inspect":
            current = states.get(key, True)
            states[key] = not current if action == "toggle" else action == "open"
            setattr(row, field, states)
            db.commit()
        return {
            "success": True,
            "room_id": key,
            "field": field,
            "open": states.get(key, True),
            "states": states,
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update room state: {str(e)[:100]}")
    finally:
        db.close()


@router.post("/api/room/interact/{room_id}/{action}", tags=["room"], summary="Open, close or inspect a room's door")
def room_interact(room_id: str, action: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    return _mutate_world_map(auth_user_id, "door_states", room_id, action)


@router.post("/api/room/door/open/{from_room}/{to_room}", tags=["room"], summary="Open the door between two rooms")
def open_door(from_room: str, to_room: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    return _mutate_world_map(auth_user_id, "door_states", f"{from_room}:{to_room}", "open")


@router.post("/api/room/window/toggle/{room_id}", tags=["room"], summary="Toggle a room's window")
def toggle_window(room_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    return _mutate_world_map(auth_user_id, "window_states", room_id, "toggle")


