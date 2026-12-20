"""Interactive world objects + destination discovery endpoints (extracted from main.py)."""
from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from ...app import database, mall
from ..services import story_service
from ..world import objects as world_objects
from ..auth import get_current_user
from ..gateway_helpers import _record_activity
from ..schemas import DestinationVisitBody, WorldObjectInteractBody

logger = logging.getLogger(__name__)

router = APIRouter()


# ── Phase 6: interactive world objects and destination discovery ─────────────

@router.get("/api/world/objects/kinds", tags=["world"], summary="Reusable interactive object kinds and actions")
async def world_object_kinds(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"kinds": world_objects.kinds()}


@router.get("/api/world/objects", tags=["world"], summary="Persistent state of the user's interactive objects")
async def world_objects_list(
    location_id: str | None = Query(default=None, max_length=80),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"objects": world_objects.list_objects(db, auth_user_id, location_id)}
    finally:
        db.close()


@router.post("/api/world/objects/inspect", tags=["world"], summary="Inspect one interactive object")
async def world_object_inspect(body: WorldObjectInteractBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = world_objects.inspect(db, auth_user_id, body.object_key, body.kind, body.location_id, shared=body.shared)
        try:
            story_service.advance_for_activity(db, auth_user_id, "interact", object_key=body.object_key, label=str(result.get("label") or result.get("message") or ""))
        except Exception:
            logger.warning("unexpected error in %s", "world_object_inspect", exc_info=True)
            pass
        return result
    finally:
        db.close()


@router.post("/api/world/objects/interact", tags=["world"], summary="Interact with a door, elevator, ATM, bench or other world object")
async def world_object_interact(body: WorldObjectInteractBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = world_objects.interact(
            db, auth_user_id, body.object_key, body.kind, body.action,
            location_id=body.location_id, payload=body.payload, shared=body.shared,
        )
        if body.kind == "atm" and body.action == "balance":
            result["wallet"] = mall.get_wallet(db, auth_user_id)
        _record_activity(auth_user_id, "world_object_interacted", {"kind": body.kind, "action": body.action}, db=db)
        # Interacting with a named world object can complete an "interact"
        # story objective (inspect a desk, sit on a bench, open a stall...).
        try:
            story_service.advance_for_activity(db, auth_user_id, "interact", object_key=body.object_key, label=str(result.get("label") or result.get("message") or ""))
        except Exception:
            logger.warning("unexpected error in %s", "world_object_interact", exc_info=True)
            pass
        return result
    finally:
        db.close()


@router.get("/api/world/destinations/visits", tags=["world"], summary="Destinations the user has discovered")
async def destination_visits(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"visits": world_objects.list_destination_visits(db, auth_user_id)}
    finally:
        db.close()


@router.post("/api/world/destinations/{destination_id}/visit", tags=["world"], summary="Record a visit to an ORVYNE destination")
async def visit_destination(destination_id: str, body: DestinationVisitBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if destination_id != body.destination_id:
        raise HTTPException(status_code=422, detail="destination_id in the path and body must match")
    db = database.get_db_session()
    try:
        result = world_objects.record_destination_visit(db, auth_user_id, destination_id, body.category)
        _record_activity(auth_user_id, "destination_visited", {"destination_id": destination_id, "category": body.category}, db=db)
        # The world drives story progression: entering a destination can
        # complete an "explore" objective whose landmark it contains.
        try:
            story_service.advance_for_activity(db, auth_user_id, "explore", venue_id=destination_id)
        except Exception:
            logger.warning("unexpected error in %s", "visit_destination", exc_info=True)
            pass
        return result
    finally:
        db.close()


