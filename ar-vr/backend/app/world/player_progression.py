"""Player progression and legacy tied to world simulation."""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from .. import database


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
    row = ensure_progression(db, user_id)
    events = db.query(database.PlayerProgressionEvent).filter_by(user_id=user_id).order_by(database.PlayerProgressionEvent.day_index.desc(), database.PlayerProgressionEvent.id.desc()).limit(20).all()
    return {
        "user_id": user_id,
        "level": int(row.level or 1),
        "reputation": round(float(row.reputation or 0.0), 4),
        "social_influence": round(float(row.social_influence or 0.0), 4),
        "career": row.career,
        "skills": dict(row.skills or {}),
        "achievements": list(row.achievements or [])[-20:],
        "recent_events": [{"event_id": e.event_id, "day_index": e.day_index, "kind": e.kind, "title": e.title, "details": e.details or {}} for e in events],
    }
