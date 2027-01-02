"""Dynamic city development API: districts, buildings, projects and funding."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import database
from ..auth import get_current_user
from ..world import city_development
from ..world.urban import observability

router = APIRouter()


class CityProjectCreateBody(BaseModel):
    district_id: str
    name: str
    project_type: str = "civic"
    description: str = ""
    required_progress: int | None = None
    required_credits: int | None = None


class CityProjectContributeBody(BaseModel):
    amount: int


class CityBuildingLifecycleBody(BaseModel):
    # Optimistic concurrency: when supplied, the write only applies if the
    # building is still at this geometry revision (else 409).
    expected_revision: int | None = None

class ZoneSettingBody(BaseModel):
    zone: str


def _translate(exc: BaseException) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


@router.get("/api/world/city/overview", tags=["world"])
def city_overview() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return city_development.city_overview(db)
    finally:
        db.close()


@router.get("/api/world/city/metrics", tags=["world"])
def city_metrics(
    days: int = Query(30, ge=1, le=365),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.SessionLocal()
    try:
        return observability.simulation_metrics(db, days=days)
    finally:
        db.close()


@router.get("/api/world/city/districts", tags=["world"])
def city_districts() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"districts": city_development.list_districts(db)}
    finally:
        db.close()



def city_district_detail(district_id: str) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return city_development.get_district(db, district_id)
    except Exception as exc:
        raise _translate(exc) from exc
    finally:
        db.close()


@router.get("/api/world/city/buildings", tags=["world"])
def city_buildings(
    district_id: str | None = Query(default=None),
    destination_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {
            "buildings": city_development.list_buildings(
                db, district_id=district_id, destination_id=destination_id, status=status,
            )
        }
    finally:
        db.close()


@router.get("/api/world/city/projects", tags=["world"])
def city_projects(
    district_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    include_completed: bool = Query(default=True),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {
            "projects": city_development.list_projects(
                db, district_id=district_id, status=status,
                include_completed=include_completed,
            )
        }
    finally:
        db.close()


@router.post("/api/world/city/projects", tags=["world"])
def city_project_create(body: CityProjectCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = city_development.propose_city_project(
            db,
            auth_user_id,
            district_id=body.district_id,
            name=body.name,
            project_type=body.project_type,
            description=body.description,
            required_progress=body.required_progress,
            required_credits=body.required_credits,
        )
        from ..world import navigation_graph

        nav = navigation_graph.sync_navigation_graph(db)
        db.commit()
        result["navigation_revision"] = nav["revision"]
        return result
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/world/city/projects/{project_id}/contribute", tags=["world"])
def city_project_contribute(
    project_id: str,
    body: CityProjectContributeBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = city_development.contribute_to_city_project(db, auth_user_id, project_id, body.amount)
        # The service only flushes and moves credits with commit=False; the HTTP
        # boundary owns the commit. A completed project also changes geometry, so
        # refresh the shared navigation graph in the same transaction.
        from ..world import navigation_graph

        navigation = navigation_graph.sync_navigation_graph(db)
        db.commit()
        if isinstance(result, dict):
            result["navigation_revision"] = navigation.get("revision")
        return result
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _lifecycle_response(db, call) -> Dict[str, Any]:
    """Run a building-lifecycle service call, sync nav, and commit atomically.

    Lifecycle writes change geometry/collision, so the shared navigation graph
    is refreshed in the same transaction. Stale revisions map to 409 and
    ownership failures to 403; domain errors reuse the city error translator.
    """
    try:
        result = call()
        from ..world import navigation_graph

        navigation = navigation_graph.sync_navigation_graph(db)
        db.commit()
        if isinstance(result, dict):
            result["navigation_revision"] = navigation.get("revision")
        return result
    except city_development.RevisionConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except HTTPException:
        db.rollback()
        raise
    except (LookupError, ValueError) as exc:
        db.rollback()
        raise _translate(exc) from exc
    except Exception:
        db.rollback()
        raise


@router.post("/api/world/city/buildings/{building_id}/upgrade", tags=["world"])
def city_building_upgrade(
    building_id: str,
    body: CityBuildingLifecycleBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _lifecycle_response(
            db,
            lambda: city_development.upgrade_building(
                db, auth_user_id, building_id, expected_revision=body.expected_revision,
            ),
        )
    finally:
        db.close()


@router.post("/api/world/city/buildings/{building_id}/demolish", tags=["world"])
def city_building_demolish(
    building_id: str,
    body: CityBuildingLifecycleBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _lifecycle_response(
            db,
            lambda: city_development.demolish_building(
                db, auth_user_id, building_id, expected_revision=body.expected_revision,
            ),
        )
    finally:
        db.close()


@router.post("/api/world/city/buildings/{building_id}/rebuild", tags=["world"])
def city_building_rebuild(
    building_id: str,
    body: CityBuildingLifecycleBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _lifecycle_response(
            db,
            lambda: city_development.rebuild_building(
                db, auth_user_id, building_id, expected_revision=body.expected_revision,
            ),
        )
    finally:
        db.close()


@router.post("/api/world/city/districts/{district_id}/zone", tags=["world"])
def set_district_zone(district_id: str, body: ZoneSettingBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        from ..world.city_development import _zone_effects
        district = city_development._find_district(db, district_id)
        if district is None:
            raise LookupError(f"unknown city district: {district_id}")
        valid_zones = ("downtown", "industrial", "cultural", "residential_suburb", "waterfront", "garden", "mixed_zone")
        if body.zone not in valid_zones:
            raise ValueError(f"invalid zone: {body.zone}, valid: {valid_zones}")
        district.zone_type = body.zone
        db.commit()
        zone_effects = _zone_effects(district)
        return {
            "district_id": district.district_id,
            "zone_type": district.zone_type,
            "name": district.name,
            "message": f"District zone set to {body.zone}",
            "growth_bonus": zone_effects["growth_bonus"],
            "attractiveness_bonus": zone_effects["attractiveness_bonus"],
            "land_value_multiplier": zone_effects["land_value_multiplier"],
        }
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
