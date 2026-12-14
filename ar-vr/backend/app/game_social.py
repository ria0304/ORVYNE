"""Social layer for the persistent game (Pack 9): closet swaps + garment diary.

Mounted under /api/game/social by game.py. Friends, blocks, home visits,
communities, careers and commissions already live in main.py/services —
this module adds only what the game shell was missing:

- closet swaps: lend a *cosmetic copy* of a look to a friend for the day
  (originals are never moved or lost), auto-expire next day, idempotent
  return;
- garment diary: per-garment memory threads aggregated from completed
  mission looks (where worn) and NPC friendship outfit memory (who noticed).

All free-text from players (swap labels) passes the profanity filter.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import database
from .auth import get_current_user
from .game_missions import MISSIONS
from .game_scoring import item_key
from .npc_friendship import PERSONAS

router = APIRouter(prefix="/social", tags=["game-social"])

_PROFANITY = {
    "damn", "hell", "shit", "fuck", "bitch", "asshole", "bastard", "whore",
    "slut", "dick", "piss", "crap",
}


def filter_text(text: Any, limit: int = 160) -> str:
    """Replace profanity with asterisks (case-insensitive, whole words)."""
    cleaned = str(text or "").strip()
    for word in _PROFANITY:
        cleaned = re.sub(rf"\b{word}\b", "*" * len(word), cleaned, flags=re.IGNORECASE)
    return cleaned[:limit]


class SwapCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    friend_id: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=160)
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    day_index: int = 0


class SwapReturnBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day_index: int = 0


def _are_friends(db: Any, a: str, b: str) -> bool:
    ua, ub = (a, b) if a < b else (b, a)
    return db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first() is not None


def _is_blocked(db: Any, a: str, b: str) -> bool:
    return (
        db.query(database.UserBlock).filter_by(blocker_id=a, blocked_id=b).first() is not None
        or db.query(database.UserBlock).filter_by(blocker_id=b, blocked_id=a).first() is not None
    )


def _display_name(db: Any, user_id: str) -> str:
    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if profile and profile.display_name:
        return str(profile.display_name)
    account = db.query(database.Account).filter_by(id=user_id).first()
    return (account.full_name if account and account.full_name else "") or f"Resident {str(user_id)[:6]}"


def _swap_payload(row: Any) -> Dict[str, Any]:
    return {
        "swap_id": row.swap_id,
        "owner_id": row.owner_id,
        "borrower_id": row.borrower_id,
        "label": row.label or "",
        "look": row.look or {},
        "day_index": int(row.day_index or 0),
        "status": row.status,
    }


def _expire_stale(db: Any, user_id: str, day_index: int) -> None:
    stale = (
        db.query(database.ClosetSwap)
        .filter(
            database.ClosetSwap.status == "active",
            database.ClosetSwap.day_index < int(day_index),
        )
        .all()
    )
    touched = False
    for row in stale:
        if user_id in (row.owner_id, row.borrower_id):
            row.status = "expired"
            touched = True
    if touched:
        db.flush()


@router.post("/swaps", summary="Lend a cosmetic copy of a look to a friend for the day")
def create_swap(body: SwapCreateBody, auth_user_id: str = Depends(get_current_user)):
    friend_id = body.friend_id.strip()
    if not friend_id or friend_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Pick a friend to swap with (not yourself).")
    if not body.items:
        raise HTTPException(status_code=422, detail="Lend a look with at least one piece — wear something first.")
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, friend_id):
            raise HTTPException(status_code=403, detail="You cannot swap looks with this person.")
        if not _are_friends(db, auth_user_id, friend_id):
            raise HTTPException(status_code=403, detail="Closet swaps are for friends — send a friend request first.")
        # Only garment fields are copied; the lender's originals never move.
        look_items = [
            {
                "slot": str(i.get("slot") or ""),
                "category": str(i.get("category") or i.get("slot") or ""),
                "item_id": str(i.get("item_id") or ""),
                "name": str(i.get("name") or ""),
                "color": str(i.get("color") or ""),
            }
            for i in body.items if isinstance(i, dict)
        ]
        row = database.ClosetSwap(
            swap_id=uuid.uuid4().hex,
            owner_id=auth_user_id,
            borrower_id=friend_id,
            label=filter_text(body.label or "A borrowed look"),
            look={"items": look_items},
            day_index=max(0, int(body.day_index or 0)),
            status="active",
        )
        db.add(row)
        db.commit()
        return {"success": True, "swap": _swap_payload(row)}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/swaps", summary="My closet swaps (lent and borrowed)")
def list_swaps(day_index: int = 0, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        _expire_stale(db, auth_user_id, day_index)
        rows = (
            db.query(database.ClosetSwap)
            .filter(
                (database.ClosetSwap.owner_id == auth_user_id)
                | (database.ClosetSwap.borrower_id == auth_user_id)
            )
            .order_by(database.ClosetSwap.id.desc())
            .limit(30)
            .all()
        )
        db.commit()
        return {
            "success": True,
            "swaps": [
                {
                    **_swap_payload(row),
                    "direction": "lent" if row.owner_id == auth_user_id else "borrowed",
                    "other_name": _display_name(db, row.borrower_id if row.owner_id == auth_user_id else row.owner_id),
                }
                for row in rows
            ],
        }
    finally:
        db.close()


@router.post("/swaps/{swap_id}/return", summary="Return a borrowed look (idempotent)")
def return_swap(swap_id: str, body: SwapReturnBody, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        row = db.query(database.ClosetSwap).filter_by(swap_id=swap_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Swap not found")
        if auth_user_id not in (row.owner_id, row.borrower_id):
            raise HTTPException(status_code=403, detail="This swap is not yours to return")
        replayed = row.status != "active"
        if not replayed:
            row.status = "returned"
        db.commit()
        return {"success": True, "replayed": replayed, "swap": _swap_payload(row)}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/diary", summary="Garment diary: where worn, who noticed, how often")
def garment_diary(auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        completed = (
            db.query(database.GameMissionProgress)
            .filter_by(user_id=auth_user_id, status="completed")
            .order_by(database.GameMissionProgress.id.asc())
            .all()
        )
        notices: Dict[str, List[str]] = {}
        friendships = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id).all()
        for rel in friendships:
            npc_name = PERSONAS.get(rel.npc_id, {}).get("name", rel.npc_id)
            for entry in rel.seen_looks or []:
                if not isinstance(entry, dict):
                    continue
                for key in entry.get("keys") or []:
                    notices.setdefault(str(key), [])
                    if npc_name not in notices[str(key)]:
                        notices[str(key)].append(npc_name)

        garments: Dict[str, Dict[str, Any]] = {}
        captures_total = db.query(database.Captures).filter_by(user_id=auth_user_id).count()
        for row in completed:
            mission = MISSIONS.get(row.mission_id) or {}
            score = row.score or {}
            seen_in_look: set[str] = set()
            for item in score.get("items") or []:
                if not isinstance(item, dict):
                    continue
                key = item_key(item)
                if key in seen_in_look:
                    continue
                seen_in_look.add(key)
                entry = garments.setdefault(key, {
                    "key": key,
                    "name": str(item.get("name") or item.get("category") or "Garment"),
                    "color": str(item.get("color") or ""),
                    "category": str(item.get("category") or ""),
                    "wears": 0,
                    "missions": [],
                    "last_location": mission.get("location_label") or "",
                    "noticed_by": notices.get(key, []),
                })
                entry["wears"] += 1
                entry["missions"].append(row.mission_id)
                entry["last_location"] = mission.get("location_label") or entry["last_location"]
        entries = sorted(garments.values(), key=lambda e: (-e["wears"], e["name"]))
        return {"success": True, "garments": entries[:30], "captures_total": int(captures_total)}
    finally:
        db.close()
