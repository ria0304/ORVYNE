"""Society layer and player progression API."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Request

from .. import database
from ..auth import get_current_user
from ..world import player_progression, society_layer

router = APIRouter()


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
def get_player_progression(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return player_progression.progression_payload(db, auth_user_id)
    finally:
        db.commit()
        db.close()
