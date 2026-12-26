"""Autonomous NPC family and generation API."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Query

from .. import database
from ..npc import families

router = APIRouter()


def _translate(exc: BaseException) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


@router.get("/api/world/families/overview", tags=["world"])
def family_overview() -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return families.family_overview(db)
    finally:
        db.commit()
        db.close()


@router.get("/api/world/families", tags=["world"])
def family_list(
    status: str | None = Query(default=None),
    destination_id: str | None = Query(default=None),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {
            "families": families.list_families(
                db, status=status, destination_id=destination_id,
            )
        }
    finally:
        db.commit()
        db.close()


@router.get("/api/world/families/{family_id}", tags=["world"])
def family_detail(family_id: str) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return families.get_family(db, family_id)
    except Exception as exc:
        raise _translate(exc) from exc
    finally:
        db.commit()
        db.close()
