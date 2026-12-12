"""Unified five-pillar Lifestyle Mastery progression service for ORVYNE."""

from __future__ import annotations

import logging
import uuid
from typing import Any, Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import database

logger = logging.getLogger(__name__)

PILLARS = ("architect", "stylist", "jeweller", "artisan", "companion")

TITLE_RULES: tuple[tuple[str, str, int], ...] = (
    ("Newcomer", "global", 1),
    ("Home Architect", "architect", 2),
    ("Personal Stylist", "stylist", 2),
    ("Master Jeweller", "jeweller", 2),
    ("Artisan Maker", "artisan", 2),
    ("Kindred Spirit", "companion", 2),
    ("Cozy Curator", "global", 3),
    ("Curator of ORVYNE", "global", 5),
)

COSMETIC_RULES: tuple[tuple[str, str, int], ...] = (
    ("lamp-warm-amber", "architect", 2),
    ("lamp-rose-quartz", "jeweller", 2),
    ("lamp-moonlight", "companion", 2),
    ("lamp-emerald-grove", "artisan", 2),
    ("avatar-atelier-crest", "global", 3),
    ("avatar-orvyne-crown", "global", 5),
)

# Event -> (pillar, default_xp, dedupe_prefix_or_none)
EVENT_XP_RULES: dict[str, tuple[str, int]] = {
    "batisse_home_built": ("architect", 30),
    "room_discovered": ("architect", 10),
    "room_function_assigned": ("architect", 5),
    "room_harmony_tier": ("architect", 10),
    "furniture_placed": ("artisan", 5),
    "wardrobe_synced": ("stylist", 15),
    "fabric_scanned": ("stylist", 8),
    "outfit_scored": ("stylist", 8),
    "tryon_generated": ("stylist", 15),
    "look_saved": ("stylist", 20),
    "avatar_outfit_updated": ("stylist", 5),
    "velaris_design_generated": ("jeweller", 12),
    "velaris_mesh_generated": ("jeweller", 15),
    "jewellery_displayed": ("jeweller", 10),
    "resource_collected": ("artisan", 1),
    "item_crafted": ("artisan", 12),
    "space_saved": ("artisan", 15),
    "npc_conversation": ("companion", 8),
    "luna_chat": ("companion", 6),
    "luna_docked": ("companion", 8),
    "capture_saved": ("companion", 10),
    "memory_framed": ("companion", 8),
    "mannequin_bound": ("stylist", 10),
    "atrium_planter_placed": ("architect", 5),
    "luna_dock_placed": ("companion", 10),
}

_COMMISSION_HOOK: Callable[[Session, str, str, dict[str, Any]], list[dict[str, Any]]] | None = None


def register_commission_hook(
    hook: Callable[[Session, str, str, dict[str, Any]], list[dict[str, Any]]],
) -> None:
    """Register the commission evaluator without creating a circular import."""
    global _COMMISSION_HOOK
    _COMMISSION_HOOK = hook


def xp_threshold_for_level(level: int) -> int:
    lvl = max(1, int(level))
    return 25 * (lvl - 1) + 10 * (lvl - 1) * (lvl - 2) // 2


def level_for_xp(xp: int) -> int:
    safe_xp = max(0, int(xp))
    level = 1
    while safe_xp >= xp_threshold_for_level(level + 1):
        level += 1
    return level


def global_xp_threshold_for_level(level: int) -> int:
    lvl = max(1, int(level))
    return 75 * (lvl - 1) + 25 * (lvl - 1) * (lvl - 2) // 2


def global_level_for_xp(xp: int) -> int:
    safe_xp = max(0, int(xp))
    level = 1
    while safe_xp >= global_xp_threshold_for_level(level + 1):
        level += 1
    return level


def _empty_pillar_map(default: int) -> dict[str, int]:
    return {pillar: default for pillar in PILLARS}


