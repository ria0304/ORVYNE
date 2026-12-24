"""Living-world API endpoints (world events, environment, infrastructure,
economy, transit and world memory). Mounted under /api/world so they stay in
the core walk_lane feature surface.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import database
from ..auth import get_current_user
from ..world import living as living_world

router = APIRouter()


class WorldEventCreateBody(BaseModel):
    event_type: str
    title: str
    description: str = ""
    target_destination: str | None = None
    max_participants: int | None = None
    start_hour: int | None = None
    duration_hours: int | None = None
    season: str | None = None
    day_index_within_season: int | None = None


class EventAttendanceBody(BaseModel):
    attended: bool = True
    quality: str | None = None


class EnvironmentAdvanceBody(BaseModel):
    day: int


class EnvironmentCleanupBody(BaseModel):
    destination_id: str
    cost: int = 5


class BuildingCreateBody(BaseModel):
    building_id: str
    destination_id: str
    cost: int = 100


class ProjectCreateBody(BaseModel):
    project_id: str
    project_name: str
    objective: str = ""
    target_amount: int


class ProjectContributeBody(BaseModel):
    amount: int


class VoteBody(BaseModel):
    vote: str


class TransitRideBody(BaseModel):
    line_id: str
    from_station: str
    to_station: str


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


def _run(call: Any) -> Any:
    try:
        return call()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _error(exc) from exc


# ── World events ─────────────────────────────────────────────────────────────


@router.get("/api/world/living/events", tags=["world"])
def living_events_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"events": living_world.events.list_world_events(db, running_only=False)}
    finally:
        db.close()


@router.post("/api/world/living/events", tags=["world"])
def living_events_create(body: WorldEventCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.events.create_world_event(
            db, user_id=auth_user_id, event_type=body.event_type,
            title=body.title, description=body.description or None,
            target_destination=body.target_destination,
            max_participants=body.max_participants,
            start_hour=body.start_hour, duration_hours=body.duration_hours,
            season=body.season, day_index_within_season=body.day_index_within_season,
        ))
    finally:
        db.close()


@router.get("/api/world/living/events/{event_id}", tags=["world"])
def living_event_get(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        event = living_world.events.get_world_event(db, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="Unknown world event")
        return {"event": living_world.events._event_payload(event)}
    finally:
        db.close()


@router.post("/api/world/living/events/{event_id}/register", tags=["world"])
def living_event_register(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.events.register_for_event(db, auth_user_id, event_id))
    finally:
        db.close()


@router.post("/api/world/living/events/{event_id}/attendance", tags=["world"])
def living_event_attendance(event_id: str, body: EventAttendanceBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        living_world.events.set_event_registration_attendance(
            db, auth_user_id, event_id, attended=body.attended, quality=body.quality,
        )
        return {"ok": True}
    finally:
        db.close()


@router.post("/api/world/living/events/{event_id}/claim-reward", tags=["world"])
def living_event_claim_reward(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.events.claim_world_event_reward(db, auth_user_id, event_id))
    finally:
        db.close()


@router.get("/api/world/living/events/{event_id}/registrations", tags=["world"])
def living_event_registrations(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"registrations": living_world.events.list_event_registrations(db, event_id=event_id)}
    finally:
        db.close()


# ── Environment ─────────────────────────────────────────────────────────────


@router.get("/api/world/living/environment/destinations", tags=["world"])
def living_environment_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.EnvironmentalState).all()
        return {"destinations": [
            {
                "destination_id": row.destination_id,
                "season": row.season,
                "weather": row.weather,
                "vegetation_density": float(row.vegetation_density or 0.0),
                "litter_level": float(row.litter_level or 0.0),
                "pollution_index": float(row.pollution_index or 0.0),
                "snow_depth": float(row.snow_depth or 0.0),
            }
            for row in rows
        ]}
    finally:
        db.close()


@router.post("/api/world/living/environment/advance", tags=["world"])
def living_environment_advance(body: EnvironmentAdvanceBody) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.environment.advance_environment(db, body.day))
    finally:
        db.close()


@router.post("/api/world/living/environment/cleanup", tags=["world"])
def living_environment_cleanup(body: EnvironmentCleanupBody) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.environment.cleanup_environment(db, body.destination_id, cost=body.cost))
    finally:
        db.close()


# ── World memory / infrastructure ───────────────────────────────────────────


@router.get("/api/world/living/memory", tags=["world"])
def living_memory(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        timeline = db.query(database.WorldTimelineEntry).order_by(database.WorldTimelineEntry.day_index.desc()).all()
        destination_history = db.query(database.DestinationHistory).order_by(database.DestinationHistory.changed_at.desc()).all()
        building_history = db.query(database.BuildingHistory).order_by(database.BuildingHistory.constructed_at.desc()).all()
        milestones = db.query(database.WorldMilestone).all()
        return {
            "timeline": [core_payload(row) for row in timeline],
            "destinations": [core_payload(row) for row in destination_history],
            "buildings": [core_payload(row) for row in building_history],
            "milestones": [core_payload(row) for row in milestones],
        }
    finally:
        db.close()


def core_payload(row: Any) -> Dict[str, Any]:
    return {
        "id": row.id,
        "title": getattr(row, "title", None) or getattr(row, "project_name", None) or getattr(row, "destination_id", None),
        "event_type": getattr(row, "event_type", None) or getattr(row, "change_type", None) or getattr(row, "category", None),
    }


@router.post("/api/world/living/buildings", tags=["world"])
def living_buildings_create(body: BuildingCreateBody) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.infrastructure.construct_public_building(
            db, body.building_id if False else "player", building_id=body.building_id,
            destination_id=body.destination_id, cost=body.cost,
        ))
    finally:
        db.close()


@router.get("/api/world/living/buildings", tags=["world"])
def living_buildings_list() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.BuildingHistory).all()
        return {"buildings": [core_payload(row) for row in rows]}
    finally:
        db.close()


@router.post("/api/world/living/projects", tags=["world"])
def living_projects_create(body: ProjectCreateBody) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.infrastructure.create_community_project(
            db, "player", project_id=body.project_id, project_name=body.project_name,
            objective=body.objective or None, target_amount=body.target_amount,
        ))
    finally:
        db.close()


@router.post("/api/world/living/projects/{project_id}/contribute", tags=["world"])
def living_project_contribute(project_id: str, body: ProjectContributeBody) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.infrastructure.contribute_to_project(db, "player", project_id=project_id, amount=body.amount))
    finally:
        db.close()


@router.post("/api/world/living/proposals/{proposal_id}/vote", tags=["world"])
def living_proposal_vote(proposal_id: str, body: VoteBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.infrastructure.cast_community_vote(db, auth_user_id, proposal_id=proposal_id, vote=body.vote))
    finally:
        db.close()


@router.post("/api/world/living/proposals/{proposal_id}/tally", tags=["world"])
def living_proposal_tally(proposal_id: str) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.infrastructure.tally_proposal(db, proposal_id))
    finally:
        db.close()


# ── Economy / property / transit ─────────────────────────────────────────────


@router.get("/api/world/living/properties", tags=["world"])
def living_properties_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"properties": living_world.economy.list_properties(db, user_id=auth_user_id)}
    finally:
        db.close()


@router.post("/api/world/living/properties/{property_id}/acquire", tags=["world"])
def living_property_acquire(property_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.economy.acquire_property(db, auth_user_id, property_id))
    finally:
        db.close()


@router.get("/api/world/living/transit", tags=["world"])
def living_transit_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        _run(lambda: living_world.transit.seed_transit(db))
        return {"lines": living_world.transit.list_transit_lines(db), "stations": living_world.transit.list_transit_stations(db)}
    finally:
        db.close()


@router.post("/api/world/living/transit/rides", tags=["world"])
def living_transit_ride(body: TransitRideBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _run(lambda: living_world.transit.ride_transit(db, auth_user_id, body.line_id, body.from_station, body.to_station))
    finally:
        db.close()
