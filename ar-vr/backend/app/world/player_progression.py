"""Player progression and legacy tied to world simulation."""
from __future__ import annotations

import hashlib
from typing import Any, Dict

from sqlalchemy.orm import Session

from .. import database


# Activity kind constants for the five systems
class ActivityKinds:
    WYA_OUTFIT = "wya_outfit"
    WYA_COLLECTION = "wya_collection"
    VELARIS_DESIGN = "velaris_design"
    VELARIS_PURCHASE = "velaris_purchase"
    TRYON_COOKING = "tryon_cooking"
    TRYON_FASHION = "tryon_fashion"
    TRYON_JEWELLERY = "tryon_jewellery"
    TRYON_INTERIOR = "tryon_interior"
    BATISSE_DESIGN = "batisse_design"
    BATISSE_ROOM = "batisse_room"
    BATISSE_FURNITURE = "batisse_furniture"
    LUNA_INTERACTION = "luna_interaction"
    LUNA_QUEST = "luna_quest"
    SOCIAL_FRIENDSHIP = "social_friendship"
    SOCIAL_VISIT = "social_visit"
    ECONOMY_EARN = "economy_earn"
    ECONOMY_SPEND = "economy_spend"


def _event_id(user_id: str, day: int, kind: str, key: str) -> str:
    raw = f"{user_id}|{day}|{kind}|{key}".encode("utf-8")
    return f"pp:{hashlib.sha256(raw).hexdigest()[:16]}"


def ensure_progression(db: Session, user_id: str) -> database.PlayerProgression:
    row = db.query(database.PlayerProgression).filter_by(user_id=user_id).first()
    if row is None:
        row = database.PlayerProgression(user_id=user_id, skills={}, achievements=[], legacy={})
        db.add(row)
        db.flush()
    return row


def record_progress_event(db: Session, *, user_id: str, day: int, kind: str, title: str, details: Dict[str, Any] | None = None) -> Dict[str, Any]:
    row = ensure_progression(db, user_id)
    details = dict(details or {})
    event_id = _event_id(user_id, day, kind, str(details.get("key") or title))
    existing = db.query(database.PlayerProgressionEvent).filter_by(event_id=event_id).first()
    if existing is None:
        db.add(database.PlayerProgressionEvent(event_id=event_id, user_id=user_id, day_index=int(day), kind=kind, title=title[:180], details=details))
        achievements = list(row.achievements or [])
        if title not in achievements:
            achievements.append(title)
            row.achievements = achievements[-100:]
        row.reputation = max(0.0, min(1.0, float(row.reputation or 0.5) + float(details.get("reputation_delta", 0.01))))
        row.social_influence = max(0.0, min(1.0, float(row.social_influence or 0.1) + float(details.get("influence_delta", 0.01))))
        skills = dict(row.skills or {})
        skill = str(details.get("skill") or "civic")
        skills[skill] = round(float(skills.get(skill, 0.0)) + 1.0, 3)
        row.skills = skills
        row.level = 1 + int(sum(float(v) for v in skills.values()) // 10)
        legacy = dict(row.legacy or {})
        legacy[str(day)] = {"kind": kind, "title": title}
        row.legacy = {k: legacy[k] for k in sorted(legacy.keys())[-100:]}
        db.flush()
    return progression_payload(db, user_id)


def progression_payload(db: Session, user_id: str) -> Dict[str, Any]:
    """Serializable progression summary with the latest events."""
    payload = get_progress_summary(db, user_id)
    events = (
        db.query(database.PlayerProgressionEvent)
        .filter_by(user_id=user_id)
        .order_by(database.PlayerProgressionEvent.day_index.desc())
        .limit(20)
        .all()
    )
    payload["recent_events"] = [
        {"event_id": e.event_id, "day": e.day_index, "kind": e.kind, "title": e.title}
        for e in events
    ]
    return payload


def record_wya_activity(db: Session, user_id: str, day: int, activity: str, item_count: int = 1, skill: str = "fashion") -> Dict[str, Any]:
    """Record a WYA (wardrobe) activity."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind=ActivityKinds.WYA_OUTFIT,
        title=f"WYA: {activity}", details={"item_count": item_count, "skill": skill}
    )


def record_velaris_activity(db: Session, user_id: str, day: int, activity: str, gem_count: int = 0, skill: str = "jewellery") -> Dict[str, Any]:
    """Record a VELARIS (jewellery) activity."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind=ActivityKinds.VELARIS_DESIGN,
        title=f"VELARIS: {activity}", details={"gem_count": gem_count, "skill": skill}
    )


