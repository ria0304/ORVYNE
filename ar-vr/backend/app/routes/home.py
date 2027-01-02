"""Home assignment and starter-home endpoints extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from .. import database
from ..auth import get_current_user
from ..home import generation as home_generation
from .social import _home_visit_allowed, _is_blocked

router = APIRouter()

def _house_assignment_payload(row) -> Dict[str, Any]:
    lot = home_generation.assign_lot(row.user_id)
    return {
        "user_id": row.user_id,
        "lot_index": row.lot_index,
        "street": row.street,
        "address": row.address,
        "house_seed": row.house_seed,
        "source": row.source,
        "lot_count": lot["lot_count"],
        "neighbours": lot["neighbours"],
        "detail": row.detail or {},
    }


def _ensure_house_assignment(db, user_id: str) -> Dict[str, Any]:
    row = db.query(database.HouseAssignments).filter_by(user_id=user_id).first()
    if row is None:
        lot = home_generation.assign_lot(user_id)
        row = database.HouseAssignments(
            user_id=user_id,
            lot_index=lot["lot_index"],
            street=lot["street"],
            address=lot["address"],
            house_seed=lot["house_seed"],
            source="starter",
            detail={"lot_count": lot["lot_count"]},
        )
        db.add(row)
        db.commit()
    return _house_assignment_payload(row)


@router.get("/api/home/assignment", tags=["home"], summary="The signed-in user's persistent residential lot")
def home_assignment_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _ensure_house_assignment(db, auth_user_id)
    finally:
        db.close()


@router.get("/api/home/starter", tags=["home"], summary="Deterministic starter home when no BATISSE floor plan exists")
def home_starter_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return a persistent, walkable starter home and the user's lot.

    This is explicitly a fallback: upload a floor plan through BATISSE to
    replace it with a floor-plan-derived home.
    """
    db = database.get_db_session()
    try:
        assignment = _ensure_house_assignment(db, auth_user_id)
        geometry = home_generation.starter_geometry(auth_user_id)
        return {
            "ready_for_3d": True,
            "source": "starter-fallback",
            "caveat": geometry["caveat"],
            "geometry": geometry,
            "assignment": assignment,
        }
    finally:
        db.close()


@router.get("/api/home/starter/for/{host_user_id}", tags=["home"], summary="View a host's starter home if allowed")
def home_starter_for_host(host_user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return a host's starter home only when social home access allows it."""
    if host_user_id == auth_user_id:
        return home_starter_get(auth_user_id)
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host_user_id):
            raise HTTPException(status_code=403, detail="Access denied")
        has_active = db.query(database.HomeVisitSession).filter(
            database.HomeVisitSession.host_user_id == host_user_id,
            database.HomeVisitSession.visitor_user_id == auth_user_id,
            database.HomeVisitSession.status == "active",
        ).first() is not None
        if not _home_visit_allowed(db, host_user_id, auth_user_id, has_accepted_invite=has_active):
            raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
        assignment = _ensure_house_assignment(db, host_user_id)
        geometry = home_generation.starter_geometry(host_user_id)
        return {
            "ready_for_3d": True,
            "source": "starter-fallback",
            "caveat": geometry["caveat"],
            "geometry": geometry,
            "assignment": assignment,
            "visiting_host_id": host_user_id,
        }
    finally:
        db.close()


_AVATAR_OUTFIT_SLOTS = {
    "top", "outer", "dress", "bottom", "shoes", "bag",
    "necklace", "ring", "earrings", "bracelet", "watch",
}