def _normalize_pillar_map(raw: Any, default: int) -> dict[str, int]:
    base = _empty_pillar_map(default)
    if isinstance(raw, dict):
        for pillar in PILLARS:
            val = raw.get(pillar)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                base[pillar] = max(default, int(val))
    return base


def get_or_create_mastery(db: Session, user_id: str) -> database.MasteryProgress:
    row = db.query(database.MasteryProgress).filter_by(user_id=user_id).first()
    if row is None:
        row = database.MasteryProgress(
            user_id=user_id,
            global_xp=0,
            global_level=1,
            active_title="Newcomer",
            unlocked_titles=["Newcomer"],
            unlocked_blueprints=[],
            unlocked_cosmetics=[],
            pillar_xp=_empty_pillar_map(0),
            pillar_levels=_empty_pillar_map(1),
            milestones_claimed=[],
        )
        db.add(row)
        db.flush()
    return row


def _recompute_unlocks(row: database.MasteryProgress) -> dict[str, list[str]]:
    pillar_levels = _normalize_pillar_map(row.pillar_levels, 1)
    g_level = max(1, int(row.global_level or 1))
    titles = set(row.unlocked_titles or ["Newcomer"])
    cosmetics = set(row.unlocked_cosmetics or [])
    new_titles: list[str] = []
    new_cosmetics: list[str] = []

    for title, scope, min_lvl in TITLE_RULES:
        current = g_level if scope == "global" else pillar_levels.get(scope, 1)
        if current >= min_lvl and title not in titles:
            titles.add(title)
            new_titles.append(title)

    for cosmetic, scope, min_lvl in COSMETIC_RULES:
        current = g_level if scope == "global" else pillar_levels.get(scope, 1)
        if current >= min_lvl and cosmetic not in cosmetics:
            cosmetics.add(cosmetic)
            new_cosmetics.append(cosmetic)

    row.unlocked_titles = sorted(titles)
    row.unlocked_cosmetics = sorted(cosmetics)
    if row.active_title not in titles:
        row.active_title = "Newcomer"
    return {"new_titles": new_titles, "new_cosmetics": new_cosmetics}


