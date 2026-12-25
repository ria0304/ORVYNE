"""Society layer and player progression API."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Header

from .. import database
from ..world import player_progression, society_layer

router = APIRouter()


def _user_id(x_user_id: Optional[str]) -> str:
    return (x_user_id or "guest").strip() or "guest"


@router.get("/api/world/society/overview", tags=["world"])
def society_overview() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return society_layer.society_layer_overview(db)
    finally:
        db.commit()
        db.close()


@router.get("/api/world/society/organizations", tags=["world"])
def society_organizations() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"organizations": society_layer.list_organizations(db)}
    finally:
        db.commit()
        db.close()


@router.get("/api/world/society/proposals", tags=["world"])
def society_proposals(status: Optional[str] = None) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"proposals": society_layer.list_proposals(db, status=status)}
    finally:
        db.commit()
        db.close()


@router.get("/api/player/progression", tags=["player"])
def get_player_progression(x_user_id: Optional[str] = Header(default="guest")) -> Dict[str, Any]:
    user_id = _user_id(x_user_id)
    db = database.get_db_session()
    try:
        return player_progression.progression_payload(db, user_id)
    finally:
        db.commit()
        db.close()
