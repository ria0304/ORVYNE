"""ORVYNE game shell: missions, style judging, rewards and persistent state.

This module is the authoritative game contract for the first playable slice.
It deliberately builds on the existing wallet ledger and progression tables so
coins, XP and unlocks are granted exactly once and survive reloads.
"""

from __future__ import annotations

import logging
import re as _re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .. import database, mall
from ..auth import get_current_user, get_wya_token
from ..home import build as _home_build_module
from ..home import collab as _home_collab_module
from ..npc import friendship as npc_friendship
from ..services import inventory_service, progression_service, story_service
from . import clock as game_clock
from . import events as _game_events_module
from . import social as _game_social_module
from .achievements import evaluate_achievements
from .missions import MISSIONS
from .scoring import item_key, score_outfit

router = APIRouter(prefix="/api/game", tags=["game"])

logger = logging.getLogger(__name__)

RANK_THRESHOLDS: tuple[tuple[int, str], ...] = (
    (0, "Newcomer"),
    (300, "Regular"),
    (900, "Tastemaker"),
    (1800, "Muse"),
    (3000, "Icon"),
)

class MissionCompleteBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    location_id: str = Field(default="", max_length=120)
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    # Presentation context (Pack 3): stored with the score so achievements
    # (rain-ready, night owl, golden hour) and repeat calls are honest.
    hour: float | None = Field(default=None)
    weather: str = Field(default="", max_length=24)
    day_index: int | None = Field(default=None)
    # Icon Mode (bonus NG+): effective only after all 10 chapters are complete.
    ng_plus: bool = False
    elapsed_seconds: Optional[float] = Field(default=None, ge=0.0, le=7200.0)


class NpcTalkBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    hour: float = Field(default=12)
    weather: str = Field(default="clear", max_length=24)
    day_index: int | None = Field(default=None)
    location_id: str = Field(default="", max_length=120)
    location_label: str = Field(default="", max_length=120)
    scheduled_line: str = Field(default="", max_length=400)
    activity: str = Field(default="", max_length=160)
    # Meaningful world moments the neighbour should remember (purchases,
    # furniture placed, venue/festival visits). Bounded and de-duplicated.
    world_events: list[dict[str, Any]] = Field(default_factory=list, max_length=8)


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


def _mission_payload(row: Optional[database.GameMissionProgress], mission: Dict[str, Any], locked_reason: Optional[str] = None, db: Any | None = None) -> Dict[str, Any]:
    status = row.status if row else "available"
    step = row.step if row else 0
    objectives = [
        {"id": "accept", "label": "Accept the invitation from Luna", "done": status != "available"},
        {"id": "travel", "label": f"Travel to {mission['location_label']}", "done": status in ("completed",) or step >= 2},
        {"id": "style", "label": "Put together a look that fits the dress code", "done": status == "completed"},
        {"id": "reward", "label": "Collect your stars and reward", "done": status == "completed"},
    ]
    branches = mission.get("branches")
    active_branch = None
    if branches and row and row.status == "completed" and db is not None:
        # Check which branch was taken
        branch_unlocks = db.query(database.GameUnlock).filter(
            database.GameUnlock.user_id == row.user_id,
            database.GameUnlock.unlock_key.startswith(f"branch:{mission['id']}:")
        ).all()
        if branch_unlocks:
            taken_key = branch_unlocks[-1].unlock_key[len("branch:"):]
            for branch in branches:
                if branch.get("branch_key") in taken_key:
                    active_branch = branch
                    break

    return {
        "id": mission["id"],
        "title": mission["title"],
        "season": mission.get("season"),
        "giver": mission["giver"],
        "giver_id": mission.get("giver_id"),
        "description": mission["description"],
        "dress_code": mission["dress_code"],
        "theme": mission["theme"],
        "theme_tags": mission.get("theme_tags") or [],
        "location_id": mission["location_id"],
        "location_label": mission["location_label"],
        "time_limit_seconds": int(mission.get("time_limit_seconds", 180) or 180),
        "requires": mission.get("requires"),
        "min_rank_index": int(mission.get("min_rank_index") or 0),
        "locked_reason": locked_reason,
        "status": status,
        "step": step,
        "stars": row.stars if row else None,
        "score": row.score if row else None,
        "objectives": objectives,
        "branches": branches or [],
        "active_branch": active_branch,
    }


