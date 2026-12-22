"""Cross-project integration endpoints and complete-look persistence extracted from main.py."""
from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import database, mall, velaris_catalogue
from ..auth import get_current_user
from ..gateway_helpers import _raise_mall_error, _record_activity
from ..schemas import (
    COMPLETE_LOOK_VERSION,
    CompleteLookEnvelope,
    CompleteLookItem,
    CompleteLookListResponse,
    CompleteLookSaveBody,
    LookMetaUpdateBody,
    RoomFunctionAssignmentBody,
    ShareLookBody,
    reject_glb_data_uri,
)
from ..services import harmony_service, inventory_service, progression_service
from .social import _require_visit_context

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
    meta: dict[str, Any] = {}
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
        stored_meta = parsed.get("meta")
        if isinstance(stored_meta, dict):
            meta = stored_meta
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
        "meta": meta,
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
        meta=_clean_look_meta(look_data.meta),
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


def _look_meta_tokens(values: list[str] | None, limit: int = 20) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        token = " ".join(str(raw).split())[:60]
        key = token.lower()
        if not token or key in seen:
            continue
        seen.add(key)
        cleaned.append(token)
        if len(cleaned) >= limit:
            break
    return cleaned


def _clean_look_meta(raw: Any) -> dict[str, Any]:
    """Bound and type-check the player-facing look metadata before storing it."""
    if not isinstance(raw, dict):
        return {}
    meta: dict[str, Any] = {}
    for key, limit in (("tags", 20), ("occasions", 20), ("seasons", 8)):
        values = raw.get(key)
        if isinstance(values, list):
            cleaned = _look_meta_tokens([str(value) for value in values], limit=limit)
            if cleaned:
                meta[key] = cleaned
    if isinstance(raw.get("favorite"), bool):
        meta["favorite"] = raw["favorite"]
    notes = raw.get("notes")
    if isinstance(notes, str) and notes.strip():
        meta["notes"] = " ".join(notes.split())[:500]
    return meta


