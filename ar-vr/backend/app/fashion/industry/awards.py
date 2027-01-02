"""Awards, showcases and one-time career reward items.

Awards are honours recorded for a player by someone with authority: an event
host, a competition host or an administrator. Career rewards are claimed from
a player's own rank and are idempotent: each role/rank pays exactly once and
the granted piece is recorded in the unified inventory.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, permissions
from ...services import inventory_service
from ..common import (
    CAREER_ROLES,
    FashionSystemError,
    bounded_int,
    clean_text,
    enum_value,
    rank_for_xp,
    utcnow,
)
from .support import _iso, _new_id

AWARD_CATEGORIES = (
    "design", "styling", "modelling", "photography", "brand", "collection",
    "runway", "editorial", "influence", "lifetime",
)

CAREER_REWARD_NAMES: Dict[str, Dict[str, str]] = {
    "designer": {"professional": "Atelier sash", "elite": "Golden shears", "icon": "Couture laurel"},
    "model": {"professional": "Runway pin", "elite": "Editorial star", "icon": "Cover legend"},
    "stylist": {"professional": "Stylist kit", "elite": "Editorial case", "icon": "Icon trolley"},
    "photographer": {"professional": "Prime lens", "elite": "Studio strobe", "icon": "Gallery print"},
    "influencer": {"professional": "Ring light", "elite": "Press pass", "icon": "Front-row seat"},
    "makeup_artist": {"professional": "Brush roll", "elite": "Pro palette", "icon": "Master kit"},
}


def _award_payload(row: database.FashionAward) -> Dict[str, Any]:
    return {
        "award_id": row.award_id, "user_id": row.user_id, "title": row.title,
        "category": row.category, "year": int(row.year or 0), "rank": int(row.rank or 1),
        "event_id": row.event_id, "competition_id": row.competition_id,
        "granted_by": row.granted_by, "details": dict(row.details or {}),
        "created_at": _iso(row.created_at),
    }


def _award_authority(db: Session, granter_id: str, event_id: Optional[str], competition_id: Optional[str]) -> None:
    if permissions.user_is_admin(db, granter_id):
        return
    if event_id:
        event = db.query(database.FashionEvent).filter_by(event_id=clean_text(event_id, 64)).first()
        if event is not None and event.host_id == granter_id:
            return
    if competition_id:
        competition = db.query(database.FashionCompetition).filter_by(competition_id=clean_text(competition_id, 64)).first()
        if competition is not None and competition.host_id == granter_id:
            return
    raise FashionSystemError(403, "Only an admin or the event/competition host can grant that award.")


def grant_award(
    db: Session,
    granter_id: str,
    recipient_id: str,
    *,
    title: Any,
    category: Any = "design",
    year: Any = 0,
    rank: Any = 1,
    event_id: Optional[str] = None,
    competition_id: Optional[str] = None,
    details: Any = None,
) -> Dict[str, Any]:
    label = clean_text(title, 120)
    if not label:
        raise FashionSystemError(422, "An award needs a title.")
    recipient = clean_text(recipient_id, 64)
    if not recipient:
        raise FashionSystemError(422, "Choose who receives the award.")
    if db.query(database.Account).filter_by(id=recipient).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    _award_authority(db, granter_id, event_id, competition_id)
    duplicate = db.query(database.FashionAward).filter_by(
        user_id=recipient, title=label, year=bounded_int(year, 0, 0, 9999),
    ).first()
    if duplicate is not None:
        raise FashionSystemError(409, "That player already holds this award for that year.")
    row = database.FashionAward(
        award_id=_new_id("awd"),
        user_id=recipient,
        title=label,
        category=enum_value(category, AWARD_CATEGORIES, "category", "design"),
        year=bounded_int(year, 0, 0, 9999),
        rank=bounded_int(rank, 1, 1, 100),
        event_id=clean_text(event_id, 64) or None,
        competition_id=clean_text(competition_id, 64) or None,
        granted_by=granter_id,
        details=details if isinstance(details, dict) else {},
    )
    db.add(row)
    progress = db.query(database.FashionProgress).filter_by(user_id=recipient).first()
    if progress is None:
        progress = database.FashionProgress(user_id=recipient)
        db.add(progress)
        db.flush()
    milestones = list(progress.milestones or [])
    milestones.append({"kind": "award", "title": label, "at": _iso(utcnow())})
    progress.milestones = milestones[-100:]
    db.commit()
    db.refresh(row)
    return _award_payload(row)


def list_awards(db: Session, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionAward)
        .filter_by(user_id=user_id)
        .order_by(database.FashionAward.year.desc(), database.FashionAward.created_at.desc())
        .limit(max(1, min(limit, 200)))
        .all()
    )
    return [_award_payload(row) for row in rows]


def career_reward_table(role: str) -> Dict[str, Any]:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    names = CAREER_REWARD_NAMES.get(role_value, {})
    return {
        "role": role_value,
        "rewards": [
            {
                "reward_id": f"{role_value}:{rank}",
                "rank": rank,
                "item_id": f"career:{role_value}:{rank}",
                "name": names.get(rank, f"{rank.title()} {role_value.replace('_', ' ')} award"),
                "kind": "item",
            }
            for rank in ("professional", "elite", "icon")
        ],
    }


def claim_career_reward(db: Session, user_id: str, role: str) -> Dict[str, Any]:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    career = db.query(database.FashionCareer).filter_by(user_id=user_id, role=role_value).first()
    if career is None:
        raise FashionSystemError(404, "Start that career before claiming its rewards.")
    rank = rank_for_xp(int(career.xp or 0))
    if rank == "aspirant":
        raise FashionSystemError(409, "Reach professional rank first.")
    reward_id = f"{role_value}:{rank}"
    existing = db.query(database.FashionCareerReward).filter_by(user_id=user_id, reward_id=reward_id).first()
    if existing is not None:
        raise FashionSystemError(409, "That career reward is already claimed.")
    table = {entry["reward_id"]: entry for entry in career_reward_table(role_value)["rewards"]}
    reward = table[reward_id]
    inventory_service.grant(
        db, user_id, item_id=reward["item_id"], source="reward", kind="accessory",
        name=reward["name"], appearance={"category": "accessory", "career": role_value, "rank": rank},
        details={"role": role_value, "rank": rank, "reward_id": reward_id},
        transaction_id=f"fashion-career-reward:{reward_id}", commit=False,
    )
    db.add(database.FashionCareerReward(
        user_id=user_id, reward_id=reward_id, role=role_value, rank=rank,
        kind="item", ref_id=reward["item_id"], details={"name": reward["name"]},
    ))
    achievements = list(career.achievements or [])
    if reward["name"] not in achievements:
        achievements.append(reward["name"])
    career.achievements = achievements[-100:]
    db.commit()
    return {"reward": reward, "rank": rank, "claimed": True}
