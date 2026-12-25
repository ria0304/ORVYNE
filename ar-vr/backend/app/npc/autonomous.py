"""Autonomous NPC society simulation.

Builds a daily, deterministic, idempotent layer on top of existing NPC life,
relationship, story and family systems. The simulation makes NPCs interact with
each other, spread information, update relationships/reputation, and emit
world-facing consequences without player input.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from .. import database
from ..world.living import core
from . import conversation as npc_conversation
from . import families as npc_families
from . import goals as npc_goals
from . import life as npc_life
from . import relationships as npc_relationships
from . import social as npc_social
from . import society as npc_society
from . import story as npc_story

AUTONOMY_DAY_JOB = "world_npc_society_day"
MAX_PAIRINGS_PER_PLACE = 3
MAX_RUMOURS_PER_DAY = 8
MAX_EVENTS_PER_DAY = 12


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _unit(*parts: Any) -> float:
    return (_seed(*parts) % 1_000_000) / 1_000_000.0


def _pick(options: Sequence[str], *parts: Any) -> str:
    if not options:
        return ""
    return options[_seed(*parts) % len(options)]


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def _event_id(day: int, kind: str, key: str) -> str:
    digest = hashlib.sha256(f"{day}|{kind}|{key}".encode("utf-8")).hexdigest()[:16]
    return f"npc-auto:{kind}:{day}:{digest}"


def _active_states(db: Session) -> List[database.NpcLifeState]:
    rows = db.query(database.NpcLifeState).order_by(database.NpcLifeState.npc_id.asc()).all()
    return [row for row in rows if str(getattr(row, "npc_id", ""))]


def _groups_by_place(states: Sequence[database.NpcLifeState]) -> Dict[str, List[database.NpcLifeState]]:
    groups: Dict[str, List[database.NpcLifeState]] = {}
    for state in states:
        place = str(getattr(state, "current_place", None) or (state.identity or {}).get("home_place") or "plaza")
        groups.setdefault(place, []).append(state)
    return groups


def _relationship_score(first: Any, second: Any) -> float:
    record = (first.relationships or {}).get(str(second.npc_id)) or {}
    trust = float(record.get("trust", 0.3))
    affection = float(record.get("affection", 0.2))
    compat = npc_relationships.personality_compatibility(first.personality or {}, second.personality or {})
    mood = (float(getattr(first, "mood", 0.0) or 0.0) + float(getattr(second, "mood", 0.0) or 0.0)) / 2.0
    return round(_clamp(0.35 * ((trust + affection) / 2.0) + 0.35 * ((compat + 1.0) / 2.0) + 0.30 * ((mood + 1.0) / 2.0)), 4)


def _pair_kind(first: Any, second: Any, day: int, place: str) -> str:
    score = _relationship_score(first, second)
    roll = _unit("pair-kind", day, place, str(first.npc_id), str(second.npc_id))
    frustration = (
        float((first.emotions or {}).get("frustration", 0.0))
        + float((second.emotions or {}).get("frustration", 0.0))
    ) / 2.0
    if frustration > 0.55 and roll < 0.20:
        return "conflict"
    if score >= 0.62 and roll < 0.18:
        return "courtship"
    if score >= 0.45:
        return "help" if roll < 0.35 else "social"
    if roll < 0.25:
        return "gossip"
    return "social"


def _record_event(
    db: Session,
    *,
    day: int,
    event_type: str,
    title: str,
    description: str,
    npc_ids: Sequence[str],
    destination_id: Optional[str],
    details: Dict[str, Any],
    severity: str = "minor",
) -> database.NpcAutonomousEvent:
    key = "|".join([event_type, *sorted(str(n) for n in npc_ids), str(destination_id or "")])
    row = database.NpcAutonomousEvent(
        event_id=_event_id(day, event_type, key),
        day_index=int(day),
        event_type=event_type,
        title=title[:180],
        description=description[:600],
        npc_ids=[str(n) for n in npc_ids],
        destination_id=destination_id,
        details=details,
    )
    existing = db.query(database.NpcAutonomousEvent).filter_by(event_id=row.event_id).first()
    if existing is None:
        db.add(row)
        db.flush()
        core.record_timeline(
            db,
            event_id=row.event_id,
            event_type="npc_life",
            title=title,
            description=description,
            day_index=int(day),
            destination_id=destination_id,
            metadata={"severity": severity, "npc_ids": list(row.npc_ids), **details},
        )
        core.create_world_notification(
            db,
            title=title,
            body=description,
            kind="npc_life",
            destination_id=destination_id,
            related_entity_type="npc_autonomous_event",
            related_entity_id=row.event_id,
        )
        existing = row
    return existing


def _autonomous_interaction(db: Session, first: Any, second: Any, *, day: int, place: str) -> Optional[Dict[str, Any]]:
    npc_society.ensure_society(first)
    npc_society.ensure_society(second)
    kind = _pair_kind(first, second, day, place)
    details: Dict[str, Any] = {"kind": kind, "place": place}
    title = ""
    description = ""
    severity = "minor"
    if kind == "social":
        npc_social.coordinate_activities(first, second, day=float(day))
        npc_life.trigger_emotion(first, "happiness", 0.08, reason=f"time with {second.name}", now=day)
        npc_life.trigger_emotion(second, "happiness", 0.08, reason=f"time with {first.name}", now=day)
        title = f"{first.name} and {second.name} spent time together"
        description = f"{first.name} and {second.name} shared time at {place} and grew closer."
    elif kind == "help":
        outcome = npc_social.invite_activity(first, second, "helping out", day=float(day))
        details["accepted"] = bool(outcome.get("accepted"))
        if outcome.get("accepted"):
            npc_life.apply_social_event(first, str(second.npc_id), "help", now=day, note="helped together")
            npc_life.apply_social_event(second, str(first.npc_id), "help", now=day, note="helped together")
            npc_story.record_witnessed_action(second, first, "helpful", day=day, community=npc_story.community_for_place(place))
            title = f"{first.name} helped {second.name}"
            description = f"{first.name} stepped in to help {second.name} around {place}."
        else:
            title = f"{first.name} checked on {second.name}"
            description = f"{first.name} reached out to {second.name} at {place}, even if plans did not line up."
    elif kind == "conflict":
        npc_life.apply_social_event(first, str(second.npc_id), "conflict", now=day, note="argument")
        npc_life.apply_social_event(second, str(first.npc_id), "conflict", now=day, note="argument")
        npc_life.trigger_emotion(first, "anger", 0.18, reason=f"argument with {second.name}", now=day)
        npc_life.trigger_emotion(second, "frustration", 0.18, reason=f"argument with {first.name}", now=day)
        npc_story.record_witnessed_action(second, first, "rude", day=day, community=npc_story.community_for_place(place))
        title = f"{first.name} and {second.name} argued"
        description = f"A disagreement flared between {first.name} and {second.name} at {place}."
        severity = "notable"
    elif kind == "courtship":
        outcome = npc_social.court(first, second, day=float(day))
        details["courtship"] = outcome
        if outcome.get("accepted"):
            title = f"{first.name} and {second.name} grew closer"
            description = f"{first.name} and {second.name} shared a warm moment at {place}."
        else:
            title = f"{first.name} reached out to {second.name}"
            description = f"{first.name} showed interest in {second.name}, but they kept things casual."
    elif kind == "gossip":
        rumor = npc_conversation.transmit_rumour(first, second, None, now=float(day))
        details["rumor"] = rumor
        if rumor.get("shared"):
            title = f"Rumor spread through {place}"
            description = f"{first.name} shared news with {second.name} at {place}."
        else:
            return None
    else:
        return None

    # keep family/social story systems aware of change
    npc_goals.remember_friend_event(first, friend_id=str(second.npc_id), what=description, now=float(day), valence=0.3 if kind != "conflict" else -0.3)
    npc_goals.remember_friend_event(second, friend_id=str(first.npc_id), what=description, now=float(day), valence=0.3 if kind != "conflict" else -0.3)
    event = _record_event(
        db,
        day=day,
        event_type=f"npc_{kind}",
        title=title,
        description=description,
        npc_ids=[str(first.npc_id), str(second.npc_id)],
        destination_id=str(place),
        details=details,
        severity=severity,
    )
    return {
        "event_id": event.event_id,
        "kind": kind,
        "place": place,
        "npc_ids": [str(first.npc_id), str(second.npc_id)],
        "title": title,
    }


def _city_pressure_events(db: Session, *, day: int) -> List[Dict[str, Any]]:
    rows = db.query(database.CityDistrict).order_by(database.CityDistrict.district_id.asc()).all()
    outcomes: List[Dict[str, Any]] = []
    for row in rows:
        housing_pressure = max(0.0, float(row.population or 0) - float(row.residential_capacity or 0))
        jobs_pressure = max(0.0, float(row.population or 0) - float(row.commercial_capacity or 0) * 2.0)
        if housing_pressure < 4 and jobs_pressure < 4:
            continue
        title = f"Pressure builds in {row.name}"
        description = (
            f"{row.name} is feeling growth pressure: housing gap {housing_pressure:.0f}, "
            f"jobs gap {jobs_pressure:.0f}."
        )
        event = _record_event(
            db,
            day=day,
            event_type="city_pressure",
            title=title,
            description=description,
            npc_ids=[],
            destination_id=str(row.destination_id),
            details={
                "district_id": row.district_id,
                "housing_pressure": round(housing_pressure, 2),
                "jobs_pressure": round(jobs_pressure, 2),
                "population": int(row.population or 0),
            },
            severity="notable" if housing_pressure >= 8 or jobs_pressure >= 8 else "minor",
        )
        outcomes.append({"event_id": event.event_id, "district_id": row.district_id, "title": title})
        if len(outcomes) >= 4:
            break
    return outcomes


def advance_society_day(db: Session, day: int) -> Dict[str, Any]:
    day = max(0, int(day))
    existing = db.query(database.NpcSocietyDay).filter_by(day_index=day).first()
    if existing is not None:
        return {"day": day, "replayed": True, **dict(existing.summary or {})}

    family_result = npc_families.ensure_families(db)
    states = _active_states(db)
    if not states:
        summary = {
            "day": day,
            "interactions": [],
            "rumors": [],
            "city_pressure": [],
            "families": family_result,
            "population": 0,
        }
        db.add(database.NpcSocietyDay(day_index=day, summary=summary))
        db.flush()
        return {"day": day, "replayed": False, **summary}

    groups = _groups_by_place(states)
    interactions: List[Dict[str, Any]] = []
    rumors: List[Dict[str, Any]] = []
    for place, members in sorted(groups.items()):
        ordered = sorted(members, key=lambda state: str(state.npc_id))
        if len(ordered) < 2:
            continue
        # deterministic adjacent pairings with a light wraparound
        count = min(MAX_PAIRINGS_PER_PLACE, len(ordered) // 2)
        for index in range(count):
            a = ordered[(index * 2 + day) % len(ordered)]
            b = ordered[(index * 2 + 1 + day) % len(ordered)]
            if a.npc_id == b.npc_id:
                continue
            outcome = _autonomous_interaction(db, a, b, day=day, place=place)
            if outcome is None:
                continue
            interactions.append(outcome)
            if outcome["kind"] == "gossip":
                rumors.append(outcome)
            if len(interactions) >= 24:
                break
        if len(interactions) >= 24:
            break

    # bounded rumor propagation pass from high-memory NPCs
    memory_rich = [s for s in states if len(s.memories or []) >= 2]
    memory_rich.sort(key=lambda s: (-len(s.memories or []), str(s.npc_id)))
    for speaker in memory_rich[:MAX_RUMOURS_PER_DAY]:
        listeners = [s for s in states if str(s.npc_id) != str(speaker.npc_id)]
        if not listeners:
            continue
        listener = listeners[_seed("rumor-listener", day, str(speaker.npc_id)) % len(listeners)]
        rumor = npc_conversation.transmit_rumour(speaker, listener, None, now=float(day))
        if rumor.get("shared"):
            rumors.append({"from": str(speaker.npc_id), "to": str(listener.npc_id), **rumor})
        if len(rumors) >= MAX_RUMOURS_PER_DAY:
            break

    for state in states:
        npc_story.ensure_story(state, now=float(day))
        npc_story.detect_milestones(state, now=float(day))
        npc_story.advance_stories(state, now=float(day))

    city_pressure = _city_pressure_events(db, day=day)

    summary = {
        "day": day,
        "population": len(states),
        "interaction_count": len(interactions),
        "rumor_count": len(rumors),
        "city_pressure_count": len(city_pressure),
        "interactions": interactions[:MAX_EVENTS_PER_DAY],
        "rumors": rumors[:MAX_EVENTS_PER_DAY],
        "city_pressure": city_pressure,
        "families": {
            "families": int(family_result.get("families") or 0),
            "members": int(family_result.get("members") or 0),
        },
    }
    db.add(database.NpcSocietyDay(day_index=day, summary=summary))
    db.flush()
    return {"day": day, "replayed": False, **summary}


def society_overview(db: Session, *, limit: int = 20) -> Dict[str, Any]:
    npc_families.ensure_families(db)
    states = _active_states(db)
    relationships = 0
    conflicts = 0
    friendships = 0
    romances = 0
    for state in states:
        for record in (state.relationships or {}).values():
            if not isinstance(record, dict):
                continue
            relationships += 1
            kind = str(record.get("kind") or "stranger")
            if kind in ("friend", "close_friend"):
                friendships += 1
            if kind in ("rival", "enemy") or float(record.get("trust", 0.3)) < 0.2:
                conflicts += 1
        family = state.family or {}
        if family.get("partner"):
            romances += 1
    recent = (
        db.query(database.NpcAutonomousEvent)
        .order_by(database.NpcAutonomousEvent.day_index.desc(), database.NpcAutonomousEvent.id.desc())
        .limit(max(1, min(100, int(limit))))
        .all()
    )
    return {
        "population": len(states),
        "relationships": relationships,
        "friendships": friendships,
        "conflicts": conflicts,
        "romance_bonds": romances // 2,
        "recent_events": [
            {
                "event_id": row.event_id,
                "day_index": row.day_index,
                "event_type": row.event_type,
                "title": row.title,
                "description": row.description,
                "npc_ids": list(row.npc_ids or []),
                "destination_id": row.destination_id,
                "details": row.details or {},
            }
            for row in recent
        ],
    }


__all__ = [
    "AUTONOMY_DAY_JOB",
    "advance_society_day",
    "society_overview",
]