@router.patch(
    "/api/integrate/looks/{look_id}",
    tags=["integration"],
    summary="Rename a saved look or edit its tags, occasion, season and favourite flag",
)
def update_complete_look(
    look_id: str,
    body: LookMetaUpdateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        saves = db.query(database.OutfitSaves).filter_by(user_id=auth_user_id).all()
        matches = [save for save in saves if _parse_complete_look_saved(save)["look_id"] == look_id]
        if not matches:
            raise HTTPException(status_code=404, detail="Saved look not found")
        updated_meta: dict[str, Any] = {}
        for save in matches:
            parsed = _parse_complete_look_saved(save)
            meta = dict(parsed.get("meta") or {})
            if body.tags is not None:
                meta["tags"] = _look_meta_tokens(body.tags)
            if body.occasions is not None:
                meta["occasions"] = _look_meta_tokens(body.occasions)
            if body.seasons is not None:
                meta["seasons"] = _look_meta_tokens(body.seasons, limit=8)
            if body.favorite is not None:
                meta["favorite"] = bool(body.favorite)
            if body.notes is not None:
                meta["notes"] = " ".join(body.notes.split())[:500]
            envelope = {
                "version": parsed.get("version", COMPLETE_LOOK_VERSION),
                "look_id": parsed["look_id"],
                "items": parsed.get("items") or [],
                "meta": meta,
            }
            save.items_json = json.dumps(envelope)
            if body.name is not None and body.name.strip():
                save.outfit_name = body.name.strip()[:255]
            if body.rating is not None:
                save.rating = body.rating
            updated_meta = meta
        db.commit()
        return {"success": True, "look_id": look_id, "meta": updated_meta}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update look: {str(exc)[:100]}") from exc
    finally:
        db.close()


def _can_receive_shared_look(db: Any, owner_id: str, target_id: str) -> bool:
    """Sharing is limited to friends and players granted wardrobe access."""
    pair = tuple(sorted((owner_id, target_id)))
    if db.query(database.Friendship).filter_by(user_a_id=pair[0], user_b_id=pair[1]).first() is not None:
        return True
    permission = (
        db.query(database.WardrobePermission)
        .filter_by(owner_user_id=owner_id, guest_user_id=target_id)
        .filter(database.WardrobePermission.revoked_at.is_(None))
        .first()
    )
    return permission is not None


@router.post(
    "/api/integrate/looks/{look_id}/share",
    tags=["integration"],
    summary="Share a saved look as a copy with a friend or wardrobe guest",
)
def share_complete_look(
    look_id: str,
    body: ShareLookBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    target = str(body.target_user_id or "").strip()
    if not target or target == auth_user_id:
        raise HTTPException(status_code=422, detail="Pick another player to share with")
    db = database.get_db_session()
    try:
        if db.query(database.Account).filter_by(id=target).first() is None:
            raise HTTPException(status_code=404, detail="Target user not found")
        blocked = db.query(database.UserBlock).filter(
            database.UserBlock.blocker_id.in_((auth_user_id, target)),
            database.UserBlock.blocked_id.in_((auth_user_id, target)),
        ).first()
        if blocked is not None:
            raise HTTPException(status_code=403, detail="You cannot share looks with this player")
        saves = db.query(database.OutfitSaves).filter_by(user_id=auth_user_id).all()
        matches = [save for save in saves if _parse_complete_look_saved(save)["look_id"] == look_id]
        if not matches:
            raise HTTPException(status_code=404, detail="Saved look not found")
        if not _can_receive_shared_look(db, auth_user_id, target):
            raise HTTPException(
                status_code=403,
                detail="You can share looks with friends or players you have granted wardrobe access.",
            )
        original = matches[0]
        parsed = _parse_complete_look_saved(original)
        for existing in db.query(database.OutfitSaves).filter_by(user_id=target).all():
            copy = _parse_complete_look_saved(existing)
            meta = copy.get("meta") or {}
            if meta.get("shared_from") == auth_user_id and meta.get("shared_look_id") == look_id:
                return {
                    "success": True, "replayed": True, "look_id": copy["look_id"],
                    "shared_with": target, "source_look_id": look_id,
                }
        new_look_id = f"{look_id}-shared-{uuid.uuid4().hex[:6]}"
        meta = dict(parsed.get("meta") or {})
        meta.update({"shared_from": auth_user_id, "shared_look_id": look_id})
        if body.note and body.note.strip():
            meta["shared_note"] = " ".join(body.note.split())[:240]
        envelope = {
            "version": parsed.get("version", COMPLETE_LOOK_VERSION),
            "look_id": new_look_id,
            "items": parsed.get("items") or [],
            "meta": meta,
        }
        db.add(database.OutfitSaves(
            user_id=target,
            outfit_name=f"{parsed['name']} (shared)"[:255],
            garment_type=original.garment_type,
            items_json=json.dumps(envelope),
            rating=None,
        ))
        db.commit()
        return {
            "success": True, "replayed": False, "look_id": new_look_id,
            "shared_with": target, "source_look_id": look_id,
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to share look: {str(exc)[:100]}") from exc
    finally:
        db.close()


@router.post(
    "/api/integrate/looks/{look_id}/duplicate",
    tags=["integration"],
    summary="Duplicate one of the signed-in user's saved looks",
)
def duplicate_complete_look(
    look_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        saves = db.query(database.OutfitSaves).filter_by(user_id=auth_user_id).all()
        matches = [save for save in saves if _parse_complete_look_saved(save)["look_id"] == look_id]
        if not matches:
            raise HTTPException(status_code=404, detail="Saved look not found")
        original = matches[0]
        parsed = _parse_complete_look_saved(original)
        new_look_id = f"{look_id}-copy-{uuid.uuid4().hex[:6]}"
        envelope = {
            "version": parsed.get("version", COMPLETE_LOOK_VERSION),
            "look_id": new_look_id,
            "items": parsed.get("items") or [],
            "meta": dict(parsed.get("meta") or {}),
        }
        db.add(database.OutfitSaves(
            user_id=auth_user_id,
            outfit_name=f"{parsed['name']} (copy)"[:255],
            garment_type=original.garment_type,
            items_json=json.dumps(envelope),
            rating=original.rating,
        ))
        db.commit()
        return {"success": True, "look_id": new_look_id, "source_look_id": look_id}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to duplicate look: {str(exc)[:100]}") from exc
    finally:
        db.close()