def record_tryon_activity(db: Session, user_id: str, day: int, activity: str, item_type: str, skill: str = "styling") -> Dict[str, Any]:
    """Record a TryOn (virtual dressing) activity."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind=ActivityKinds.TRYON_FASHION,
        title=f"TryOn: {activity}", details={"item_type": item_type, "skill": skill}
    )


def record_batisse_activity(db: Session, user_id: str, day: int, activity: str, room: str = "", furniture_count: int = 0, skill: str = "interior") -> Dict[str, Any]:
    """Record a BATISSE (home design) activity."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind=ActivityKinds.BATISSE_DESIGN,
        title=f"BATISSE: {activity}", details={"room": room, "furniture_count": furniture_count, "skill": skill}
    )


def record_luna_activity(db: Session, user_id: str, day: int, activity: str, hint_type: str = "") -> Dict[str, Any]:
    """Record a Luna (AI companion) activity."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind=ActivityKinds.LUNA_INTERACTION,
        title=f"Luna: {activity}", details={"hint_type": hint_type}
    )


def record_social_activity(db: Session, user_id: str, day: int, activity: str, npc_id: str = "", relationship_gain: int = 0) -> Dict[str, Any]:
    """Record a social activity."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind=ActivityKinds.SOCIAL_FRIENDSHIP,
        title=f"Social: {activity}", details={"npc_id": npc_id, "relationship_gain": relationship_gain}
    )


def record_economy_activity(db: Session, user_id: str, day: int, activity: str, amount: int = 0, skill: str = "finance") -> Dict[str, Any]:
    """Record an economy activity."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind=ActivityKinds.ECONOMY_EARN,
        title=f"Economy: {activity}", details={"amount": amount, "skill": skill}
    )


def record_achievement(db: Session, user_id: str, day: int, achievement_id: str, title: str, reputation_delta: float = 0.01, influence_delta: float = 0.01, skill: str = "civic") -> Dict[str, Any]:
    """Record an achievement unlock."""
    return record_progress_event(
        db, user_id=user_id, day=day, kind="achievement_unlocked",
        title=f"Achievement: {title}", details={
            "achievement_id": achievement_id,
            "reputation_delta": reputation_delta,
            "influence_delta": influence_delta,
            "skill": skill
        }
    )


def get_progress_summary(db: Session, user_id: str) -> Dict[str, Any]:
    """Get a comprehensive progress summary across all five systems."""
    from ..world.player_progression import ensure_progression
    row = ensure_progression(db, user_id)
    
    # Count activities by kind
    activities_by_kind = {}
    if row.achievements:
        # Get the last 100 achievement events
        events = db.query(database.PlayerProgressionEvent).filter_by(user_id=user_id).order_by(database.PlayerProgressionEvent.day_index.desc()).limit(100).all()
        for event in events:
            kind = event.kind
            if kind not in activities_by_kind:
                activities_by_kind[kind] = 0
            activities_by_kind[kind] += 1
    
    return {
        "user_id": user_id,
        "level": int(row.level or 1),
        "reputation": round(float(row.reputation if row.reputation is not None else 0.5), 4),
        "social_influence": round(float(row.social_influence or 0.0), 4),
        "career": row.career,
        "skills": dict(row.skills or {}),
        "achievements": list(row.achievements or [])[-20:],
        "activities_by_kind": activities_by_kind,
        "total_activities": sum(activities_by_kind.values()),
    }
