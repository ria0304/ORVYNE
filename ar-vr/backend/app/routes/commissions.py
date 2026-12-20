"""World harmony and commission endpoints extracted from main.py."""
from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ..services import commission_service, harmony_service, progression_service
from ...app import database
from ..auth import get_current_user
from ..schemas import CommissionClaimBody, HarmonyRecomputeBody, VenueVisitBody
from ..services.tryon_service import get_tryon_service
from ..services.velaris_service import get_velaris_service
from ..services.wya_service import get_wya_service

logger = logging.getLogger(__name__)

router = APIRouter()

@router.get("/api/world/harmony", tags=["world"], summary="Room Harmony scores and tiers for the signed-in user")
def world_harmony_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return harmony_service.harmony_summary(db, auth_user_id)
    finally:
        db.close()


@router.post("/api/world/harmony/recompute", tags=["world"], summary="Recompute Room Harmony scores from current furnishings")
def world_harmony_recompute(
    body: HarmonyRecomputeBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rooms = [item.model_dump() for item in body.rooms]
        return harmony_service.recompute_all_rooms(db, auth_user_id, rooms)
    finally:
        db.close()


@router.get("/api/commissions", tags=["commissions"], summary="Contextual Luna and NPC commissions")
async def commissions_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    ready = {"wya": False, "tryon": False, "velaris": False}
    for key, fn in (
        ("wya", lambda: get_wya_service().ping()),
        ("tryon", lambda: get_tryon_service().ping()),
        ("velaris", lambda: get_velaris_service().ping()),
    ):
        try:
            ready[key] = bool(await fn())
        except Exception:
            logger.warning("unexpected error in %s", "commissions_list", exc_info=True)
            ready[key] = False
    db = database.get_db_session()
    try:
        return commission_service.list_commissions(db, auth_user_id, ready)
    finally:
        db.close()


@router.post("/api/commissions/{commission_id}/accept", tags=["commissions"], summary="Accept an offered commission")
def commissions_accept(commission_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_service.accept_commission(db, auth_user_id, commission_id)
    except commission_service.CommissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        db.close()


@router.post("/api/commissions/{commission_id}/dismiss", tags=["commissions"], summary="Dismiss a commission without penalty")
def commissions_dismiss(commission_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_service.dismiss_commission(db, auth_user_id, commission_id)
    except commission_service.CommissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        db.close()


@router.post("/api/commissions/{commission_id}/claim", tags=["commissions"], summary="Claim a completed commission reward")
def commissions_claim(
    commission_id: str,
    body: CommissionClaimBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_service.claim_commission(db, auth_user_id, commission_id, body.request_id)
    except commission_service.CommissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        db.close()


@router.post("/api/commissions/venue-visit", tags=["commissions"], summary="Record visiting a 3D district venue")
def commissions_venue_visit(
    body: VenueVisitBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = progression_service.emit_world_event(
            db,
            auth_user_id,
            "venue_visited",
            detail={"venue_id": body.venue_id},
            dedupe_key=f"venue_visited:{body.venue_id}",
        )
        db.commit()
        return {"success": True, "venue_id": body.venue_id, **result}
    finally:
        db.close()


