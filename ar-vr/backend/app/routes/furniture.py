"""Furniture persistence endpoints extracted from main.py."""
from __future__ import annotations

import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from ...app import database, mall
from ..services import harmony_service, inventory_service, progression_service
from ..auth import get_current_user
from ..gateway_helpers import _raise_mall_error, _record_activity
from .integration import _parse_complete_look_saved
from .social import _resolve_home_owner, get_visit_context
from ..schemas import CompleteLookItem, FurnitureSaveBody, reject_glb_data_uri

router = APIRouter()

# ── Furniture persistence ─────────────────────────────────────────────────────

def _validate_furniture_world_state(
    db: Any,
    user_id: str,
    furniture_type: str,
    world_state: Dict[str, Any],
) -> Dict[str, Any]:
    state = dict(world_state or {})
    try:
        reject_glb_data_uri(state, "world_state")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    ftype = furniture_type.strip().lower()
    if ftype == "framed memory" and state.get("capture_id"):
        cid = str(state["capture_id"]).strip()
        cap = db.query(database.Captures).filter_by(user_id=user_id, capture_id=cid).first()
        if cap is None:
            raise HTTPException(status_code=404, detail="Capture not found for framed memory")
        state["capture_id"] = cid
    elif ftype == "outfit mannequin" and state.get("look_id"):
        lid = str(state["look_id"]).strip()
        saves = db.query(database.OutfitSaves).filter_by(user_id=user_id).all()
        if not any(_parse_complete_look_saved(s)["look_id"] == lid for s in saves):
            raise HTTPException(status_code=404, detail="Saved look not found for mannequin")
        state["look_id"] = lid
    elif ftype == "atelier pedestal" and state.get("design_params") is not None:
        if not isinstance(state["design_params"], dict):
            raise HTTPException(status_code=422, detail="design_params must be an object")
        CompleteLookItem.model_validate(state["design_params"])
    elif ftype == "lamp" and state.get("tint"):
        tint = str(state["tint"]).strip().lower()
        tint_cosmetic = {
            "amber": "lamp-warm-amber",
            "rose": "lamp-rose-quartz",
            "cool": "lamp-moonlight",
            "emerald": "lamp-emerald-grove",
        }.get(tint)
        if tint_cosmetic is not None:
            mastery = progression_service.get_or_create_mastery(db, user_id)
            if tint_cosmetic not in (mastery.unlocked_cosmetics or []):
                raise HTTPException(status_code=403, detail=f"Lamp tint '{tint}' is not unlocked yet")
        state["tint"] = tint
    return state