def _locked_reason(db: Any, user_id: str, mission: Dict[str, Any], xp: int, mission_name: str | None = None) -> Optional[str]:
    requires = mission.get("requires")
    if requires:
        prereq = _mission_row(db, user_id, requires)
        if prereq is None or prereq.status != "completed":
            prereq_title = MISSIONS.get(requires, {}).get("title", requires)
            return f"Complete “{prereq_title}” first"
    _rank, rank_index = _rank_for_xp(int(xp or 0))
    min_rank = int(mission.get("min_rank_index") or 0)
    if rank_index < min_rank:
        return f"Requires {RANK_THRESHOLDS[min_rank][1]} rank"
    # Check branch prerequisites
    branches = mission.get("branches")
    if branches:
        for branch in branches:
            branch_key = branch.get("branch_key")
            if branch_key:
                # Check if this branch is already taken (via game_unlocks)
                mission_id = mission_name or mission.get("id", "")
                unlock_key = f"branch:{mission_id}:{branch_key}"
                existing = db.query(database.GameUnlock).filter_by(
                    user_id=user_id, unlock_key=unlock_key
                ).first()
                if not existing:
                    branch_if_met = branch.get("if_met")
                    if branch_if_met:
                        # Check if the condition is met (e.g., another mission completed)
                        if branch_if_met not in (mission.get("requires") or []):
                            return f"Complete “{branch_if_met}” first to take this branch"
    return None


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
        view = _mission_payload(row, mission, _locked_reason(db, user_id, mission, xp), db)
        missions.append(view)
        if view["status"] in ("accepted", "active", "ready_to_rate"):
            active = view

    unlocks = (
        db.query(database.GameUnlock)
        .filter_by(user_id=user_id)
        .order_by(database.GameUnlock.created_at.asc())
        .all()
    )
    achievements = evaluate_achievements(db, user_id, wallet, rank_index)
    friendships = npc_friendship.friendships_payload(db, user_id)
    wallet_owned = sum(int(v) for v in (wallet.get("owned") or {}).values() if isinstance(v, int))
    owned_count = max(wallet_owned, inventory_service.total_quantity(db, user_id))
    
    # Check long-term milestones
    milestones: list[dict[str, Any]] = []
    if db:
        mastery = progression_service.mastery_payload(db, user_id)
        # Milestone checking requires the db session; integrate simply here
        # by checking the mastery payload data we already have
        g_level = int(mastery.get("global_level") or 1)
        completed_missions = (
            db.query(database.GameMissionProgress)
            .filter_by(user_id=user_id, status="completed")
            .count()
        )
        stars_total = 0
        completed = (
            db.query(database.GameMissionProgress)
            .filter_by(user_id=user_id, status="completed")
            .all()
        )
        for r in completed:
            stars_total += int(r.stars or 0)
        distinct_categories = len(set(
            str(item.get("color") or item.get("slot") or "").strip().lower().lstrip("#")
            for r in completed
            for item in (r.score or {}).get("items") or []
            if isinstance(item, dict)
        )) if completed else 0
        owned_count_2 = max(wallet_owned, inventory_service.total_quantity(db, user_id))
        npc_rows = db.query(database.NpcFriendship).filter_by(user_id=user_id).all()
        total_talks = sum(int(r.talks or 0) for r in npc_rows)
        captures_count = db.query(database.Captures).filter_by(user_id=user_id).count()
        
    # Check long-term milestones
    claimed: set[str] = set(mastery.get("milestones_claimed") or [])
    MILESTONE_RULES: tuple[tuple[str, str, int, str], ...] = (
        ("First Steps", "completed_1_mission", 1, "Complete your first mission"),
        ("Lane Regular", "completed_3_missions", 3, "Complete 3 missions on the Lane"),
        ("Tastemaker", "completed_6_missions", 6, "Complete 6 missions on the Lane"),
        ("Season Collector", "seasons_completed", 4, "Complete missions in all 4 seasons"),
        ("Star Collector", "stars_total", 10, "Earn 10 mission stars in total"),
        ("Perfect Season", "stars_total", 25, "Earn 25 mission stars in total"),
        ("Full Wardrobe", "distinct_categories", 8, "Try 8 different garment categories"),
        ("Collector", "owned_count", 50, "Own 50 items in your inventory"),
        ("Reputation Regular", "global_level", 2, "Reach Regular reputation rank"),
        ("Reputation Tastemaker", "global_level", 3, "Reach Tastemaker reputation rank"),
        ("Reputation Muse", "global_level", 4, "Reach Muse reputation rank"),
        ("Reputation Icon", "global_level", 5, "Reach Icon reputation rank"),
        ("Master Craftsman", "items_crafted", 20, "Craft 20 items"),
        ("Social Butterfly", "total_talks", 50, "Have 50 conversations with neighbours"),
        ("Photographer", "captures", 20, "Capture 20 photo moments"),
    )
    for rule_id, rule_scope, rule_target, rule_desc in MILESTONE_RULES:
        if rule_id in claimed:
            continue
        achieved = False
        current = 0
        if rule_scope == "completed_1_mission" or rule_scope == "completed_3_missions" or rule_scope == "completed_6_missions":
            current = completed_missions
        elif rule_scope == "stars_total":
            current = stars_total
        elif rule_scope == "distinct_categories":
            current = distinct_categories
        elif rule_scope == "owned_count":
            current = owned_count_2
        elif rule_scope == "global_level":
            current = g_level
        elif rule_scope == "total_talks":
            current = total_talks
        elif rule_scope == "captures":
            current = captures_count
        
        if current >= rule_target and rule_target > 0:
            achieved = True
            milestones.append({
                "id": rule_id,
                "description": rule_desc,
                "target": rule_target,
                "achieved": achieved,
            })
    
    db.commit()
    return {
        "success": True,
        "npcs": friendships,
        "achievements": achievements,
        "milestones": milestones,
        "player": {
            "display_name": display_name,
            "avatar_saved": avatar_saved,
            "style_level": int(mastery.get("global_level") or 1),
            "level_base_xp": progression_service.global_xp_threshold_for_level(int(mastery.get("global_level") or 1)),
            "style_xp": xp,
            "next_level_xp": int(mastery.get("next_level_xp") or 0),
            "title": mastery.get("active_title") or rank,
            "rank": rank,
            "rank_index": rank_index,
        },
        "wallet": {
            "credits": int(wallet.get("credits") or 0),
            "currency": wallet.get("currency") or "ORV",
            "owned_count": owned_count,
        },
        "missions": missions,
        "active_mission": active,
        "unlocks": [
            {"key": row.unlock_key, "kind": row.unlock_kind, "label": row.label, "source": row.source}
            for row in unlocks
        ],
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
        inventory_service.record_reward_unlock(
            db, user_id, key,
            unlock_kind=str(mission.get("unlock_kind") or ""),
            label=str(mission.get("unlock_label") or key),
            transaction_id=f"reward:mission:{mission['id']}:{key}",
            details={"mission_id": mission["id"]},
        )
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


class ScorePreviewBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    theme: str = Field(default="signature", max_length=80)


class ScanAddBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    image: str = Field(default="", max_length=12_000_000)
    name: str = Field(default="", max_length=120)


@router.post("/score-preview", summary="Preview a style score without granting anything")
def score_preview(body: ScorePreviewBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Smart Mirror check (Pack 5): same deterministic judge as missions,
    but preview-only — no coins, XP, progress or unlocks are touched."""
    rating = score_outfit(body.items, body.theme or "signature")
    return {"success": True, "rating": rating}


# Reliable scan-add (Priority 3): only raster garment photos, capped to the
# same 8 MB encoded limit WYA itself enforces, with a category alias table so
# classifier wording ("Tops", "blouse", "denim jeans") lands in a known slot.
_SCAN_IMAGE_RE = _re.compile(
    r"^data:image/(?:png|jpe?g|webp);base64,[A-Za-z0-9+/=\s]+$", _re.IGNORECASE
)
_SCAN_MAX_ENCODED = 8 * 1024 * 1024
_CATEGORY_ALIASES: dict[str, str] = {
    "top": "top", "tops": "top", "shirt": "top", "blouse": "top", "tee": "top",
    "tshirt": "top", "t-shirt": "top", "sweater": "top", "knit": "top",
    "knitwear": "top", "hoodie": "outer", "cardigan": "outer",
    "bottom": "bottom", "bottoms": "bottom", "pants": "bottom", "trousers": "bottom",
    "jeans": "bottom", "denim": "bottom", "shorts": "bottom", "skirt": "bottom",
    "dress": "dress", "gown": "dress", "jumpsuit": "dress",
    "outer": "outer", "jacket": "outer", "coat": "outer", "blazer": "outer",
    "shoes": "shoes", "footwear": "shoes", "boots": "shoes", "heels": "shoes",
    "sneakers": "shoes", "bag": "bag", "handbag": "bag", "tote": "bag",
    "necklace": "necklace", "ring": "ring", "earrings": "earrings",
    "bracelet": "bracelet", "watch": "watch", "jewellery": "necklace", "jewelry": "necklace",
}


def _validate_scan_image(image: str) -> str:
    cleaned = (image or "").strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="A garment photo is needed before scanning.")
    if len(cleaned) > _SCAN_MAX_ENCODED:
        raise HTTPException(status_code=422, detail="That photo is too large to scan (max 8 MB). Nothing was added.")
    if not _SCAN_IMAGE_RE.match(cleaned):
        raise HTTPException(
            status_code=422,
            detail="That file is not a PNG, JPEG or WebP garment photo. Nothing was added.",
        )
    return cleaned


@router.post("/wardrobe/scan-add", summary="Classify a garment photo and add it to the WYA wardrobe")
async def wardrobe_scan_add(body: ScanAddBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Photo → WYA fabric scan → WYA wardrobe (the one wardrobe store).

    Honest failures: no/invalid image, no WYA link, or WYA down all return a
    typed error and add nothing. Low-confidence classifications (unknown
    category, or missing colour/fabric) are still filed — in the scan-
    normalised category — but flagged ``needs_review`` so the wardrobe UI
    prompts a one-tap correction through the item update endpoint. The photo
    is stored by WYA as the garment's image (the gateway keeps no copy).
    """
    image = _validate_scan_image(body.image)
    from ..services.wya_service import get_wya_service

    service = get_wya_service()
    try:
        token = get_wya_token(auth_user_id)
        classification = await service.scan_fabric(token, image)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"WYA wardrobe is unavailable right now — the garment was not added. ({str(exc)[:80]})",
        ) from exc
    if not isinstance(classification, dict):
        classification = {}
    nested = classification.get("classification") if isinstance(classification.get("classification"), dict) else {}
    merged = {**classification, **nested}
    raw_category = str(merged.get("category") or merged.get("type") or "").strip().lower()
    category = _CATEGORY_ALIASES.get(raw_category, "") or _CATEGORY_ALIASES.get(raw_category.replace(" ", ""), "")
    needs_review = not category
    category = category or "top"
    color_raw = merged.get("color") or merged.get("colour") or ""
    if isinstance(color_raw, dict):
        color = str(color_raw.get("hex") or color_raw.get("name") or "")
    elif isinstance(color_raw, list):
        color = str(color_raw[0]) if color_raw else ""
    else:
        color = str(color_raw)
    fabric = str(merged.get("fabric") or merged.get("material") or "")
    if not color or not fabric:
        needs_review = True
    name = body.name.strip() or str(merged.get("name") or f"{category.title()} piece")
    try:
        item = await service.add_wardrobe_item(token, {
            "name": name,
            "category": category,
            "color": color,
            "fabric": fabric,
            "image_url": image,
        })
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"WYA wardrobe is unavailable right now — the garment was not added. ({str(exc)[:80]})",
        ) from exc
    db = database.get_db_session()
    try:
        mirrored = inventory_service.record_wya_garment(
            db, auth_user_id, item if isinstance(item, dict) else {},
            category=category, name=name, color=color, fabric=fabric, commit=True,
        )
        if mirrored is None:
            raise ValueError("WYA garment has no item_id to mirror")
    except Exception as exc:
        db.rollback()
        logger.warning("Failed to mirror a WYA garment into the unified inventory", exc_info=True)
        # Compensate: the garment must not exist in WYA without an ownership
        # record. Remove it and report failure honestly instead of success.
        item_id = str(item.get("item_id") or "") if isinstance(item, dict) else ""
        removed = False
        if item_id:
            try:
                await service.delete_wardrobe_item(token, item_id)
                removed = True
            except Exception:
                logger.error("WYA rollback failed after inventory mirror failure", exc_info=True)
        raise HTTPException(
            status_code=503,
            detail=(
                "The garment was removed again because it could not be recorded in your inventory."
                if removed
                else "The garment could not be recorded in your inventory and could not be removed automatically — please check your wardrobe before scanning again."
            ),
        ) from exc
    finally:
        db.close()
    return {
        "success": True,
        "source": "wya",
        "item": item,
        "classification": merged,
        "needs_review": needs_review,
        "normalised_category": category,
    }


