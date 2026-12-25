"""Living-world API endpoints (world events, environment, infrastructure,
economy, transit and world memory). Mounted under /api/world so they stay in
the core walk_lane feature surface.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import database, permissions
from ..auth import get_current_user
from ..gateway_helpers import _is_admin_user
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
    trip_id: str | None = None
    day_index: int | None = None
    day: int | None = None


def _require_proposal_tally_auth(db: Any, auth_user_id: str, proposal_id: str) -> None:
    if _is_admin_user(auth_user_id) or permissions.user_is_admin(db, auth_user_id):
        return
    proposal = db.query(database.CommunityProposals).filter_by(proposal_id=proposal_id).first()
    if proposal is not None:
        membership = db.query(database.CommunityMembers).filter_by(
            community_id=proposal.community_id,
            user_id=auth_user_id,
            status="active",
        ).first()
        if membership is not None and membership.role in ("owner", "moderator"):
            return
    raise HTTPException(
        status_code=403,
        detail="Administrator or community governance authorization required",
    )


def _translate(exc: BaseException) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


def _payload_from(exc: BaseException) -> HTTPException:
    if isinstance(exc, HTTPException):
        raise exc
    raise _translate(exc)


def _timeline_payload(row: Any) -> Dict[str, Any]:
    return {
        "event_id": row.event_id,
        "event_type": row.event_type,
        "title": row.title,
        "description": row.description,
        "season": row.season,
        "day_index": row.day_index,
        "destination_id": row.destination_id,
        "actor_user_id": row.actor_user_id,
    }


def _destination_history_payload(row: Any) -> Dict[str, Any]:
    return {
        "destination_id": row.destination_id,
        "user_id": row.user_id,
        "change_type": row.change_type,
        "reason": row.reason,
    }


def _building_history_payload(row: Any) -> Dict[str, Any]:
    return {
        "building_id": row.building_id,
        "user_id": row.user_id,
        "change_type": row.change_type,
        "description": row.description,
    }


# ── World events ─────────────────────────────────────────────────────────────


@router.get("/api/world/living/events", tags=["world"])
def living_events_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"events": living_world.events.list_world_events(db)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/events", tags=["world"])
def living_events_create(body: WorldEventCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = living_world.events.create_world_event(
            db, user_id=auth_user_id, event_type=body.event_type, title=body.title,
            description=body.description or None, target_destination=body.target_destination,
            max_participants=body.max_participants, start_hour=body.start_hour,
            duration_hours=body.duration_hours, season=body.season,
            day_index_within_season=body.day_index_within_season,
        )
        return {"event": result}
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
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
        db.commit()
        db.close()


@router.post("/api/world/living/events/{event_id}/register", tags=["world"])
def living_event_register(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.events.register_for_event(db, auth_user_id, event_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/events/{event_id}/attendance", tags=["world"])
def living_event_attendance(event_id: str, body: EventAttendanceBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        living_world.events.set_event_registration_attendance(
            db, auth_user_id, event_id, attended=body.attended, quality=body.quality,
        )
        return {"ok": True}
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/events/{event_id}/claim-reward", tags=["world"])
def living_event_claim_reward(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.events.claim_world_event_reward(db, auth_user_id, event_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.get("/api/world/living/events/{event_id}/registrations", tags=["world"])
def living_event_registrations(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"registrations": living_world.events.list_event_registrations(db, event_id=event_id)}
    finally:
        db.commit()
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
        db.commit()
        db.close()


@router.post("/api/world/living/environment/advance", tags=["world"])
def living_environment_advance(body: EnvironmentAdvanceBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.environment.advance_environment(db, body.day)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/environment/cleanup", tags=["world"])
def living_environment_cleanup(body: EnvironmentCleanupBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.environment.cleanup_environment(db, auth_user_id, body.destination_id, cost=body.cost)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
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
            "timeline": [_timeline_payload(row) for row in timeline],
            "destinations": [_destination_history_payload(row) for row in destination_history],
            "buildings": [_building_history_payload(row) for row in building_history],
            "milestones": [
                {
                    "milestone_id": row.milestone_id,
                    "title": row.title,
                    "category": row.category,
                    "achieved_by": row.achieved_by,
                }
                for row in milestones
            ],
        }
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/buildings", tags=["world"])
def living_buildings_create(body: BuildingCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.infrastructure.construct_public_building(
            db, auth_user_id, building_id=body.building_id,
            destination_id=body.destination_id, cost=body.cost,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.get("/api/world/living/buildings", tags=["world"])
def living_buildings_list() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.BuildingHistory).all()
        return {"buildings": [_building_history_payload(row) for row in rows]}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/projects", tags=["world"])
def living_projects_create(body: ProjectCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.infrastructure.create_community_project(
            db, auth_user_id, project_id=body.project_id, project_name=body.project_name,
            objective=body.objective or None, target_amount=body.target_amount,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/projects/{project_id}/contribute", tags=["world"])
def living_project_contribute(project_id: str, body: ProjectContributeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.infrastructure.contribute_to_project(db, auth_user_id, project_id=project_id, amount=body.amount)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/proposals/{proposal_id}/vote", tags=["world"])
def living_proposal_vote(proposal_id: str, body: VoteBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.infrastructure.cast_community_vote(db, auth_user_id, proposal_id=proposal_id, vote=body.vote)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/proposals/{proposal_id}/tally", tags=["world"])
def living_proposal_tally(proposal_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        _require_proposal_tally_auth(db, auth_user_id, proposal_id)
        return living_world.infrastructure.tally_proposal(db, proposal_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


# ── Economy / property / transit ─────────────────────────────────────────────


@router.get("/api/world/living/properties", tags=["world"])
def living_properties_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"properties": living_world.economy.list_properties(db, user_id=auth_user_id)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/properties/{property_id}/acquire", tags=["world"])
def living_property_acquire(property_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.economy.acquire_property(db, auth_user_id, property_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.get("/api/world/living/transit", tags=["world"])
def living_transit_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        living_world.transit.seed_transit(db)
        return {"lines": living_world.transit.list_transit_lines(db), "stations": living_world.transit.list_transit_stations(db)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/transit/rides", tags=["world"])
def living_transit_ride(body: TransitRideBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_world.transit.ride_transit(
            db, auth_user_id, body.line_id, body.from_station, body.to_station,
            trip_id=body.trip_id, day_index=body.day_index, day=body.day,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()
