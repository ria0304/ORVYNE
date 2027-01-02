"""Player reputation endpoints (social read model)."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import database, reputation
from ..auth import get_current_user
from .social import _is_blocked

router = APIRouter()


@router.get("/api/social/reputation/me", tags=["social"], summary="My cross-system reputation and breakdown")
def reputation_me(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        payload = reputation.reputation_for(db, auth_user_id)
        payload["leaderboard_rank"] = reputation.rank_for(db, auth_user_id)
        payload["tiers"] = reputation.TIERS
        return payload
    finally:
        db.close()


@router.get("/api/social/reputation/leaderboard", tags=["social"], summary="Player reputation leaderboard")
def reputation_leaderboard(
    limit: int = Query(default=20, ge=1, le=100),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = [
            row for row in reputation.leaderboard(db, limit=limit)
            if not _is_blocked(db, auth_user_id, row["user_id"])
        ]
        return {"leaderboard": rows}
    finally:
        db.close()


@router.get("/api/social/reputation/{user_id}", tags=["social"], summary="A player's public reputation breakdown")
def reputation_user(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, user_id):
            raise HTTPException(status_code=404, detail="User not found")
        account = db.query(database.Account).filter_by(id=user_id, is_active=True).first()
        if account is None:
            raise HTTPException(status_code=404, detail="User not found")
        payload = reputation.reputation_for(db, user_id)
        payload["leaderboard_rank"] = reputation.rank_for(db, user_id)
        return payload
    finally:
        db.close()
