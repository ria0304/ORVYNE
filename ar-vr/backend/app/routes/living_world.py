"""Living-world API endpoints (world events, environment, infrastructure,
economy, transit and world memory). Mounted under /api/world so they stay in
the core walk_lane feature surface.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel

from .. import database, mall, permissions
from ..auth import get_current_user
from ..gateway_helpers import _is_admin_user
from ..world.living import core
from ..world.living import services as living_services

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
        return {"events": living_services.events.list_world_events(db)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/events", tags=["world"])
def living_events_create(body: WorldEventCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = living_services.events.create_world_event(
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
        event = living_services.events.get_world_event(db, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="Unknown world event")
        return {"event": living_services.events._event_payload(event)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/events/{event_id}/register", tags=["world"])
def living_event_register(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_services.events.register_for_event(db, auth_user_id, event_id)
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
        living_services.events.set_event_registration_attendance(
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
        return living_services.events.claim_world_event_reward(db, auth_user_id, event_id)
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
        return {"registrations": living_services.events.list_event_registrations(db, event_id=event_id)}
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
        return living_services.environment.advance_environment(db, body.day)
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
        return living_services.environment.cleanup_environment(db, auth_user_id, body.destination_id, cost=body.cost)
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
        return living_services.infrastructure.construct_public_building(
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
        return living_services.infrastructure.create_community_project(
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
        return living_services.infrastructure.contribute_to_project(db, auth_user_id, project_id=project_id, amount=body.amount)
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
        return living_services.infrastructure.cast_community_vote(db, auth_user_id, proposal_id=proposal_id, vote=body.vote)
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
        return living_services.infrastructure.tally_proposal(db, proposal_id)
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
        return {"properties": living_services.economy.list_properties(db, user_id=auth_user_id)}
    finally:
        db.commit()
        db.close()


@router.get("/api/world/living/land-parcels", tags=["world"])
def living_land_parcels_list(auth_user_id: str = Depends(get_current_user), location_type: str = Query(default=None)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"parcels": living_services.economy.list_land_parcels(db, user_id=auth_user_id, location_type=location_type)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/properties/{property_id}/acquire", tags=["world"])
def living_property_acquire(property_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = living_services.economy.acquire_property(db, auth_user_id, property_id)
        db.commit()
        return result
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise _payload_from(exc) from exc
    finally:
        db.close()


@router.post("/api/world/living/land", tags=["world"])
def living_land_create(
    auth_user_id: str = Depends(get_current_user),
    location_type: str = Query(...),
    description: str = Query(default=""),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        import uuid
        property_id = f"land:{uuid.uuid4().hex[:12]}"
        # Check if user already has land of this type
        existing = db.query(database.PropertyValue).filter_by(
            user_id=auth_user_id, location_type=location_type
        ).first()
        if existing is not None:
            raise LookupError(f"user already has {location_type} land")
        # Seed initial value based on location type
        base_values = {
            "residential": 5000, "commercial": 8000, "industrial": 3000,
            "cultural": 6000, "recreational": 4000, "agricultural": 2000, "mixed": 7000,
        }
        row = database.PropertyValue(
            property_id=property_id,
            user_id=auth_user_id,
            location_type=location_type,
            current_value=base_values.get(location_type, 5000),
            market_demand=0.5,
        )
        db.add(row)
        db.flush()
        core.record_player_impact(
            db, user_id=auth_user_id, action_type="land_acquire", target_id=property_id,
            target_type="land", effect_on="economy",
            effect_description=f"created {location_type} land parcel",
        )
        core.record_timeline(
            db,
            event_id=f"timeline:{property_id}",
            event_type="player",
            title=f"Land acquired: {property_id}",
            day_index=0,
            actor_user_id=auth_user_id,
            metadata={"source": "property", "property_id": property_id, "location_type": location_type},
        )
        db.flush()
        return {"property_id": property_id, "location_type": location_type, "initial_value": row.current_value, "message": f"Created {location_type} land parcel"}
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/world/living/properties/{property_id}/release", tags=["world"])
def living_land_release(property_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.PropertyValue).filter_by(property_id=property_id).first()
        if row is None:
            raise LookupError(f"unknown property: {property_id}")
        if row.user_id != auth_user_id:
            raise LookupError(f"property not owned by {auth_user_id}")
        # Return to market - reset owner, keep history and value
        row.user_id = None
        row.last_sold = None
        core.record_player_impact(
            db, user_id=auth_user_id, action_type="land_release", target_id=property_id,
            target_type="land", effect_on="economy",
            effect_description=f"released land parcel {property_id} back to market",
        )
        core.record_timeline(
            db,
            event_id=f"timeline:{property_id}_release",
            event_type="player",
            title=f"Land released: {property_id}",
            day_index=0,
            actor_user_id=auth_user_id,
            metadata={"source": "property", "property_id": property_id},
        )
        db.flush()
        return {"property_id": property_id, "message": f"Released {property_id} back to market"}
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/world/living/properties/{property_id}/transfer", tags=["world"])
def living_land_transfer(
    property_id: str,
    target_user_id: str = Query(...),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.PropertyValue).filter_by(property_id=property_id).first()
        if row is None:
            raise LookupError(f"unknown property: {property_id}")
        if row.user_id != auth_user_id:
            raise LookupError(f"property not owned by {auth_user_id}")
        # Check target user can acquire
        target_row = db.query(database.PropertyValue).filter_by(user_id=target_user_id, location_type=row.location_type).first()
        if target_row is not None and target_row.user_id == target_user_id:
            raise LookupError(f"target user already has {row.location_type} land")
        # Apply credit delta to seller
        price = int(row.current_value or 0)
        mall.apply_credit_delta(
            db, auth_user_id, amount=-price, kind="land_transfer",
            description=f"Transferred property {property_id}",
            idempotency_key=f"land_transfer:{property_id}:{auth_user_id}",
            commit=False,
        )
        # Apply credit delta to buyer
        mall.apply_credit_delta(
            db, target_user_id, amount=price, kind="land_transfer",
            description=f"Purchased property {property_id} from {auth_user_id}",
            idempotency_key=f"land_transfer:{property_id}:{target_user_id}",
            commit=False,
        )
        # Transfer ownership
        row.user_id = target_user_id
        row.last_sold = datetime.now()
        history = row.sale_history if isinstance(row.sale_history, list) else []
        history.append({"price": int(price or 0), "buyer": target_user_id, "sold_at": datetime.now().isoformat(), "from": auth_user_id})
        row.sale_history = history
        row.market_demand = min(1.0, float(row.market_demand or 0.0) + 0.1)
        core.record_player_impact(
            db, user_id=auth_user_id, action_type="land_transfer", target_id=property_id,
            target_type="land", effect_on="economy",
            effect_description=f"transferred property {property_id} to {target_user_id}",
        )
        core.record_player_impact(
            db, user_id=target_user_id, action_type="land_transfer", target_id=property_id,
            target_type="land", effect_on="economy",
            effect_description=f"acquired property {property_id} from {auth_user_id}",
        )
        core.record_timeline(
            db,
            event_id=f"timeline:{property_id}_transfer",
            event_type="player",
            title=f"Land transferred: {property_id}",
            day_index=0,
            actor_user_id=auth_user_id,
            metadata={"source": "property", "property_id": property_id, "from": auth_user_id, "to": target_user_id},
        )
        db.flush()
        return {
            "property_id": property_id,
            "from": auth_user_id,
            "to": target_user_id,
            "price": price,
            "message": f"Transferred {property_id} from {auth_user_id} to {target_user_id}",
        }
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ── Public services ─────────────────────────────────────────────────────────────


@router.get("/api/world/living/utilities", tags=["world"])
def living_utilities_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"services": living_services.services.list_utilities(db, user_id=auth_user_id)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/utilities/{utility_type}/install", tags=["world"])
def living_utility_install(
    utility_type: str = Path(...),
    auth_user_id: str = Depends(get_current_user),
    destination_id: str = Query(default=""),
    cost: int = Query(default=100),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_services.services.install_utility(
            db, auth_user_id, utility_type=utility_type, destination_id=destination_id, cost=cost,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/healthcare/provide", tags=["world"])
def living_healthcare_provide(
    auth_user_id: str = Depends(get_current_user),
    destination_id: str = Query(default=""),
    service_type: str = Query(default="general"),
    cost: int = Query(default=50),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_services.services.provide_healthcare(
            db, auth_user_id, destination_id=destination_id, service_type=service_type, cost=cost,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/education/enrol", tags=["world"])
def living_education_enrol(
    auth_user_id: str = Depends(get_current_user),
    destination_id: str = Query(default=""),
    program: str = Query(...),
    cost: int = Query(default=80),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_services.services.enroll_education(
            db, auth_user_id, destination_id=destination_id, program=program, cost=cost,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _payload_from(exc) from exc
    finally:
        db.commit()
        db.close()


@router.get("/api/world/living/governance", tags=["world"])
def living_governance_overview(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_services.services.city_governance_overview(db)
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/transit", tags=["world"])
def living_transit_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        living_services.transit.seed_transit(db)
        return {"lines": living_services.transit.list_transit_lines(db), "stations": living_services.transit.list_transit_stations(db)}
    finally:
        db.commit()
        db.close()


@router.post("/api/world/living/transit/rides", tags=["world"])
def living_transit_ride(body: TransitRideBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return living_services.transit.ride_transit(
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
