"""Cross-project integration endpoints and complete-look persistence extracted from main.py."""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from . import database, harmony_service, inventory_service, mall, progression_service, velaris_catalogue
from .auth import get_current_user
from .gateway_helpers import _raise_mall_error, _record_activity
from .routes_social import _require_visit_context
from .schemas import (
    COMPLETE_LOOK_VERSION,
    CompleteLookEnvelope,
    CompleteLookItem,
    CompleteLookListResponse,
    CompleteLookSaveBody,
    RoomFunctionAssignmentBody,
    reject_glb_data_uri,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Cross-project integration endpoints ────────────────────────────────────────

@router.post(
    "/api/integrate/assign-room-function",
    tags=["integration"],
    summary="User assigns a function to a house room",
)
def assign_room_function(
    assignment: RoomFunctionAssignmentBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Allow user to assign a validated virtual function to a house room."""
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    room_id = assignment.room_id.strip()
    function = assignment.function
    if not room_id:
        raise HTTPException(status_code=422, detail="room_id must not be blank")
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        if not meta:
            meta = database.IntegrationMetadata(
                user_id=auth_user_id,
                room_assignments={}
            )
            db.add(meta)

        assignments = dict(meta.room_assignments or {})
        assignments[room_id] = function
        meta.room_assignments = assignments
        progression_service.emit_world_event(
            db, auth_user_id, "room_function_assigned",
            detail={"room_id": room_id, "function": function},
            dedupe_key=f"room_function_assigned:{room_id}",
        )
        harmony = harmony_service.recompute_room(db, auth_user_id, room_id, function)
        db.commit()

        return {
            "success": True,
            "room_id": room_id,
            "assigned_function": function,
            "harmony": harmony,
            "note": "Room function assignment recorded. Original geometry unchanged.",
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to assign room function: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get(
    "/api/integrate/room-assignments",
    tags=["integration"],
    summary="The signed-in user's saved room functions",
)
def get_room_assignments(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        assignments = dict(meta.room_assignments or {}) if meta else {}
        return {"success": True, "assignments": assignments}
    finally:
        db.close()


@router.delete(
    "/api/integrate/room-assignments/{room_id}",
    tags=["integration"],
    summary="Remove a saved room function",
)
def delete_room_assignment(room_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        assignments = dict(meta.room_assignments or {}) if meta else {}
        if room_id not in assignments:
            raise HTTPException(status_code=404, detail="No assignment for that room")
        del assignments[room_id]
        meta.room_assignments = assignments
        db.commit()
        return {"success": True, "assignments": assignments}
    finally:
        db.close()


def _validate_complete_look_item(item: Any, path: str) -> Any:
    if isinstance(item, dict):
        return CompleteLookItem.model_validate(item).model_dump(exclude_none=True, mode="json")
    reject_glb_data_uri(item, path)
    return item


def _normalize_legacy_complete_look_item(item: Any, kind: str, path: str) -> Any:
    if isinstance(item, dict):
        payload = dict(item)
        payload.setdefault("kind", kind)
        return _validate_complete_look_item(payload, path)
    reject_glb_data_uri(item, path)
    return {"kind": kind, "value": item}


def _normalize_complete_look_items(body: CompleteLookSaveBody) -> list[Any]:
    items = [
        _validate_complete_look_item(item, f"items[{index}]")
        for index, item in enumerate(body.items)
    ]
    if body.clothing_items:
        items.extend(
            _normalize_legacy_complete_look_item(item, "wya_garment", f"clothing_items[{index}]")
            for index, item in enumerate(body.clothing_items)
        )
    if body.jewellery_item is not None:
        items.append(
            _normalize_legacy_complete_look_item(body.jewellery_item, "velaris_design", "jewellery_item")
        )
    if body.outfit:
        for index, item in enumerate(body.outfit):
            payload = item.model_dump(mode="json")
            payload["kind"] = "avatar_outfit"
            items.append(_validate_complete_look_item(payload, f"outfit[{index}]"))
    return items


def _sanitize_saved_complete_look_items(items: list[Any]) -> list[Any]:
    sanitized: list[Any] = []
    for index, item in enumerate(items):
        try:
            sanitized.append(_validate_complete_look_item(item, f"items[{index}]"))
        except Exception:
            logger.warning("unexpected error in %s", "_sanitize_saved_complete_look_items", exc_info=True)
            sanitized.append({"kind": "invalid", "reason": "omitted"})
    return sanitized


def _parse_complete_look_saved(save: Any) -> Dict[str, Any]:
    stored = getattr(save, "items_json", None)
    parsed: Any = []
    if stored:
        try:
            parsed = json.loads(stored)
        except (TypeError, json.JSONDecodeError):
            parsed = []

    version = COMPLETE_LOOK_VERSION
    look_id: str | None = None
    items: list[Any] = []
    if isinstance(parsed, dict):
        stored_version = parsed.get("version")
        if isinstance(stored_version, int) and stored_version >= 1:
            version = stored_version
        stored_look_id = parsed.get("look_id")
        if isinstance(stored_look_id, str) and stored_look_id:
            look_id = stored_look_id
        stored_items = parsed.get("items")
        if isinstance(stored_items, list):
            items = stored_items
    elif isinstance(parsed, list):
        items = parsed

    items = _sanitize_saved_complete_look_items(items)

    if not look_id:
        name = getattr(save, "outfit_name", "") or ""
        prefix = "Saved Look - "
        if name.startswith(prefix) and name[len(prefix):]:
            look_id = name[len(prefix):]
        else:
            look_id = f"legacy-{getattr(save, 'id', 0)}"

    created_at = getattr(save, "created_at", None)
    if hasattr(created_at, "isoformat"):
        created_at_value = created_at.isoformat()
    elif created_at:
        created_at_value = str(created_at)
    else:
        created_at_value = ""

    return {
        "look_id": look_id,
        "name": getattr(save, "outfit_name", "") or "",
        "garment_type": getattr(save, "garment_type", "outfit") or "outfit",
        "items": items,
        "rating": getattr(save, "rating", None),
        "created_at": created_at_value,
        "version": version,
    }


@router.post(
    "/api/integrate/save-look",
    tags=["integration"],
    summary="Save a complete user look (clothing + jewellery)",
)
def save_complete_look(
    look_data: CompleteLookSaveBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    look_id = look_data.look_id or f"look-{int(time.time())}"
    items = _normalize_complete_look_items(look_data)
    envelope = CompleteLookEnvelope(
        version=COMPLETE_LOOK_VERSION,
        look_id=look_id,
        items=items,
    ).model_dump(mode="json")

    db = database.get_db_session()
    try:
        # A saved look may only reference gateway items the user owns (same
        # gate as wearing them). Bare WYA/custom ids and generated VELARIS
        # designs are not gateway references and stay permissive.
        _look_refs = [
            {
                "item_id": entry.get("item_id") or entry.get("product_id"),
                "name": entry.get("name"),
                "metadata": entry.get("metadata"),
            }
            for entry in items
            if isinstance(entry, dict)
        ]
        velaris_catalogue.assert_catalogue_ownership(db, auth_user_id, _look_refs)
        inventory_service.assert_gateway_ownership(db, auth_user_id, _look_refs)
        save = database.OutfitSaves(
            user_id=auth_user_id,
            outfit_name=look_data.name or f"Saved Look - {look_id}",
            garment_type=look_data.garment_type,
            items_json=json.dumps(envelope),
            rating=look_data.rating,
        )
        db.add(save)
        db.commit()
        has_jewellery = any(isinstance(entry, dict) and entry.get("kind") == "velaris_design" for entry in items)
        _record_activity(
            auth_user_id,
            "look_saved",
            {"look_id": look_id, "has_jewellery": has_jewellery},
            db=db,
            dedupe_key=f"look_saved:{look_id}",
        )
        return {
            "success": True,
            "look_id": look_id,
            "user_id": auth_user_id,
            "note": "Complete look saved to database.",
        }
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save look: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get(
    "/api/integrate/looks",
    response_model=CompleteLookListResponse,
    tags=["integration"],
    summary="The signed-in user's saved complete looks",
)
def list_complete_looks(auth_user_id: str = Depends(get_current_user)) -> CompleteLookListResponse:
    db = database.get_db_session()
    try:
        saves = db.query(database.OutfitSaves) \
            .filter_by(user_id=auth_user_id) \
            .order_by(database.OutfitSaves.created_at.desc(), database.OutfitSaves.id.desc()) \
            .all()
        return {
            "success": True,
            "looks": [_parse_complete_look_saved(save) for save in saves],
        }
    finally:
        db.close()


@router.delete(
    "/api/integrate/looks/{look_id}",
    tags=["integration"],
    summary="Delete one of the signed-in user's saved complete looks",
)
def delete_complete_look(
    look_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        saves = db.query(database.OutfitSaves).filter_by(user_id=auth_user_id).all()
        matches = [
            save for save in saves if _parse_complete_look_saved(save)["look_id"] == look_id
        ]
        if not matches:
            raise HTTPException(status_code=404, detail="Saved look not found")
        for match in matches:
            db.delete(match)
        db.commit()
        return {"success": True, "look_id": look_id}
    finally:
        db.close()


