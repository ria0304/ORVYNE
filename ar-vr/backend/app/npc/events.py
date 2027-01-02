"""NPC 2.0 celebrations, festivals, disappointments and community events.

Focused part of the story system; builds on reputation, the life core and the
society record, and is imported lazily by story.py.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from . import goals as npc_goals
from . import life as npc_life
from . import story as npc_story

# ── Celebrations, festivals, disappointments and community events ──────

FESTIVALS: Dict[int, Dict[str, str]] = {
    3: {"name": "Lantern Day", "place": "plaza"},
    10: {"name": "Harvest Market", "place": "market"},
    17: {"name": "Studio Open Night", "place": "studio"},
    24: {"name": "Riverside Picnic", "place": "riverside"},
}

MAX_EVENT_RSVPS = 20


def local_festival(day: float) -> Optional[Dict[str, Any]]:
    """The festival on this calendar day, if any (28-day cycle)."""
    index = int(day) % 28
    spec = FESTIVALS.get(index)
    if spec is None:
        return None
    return {
        "day": int(day), "name": spec["name"], "place": spec["place"],
        "cycle": int(day) // 28, "key": f"festival:{int(day) // 28}:{index}",
    }


def celebrate(state: Any, occasion: str, *, now: float, importance: float = 0.7) -> Dict[str, Any]:
    """A private celebration recorded as a public milestone and a memory."""
    npc_story.ensure_story(state, now=now)
    milestone = {
        "key": f"celebration:{occasion}:{int(now)}", "day": round(float(now), 3),
        "kind": "celebration", "title": f"Celebrated {occasion}", "public": True,
    }
    npc_story._record_milestone(state, milestone)
    npc_life.trigger_emotion(state, "happiness", 0.3, reason=occasion, now=now)
    npc_life.trigger_emotion(state, "gratitude", 0.15, reason=occasion, now=now)
    npc_life.remember_event(
        state, kind="event", content=f"Celebrated {occasion}.", day=now,
        importance=float(importance), valence=0.8,
    )
    return {"celebrated": True, "occasion": occasion, "milestone": milestone}


def relationship_milestone(state: Any, other_id: str, *, years: int, now: float) -> Dict[str, Any]:
    """An anniversary or friendship milestone with another person."""
    outcome = celebrate(state, f"{years} year(s) with {other_id}", now=now)
    npc_life.apply_social_event(state, other_id, "gift", now=now, note="an anniversary")
    npc_life.trigger_emotion(state, "affection", 0.25, reason="an anniversary", now=now)
    return {**outcome, "other_id": other_id, "years": years}


def record_disappointment(state: Any, what: str, *, now: float, severity: float = 0.5) -> Dict[str, Any]:
    """A personal disappointment kept in the life record, not just an emotion."""
    npc_story.ensure_story(state, now=now)
    severity = npc_story._clamp(severity)
    milestone = {
        "key": f"disappointment:{what}:{int(now)}", "day": round(float(now), 3),
        "kind": "setback", "title": f"Disappointed: {what}", "public": False,
    }
    npc_story._record_milestone(state, milestone)
    npc_life.trigger_emotion(state, "disappointment", 0.3 * severity, reason=what, now=now)
    npc_life.trigger_emotion(state, "sadness", 0.2 * severity, reason=what, now=now)
    npc_life.remember_event(
        state, kind="emotional", content=f"Was disappointed: {what}.", day=now,
        importance=round(0.4 + 0.3 * severity, 4), valence=-0.6,
    )
    return {"recorded": True, "what": what, "severity": severity, "milestone": milestone}


def community_event(
    state: Any,
    *,
    title: str,
    place: str,
    attendees: Sequence[Any] = (),
    now: float,
) -> Dict[str, Any]:
    """Host or take part in a community event with other real NPCs."""
    npc_story.ensure_story(state, now=now)
    people = [person for person in attendees if person is not None and person is not state]
    milestone = {
        "key": f"community:{title}:{int(now)}", "day": round(float(now), 3),
        "kind": "community_event", "title": title, "place": place, "public": True,
    }
    npc_story._record_milestone(state, milestone)
    for person in people:
        npc_life.npc_interaction(state, person, kind="chat", now=now, note=f"{title} at {place}")
    npc_life.trigger_emotion(state, "happiness", 0.2, reason=title, now=now)
    npc_life.remember_event(
        state, kind="event", content=f"Joined {title} at {place}.", day=now,
        participants=[str(person.npc_id) for person in people], importance=0.6, valence=0.6,
    )
    return {"hosted": True, "title": title, "place": place, "attendees": [str(person.npc_id) for person in people]}


def public_celebration(state: Any, *, reason: str, now: float, crowd: int = 0) -> Dict[str, Any]:
    """A public celebration scaled by the NPC's standing in the community."""
    npc_story.ensure_reputation(state)
    standing = float(((state.reputation or {}).get("self") or {}).get("standing", 0.5))
    outcome = celebrate(state, reason, now=now, importance=0.6 + 0.3 * standing)
    reputation = dict(state.reputation)
    self_rep = dict(reputation.get("self") or {})
    self_rep["popularity"] = round(npc_story._clamp(float(self_rep.get("popularity", 0.0)) + 0.03 + 0.02 * min(5, int(crowd))), 4)
    reputation["self"] = self_rep
    state.reputation = reputation
    npc_story._record_rep(state, {"day": round(float(now), 3), "kind": "public_celebration", "crowd": int(crowd)})
    return {**outcome, "standing": standing, "crowd": int(crowd)}


