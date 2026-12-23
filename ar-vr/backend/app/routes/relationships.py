"""Player relationship progression endpoints (social read model)."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import database, player_relationships
from ..auth import get_current_user
from .social import _is_blocked

router = APIRouter()


@router.get("/api/social/relationships/me", tags=["social"], summary="My relationship progression with neighbours")
def relationships_me(
    limit: int = Query(default=100, ge=1, le=100),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = [
            row for row in player_relationships.relationships_for_user(db, auth_user_id, limit=limit)
            if not _is_blocked(db, auth_user_id, row["user_id"])
        ]
        return {"relationships": rows, "tiers": player_relationships.TIERS}
    finally:
        db.close()


@router.get("/api/social/relationships/{user_id}", tags=["social"], summary="Progression with one player")
def relationship_user(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if user_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Cannot form a relationship with yourself")
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, user_id):
            raise HTTPException(status_code=404, detail="User not found")
        account = db.query(database.Account).filter_by(id=user_id, is_active=True).first()
        if account is None:
            raise HTTPException(status_code=404, detail="User not found")
        payload = player_relationships.relationship_for(db, auth_user_id, user_id)
        payload["tiers"] = player_relationships.TIERS
        return payload
    finally:
        db.close()
