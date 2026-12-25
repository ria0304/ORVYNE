"""World-state persistence endpoints (exploration, world simulation) extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import database
from ..auth import get_current_user
from ..gateway_helpers import _record_activity
from ..schemas import WorldStateBody
from ..world import history as world_history
from ..world import simulation as world_simulation
from ..world import civilization as world_civilization
from ..world import society_layer as world_society
from ..world import city_development
from ..world import player_progression
from .inventory_state import _normalize_visited_rooms
from .room import _bool_map, _npc_destinations, _vehicle_state_payload, _venue_npc_state, _world_row
from .social import _require_visit_context, _resolve_home_owner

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
        # Refresh the living world first: time, season, weather and events are
        # derived from the server-anchored clock, even after long absences.
        simulation = world_simulation.WorldSimulation(db, owner_id)
        sim_state = simulation.snapshot()
        db.commit()
        state = db.query(database.WorldStates).filter_by(user_id=owner_id).first()
        if state is None:
            return {
                "saved": False, "visited_rooms": [], "weather": sim_state["weather"],
                "time_of_day": sim_state["time_of_day"], "season": sim_state["season"], "wind": 0.25,
                "door_states": {}, "window_states": {}, "vehicle_state": None,
                "npc_destinations": {}, "venue_npc_state": {},
                "simulation": sim_state,
                "visiting_host_id": visit.host_user_id if visit else None,
            }
        return {
            "saved": True,
            "visited_rooms": [str(room) for room in (state.visited_rooms or [])],
            "weather": sim_state["weather"],
            "time_of_day": sim_state["time_of_day"],
            "season": sim_state["season"],
            "wind": float(state.wind if state.wind is not None else 0.25),
            "door_states": _bool_map(state.door_states),
            "window_states": _bool_map(state.window_states),
            "vehicle_state": _vehicle_state_payload(getattr(state, "vehicle_state", None)),
            "npc_destinations": _npc_destinations(getattr(state, "npc_destinations", None)),
            "venue_npc_state": _venue_npc_state(getattr(state, "venue_npc_state", None)),
            "simulation": sim_state,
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
        tracked_slices = ("door_states", "window_states", "vehicle_state", "npc_destinations", "venue_npc_state")
        previous_world = {key: dict(getattr(row, key) or {}) for key in tracked_slices}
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
        # Record durable history for every changed world slice in the same
        # transaction as the write: a restart between the save and a later
        # outbox write used to lose these changes silently.
        for key in tracked_slices:
            new_value = dict(getattr(row, key) or {})
            if new_value == previous_world[key]:
                continue
            world_history.enqueue_world_change(
                db,
                auth_user_id,
                "object",
                {key: new_value},
                {key: previous_world[key]},
                changed_by=auth_user_id,
                reason=f"world save: {key}",
            )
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
        # The world keeps evolving after this save; never clobber a value the
        # player just pinned within the same weather segment.
        simulation = world_simulation.WorldSimulation(db, auth_user_id)
        sim_state = simulation.snapshot()
        db.commit()
        return {
            "success": True,
            "visited_rooms": visited if state.visited_rooms is not None else [str(r) for r in (row.visited_rooms or [])],
            "weather": sim_state["weather"],
            "time_of_day": sim_state["time_of_day"], "season": sim_state["season"], "wind": float(row.wind),
            "simulation": sim_state,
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

@router.get(
    "/api/world/event",
    tags=["world"],
    summary="The current living-world event and whether you joined it",
)
def world_event_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return world_simulation.world_event_status(db, auth_user_id)
    finally:
        db.close()


@router.post(
    "/api/world/event/join",
    tags=["world"],
    summary="Join the running world event (rewarded once)",
)
def world_event_join(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = world_simulation.join_world_event(db, auth_user_id)
        if not result.get("joined"):
            raise HTTPException(status_code=409, detail="No world event is running right now")
        if not result.get("replayed"):
            from ..game.events import _grant_coins

            event_id = str(result["event"]["id"])
            reward = _grant_coins(
                db, auth_user_id, 15,
                f"world-event:{event_id}:coins",
                f"World event participation · {event_id}",
            )
            _record_activity(
                auth_user_id,
                "destination_activity_completed",
                {"activity": f"world-event:{event_id}", "event_type": result["event"].get("type")},
                db=db,
                dedupe_key=f"world-event:{event_id}",
            )
            db.commit()
            result["reward_credits"] = reward
        return result
    finally:
        db.close()


@router.get(
    "/api/world/history",
    tags=["world"],
    summary="Durable history of world changes (newest first)",
)
def world_history_get(
    limit: int = 50,
    change_type: str | None = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        changes = world_history.query_timeline(
            db, auth_user_id, limit=limit, change_type=change_type,
        )
        return {"changes": changes, "count": len(changes)}
    finally:
        db.close()


@router.get(
    "/api/world/offline-summary",
    tags=["world"],
    summary="While-you-were-away digest of recorded world changes",
)
def world_offline_summary_get(
    limit: int = 10,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return world_history.offline_summary(db, auth_user_id, limit=limit)
    finally:
        db.close()


@router.get(
    "/api/world/snapshots/{state_key}",
    tags=["world"],
    summary="Latest checksummed snapshot of one world-state slice",
)
def world_snapshot_get(
    state_key: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        snapshot = world_history.latest_snapshot(db, auth_user_id, state_key[:128])
        if snapshot is None:
            raise HTTPException(status_code=404, detail="No snapshot recorded for this state key")
        return {"snapshot": snapshot}
    finally:
        db.close()


@router.get(
    "/api/world/recovery",
    tags=["world"],
    summary="Audit snapshot replay and world-state consistency",
)
def world_recovery_get(
    state_key: str = "environment",
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        report = world_history.recovery_report(db, auth_user_id, state_key[:128])
        report.pop("snapshot_row", None)
        return report
    finally:
        db.close()


@router.post(
    "/api/world/recovery/restore",
    tags=["world"],
    summary="Restore world state from the latest valid snapshot plus history",
)
def world_recovery_restore(
    state_key: str = "environment",
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return world_history.restore_world_state(db, auth_user_id, state_key[:128])
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        db.close()


@router.get(
    "/api/world/checkpoint",
    tags=["world"],
    summary="Server-authoritative world checkpoint for recovery/resume",
)
def world_checkpoint_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        state = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        checkpoint = {
            "user_id": auth_user_id,
            "world_state_version": int(getattr(state, "world_state_version", 0) or 0) if state else 0,
            "snapshot_kind": getattr(state, "world_state_snapshot", "incremental") if state else "incremental",
            "last_snapshot_at": state.world_state_last_snapshot_at.isoformat() if state and state.world_state_last_snapshot_at else None,
            "current_room": getattr(db.query(database.PlayerState).filter_by(user_id=auth_user_id).first(), "current_room", None),
            "weather": getattr(state, "weather", None) if state else None,
            "season": getattr(state, "season", None) if state else None,
            "time_of_day": float(state.time_of_day) if state and state.time_of_day is not None else None,
        }
        overview = {
            "city": city_development.city_overview(db),
            "civilization": world_civilization.civilization_overview(db),
            "society": world_society.society_layer_overview(db),
            "progression": player_progression.progression_payload(db, auth_user_id),
        }
        return {"checkpoint": checkpoint, "overview": overview}
    finally:
        db.close()
