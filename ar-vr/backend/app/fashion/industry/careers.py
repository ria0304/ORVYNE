"""Careers, progress, achievements and leaderboards."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    CAREER_RANKS,
    CAREER_ROLES,
    FashionSystemError,
    bounded_int,
    clamp,
    clean_text,
    enum_value,
    rank_for_xp,
    utcnow,
)
from .catalogue import CATALOGUE_COLLECTIONS, collection_progress
from .contracts import list_contracts
from .support import _iso

CAREER_SPECIALISATIONS: Dict[str, Tuple[str, ...]] = {
    "designer": ("couture", "streetwear", "bridal", "sustainable", "knitwear", "accessories"),
    "model": ("runway", "editorial", "commercial", "catalogue", "campaign"),
    "stylist": ("celebrity", "editorial", "runway", "personal", "wardrobe"),
    "photographer": ("editorial", "campaign", "portrait", "runway", "product"),
    "influencer": ("fashion", "beauty", "lifestyle", "sustainable", "luxury"),
    "makeup_artist": ("bridal", "editorial", "beauty", "special_effects", "celebrity"),
}


_SALARY_BASE = {
    "designer": 60, "model": 40, "stylist": 35, "photographer": 45,
    "influencer": 30, "makeup_artist": 38,
}


_RANK_MULTIPLIER = {"aspirant": 1.0, "professional": 1.6, "elite": 2.4, "icon": 3.5}


def salary_for(role: str, rank: str) -> int:
    role_key = role if role in _SALARY_BASE else "designer"
    rank_key = rank if rank in _RANK_MULTIPLIER else "aspirant"
    return int(round(_SALARY_BASE[role_key] * _RANK_MULTIPLIER[rank_key]))


def _career_payload(row: database.FashionCareer) -> Dict[str, Any]:
    from ..common import CAREER_RANK_XP

    rank = rank_for_xp(int(row.xp or 0))
    next_rank = None
    for candidate in CAREER_RANKS:
        if CAREER_RANK_XP[candidate] > int(row.xp or 0):
            next_rank = candidate
            break
    threshold = CAREER_RANK_XP.get(next_rank, CAREER_RANK_XP["icon"]) if next_rank else CAREER_RANK_XP["icon"]
    floor = CAREER_RANK_XP[rank]
    progress = clamp((int(row.xp or 0) - floor) / max(1, threshold - floor))
    return {
        "role": row.role, "xp": int(row.xp or 0), "rank": rank,
        "next_rank": next_rank, "xp_to_next": max(0, threshold - int(row.xp or 0)),
        "progress": round(progress, 3), "reputation": int(row.reputation or 0),
        "specialisation": row.specialisation, "portfolio": list(row.portfolio or []),
        "income": int(row.income or 0), "royalties": int(row.royalties or 0),
        "achievements": list(row.achievements or []), "milestones": list(row.milestones or []),
        "salary": salary_for(row.role, rank),
        "updated_at": _iso(row.updated_at),
    }


def _career_row(db: Session, user_id: str, role: str) -> database.FashionCareer:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    row = db.query(database.FashionCareer).filter_by(user_id=user_id, role=role_value).first()
    if row is None:
        row = database.FashionCareer(user_id=user_id, role=role_value)
        db.add(row)
        db.flush()
    return row


def get_career(db: Session, user_id: str, role: str) -> Dict[str, Any]:
    row = _career_row(db, user_id, role)
    db.commit()
    return {
        **_career_payload(row),
        "specialisations": list(CAREER_SPECIALISATIONS.get(row.role, ())),
        "contracts": list_contracts(db, user_id, role=row.role, limit=5),
    }


def _progress_row(db: Session, user_id: str) -> database.FashionProgress:
    row = db.query(database.FashionProgress).filter_by(user_id=user_id).first()
    if row is None:
        row = database.FashionProgress(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def get_progress(db: Session, user_id: str) -> Dict[str, Any]:
    row = _progress_row(db, user_id)
    db.commit()
    return {
        "xp": dict(row.xp or {}), "reputation": dict(row.reputation or {}),
        "achievements": list(row.achievements or []), "milestones": list(row.milestones or []),
        "history": list(row.history or []),
    }


FASHION_ACHIEVEMENTS: Tuple[Dict[str, Any], ...] = (
    {"id": "first-outfit", "title": "First Look", "domain": "fashion", "metric": "outfits", "threshold": 1},
    {"id": "wardrobe-builder", "title": "Wardrobe Builder", "domain": "fashion", "metric": "outfits", "threshold": 25},
    {"id": "first-design", "title": "Sketch to Life", "domain": "creator", "metric": "designs", "threshold": 1},
    {"id": "collection-creator", "title": "Collection Creator", "domain": "designer", "metric": "designs", "threshold": 10},
    {"id": "opening-night", "title": "Opening Night", "domain": "show", "metric": "shows", "threshold": 1},
    {"id": "show-director", "title": "Show Director", "domain": "show", "metric": "shows", "threshold": 5},
    {"id": "on-the-floor", "title": "On the Floor", "domain": "competition", "metric": "competition_entries", "threshold": 1},
    {"id": "winners-circle", "title": "Winner's Circle", "domain": "competition", "metric": "competition_wins", "threshold": 1},
    {"id": "shopkeeper", "title": "Shopkeeper", "domain": "boutique", "metric": "boutiques", "threshold": 1},
    {"id": "first-sale", "title": "First Sale", "domain": "boutique", "metric": "boutique_sales", "threshold": 1},
    {"id": "collector", "title": "Collector", "domain": "collection", "metric": "collection_complete", "threshold": 1},
    {"id": "portfolio-reviewed", "title": "Portfolio Reviewed", "domain": "creator", "metric": "portfolio_entries", "threshold": 10},
    {"id": "industry-icon", "title": "Industry Icon", "domain": "career", "metric": "icon_rank", "threshold": 1},
)


def _achievement_metrics(db: Session, user_id: str) -> Dict[str, int]:
    boutiques = db.query(database.FashionBoutique).filter_by(owner_id=user_id).all()
    boutique_ids = [row.boutique_id for row in boutiques]
    sales = (
        db.query(database.FashionBoutiqueSale)
        .filter(database.FashionBoutiqueSale.boutique_id.in_(boutique_ids))
        .count()
        if boutique_ids else 0
    )
    wins = sum(
        1 for row in db.query(database.FashionCompetition).all()
        if (row.results or {}).get("winner") == user_id
    )
    complete = 0
    for collection in CATALOGUE_COLLECTIONS:
        if collection_progress(db, user_id, collection)["complete"]:
            complete += 1
    careers = db.query(database.FashionCareer).filter_by(user_id=user_id).all()
    return {
        "outfits": db.query(database.FashionOutfitPreset).filter_by(user_id=user_id).count(),
        "designs": db.query(database.FashionDesign).filter_by(user_id=user_id).count(),
        "shows": db.query(database.FashionShowSession).filter_by(host_id=user_id).count(),
        "competition_entries": db.query(database.FashionCompetitionEntry).filter_by(user_id=user_id).count(),
        "competition_wins": wins,
        "boutiques": len(boutiques),
        "boutique_sales": sales,
        "collection_complete": complete,
        "portfolio_entries": sum(len(row.portfolio or []) for row in careers),
        "icon_rank": 1 if any(int(row.xp or 0) >= 1000 for row in careers) else 0,
    }


def evaluate_fashion_achievements(db: Session, user_id: str) -> Dict[str, Any]:
    """Unlock every achievement whose threshold the player now meets."""
    metrics = _achievement_metrics(db, user_id)
    progress = _progress_row(db, user_id)
    achievements = list(progress.achievements or [])
    unlocked: List[Dict[str, Any]] = []
    for entry in FASHION_ACHIEVEMENTS:
        if metrics.get(entry["metric"], 0) < entry["threshold"]:
            continue
        if entry["title"] in achievements:
            continue
        achievements.append(entry["title"])
        unlocked.append(dict(entry))
    progress.achievements = achievements[-200:]
    if unlocked:
        milestones = list(progress.milestones or [])
        for entry in unlocked:
            milestones.append({"kind": "achievement", "id": entry["id"], "title": entry["title"], "at": _iso(utcnow())})
        progress.milestones = milestones[-100:]
    db.commit()
    return {
        "unlocked": unlocked,
        "achievements": achievements,
        "metrics": metrics,
        "all": [dict(entry) for entry in FASHION_ACHIEVEMENTS],
    }


def award_career_xp(
    db: Session,
    user_id: str,
    role: str,
    amount: Any,
    reason: Any = "",
    achievement: Optional[str] = None,
) -> Dict[str, Any]:
    gained = bounded_int(amount, 0, 0, 10_000)
    if gained <= 0:
        raise FashionSystemError(422, "XP amount must be positive.")
    row = _career_row(db, user_id, role)
    before_rank = rank_for_xp(int(row.xp or 0))
    row.xp = int(row.xp or 0) + gained
    after_rank = rank_for_xp(int(row.xp))
    row.rank = after_rank
    levelled = after_rank != before_rank
    if levelled:
        milestones = list(row.milestones or [])
        milestones.append({"kind": "rank", "rank": after_rank, "at": _iso(utcnow()), "reason": clean_text(reason, 120)})
        row.milestones = milestones[-50:]
        achievements = list(row.achievements or [])
        label = f"Reached {after_rank} as a {row.role}"
        if label not in achievements:
            achievements.append(label)
        row.achievements = achievements[-100:]
    progress = _progress_row(db, user_id)
    xp_map = dict(progress.xp or {})
    xp_map[row.role] = int(xp_map.get(row.role, 0)) + gained
    progress.xp = xp_map
    if achievement:
        achievements = list(progress.achievements or [])
        if achievement not in achievements:
            achievements.append(achievement)
        progress.achievements = achievements[-200:]
    history = list(progress.history or [])
    history.append({"at": _iso(utcnow()), "role": row.role, "xp": gained, "reason": clean_text(reason, 120)})
    progress.history = history[-100:]
    db.commit()
    db.refresh(row)
    return {"career": _career_payload(row), "levelled_up": levelled, "rank": after_rank}


def career_leaderboard(db: Session, role: str, limit: int = 10) -> List[Dict[str, Any]]:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    rows = (
        db.query(database.FashionCareer)
        .filter_by(role=role_value)
        .order_by(database.FashionCareer.xp.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    return [
        {"user_id": row.user_id, "xp": int(row.xp or 0), "rank": rank_for_xp(int(row.xp or 0)), "reputation": int(row.reputation or 0)}
        for row in rows
    ]


def add_portfolio_entry(
    db: Session,
    user_id: str,
    role: str,
    *,
    title: Any,
    kind: Any = "work",
    ref_id: Any = "",
    description: Any = "",
) -> Dict[str, Any]:
    row = _career_row(db, user_id, role)
    portfolio = list(row.portfolio or [])
    if len(portfolio) >= 100:
        raise FashionSystemError(409, "The portfolio is full; archive an older entry first.")
    entry = {
        "title": clean_text(title, 120) or "Untitled",
        "kind": clean_text(kind, 24) or "work",
        "ref_id": clean_text(ref_id, 80),
        "description": clean_text(description, 300),
        "at": _iso(utcnow()),
    }
    portfolio.append(entry)
    row.portfolio = portfolio
    db.commit()
    return entry
