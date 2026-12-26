"""Autonomous NPC society simulation API."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Query

from .. import database
from ..npc import autonomous

router = APIRouter()


@router.get("/api/world/society/overview", tags=["world"])
def society_overview(limit: int = Query(default=20, ge=1, le=100)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return autonomous.society_overview(db, limit=limit)
    finally:
        db.commit()
        db.close()
