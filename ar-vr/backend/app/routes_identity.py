"""Avatar appearance, outfit, wear history, progression and title endpoints extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func

from fastapi import Depends, HTTPException, Request

from . import appearance_service, database, inventory_service, mall, progression_service, velaris_catalogue
from .auth import get_current_user
from .gateway_helpers import _activity_dedupe, _raise_mall_error, _record_activity
from .routes_home import _AVATAR_OUTFIT_SLOTS
from .routes_social import _require_visit_context
from .schemas import AvatarOutfitBody, AvatarOutfitResponse, TitleUpdateBody

from fastapi import APIRouter

router = APIRouter()

def _equipped_item_payload(row: Any) -> Dict[str, Any]:
    return {
        "slot": row.slot,
        "source": row.source,
        "item_id": row.item_id,
        "name": row.name,
        "category": row.category,
        "color": row.color,
        "preview_url": row.preview_url,
        "asset_url": row.asset_url,
        "metadata": row.detail or {},
    }


@router.get("/api/identity/appearance", tags=["identity"], summary="Canonical avatar appearance (avatar + equipped items, one render model)")
def avatar_appearance_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """The single appearance spec used by the local avatar, remote players and presence.

    Reads the durable avatar profile and equipped records; it never rebuilds
    ownership from separate wardrobe/catalogue copies.
    """
    db = database.get_db_session()
    try:
        return appearance_service.resolve_appearance(db, auth_user_id)
    finally:
        db.close()


@router.get("/api/identity/outfit", response_model=AvatarOutfitResponse, tags=["identity"], summary="Restore the signed-in user's worn clothing and jewellery")
def avatar_outfit_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.AvatarEquippedItems).filter_by(user_id=auth_user_id).all()
        rows.sort(key=lambda row: (row.slot, row.id or 0))
        return {"saved": bool(rows), "items": [_equipped_item_payload(row) for row in rows]}
    finally:
        db.close()


@router.put("/api/identity/outfit", response_model=AvatarOutfitResponse, tags=["identity"], summary="Save the signed-in user's worn clothing and jewellery")
def avatar_outfit_put(body: AvatarOutfitBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify outfit while visiting another home")
    db = database.get_db_session()
    try:
        # Priority 3 ownership truth: a VELARIS catalogue piece may only be
        # worn by its owner. Custom/starter/WYA ids are not catalogue-gated.
        velaris_catalogue.assert_catalogue_ownership(
            db, auth_user_id, [item.model_dump() for item in body.items]
        )
        inventory_service.assert_gateway_ownership(
            db, auth_user_id, [item.model_dump() for item in body.items]
        )
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    finally:
        db.close()
    db = database.get_db_session()
    try:
        db.query(database.AvatarEquippedItems).filter_by(user_id=auth_user_id).delete(synchronize_session=False)
        for item in body.items:
            values = item.model_dump()
            detail = values.pop("metadata")
            db.add(database.AvatarEquippedItems(user_id=auth_user_id, detail=detail, **values))
        db.commit()
        _record_activity(auth_user_id, "avatar_outfit_updated", {"items": len(body.items)}, db=db,
                         dedupe_key=_activity_dedupe("avatar_outfit_updated", sorted(
                             (item.slot, item.item_id) for item in body.items
                         )))
        return {"saved": bool(body.items), "items": [item.model_dump() for item in body.items]}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save outfit: {str(e)[:100]}") from e
    finally:
        db.close()


@router.delete("/api/identity/outfit/{slot}", tags=["identity"], summary="Remove one worn clothing or jewellery slot")
def avatar_outfit_delete(slot: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify outfit while visiting another home")
    if slot not in _AVATAR_OUTFIT_SLOTS:
        raise HTTPException(status_code=422, detail="Unknown avatar outfit slot")
    db = database.get_db_session()
    try:
        deleted = db.query(database.AvatarEquippedItems).filter_by(user_id=auth_user_id, slot=slot).delete(synchronize_session=False)
        db.commit()
        if deleted:
            _record_activity(auth_user_id, "avatar_outfit_cleared", {"slot": slot}, db=db)
        return {"success": True, "slot": slot, "removed": bool(deleted)}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to clear outfit slot: {str(e)[:100]}") from e
    finally:
        db.close()


class GarmentWearBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_id: str = Field(min_length=1, max_length=255)
    count_delta: int = Field(default=1, ge=1, le=10000)
    last_worn_at: Optional[str] = Field(default=None, max_length=64)


def _wear_log_payload(db: Any, user_id: str) -> Dict[str, Any]:
    rows = db.query(database.GarmentWears).filter_by(user_id=user_id).all()
    return {
        row.item_id: {"count": int(row.count or 0), "lastWornAt": row.last_worn_at or ""}
        for row in rows
    }


@router.get("/api/identity/wear", tags=["identity"], summary="Restore the signed-in user's garment wear history")
def garment_wear_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"items": _wear_log_payload(db, auth_user_id)}
    finally:
        db.close()


@router.post("/api/identity/wear", tags=["identity"], summary="Record wears of a garment equipped on the avatar")
def garment_wear_post(body: GarmentWearBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot record wears while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.GarmentWears).filter_by(user_id=auth_user_id, item_id=body.item_id).first()
        if row is None:
            row = database.GarmentWears(user_id=auth_user_id, item_id=body.item_id, count=0)
            db.add(row)
        row.count = int(row.count or 0) + body.count_delta
        if body.last_worn_at:
            row.last_worn_at = body.last_worn_at
        db.commit()
        return {
            "item_id": body.item_id,
            "count": row.count,
            "lastWornAt": row.last_worn_at or "",
            "items": _wear_log_payload(db, auth_user_id),
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record garment wear: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get("/api/identity/progress", tags=["identity"], summary="Private activity history and creativity progression")
def identity_progress(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        counts = {
            "rooms_discovered": len({str(room) for room in (world.visited_rooms or [])}) if world else 0,
            "furniture_placed": db.query(database.FurnitureSaves).filter_by(user_id=auth_user_id).count(),
            "saved_spaces": db.query(database.DesignCollections).filter_by(user_id=auth_user_id).count(),
            "captures": db.query(database.Captures).filter_by(user_id=auth_user_id).count(),
            "saved_looks": db.query(database.OutfitSaves).filter_by(user_id=auth_user_id).count(),
            "garments_in_world": db.query(database.GarmentRepresentations).filter_by(user_id=auth_user_id, stale=False).count(),
            "npc_conversations": int(
                db.query(func.coalesce(func.sum(database.NpcStates.interaction_count), 0))
                .filter_by(user_id=auth_user_id).scalar() or 0
            ),
        }
        achievements = [
            {"id": "first-steps", "label": "First steps", "unlocked": counts["rooms_discovered"] > 0},
            {"id": "interior-designer", "label": "Interior designer", "unlocked": counts["furniture_placed"] >= 5},
            {"id": "curator", "label": "Curator", "unlocked": counts["saved_spaces"] >= 1},
            {"id": "photographer", "label": "Photographer", "unlocked": counts["captures"] >= 1},
            {"id": "stylist", "label": "Stylist", "unlocked": counts["saved_looks"] >= 1},
            {"id": "world-traveller", "label": "World traveller", "unlocked": counts["rooms_discovered"] >= 5},
        ]
        events = db.query(database.ActivityEvents).filter_by(user_id=auth_user_id) \
            .order_by(database.ActivityEvents.created_at.desc()).limit(40).all()
        mastery = progression_service.mastery_payload(db, auth_user_id)
        db.commit()
        return {
            "success": True,
            "counts": counts,
            "achievements": achievements,
            "mastery": mastery,
            "activity": [
                {"kind": event.kind, "detail": event.detail or {}, "created_at": event.created_at.isoformat() if event.created_at else None}
                for event in events
            ],
        }
    finally:
        db.close()


@router.put("/api/identity/title", tags=["identity"], summary="Equip an unlocked Lifestyle Mastery title")
def identity_set_title(body: TitleUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return progression_service.set_active_title(db, auth_user_id, body.title.strip())
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    finally:
        db.close()