def consider_event(state: Any, event: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """Attend or skip a local event, then persist the choice."""
    npc_story.ensure_story(state, now=now)
    title = str(event.get("title") or event.get("name") or "a local event")
    place = str(event.get("place") or "plaza")
    hour = float(event.get("hour", npc_life.hour_of(now)))
    personality = state.personality or {}
    needs = state.needs or {}
    career = state.career or {}
    interest = (
        0.45 * npc_life.extraversion(personality)
        + 0.25 * float(personality.get("curiosity", 0.5))
        + 0.30 * (1.0 - float(needs.get("social", 1.0)))
    )
    conflict = 0.0
    contract = (career.get("contract") or {}).get("hours") or []
    if career.get("status") == "employed" and len(contract) == 2 and float(contract[0]) <= hour < float(contract[1]):
        conflict = 0.5
    attend = interest - conflict >= 0.45
    story = dict(state.story or {})
    rsvps = list(story.get("event_rsvps") or [])
    rsvps.append({"day": round(float(now), 3), "title": title, "attend": attend, "interest": round(interest, 4)})
    story["event_rsvps"] = rsvps[-MAX_EVENT_RSVPS:]
    state.story = story
    if attend:
        npc_goals.remember_intention(state, activity="attend_event", place=place, reason=title, now=now)
        npc_life.trigger_emotion(state, "excitement", 0.12, reason=title, now=now)
    else:
        npc_life.trigger_emotion(state, "disappointment", 0.05, reason=f"skipping {title}", now=now, remember=False)
    return {"title": title, "attend": attend, "interest": round(interest, 4), "conflict": conflict}


def missed_event(state: Any, event: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """Consequences of not showing up to something that mattered."""
    title = str(event.get("title") or event.get("name") or "an event")
    public = bool(event.get("public", False))
    outcome = record_disappointment(state, f"missed {title}", now=now, severity=0.4 + (0.3 if public else 0.0))
    if public:
        reputation = dict(state.reputation or {})
        self_rep = dict(reputation.get("self") or {})
        self_rep["public_trust"] = round(npc_story._clamp(float(self_rep.get("public_trust", 0.5)) - 0.02), 4)
        reputation["self"] = self_rep
        state.reputation = reputation
    return {**outcome, "public": public}


# ── Advanced: emergent events and individual AI identities ────────────

def emergent_community_event(states: Sequence[Any], *, day: float) -> Dict[str, Any]:
    """Let the community organise something on its own initiative.

    The festival calendar supplies the occasion when there is one; otherwise
    the most respected inhabitant hosts an ordinary gathering. Attendance is
    decided by each NPC's own personality and obligations.
    """
    people = sorted([state for state in states if state is not None], key=lambda state: str(state.npc_id))
    if not people:
        return {"held": False, "reason": "empty-population"}
    host = max(
        people,
        key=lambda state: (
            float(((state.reputation or {}).get("self") or {}).get("standing", 0.5)),
            str(state.npc_id),
        ),
    )
    festival = local_festival(day)
    if festival:
        title, place = festival["name"], festival["place"]
    else:
        title, place = f"A gathering at {host.current_place or 'plaza'}", str(host.current_place or "plaza")
    event = {"title": title, "place": place, "hour": 18.0, "public": True}
    attendees = [
        person for person in people
        if person is not host and consider_event(person, event, now=day)["attend"]
    ][:5]
    outcome = community_event(host, title=title, place=place, attendees=attendees, now=day)
    return {"held": True, "festival": bool(festival), "host": str(host.npc_id), **outcome}


