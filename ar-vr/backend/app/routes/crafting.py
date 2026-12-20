"""Resource collection, crafting and progression endpoints extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ..services import crafting_service
from ...app import database
from ..auth import get_current_user
from ..schemas import CraftActionBody, CraftingStationSyncBody, CraftStartBody, ResourceCollectBody, ResourceSyncBody

router = APIRouter()

# ── Resource collection, crafting and progression ──────────────────────────────

def _raise_crafting_error(error: crafting_service.CraftingError) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.get(
    "/api/crafting/state",
    tags=["crafting"],
    summary="Restore resource nodes, stations, crafting jobs and progression",
)
def crafting_state_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.full_state(db, auth_user_id)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@router.post(
    "/api/crafting/nodes/sync",
    tags=["crafting"],
    summary="Register generated resource nodes for a signed-in user",
)
def crafting_nodes_sync(
    body: ResourceSyncBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = crafting_service.sync_nodes(db, auth_user_id, body.nodes)
        return {"success": True, **result}
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@router.post(
    "/api/crafting/stations/sync",
    tags=["crafting"],
    summary="Register generated crafting stations for a signed-in user",
)
def crafting_stations_sync(
    body: CraftingStationSyncBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = crafting_service.sync_stations(db, auth_user_id, body.stations)
        return {"success": True, **result}
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@router.post(
    "/api/crafting/collect",
    tags=["crafting"],
    summary="Collect a validated resource node into server-side inventory",
)
def crafting_collect(
    body: ResourceCollectBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.collect_resource(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@router.post(
    "/api/crafting/craft",
    tags=["crafting"],
    summary="Start a validated crafting job at a nearby station",
)
def crafting_start(
    body: CraftStartBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.start_craft(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@router.post(
    "/api/crafting/craft/cancel",
    tags=["crafting"],
    summary="Cancel a running crafting job and refund its inputs",
)
def crafting_cancel(
    body: CraftActionBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.cancel_craft(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@router.post(
    "/api/crafting/craft/complete",
    tags=["crafting"],
    summary="Complete a finished crafting job and add its output",
)
def crafting_complete(
    body: CraftActionBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.complete_craft(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