def award_xp(
    db: Session,
    user_id: str,
    pillar: str,
    xp: int,
    source_kind: str,
    detail: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> dict[str, Any]:
    """Award XP to one pillar idempotently when dedupe_key is provided."""
    if pillar not in PILLARS:
        raise ValueError(f"Unknown pillar: {pillar}")
    amount = max(0, int(xp))
    row = get_or_create_mastery(db, user_id)
    if amount <= 0:
        return {"awarded": 0, "replayed": False, "new_titles": [], "new_cosmetics": []}

    key = dedupe_key or f"{source_kind}:{uuid.uuid4().hex[:12]}"
    if dedupe_key is not None:
        existing = (
            db.query(database.ProgressionEvent)
            .filter_by(user_id=user_id, dedupe_key=key)
            .first()
        )
        if existing is not None:
            return {"awarded": 0, "replayed": True, "new_titles": [], "new_cosmetics": []}

    try:
        with db.begin_nested():
            db.add(
                database.ProgressionEvent(
                    user_id=user_id,
                    dedupe_key=key,
                    pillar=pillar,
                    xp_awarded=amount,
                    source_kind=source_kind[:64],
                    detail=detail or {},
                )
            )
            db.flush()
    except IntegrityError:
        return {"awarded": 0, "replayed": True, "new_titles": [], "new_cosmetics": []}

    pillar_xp = _normalize_pillar_map(row.pillar_xp, 0)
    pillar_xp[pillar] = pillar_xp[pillar] + amount
    pillar_levels = {p: level_for_xp(pillar_xp[p]) for p in PILLARS}
    total_xp = sum(pillar_xp.values())

    row.pillar_xp = pillar_xp
    row.pillar_levels = pillar_levels
    row.global_xp = total_xp
    row.global_level = global_level_for_xp(total_xp)
    unlocked = _recompute_unlocks(row)
    db.flush()
    return {
        "awarded": amount,
        "replayed": False,
        "pillar": pillar,
        "global_level": row.global_level,
        **unlocked,
    }


def grant_rewards(
    db: Session,
    user_id: str,
    *,
    cosmetics: list[str] | None = None,
    blueprints: list[str] | None = None,
    titles: list[str] | None = None,
) -> None:
    row = get_or_create_mastery(db, user_id)
    if cosmetics:
        row.unlocked_cosmetics = sorted(set(row.unlocked_cosmetics or []) | set(cosmetics))
    if blueprints:
        row.unlocked_blueprints = sorted(set(row.unlocked_blueprints or []) | set(blueprints))
    if titles:
        row.unlocked_titles = sorted(set(row.unlocked_titles or ["Newcomer"]) | set(titles))
    db.flush()



def award_cash(
    db: Session,
    user_id: str,
    amount: int,
    source: str,
    detail: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> dict[str, Any]:
    """Award cash to user (can be negative for penalties)."""
    amount = max(0, int(amount))
    row = get_or_create_mastery(db, user_id)
    row.wealth += amount
    row.bank_balance += amount
    row.total_asset_value = row.wealth + sum(
        (p.get('current_value', 0) for p in (row.property_ownership or {}).values())
    )
    # Award XP for significant cash events
    if amount >= 100:
        try:
            emit_world_event(
                db, user_id, f'cash_awarded_{amount}',
                detail={**detail, 'amount': amount, 'source': source},
                dedupe_key=dedupe_key,
            )
        except Exception:
            pass  # Best-effort
    return {'wealth': row.wealth, 'bank_balance': row.bank_balance, 'awarded': amount}

def pay_penalty(
    db: Session,
    user_id: str,
    amount: int,
    reason: str,
) -> dict[str, Any]:
    """Pay a penalty (reduces wealth and bank balance)."""
    amount = max(0, int(amount))
    row = get_or_create_mastery(db, user_id)
    row.wealth = max(0, row.wealth - amount)
    row.bank_balance = max(0, row.bank_balance - amount)
    row.total_asset_value = row.wealth + sum(
        (p.get('current_value', 0) for p in (row.property_ownership or {}).values())
    )
    # Award negative XP for major penalties
    if amount >= 500:
        try:
            emit_world_event(
                db, user_id, f'penalty_paid_{amount}',
                detail={'amount': amount, 'reason': reason},
                dedupe_key=f'penalty_{user_id}_{amount}',
            )
        except Exception:
            pass  # Best-effort
    return {'wealth': row.wealth, 'bank_balance': row.bank_balance, 'penalty': amount}

def award_cash(
    db: Session,
    user_id: str,
    amount: int,
    source: str,
    detail: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> dict[str, Any]:
    """Award cash to user (can be negative for penalties)."""
    amount = max(0, int(amount))
    row = get_or_create_mastery(db, user_id)
    row.wealth += amount
    row.bank_balance += amount
    row.total_asset_value = row.wealth + sum(
        (p.get('current_value', 0) for p in (row.property_ownership or {}).values())
    )
    # Award XP for significant cash events
    if amount >= 100:
        try:
            emit_world_event(
                db, user_id, f'cash_awarded_{amount}',
                detail={**detail, 'amount': amount, 'source': source},
                dedupe_key=dedupe_key,
            )
        except Exception:
            pass  # Best-effort
    return {'wealth': row.wealth, 'bank_balance': row.bank_balance, 'awarded': amount}

def pay_penalty(
    db: Session,
    user_id: str,
    amount: int,
    reason: str,
) -> dict[str, Any]:
    """Pay a penalty (reduces wealth and bank balance)."""
    amount = max(0, int(amount))
    row = get_or_create_mastery(db, user_id)
    row.wealth = max(0, row.wealth - amount)
    row.bank_balance = max(0, row.bank_balance - amount)
    row.total_asset_value = row.wealth + sum(
        (p.get('current_value', 0) for p in (row.property_ownership or {}).values())
    )
    # Award negative XP for major penalties
    if amount >= 500:
        try:
            emit_world_event(
                db, user_id, f'penalty_paid_{amount}',
                detail={'amount': amount, 'reason': reason},
                dedupe_key=f'penalty_{user_id}_{amount}',
            )
        except Exception:
            pass  # Best-effort
    return {'wealth': row.wealth, 'bank_balance': row.bank_balance, 'penalty': amount}




def emit_world_event(
    db: Session,
    user_id: str,
    kind: str,
    detail: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
    xp_override: int | None = None,
) -> dict[str, Any]:
    """Record progression XP and evaluate active commissions in the same DB transaction."""
    info = dict(detail or {})
    xp_result: dict[str, Any] = {"awarded": 0, "replayed": False, "new_titles": [], "new_cosmetics": []}
    if kind in EVENT_XP_RULES:
        pillar, default_xp = EVENT_XP_RULES[kind]
        xp_amount = default_xp if xp_override is None else max(0, int(xp_override))
        xp_result = award_xp(
            db,
            user_id,
            pillar=pillar,
            xp=xp_amount,
            source_kind=kind,
            detail=info,
            dedupe_key=dedupe_key,
        )

    # Secondary cross-app bonus: saving a look that also includes VELARIS jewellery
    if kind == "look_saved" and info.get("has_jewellery") and not xp_result.get("replayed"):
        bonus_key = f"{dedupe_key}:jewellery" if dedupe_key else None
        award_xp(db, user_id, pillar="jeweller", xp=10, source_kind=kind, detail=info, dedupe_key=bonus_key)

    ready_commissions: list[dict[str, Any]] = []
    if _COMMISSION_HOOK is not None:
        try:
            ready_commissions = _COMMISSION_HOOK(db, user_id, kind, info)
        except Exception as exc:
            logger.warning("Commission evaluation failed (%s): %s", kind, exc)

    return {**xp_result, "commissions_ready": ready_commissions}


def mastery_payload(db: Session, user_id: str) -> dict[str, Any]:
    row = get_or_create_mastery(db, user_id)
    _recompute_unlocks(row)
    pillar_xp = _normalize_pillar_map(row.pillar_xp, 0)
    pillar_levels = {p: level_for_xp(pillar_xp[p]) for p in PILLARS}
    total_xp = sum(pillar_xp.values())
    g_level = global_level_for_xp(total_xp)

    # Include CraftingProgress recipes if any
    crafting_row = db.query(database.CraftingProgress).filter_by(user_id=user_id).first()
    blueprints = set(row.unlocked_blueprints or [])
    if crafting_row and isinstance(crafting_row.recipes_discovered, list):
        blueprints.update(str(r) for r in crafting_row.recipes_discovered)

    pillars = {
        p: {
            "xp": pillar_xp[p],
            "level": pillar_levels[p],
            "next_level_xp": xp_threshold_for_level(pillar_levels[p] + 1),
        }
        for p in PILLARS
    }
    return {
        "global_xp": total_xp,
        "global_level": g_level,
        "next_level_xp": global_xp_threshold_for_level(g_level + 1),
        "active_title": row.active_title or "Newcomer",
        "unlocked_titles": list(row.unlocked_titles or ["Newcomer"]),
        "unlocked_cosmetics": list(row.unlocked_cosmetics or []),
        "unlocked_blueprints": sorted(blueprints),
        "pillars": pillars,
    }


def set_active_title(db: Session, user_id: str, title: str) -> dict[str, Any]:
    row = get_or_create_mastery(db, user_id)
    _recompute_unlocks(row)
    unlocked = list(row.unlocked_titles or ["Newcomer"])
    if title not in unlocked:
        raise ValueError("Title is not unlocked yet")
    row.active_title = title
    db.commit()
    return {"success": True, "active_title": row.active_title, "unlocked_titles": unlocked}