@router.post(
    "/api/furniture/save",
    tags=["furniture"],
    summary="Save a furniture placement for the user",
)
def furniture_save(
    request: Request,
    furniture: FurnitureSaveBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Save a furniture placement (type, room_id, position, rotation)."""
    visit_ctx = get_visit_context(request, auth_user_id)
    if visit_ctx is not None and not visit_ctx.can_edit:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    # Collaborators edit the host's home; owners edit their own.
    owner_id = visit_ctx.host_user_id if visit_ctx is not None else auth_user_id
    db = database.get_db_session()
    try:
        fid = furniture.furniture_id or f"furn-{int(time.time() * 1000)}"
        validated_state = _validate_furniture_world_state(
            db, owner_id, furniture.furniture_type, furniture.world_state
        )
        save = db.query(database.FurnitureSaves).filter_by(user_id=owner_id, furniture_id=fid).first()
        created = save is None
        refs = []
        if furniture.product_id:
            refs.append({"product_id": furniture.product_id, "kind": furniture.furniture_type})
        for key in ("product_id", "mall_product_id"):
            if validated_state.get(key):
                refs.append({"product_id": str(validated_state[key]), "kind": furniture.furniture_type})
        previous_state = (save.world_state or {}) if save is not None else {}
        previous_refs = []
        for key in ("product_id", "mall_product_id"):
            if previous_state.get(key):
                previous_refs.append({
                    "product_id": str(previous_state[key]),
                    "kind": save.furniture_type,
                })
        type_changed = (
            save is not None
            and str(save.furniture_type or "").strip().lower()
            != furniture.furniture_type.strip().lower()
        )
        refs_changed = sorted((r["product_id"], r["kind"]) for r in refs) != sorted(
            (r["product_id"], r["kind"]) for r in previous_refs
        )
        if created or type_changed or refs_changed:
            # Ownership gate for purchasable pieces (bare starter kinds and
            # rearranges of existing placements stay free). Runs after world
            # state validation so its 404/422/403 precedence is preserved.
            inventory_service.assert_furniture_ownership(db, owner_id, refs)
            # Crafted-only pieces need the crafted item owned, unless this
            # placement binds already-validated owned content
            # (capture/look/design). A mall product reference never replaces
            # the crafted item itself.
            _bound = any(validated_state.get(k) for k in ("capture_id", "look_id", "design_params"))
            if not _bound:
                inventory_service.assert_crafted_furniture_ownership(db, owner_id, furniture.furniture_type)
        if created:
            save = database.FurnitureSaves(user_id=owner_id, furniture_id=fid)
            db.add(save)
        save.furniture_type = furniture.furniture_type
        save.room_id = furniture.room_id
        save.position_x = furniture.position_x
        save.position_y = furniture.position_y
        save.position_z = furniture.position_z
        save.rotation_y = furniture.rotation_y
        save.world_state = validated_state
        db.commit()
        if created:
            _record_activity(auth_user_id, "furniture_placed", {"furniture_type": furniture.furniture_type}, db=db,
                             dedupe_key=f"furniture_placed:{fid}")
        if validated_state.get("capture_id"):
            progression_service.emit_world_event(
                db, auth_user_id, "memory_framed",
                detail={"furniture_id": fid, "capture_id": validated_state["capture_id"]},
                dedupe_key=f"memory_framed:{fid}",
            )
        if validated_state.get("look_id"):
            progression_service.emit_world_event(
                db, auth_user_id, "mannequin_bound",
                detail={"furniture_id": fid, "look_id": validated_state["look_id"]},
                dedupe_key=f"mannequin_bound:{fid}",
            )
        if validated_state.get("design_params"):
            progression_service.emit_world_event(
                db, auth_user_id, "jewellery_displayed",
                detail={"furniture_id": fid},
                dedupe_key=f"jewellery_displayed:{fid}",
            )
        harmony = harmony_service.recompute_room(db, owner_id, furniture.room_id)
        db.commit()
        return {"success": True, "furniture_id": save.furniture_id, "harmony": harmony}
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save furniture: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get(
    "/api/furniture/restore",
    tags=["furniture"],
    summary="Restore saved furniture placements for the owner (or visited host)",
)
def furniture_restore(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return furniture placements for the signed-in user, or for a host being visited."""
    owner_id, visit = _resolve_home_owner(request, auth_user_id)
    db = database.get_db_session()
    try:
        saves = db.query(database.FurnitureSaves) \
            .filter_by(user_id=owner_id) \
            .order_by(database.FurnitureSaves.created_at.desc()) \
            .all()
        return {
            "success": True,
            "count": len(saves),
            "visiting_host_id": visit.host_user_id if visit else None,
            "furniture": [
                {
                    "furniture_id": s.furniture_id,
                    "furniture_type": s.furniture_type,
                    "room_id": s.room_id,
                    "position": {"x": s.position_x, "y": s.position_y, "z": s.position_z},
                    "rotation_y": s.rotation_y,
                    "world_state": s.world_state or {},
                }
                for s in saves
            ],
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to restore furniture: {str(e)[:100]}") from e
    finally:
        db.close()


@router.post(
    "/api/furniture/delete",
    tags=["furniture"],
    summary="Remove a saved furniture placement for the user",
)
def furniture_delete(
    request: Request,
    payload: dict,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Remove one of the signed-in user's saved furniture placements."""
    visit_ctx = get_visit_context(request, auth_user_id)
    if visit_ctx is not None and not visit_ctx.can_edit:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    owner_id = visit_ctx.host_user_id if visit_ctx is not None else auth_user_id
    fid = str(payload.get("furniture_id", ""))
    if not fid:
        raise HTTPException(status_code=422, detail="furniture_id is required")
    db = database.get_db_session()
    try:
        save = db.query(database.FurnitureSaves).filter_by(
            user_id=owner_id, furniture_id=fid
        ).first()
        deleted = save is not None
        room_id = save.room_id if save is not None else None
        if deleted:
            db.delete(save)
            db.commit()
            if room_id:
                harmony_service.recompute_room(db, owner_id, room_id)
                db.commit()
        return {"success": True, "furniture_id": fid, "deleted": deleted}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete furniture: {str(e)[:100]}") from e
    finally:
        db.close()


