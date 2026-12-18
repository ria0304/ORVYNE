"""Personal design collection endpoints extracted from main.py."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import Depends, HTTPException, Request

from . import database, harmony_service, inventory_service, mall
from .auth import get_current_user
from .gateway_helpers import _record_activity
from .routes_inventory_state import _normalize_inventory_slots, _normalize_visited_rooms
from .routes_social import _require_visit_context
from .schemas import DesignCollectionPayload, DesignCollectionSaveBody

from fastapi import APIRouter

router = APIRouter()

# ── Personal design collections ───────────────────────────────────────────────

def _assert_collection_furniture_ownership(db: Any, user_id: str, furniture: Any) -> None:
    """Gate crafted-only furniture stored/restored by a personal collection."""
    try:
        for item in furniture or []:
            if isinstance(item, dict):
                ftype = item.get("furniture_type")
            else:
                ftype = getattr(item, "furniture_type", None)
            inventory_service.assert_crafted_furniture_ownership(db, user_id, ftype)
    except mall.MallError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _collection_summary(row: Any) -> Dict[str, Any]:
    payload = row.payload or {}
    return {
        "collection_id": row.collection_id,
        "name": row.name,
        "kind": row.kind,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "item_count": len(payload.get("furniture") or []),
        "room_count": len(payload.get("room_assignments") or {}),
    }


@router.get(
    "/api/collections",
    tags=["collections"],
    summary="List the signed-in user's saved personal spaces",
)
def collections_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.DesignCollections) \
            .filter_by(user_id=auth_user_id) \
            .order_by(database.DesignCollections.updated_at.desc()) \
            .all()
        return {"success": True, "collections": [_collection_summary(row) for row in rows]}
    finally:
        db.close()


@router.post(
    "/api/collections",
    tags=["collections"],
    summary="Save a named snapshot of the signed-in user's personal space",
)
def collection_save(
    collection: DesignCollectionSaveBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot save collections while visiting a host home")
    payload = collection.payload.model_dump(mode="json")
    if len(json.dumps(payload)) > 200_000:
        raise HTTPException(status_code=422, detail="Collection snapshot is too large")
    payload["saved_at"] = datetime.now(timezone.utc).isoformat()
    cid = (collection.collection_id or "").strip() or uuid.uuid4().hex
    name = collection.name.strip()
    db = database.get_db_session()
    try:
        _assert_collection_furniture_ownership(db, auth_user_id, payload.get("furniture"))
        row = db.query(database.DesignCollections).filter_by(
            user_id=auth_user_id, collection_id=cid
        ).first()
        if row is None:
            row = database.DesignCollections(
                user_id=auth_user_id, collection_id=cid, name=name, kind=collection.kind
            )
            db.add(row)
        row.name = name
        row.kind = collection.kind
        row.payload = payload
        db.commit()
        _record_activity(auth_user_id, "space_saved", {"name": name, "collection_id": cid}, db=db,
                         dedupe_key=f"space_saved:{cid}")
        return {"success": True, **_collection_summary(row)}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save collection: {str(e)[:100]}") from e
    finally:
        db.close()


@router.delete(
    "/api/collections/{collection_id}",
    tags=["collections"],
    summary="Delete one of the signed-in user's saved personal spaces",
)
def collection_delete(
    collection_id: str,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete collections while visiting a host home")
    db = database.get_db_session()
    try:
        row = db.query(database.DesignCollections).filter_by(
            user_id=auth_user_id, collection_id=collection_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Collection not found")
        db.delete(row)
        db.commit()
        return {"success": True, "collection_id": collection_id}
    finally:
        db.close()


@router.post(
    "/api/collections/{collection_id}/restore",
    tags=["collections"],
    summary="Atomically restore a saved personal space",
)
def collection_restore(
    collection_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.DesignCollections).filter_by(
            user_id=auth_user_id, collection_id=collection_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Collection not found")
        payload = DesignCollectionPayload.model_validate(row.payload or {})
        _assert_collection_furniture_ownership(db, auth_user_id, payload.furniture)
        slots = _normalize_inventory_slots(payload.slots, 9)
        storage = _normalize_inventory_slots(payload.storage, 24)
        visited = _normalize_visited_rooms(payload.visited_rooms)
        assignments: Dict[str, str] = {}
        for room_id, function in payload.room_assignments.items():
            clean = room_id.strip()
            if clean and len(clean) <= 120:
                assignments[clean] = function

        # Keep per-item metadata (framed-memory/mannequin bindings) that the
        # layout snapshot does not carry instead of resetting it on restore.
        prior_world_state = {
            row.furniture_id: row.world_state
            for row in db.query(database.FurnitureSaves).filter_by(user_id=auth_user_id).all()
        }
        db.query(database.FurnitureSaves).filter_by(user_id=auth_user_id).delete(synchronize_session=False)
        seen: set[str] = set()
        for item in payload.furniture:
            fid = item.furniture_id.strip()
            if not fid or fid in seen:
                continue
            seen.add(fid)
            db.add(database.FurnitureSaves(
                user_id=auth_user_id,
                furniture_id=fid,
                furniture_type=item.furniture_type,
                room_id=item.room_id,
                position_x=item.position_x,
                position_y=item.position_y,
                position_z=item.position_z,
                rotation_y=item.rotation_y,
                world_state=prior_world_state.get(fid) or {"placed_by_user": True},
            ))

        inventory = db.query(database.InventoryStates).filter_by(user_id=auth_user_id).first()
        if inventory is None:
            inventory = database.InventoryStates(user_id=auth_user_id)
            db.add(inventory)
        inventory.slots = slots
        inventory.storage = storage

        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        if world is None:
            world = database.WorldStates(user_id=auth_user_id)
            db.add(world)
        world.visited_rooms = visited
        world.weather = payload.weather

        integration = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        if integration is None:
            integration = database.IntegrationMetadata(user_id=auth_user_id, room_assignments={})
            db.add(integration)
        integration.room_assignments = assignments

        if payload.material_overrides:
            integration.material_overrides = json.loads(
                json.dumps(payload.material_overrides)
            ) if isinstance(payload.material_overrides, str) else dict(payload.material_overrides)

        harmony_service.recompute_all_rooms(db, auth_user_id)
        db.commit()
        return {
            "success": True,
            "collection_id": collection_id,
            "payload": {
                **payload.model_dump(mode="json"),
                "slots": slots,
                "storage": storage,
                "room_assignments": assignments,
                "visited_rooms": visited,
            },
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to restore collection: {str(e)[:100]}") from e
    finally:
        db.close()