@router.post("/clock", summary="Anchor the server game clock (idempotent)")
def game_clock_anchor(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """First contact anchors the per-user clock; later calls just report it.

    Once anchored, per-day rewards derive the day server-side and ignore
    any client-supplied day_index (see game_clock.resolve_day).
    """
    db = database.get_db_session()
    try:
        payload = game_clock.anchor_clock(db, auth_user_id)
        db.commit()
        return {"success": True, **payload}
    finally:
        db.close()


@router.get("/clock", summary="Read the server game clock (never anchors)")
def game_clock_read(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, **game_clock.clock_payload(db, auth_user_id)}
    finally:
        db.close()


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
            mastery = progression_service.mastery_payload(db, auth_user_id)
            xp_now = int(mastery.get("global_xp") or 0)
            reason = _locked_reason(db, auth_user_id, mission, xp_now)
            if reason:
                db.rollback()
                raise HTTPException(status_code=409, detail=reason)
            row.status = "accepted"
            row.step = 1
            row.accepted_at = datetime.now(timezone.utc)
            db.commit()
        return {"success": True, "mission": _mission_payload(row, mission)}
    finally:
        db.close()


@router.post("/missions/{mission_id}/branch", summary="Select a branch in a branching mission")
def select_mission_branch(mission_id: str, branch_key: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    mission = MISSIONS.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    db = database.get_db_session()
    try:
        row = _mission_row(db, auth_user_id, mission_id)
        if row is None or row.status != "accepted":
            raise HTTPException(status_code=409, detail="Accept the mission first before selecting a branch")
        branches = mission.get("branches")
        if not branches:
            raise HTTPException(status_code=400, detail="This mission has no branching options")
        selected_branch = None
        for branch in branches:
            if branch.get("branch_key") == branch_key:
                selected_branch = branch
                break
        if selected_branch is None:
            raise HTTPException(status_code=400, detail="Invalid branch key")
        # Record the branch choice
        branch_unlock_key = f"branch:{mission_id}:{branch_key}"
        existing = db.query(database.GameUnlock).filter_by(
            user_id=auth_user_id, unlock_key=branch_unlock_key
        ).first()
        if not existing:
            db.add(database.GameUnlock(
                user_id=auth_user_id,
                unlock_key=branch_unlock_key,
                unlock_kind="decision",
                label=f"Branch choice: {branch_key} in {mission['id']}",
                source=f"mission:{mission_id}",
            ))
            db.flush()
        # Unlock the next mission in the branch
        next_mission_id = selected_branch.get("unlocks")
        if next_mission_id:
            next_row = _mission_row(db, auth_user_id, next_mission_id)
            if next_row is None:
                next_row = database.GameMissionProgress(
                    user_id=auth_user_id,
                    mission_id=next_mission_id,
                    status="available",
                    step=0,
                    score={},
                )
                db.add(next_row)
                db.flush()
            if next_row.status == "available":
                mastery = progression_service.mastery_payload(db, auth_user_id)
                xp_now = int(mastery.get("global_xp") or 0)
                reason = _locked_reason(db, auth_user_id, next_row, xp_now, mission=next_row)
                if reason:
                    db.rollback()
                    raise HTTPException(status_code=409, detail=reason)
            next_row.status = "accepted"
            next_row.step = 1
            next_row.accepted_at = datetime.now(timezone.utc)
        db.commit()
        return {"success": True, "mission": _mission_payload(row, mission), "next_mission": next_mission_id}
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
            rating = row.score or {}
            stars = int(rating.get("stars") or 0)
            giver = str(mission.get("giver") or "Client")
            return {
                "success": True,
                "replayed": True,
                "mission": _mission_payload(row, mission),
                "rating": rating,
                "rewards": {
                    "coins": int(by_kind["coins"].coins) if "coins" in by_kind else 0,
                    "xp": int(by_kind["xp"].xp) if "xp" in by_kind else 0,
                    "unlock": by_kind["unlock"].unlock_key if "unlock" in by_kind else None,
                    "unlock_label": mission.get("unlock_label"),
                },
                "client_reaction": {
                    "giver": giver,
                    "line": f"{giver} already rated this look.",
                    "mood": "pleased",
                    "stars": stars,
                },
            }
        if body.location_id != mission["location_id"]:
            raise HTTPException(status_code=409, detail="You must be at the mission location to submit this look")

        previous_rows = (
            db.query(database.GameMissionProgress)
            .filter_by(user_id=auth_user_id, status="completed")
            .all()
        )
        previous_sigs = [
            str((r.score or {}).get("signature"))
            for r in previous_rows if isinstance(r.score, dict) and (r.score or {}).get("signature")
        ]
        previous_keys = [
            [item_key(i) for i in ((r.score or {}).get("items") or []) if isinstance(i, dict)]
            for r in previous_rows if isinstance(r.score, dict)
        ]
        rating = score_outfit(
            body.items,
            mission["theme"],
            theme_tags=mission.get("theme_tags"),
            previous_signatures=previous_sigs,
            previous_item_keys=previous_keys,
        )
        # Phase 4 mechanics (deterministic, mission-specific).
        mechanics: Dict[str, Any] = {"mission_type": mission_id}
        if mission_id == "rush-order":
            limit = float(mission.get("time_limit_seconds") or 90)
            elapsed = float(body.elapsed_seconds) if body.elapsed_seconds is not None else limit
            speed_bonus = 8 if elapsed <= limit * 0.5 else 4 if elapsed <= limit * 0.8 else 0
            if speed_bonus:
                rating["total"] = min(100, int(rating["total"]) + speed_bonus)
                rating["breakdown"]["originality"] = min(100, int(rating["breakdown"].get("originality", 0)) + speed_bonus)
                rating["stars"] = 3 if rating["total"] >= 78 else 2 if rating["total"] >= 55 else 1
            mechanics.update({"type": "rush", "elapsed_seconds": round(elapsed, 2), "speed_bonus": speed_bonus})
        elif mission_id == "thrift-hunt":
            thrift_count = sum(1 for i in body.items if isinstance(i, dict) and ("thrift" in str(i.get("item_id") or "").lower() or "thrift" in str(i.get("name") or "").lower() or "vintage" in str(i.get("name") or "").lower()))
            thrift_bonus = 6 if thrift_count >= 2 else 3 if thrift_count >= 1 else 0
            if thrift_bonus:
                rating["total"] = min(100, int(rating["total"]) + thrift_bonus)
                rating["breakdown"]["theme"] = min(100, int(rating["breakdown"].get("theme", 0)) + thrift_bonus)
                rating["stars"] = 3 if rating["total"] >= 78 else 2 if rating["total"] >= 55 else 1
            mechanics.update({"type": "thrift", "thrift_pieces": thrift_count, "thrift_bonus": thrift_bonus})
        elif mission_id == "style-battle":
            rival_total = 72
            win = int(rating["total"]) >= rival_total
            mechanics.update({"type": "battle", "rival_name": "Mira", "rival_total": rival_total, "win": win})
        rating["mechanics"] = mechanics
        rating["items"] = [
            {
                "slot": str(i.get("slot") or ""),
                "category": str(i.get("category") or i.get("slot") or ""),
                "color": str(i.get("color") or ""),
                "name": str(i.get("name") or ""),
            }
            for i in body.items if isinstance(i, dict)
        ]
        rating["context"] = {
            "location_id": body.location_id or mission["location_id"],
            "weather": body.weather or "",
            "hour": body.hour,
            "day_index": body.day_index,
            "elapsed_seconds": body.elapsed_seconds,
        }
        stars = int(rating["stars"])
        coins = 30 + stars * 30
        xp = 10 + stars * 15
        # Icon Mode: replaying chapters after the finale pays double XP and
        # 1.5x coins, once per mission as usual (same dedupe keys).
        prior_completed = (
            db.query(database.GameMissionProgress)
            .filter_by(user_id=auth_user_id, status="completed")
            .count()
        )
        if body.ng_plus and prior_completed >= 9:  # the chapter that completes the set pays double
            xp *= 2
            coins = int(coins * 1.5)
            rating["ng_plus"] = True
        unlock_key = mission["unlock_key"]
        unlock_label = mission["unlock_label"]

        # Record branch decision if this mission has branches
        branches = mission.get("branches")
        if branches and body.branch_key:
            branch_unlock_key = f"branch:{mission_id}:{body.branch_key}"
            # Check if this branch hasn't been claimed yet
            existing_branch = db.query(database.GameUnlock).filter_by(
                user_id=auth_user_id, unlock_key=branch_unlock_key
            ).first()
            if not existing_branch:
                db.add(database.GameUnlock(
                    user_id=auth_user_id,
                    unlock_key=branch_unlock_key,
                    unlock_kind="decision",
                    label=f"Branch choice: {body.branch_key} in {mission['id']}",
                    source=f"mission:{mission_id}",
                ))
                db.flush()

        row.status = "completed"
        row.step = 3
        row.stars = stars
        row.score = rating
        row.completed_at = datetime.now(timezone.utc)

        _grant_audit(db, auth_user_id, mission_id, "coins", coins=coins, details={"stars": stars, "score": rating})
        _grant_audit(db, auth_user_id, mission_id, "xp", xp=xp, details={"stars": stars, "score": rating})
        _grant_audit(db, auth_user_id, mission_id, "unlock", unlock_key=unlock_key, details={"stars": stars})

        xp_result = progression_service.award_xp(
            db,
            auth_user_id,
            pillar="stylist",
            xp=xp,
            source_kind="game_mission_completed",
            detail={"mission_id": mission_id, "stars": stars, "score": rating["total"]},
            dedupe_key=_reward_key(mission_id, "xp"),
        )
        _grant_coins(db, auth_user_id, coins, _reward_key(mission_id, "coins"), mission_id)
        _grant_unlock(db, auth_user_id, mission, unlock_key)
        db.commit()

        giver = str(mission.get("giver") or "Client")
        mech = rating.get("mechanics") or {}
        extra = ""
        if mech.get("type") == "rush":
            extra = f" Rush bonus +{int(mech.get('speed_bonus') or 0)} for speed."
        elif mech.get("type") == "thrift":
            extra = f" Thrift bonus +{int(mech.get('thrift_bonus') or 0)} for vintage finds."
        elif mech.get("type") == "battle":
            extra = " You beat Mira." if mech.get("win") else " Mira edged this round."
        if stars >= 3:
            reaction_line = f"{giver} loves the look. It fits the brief perfectly.{extra}"
            reaction_mood = "delighted"
        elif stars == 2:
            reaction_line = f"{giver} likes the look, but sees room to sharpen the brief.{extra}"
            reaction_mood = "pleased"
        else:
            reaction_line = f"{giver} wants a bolder take on the brief. Try again with the dress code in mind.{extra}"
            reaction_mood = "unsure"

        return {
            "success": True,
            "replayed": False,
            "xp_awarded": int(xp_result.get("awarded") or 0),
            "mission": _mission_payload(row, mission),
            "rating": rating,
            "rewards": {"coins": coins, "xp": xp, "unlock": unlock_key, "unlock_label": unlock_label},
            "client_reaction": {"giver": giver, "line": reaction_line, "mood": reaction_mood, "stars": stars},
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Mission completion failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.post("/npcs/{npc_id}/talk", summary="Talk with a Lane neighbour (friendship + outfit memory)")
def talk_to_npc(npc_id: str, body: NpcTalkBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if npc_id not in npc_friendship.PERSONAS:
        raise HTTPException(status_code=404, detail="Unknown neighbour")
    db = database.get_db_session()
    try:
        result = npc_friendship.process_talk(db, auth_user_id, npc_id, body.model_dump())
        db.commit()
        # Talking with a neighbour is a real "talk" activity: an NPC-dependent
        # story objective advances on the conversation that just happened.
        try:
            story_service.advance_for_activity(db, auth_user_id, "talk", npc_id=npc_id, label=str(result.get("name") or ""))
        except Exception:
            logger.warning("unexpected error in %s", "talk_to_npc", exc_info=True)
            db.rollback()
        return {"success": True, **result}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Conversation failed: {str(exc)[:120]}") from exc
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

# Home build (Pack 6) routes live in home_build.py under /api/game/home.
router.include_router(_home_build_module.router)
router.include_router(_home_collab_module.router)
router.include_router(_game_events_module.router)
router.include_router(_game_social_module.router)
