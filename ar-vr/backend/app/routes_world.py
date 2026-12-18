"""World-state persistence endpoints (exploration, world simulation) extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import Depends, HTTPException, Request

from . import database
from .auth import get_current_user
from .gateway_helpers import _record_activity
from .routes_inventory_state import _normalize_visited_rooms
from .routes_social import _require_visit_context, _resolve_home_owner
from .routes_room import _bool_map, _npc_destinations, _venue_npc_state, _vehicle_state_payload, _world_row
from .schemas import WorldStateBody

from fastapi import APIRouter

router = APIRouter()

# ── Exploration/world simulation persistence ──────────────────────────────────

@router.get(
    "/api/world/state",
    tags=["world"],
    summary="Restore world state for the signed-in user or visited host",
)
def world_state_get(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    owner_id, visit = _resolve_home_owner(request, auth_user_id)
    db = database.get_db_session()
    try:
        state = db.query(database.WorldStates).filter_by(user_id=owner_id).first()
        if state is None:
            return {
                "saved": False, "visited_rooms": [], "weather": "clear",
                "time_of_day": 0.35, "season": "spring", "wind": 0.25,
                "door_states": {}, "window_states": {}, "vehicle_state": None,
                "npc_destinations": {}, "venue_npc_state": {},
                "visiting_host_id": visit.host_user_id if visit else None,
            }
        return {
            "saved": True,
            "visited_rooms": [str(room) for room in (state.visited_rooms or [])],
            "weather": state.weather or "clear",
            "time_of_day": float(state.time_of_day if state.time_of_day is not None else 0.35),
            "season": state.season or "spring",
            "wind": float(state.wind if state.wind is not None else 0.25),
            "door_states": _bool_map(state.door_states),
            "window_states": _bool_map(state.window_states),
            "vehicle_state": _vehicle_state_payload(getattr(state, "vehicle_state", None)),
            "npc_destinations": _npc_destinations(getattr(state, "npc_destinations", None)),
            "venue_npc_state": _venue_npc_state(getattr(state, "venue_npc_state", None)),
            "visiting_host_id": visit.host_user_id if visit else None,
        }
    finally:
        db.close()


@router.put(
    "/api/world/state",
    tags=["world"],
    summary="Save the signed-in user's exploration and weather state",
)
def world_state_put(
    state: WorldStateBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        db = database.get_db_session()
        try:
            row = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
            if row is None:
                return {
                    "success": True, "visited_rooms": [], "weather": "clear",
                    "time_of_day": 0.35, "season": "spring", "wind": 0.25,
                    "door_states": {}, "window_states": {}, "vehicle_state": None,
                    "npc_destinations": _npc_destinations(getattr(row, "npc_destinations", None)),
                    "venue_npc_state": _venue_npc_state(getattr(row, "venue_npc_state", None) if row else {}), "ignored": True,
                }
            return {
                "success": True,
                "visited_rooms": [str(room) for room in (row.visited_rooms or [])],
                "weather": row.weather or "clear",
                "time_of_day": float(row.time_of_day if row.time_of_day is not None else 0.35),
                "season": row.season or "spring",
                "wind": float(row.wind if row.wind is not None else 0.25),
                "door_states": _bool_map(row.door_states),
                "window_states": _bool_map(row.window_states),
                "vehicle_state": _vehicle_state_payload(getattr(row, "vehicle_state", None)),
                "npc_destinations": _npc_destinations(getattr(row, "npc_destinations", None)),
                "venue_npc_state": _venue_npc_state(getattr(row, "venue_npc_state", None)),
                "ignored": True,
            }
        finally:
            db.close()
    visited = _normalize_visited_rooms(state.visited_rooms)
    weather = state.weather or "clear"
    db = database.get_db_session()
    try:
        row = _world_row(db, auth_user_id)
        previous_rooms = set(row.visited_rooms or [])
        # Partial PUTs (e.g. venue_npc_state-only saves) must not reset
        # fields the caller did not send.
        if state.visited_rooms is not None:
            row.visited_rooms = visited
        if state.weather is not None:
            row.weather = weather
        if state.time_of_day is not None:
            row.time_of_day = state.time_of_day
        if state.season is not None:
            row.season = state.season
        if state.wind is not None:
            row.wind = state.wind
        if state.door_states is not None:
            row.door_states = _bool_map(state.door_states)
        if state.window_states is not None:
            row.window_states = _bool_map(state.window_states)
        if state.vehicle_state is not None:
            payload = _vehicle_state_payload(state.vehicle_state.model_dump(mode="json")) or {}
            payload["vehicle_id"] = "personal-cruiser"
            if payload.get("parked"):
                payload["speed"] = 0.0
            row.vehicle_state = payload
        if state.npc_destinations is not None:
            row.npc_destinations = _npc_destinations(state.npc_destinations)
        if state.venue_npc_state is not None:
            row.venue_npc_state = _venue_npc_state(state.venue_npc_state)
        db.commit()
        for room in visited:
            if room not in previous_rooms:
                _record_activity(
                    auth_user_id,
                    "room_discovered",
                    {"room_id": room},
                    db=db,
                    dedupe_key=f"room_discovered:{room}",
                )
        return {
            "success": True,
            "visited_rooms": visited if state.visited_rooms is not None else [str(r) for r in (row.visited_rooms or [])],
            "weather": weather if state.weather is not None else (row.weather or "clear"),
            "time_of_day": float(row.time_of_day), "season": row.season, "wind": float(row.wind),
            "door_states": _bool_map(row.door_states), "window_states": _bool_map(row.window_states),
            "vehicle_state": _vehicle_state_payload(getattr(row, "vehicle_state", None)),
            "npc_destinations": _npc_destinations(getattr(row, "npc_destinations", None)),
            "venue_npc_state": _venue_npc_state(getattr(row, "venue_npc_state", None)),
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save world state: {str(e)[:100]}") from e
    finally:
        db.close()


