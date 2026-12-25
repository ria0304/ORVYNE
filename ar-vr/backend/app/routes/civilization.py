"""Autonomous civilization overview API."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter

from .. import database
from ..world import civilization

router = APIRouter()


@router.get("/api/world/civilization/overview", tags=["world"])
def civilization_overview() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return civilization.civilization_overview(db)
    finally:
        db.commit()
        db.close()
