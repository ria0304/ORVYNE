"""ORVYNE game shell: missions, style judging, rewards and persistent state.

This module is the authoritative game contract for the first playable slice.
It deliberately builds on the existing wallet ledger and progression tables so
coins, XP and unlocks are granted exactly once and survive reloads.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func

from . import database, mall, progression_service
from .auth import get_current_user

router = APIRouter(prefix="/api/game", tags=["game"])

RANK_THRESHOLDS: tuple[tuple[int, str], ...] = (
    (0, "Newcomer"),
    (300, "Regular"),
    (900, "Tastemaker"),
    (1800, "Muse"),
    (3000, "Icon"),
)

MISSIONS: Dict[str, Dict[str, Any]] = {
    "lane-welcome": {
        "id": "lane-welcome",
        "title": "First Impression",
        "giver": "Luna",
        "description": "Luna has booked you a styling introduction at Studio 12. Meet Ines and show the Lane what you brought with you.",
        "dress_code": "Warm neutrals, smart casual",
        "theme": "warm neutrals",
        "location_id": "neighbour-studio",
        "location_label": "Studio 12 · ORVYNE Lane",
        "unlock_key": "furniture:amber-floor-lamp",
        "unlock_kind": "furniture",
        "unlock_label": "Amber floor lamp",
        "next_mission": None,
    }
}

WARM_WORDS = {
    "amber", "beige", "bronze", "brown", "burgundy", "camel", "caramel", "champagne",
    "coral", "cream", "gold", "ivory", "mustard", "orange", "peach", "pink", "red",
    "rose", "rust", "sand", "terracotta", "tan", "warm", "yellow",
}
NEUTRAL_WORDS = {"black", "charcoal", "grey", "gray", "silver", "white", "slate", "stone"}


class MissionCompleteBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    location_id: str = Field(default="", max_length=120)
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)


def _rank_for_xp(xp: int) -> tuple[str, int]:
    idx = 0
    for index, (threshold, _label) in enumerate(RANK_THRESHOLDS):
        if xp >= threshold:
            idx = index
    return RANK_THRESHOLDS[idx][1], idx


def _mission_row(db: Any, user_id: str, mission_id: str) -> Optional[database.GameMissionProgress]:
    return (
        db.query(database.GameMissionProgress)
        .filter_by(user_id=user_id, mission_id=mission_id)
        .first()
    )


def _mission_payload(row: Optional[database.GameMissionProgress], mission: Dict[str, Any]) -> Dict[str, Any]:
    status = row.status if row else "available"
    step = row.step if row else 0
    objectives = [
        {"id": "accept", "label": "Accept the invitation from Luna", "done": status != "available"},
        {"id": "travel", "label": f"Travel to {mission['location_label']}", "done": status in ("completed",) or step >= 2},
        {"id": "style", "label": "Put together a look that fits the dress code", "done": status == "completed"},
        {"id": "reward", "label": "Collect your stars and reward", "done": status == "completed"},
    ]
    return {
        "id": mission["id"],
        "title": mission["title"],
        "giver": mission["giver"],
        "description": mission["description"],
        "dress_code": mission["dress_code"],
        "theme": mission["theme"],
        "location_id": mission["location_id"],
        "location_label": mission["location_label"],
        "status": status,
        "step": step,
        "stars": row.stars if row else None,
        "score": row.score if row else None,
        "objectives": objectives,
    }


def _state_payload(db: Any, user_id: str) -> Dict[str, Any]:
    wallet = mall.get_wallet(db, user_id)
    mastery = progression_service.mastery_payload(db, user_id)
    xp = int(mastery.get("global_xp") or 0)
    rank, rank_index = _rank_for_xp(xp)

    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    avatar_saved = bool(profile and (profile.display_name or profile.model_spec))
    display_name = (profile.display_name if profile and profile.display_name else "") or "Newcomer"

    missions = []
    active = None
    for mission in MISSIONS.values():
        row = _mission_row(db, user_id, mission["id"])
        view = _mission_payload(row, mission)
        missions.append(view)
        if view["status"] in ("accepted", "active", "ready_to_rate"):
            active = view

    unlocks = (
        db.query(database.GameUnlock)
        .filter_by(user_id=user_id)
        .order_by(database.GameUnlock.created_at.asc())
        .all()
    )
    db.commit()
    return {
        "success": True,
        "player": {
            "display_name": display_name,
            "avatar_saved": avatar_saved,
            "style_level": int(mastery.get("global_level") or 1),
            "style_xp": xp,
            "next_level_xp": int(mastery.get("next_level_xp") or 0),
            "title": mastery.get("active_title") or rank,
            "rank": rank,
            "rank_index": rank_index,
        },
        "wallet": {
            "credits": int(wallet.get("credits") or 0),
            "currency": wallet.get("currency") or "ORV",
            "owned_count": sum(int(v) for v in (wallet.get("owned") or {}).values() if isinstance(v, int)),
        },
        "missions": missions,
        "active_mission": active,
        "unlocks": [
            {"key": row.unlock_key, "kind": row.unlock_kind, "label": row.label, "source": row.source}
            for row in unlocks
        ],
    }


def _color_key(value: Any) -> str:
    return str(value or "").strip().lower().lstrip("#")


def _is_warm(value: Any) -> Optional[bool]:
    text = _color_key(value)
    if not text:
        return None
    if len(text) == 6 and all(ch in "0123456789abcdef" for ch in text):
        r, g, b = (int(text[i:i + 2], 16) for i in (0, 2, 4))
        if r - b >= 18 and r >= g - 10:
            return True
        if abs(r - b) <= 16 and r >= 170:
            return None
        return False
    words = set(text.replace("-", " ").replace("_", " ").split())
    if words & WARM_WORDS:
        return True
    if words & NEUTRAL_WORDS:
        return None
    return False


def _category(item: Dict[str, Any]) -> str:
    return str(item.get("category") or item.get("slot") or item.get("kind") or "").strip().lower()


def score_outfit(items: Iterable[Dict[str, Any]], theme: str) -> Dict[str, Any]:
    """Deterministic, body-neutral style score used when WYA is unavailable.

    The breakdown is explicit so the UI can explain the result. Body type is
    never read. Re-wearing is allowed; only the combination is judged.
    """
    rows = [item for item in items if isinstance(item, dict)]
    categories = [_category(item) for item in rows]
    colours = [item.get("color") for item in rows if _color_key(item.get("color"))]

    warm = [flag for flag in (_is_warm(c) for c in colours) if flag is not None]
    warm_ratio = (sum(1 for flag in warm if flag) / len(warm)) if warm else 0.0
    theme_score = round(100 * (0.75 * warm_ratio + 0.25 * (1 if warm else 0)))

    families = {_color_key(c) for c in colours}
    if len(families) <= 2:
        harmony = 92
    elif len(families) == 3:
        harmony = 74
    elif len(families) == 4:
        harmony = 58
    else:
        harmony = 40

    has_top = any(c in {"top", "shirt", "blouse", "sweater", "outer", "jacket", "coat"} for c in categories)
    has_bottom = any(c in {"bottom", "pants", "trousers", "skirt", "jeans"} for c in categories)
    has_dress = any(c in {"dress", "gown", "jumpsuit"} for c in categories)
    has_shoes = any(c in {"shoes", "boots", "heels", "sneakers"} for c in categories)
    occasion = 35
    occasion += 30 if (has_dress or (has_top and has_bottom)) else 0
    occasion += 20 if has_shoes else 0
    occasion += 15 if any(c in {"outer", "bag", "necklace", "earrings", "ring", "bracelet", "accessory", "jewellery"} for c in categories) else 0
    occasion = min(100, occasion)

    distinct = len(set(categories))
    originality = min(100, 35 + distinct * 12 + max(0, len(rows) - 2) * 4)

    total = round(theme_score * 0.35 + harmony * 0.25 + occasion * 0.20 + originality * 0.20)
    stars = 3 if total >= 78 else 2 if total >= 55 else 1
    return {
        "total": total,
        "stars": stars,
        "breakdown": {
            "theme": theme_score,
            "harmony": harmony,
            "occasion": occasion,
            "originality": originality,
        },
        "theme": theme,
        "judge": "local-deterministic",
        "body_neutral": True,
    }


def _grant_coins(db: Any, user_id: str, amount: int, key: str, mission_id: str) -> int:
    existing = (
        db.query(database.MallTransactions)
        .filter_by(user_id=user_id, idempotency_key=key)
        .first()
    )
    if existing is not None:
        return int(existing.amount or 0)
    row = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    if row is None:
        mall.get_wallet(db, user_id)
        row = db.query(database.MallWallets).filter_by(user_id=user_id).one()
    balance = int(row.credits or 0) + max(0, int(amount))
    row.credits = balance
    row.version = int(row.version or 0) + 1
    db.add(database.MallTransactions(
        user_id=user_id,
        wallet_id=row.id,
        type="game_reward",
        amount=max(0, int(amount)),
        balance_after=balance,
        currency=row.currency or "ORV",
        idempotency_key=key,
        description=f"Mission reward · {mission_id}",
        details={"mission_id": mission_id, "source": "game"},
        created_at=datetime.now(timezone.utc),
    ))
    db.flush()
    return max(0, int(amount))


def _grant_unlock(db: Any, user_id: str, mission: Dict[str, Any], key: str) -> Optional[str]:
    if not key:
        return None
    existing = db.query(database.GameUnlock).filter_by(user_id=user_id, unlock_key=key).first()
    if existing is None:
        db.add(database.GameUnlock(
            user_id=user_id,
            unlock_key=key,
            unlock_kind=mission["unlock_kind"],
            label=mission["unlock_label"],
            source=f"mission:{mission['id']}",
        ))
        db.flush()
    return key


def _reward_key(mission_id: str, kind: str) -> str:
    """Stable key: one grant per user, mission and reward kind. Never stars."""
    return f"game:{mission_id}:{kind}"


def _grant_audit(
    db: Any,
    user_id: str,
    mission_id: str,
    kind: str,
    *,
    coins: int = 0,
    xp: int = 0,
    unlock_key: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    key = _reward_key(mission_id, kind)
    if db.query(database.GameRewardGrant).filter_by(user_id=user_id, grant_key=key).first() is not None:
        return
    db.add(database.GameRewardGrant(
        user_id=user_id,
        mission_id=mission_id,
        reward_kind=kind,
        grant_key=key,
        coins=int(coins),
        xp=int(xp),
        unlock_key=unlock_key,
        details=details or {},
    ))
    db.flush()


@router.get("/state", summary="Load the persistent ORVYNE game state")
def game_state(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _state_payload(db, auth_user_id)
    finally:
        db.close()


@router.post("/missions/{mission_id}/accept", summary="Accept a mission from Luna")
def accept_mission(mission_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    mission = MISSIONS.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    db = database.get_db_session()
    try:
        row = _mission_row(db, auth_user_id, mission_id)
        if row is None:
            row = database.GameMissionProgress(
                user_id=auth_user_id,
                mission_id=mission_id,
                status="available",
                step=0,
                score={},
            )
            db.add(row)
            db.flush()
        if row.status == "available":
            row.status = "accepted"
            row.step = 1
            row.accepted_at = datetime.now(timezone.utc)
            db.commit()
        return {"success": True, "mission": _mission_payload(row, mission)}
    finally:
        db.close()


@router.post("/missions/{mission_id}/complete", summary="Submit a look and complete a mission")
def complete_mission(
    mission_id: str,
    body: MissionCompleteBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    mission = MISSIONS.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission not found")

    db = database.get_db_session()
    try:
        row = _mission_row(db, auth_user_id, mission_id)
        if row is None or row.status == "available":
            raise HTTPException(status_code=409, detail="Accept the mission before completing it")
        if row.status == "completed":
            grants = db.query(database.GameRewardGrant).filter_by(
                user_id=auth_user_id, mission_id=mission_id
            ).all()
            by_kind = {grant.reward_kind: grant for grant in grants}
            return {
                "success": True,
                "replayed": True,
                "mission": _mission_payload(row, mission),
                "rating": row.score or {},
                "rewards": {
                    "coins": int(by_kind["coins"].coins) if "coins" in by_kind else 0,
                    "xp": int(by_kind["xp"].xp) if "xp" in by_kind else 0,
                    "unlock": by_kind["unlock"].unlock_key if "unlock" in by_kind else None,
                },
            }
        if body.location_id != mission["location_id"]:
            raise HTTPException(status_code=409, detail="You must be at the mission location to submit this look")

        rating = score_outfit(body.items, mission["theme"])
        stars = int(rating["stars"])
        coins = 30 + stars * 30
        xp = 10 + stars * 15
        unlock_key = mission["unlock_key"] if stars >= 2 else "garment:ivory-scarf"
        unlock_label = mission["unlock_label"] if stars >= 2 else "Ivory scarf"

        row.status = "completed"
        row.step = 3
        row.stars = stars
        row.score = rating
        row.completed_at = datetime.now(timezone.utc)

        xp_result = progression_service.award_xp(
            db,
            auth_user_id,
            pillar="stylist",
            xp=xp,
            source_kind="game_mission_completed",
            detail={"mission_id": mission_id, "stars": stars, "score": rating["total"]},
            dedupe_key=f"game:{mission_id}:xp",
        )
        _grant_coins(db, auth_user_id, coins, f"game:{mission_id}:coins", mission_id)
        _grant_unlock(db, auth_user_id, mission, unlock_key)
        db.add(database.GameRewardGrant(
            user_id=auth_user_id,
            mission_id=mission_id,
            grant_key=f"mission:{mission_id}",
            coins=coins,
            xp=xp,
            unlock_key=unlock_key,
            details={"stars": stars, "score": rating},
        ))
        db.commit()

        return {
            "success": True,
            "replayed": False,
            "xp_awarded": int(xp_result.get("awarded") or 0),
            "mission": _mission_payload(row, mission),
            "rating": rating,
            "rewards": {"coins": coins, "xp": xp, "unlock": unlock_key, "unlock_label": unlock_label},
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Mission completion failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.get("/leaderboard/reputation", summary="Reputation rank thresholds for the Lane")
def reputation_ranks() -> Dict[str, Any]:
    return {
        "ranks": [
            {"name": name, "min_xp": threshold, "index": index}
            for index, (threshold, name) in enumerate(RANK_THRESHOLDS)
        ]
    }
