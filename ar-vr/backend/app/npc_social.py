"""NPC-to-NPC social acts beyond conversation.

Invitations, home visits, gatherings, activity coordination, shared event
reactions, goods exchange and professional recommendations. Every act is
deterministic, updates both parties' relationships and memories, and never
moves goods or jobs without an ownership check.

Also provides investigation: an NPC can chase a rumour through witnesses and
ends up with second-hand knowledge, never with a false first-hand memory.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Sequence

from . import npc_conversation, npc_life, npc_society

MAX_INVENTORY = 20


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _unit(*parts: Any) -> float:
    return (_seed(*parts) % 1_000_000) / 1_000_000.0


def _relationship(state: Any, other_id: str) -> Dict[str, Any]:
    record = (state.relationships or {}).get(other_id)
    return dict(record) if isinstance(record, dict) else {}


def _pair(
    first: Any,
    second: Any,
    *,
    event: str,
    content: str,
    day: float,
    valence: float = 0.4,
    shareable: bool = True,
) -> None:
    for actor, other in ((first, second), (second, first)):
        npc_life.apply_social_event(actor, str(other.npc_id), event, now=day, note=content)
        npc_life.remember_event(
            actor, kind="social", content=content, day=day, subject=str(other.npc_id),
            participants=[str(other.npc_id)], importance=0.5, valence=valence, shareable=shareable,
        )


# ── Invitations and gatherings ────────────────────────────────────────

def invite_activity(host: Any, guest: Any, activity: str, *, day: float) -> Dict[str, Any]:
    """Invite another NPC somewhere; acceptance depends on the relationship."""
    host_view = _relationship(host, str(guest.npc_id))
    guest_view = _relationship(guest, str(host.npc_id))
    closeness = 0.5 * float(host_view.get("trust", 0.3)) + 0.5 * float(guest_view.get("affection", 0.2))
    ext = npc_life.extraversion(guest.personality or {})
    energy = float((guest.needs or {}).get("energy", 0.6))
    chance = npc_life.clamp(0.2 + closeness * 0.6 + ext * 0.2 - max(0.0, 0.5 - energy) * 0.6)
    roll = _unit("invite", host.npc_id, guest.npc_id, int(day), activity)
    accepted = roll < chance
    if accepted:
        _pair(host, guest, event="chat", content=f"{host.name} invited {guest.name} to {activity}.", day=day)
        npc_life.trigger_emotion(guest, "happiness", 0.15, reason=f"an invitation from {host.name}", now=day)
    else:
        npc_life.apply_social_event(guest, str(host.npc_id), "ignore", now=day, note="declined an invitation")
        npc_life.remember_event(
            host, kind="social", content=f"{guest.name} declined an invitation to {activity}.", day=day,
            subject=str(guest.npc_id), importance=0.3, valence=-0.2,
        )
    return {"accepted": accepted, "activity": activity, "chance": round(chance, 4), "roll": round(roll, 4)}


def visit_home(host: Any, guest: Any, *, day: float) -> Dict[str, Any]:
    """A home visit needs enough trust; otherwise the guest is turned away."""
    trust = float(_relationship(guest, str(host.npc_id)).get("trust", 0.3))
    if trust < 0.5:
        npc_life.remember_event(
            guest, kind="episodic", content=f"Was not invited into {host.name}'s home.", day=day,
            subject=str(host.npc_id), importance=0.3, valence=-0.3,
        )
        return {"visited": False, "reason": "insufficient-trust", "trust": round(trust, 4)}
    _pair(host, guest, event="chat", content=f"{guest.name} visited {host.name} at home.", day=day, valence=0.5)
    npc_life.remember_event(
        guest, kind="location", content=f"Visited {host.name}'s home at {host.home_place}.", day=day,
        subject=str(host.npc_id), importance=0.5,
    )
    npc_life.trigger_emotion(host, "affection", 0.2, reason=f"{guest.name} visited", now=day)
    return {"visited": True, "place": str(host.home_place), "trust": round(trust, 4)}


def organise_gathering(host: Any, guests: Sequence[Any], *, day: float, place: str = "plaza") -> Dict[str, Any]:
    """Invite several NPCs; only accepting guests attend."""
    invited = [guest for guest in guests if guest is not None and guest is not host]
    outcomes = [invite_activity(host, guest, "gathering", day=day) for guest in invited]
    attendees = [guest for guest, outcome in zip(invited, outcomes) if outcome["accepted"]]
    if attendees:
        for guest in attendees:
            npc_life.remember_event(
                guest, kind="event", content=f"{host.name} hosted a gathering at {place}.", day=day,
                subject=str(host.npc_id), participants=[str(host.npc_id)], importance=0.5, valence=0.5,
            )
        npc_life.trigger_emotion(host, "happiness", 0.25, reason="hosting a gathering", now=day)
    return {
        "host": str(host.npc_id), "invited": len(invited), "attendees": [str(guest.npc_id) for guest in attendees],
        "place": place,
    }


# ── Coordination and shared events ────────────────────────────────────

def coordinate_activities(first: Any, second: Any, *, day: float) -> Dict[str, Any]:
    """Two NPCs agree to spend time together at one place."""
    place = str(first.current_place or first.home_place or "plaza")
    for actor, other in ((first, second), (second, first)):
        actor.current_activity = "socialize"
        actor.current_place = place
        actor.activity_started_at = float(day)
        actor.activity_until = round(float(day) + 2.0 / 24.0, 4)
        npc_life.apply_social_event(actor, str(other.npc_id), "chat", now=day, note="coordinated an activity")
        npc_life.remember_event(
            actor, kind="social", content=f"Coordinated to meet {other.name} at {place}.", day=day,
            subject=str(other.npc_id), participants=[str(other.npc_id)], importance=0.4,
        )
    return {"coordinated": True, "activity": "socialize", "place": place}


def react_to_event_together(first: Any, second: Any, event: str, *, day: float) -> Dict[str, Any]:
    """Both NPCs experience the same world event, with different intensities."""
    valence = {"festival": 0.6, "market": 0.3, "fire": -0.7, "storm": -0.4, "parade": 0.5}.get(event, 0.2)
    emotion = "excitement" if valence > 0 else "fear"
    intensities = {}
    for actor, other in ((first, second), (second, first)):
        result = npc_life.trigger_emotion(
            actor, emotion, abs(valence) * 0.5, reason=f"{event} with {other.name}", now=day,
        )
        intensities[str(actor.npc_id)] = result.get("after")
        npc_life.apply_social_event(actor, str(other.npc_id), "chat", now=day, note=f"witnessed {event} together")
        npc_life.remember_event(
            actor, kind="event", content=f"Witnessed {event} with {other.name}.", day=day,
            subject=str(other.npc_id), participants=[str(other.npc_id)],
            importance=0.6, valence=valence,
        )
    return {"event": event, "emotion": emotion, "valence": valence, "intensities": intensities}


# ── Goods and professional help ──────────────────────────────────────

def _inventory(state: Any) -> List[str]:
    housing = dict(state.housing or {})
    return [str(item) for item in (housing.get("inventory") or [])]


def _save_inventory(state: Any, items: List[str]) -> None:
    housing = dict(state.housing or {})
    housing["inventory"] = items[-MAX_INVENTORY:]
    state.housing = housing


def acquire_goods(state: Any, item: str) -> bool:
    item = str(item).strip()
    if not item:
        return False
    items = _inventory(state)
    if item in items:
        return False
    _save_inventory(state, items + [item])
    return True


def exchange_goods(giver: Any, receiver: Any, item: str, *, day: float) -> Dict[str, Any]:
    """Move one owned item between households; never creates goods from nothing."""
    items = _inventory(giver)
    if item not in items:
        return {"exchanged": False, "reason": "does-not-own"}
    _save_inventory(giver, [entry for entry in items if entry != item])
    _save_inventory(receiver, _inventory(receiver) + [item])
    _pair(
        giver, receiver, event="gift", content=f"{giver.name} gave {receiver.name} a {item}.",
        day=day, valence=0.6,
    )
    return {"exchanged": True, "item": item, "from": str(giver.npc_id), "to": str(receiver.npc_id)}


def share_professional_opportunity(advisor: Any, advisee: Any, *, day: float) -> Dict[str, Any]:
    npc_society.ensure_society(advisor)
    postings = npc_society.job_postings(advisor)
    if not postings:
        return {"shared": False, "reason": "no-posting"}
    posting = postings[0]
    npc_life.remember_event(
        advisee, kind="knowledge", content=f"{advisor.name} mentioned a {posting['occupation']} opening at {posting['workplace']}.",
        day=day, subject=str(advisor.npc_id), participants=[str(advisor.npc_id)], importance=0.5,
    )
    _pair(
        advisor, advisee, event="help", content=f"{advisor.name} shared a job lead with {advisee.name}.",
        day=day,
    )
    return {"shared": True, "posting": posting}


def recommend_employee(recommender: Any, candidate: Any, employer: Any, *, day: float) -> Dict[str, Any]:
    """A trusted recommendation can actually result in a hiring."""
    npc_society.ensure_society(employer)
    npc_society.ensure_society(candidate)
    trust = float(_relationship(recommender, str(candidate.npc_id)).get("trust", 0.3))
    respect = float(_relationship(employer, str(recommender.npc_id)).get("respect", 0.3))
    strength = npc_life.clamp(0.2 + 0.5 * trust + 0.4 * respect)
    hired: Dict[str, Any] = {"hired": False}
    if strength >= 0.5:
        hired = npc_society.hire_employee(employer, candidate, day=day)
    _pair(
        recommender, candidate, event="help",
        content=f"{recommender.name} recommended {candidate.name} for work.", day=day,
    )
    return {"recommended": True, "strength": round(strength, 4), "hired": bool(hired.get("hired"))}


# ── Player introductions and investigation ───────────────────────────

def introduce_friend_to_player(introducer: Any, friend: Any, *, player_id: str, day: float) -> Dict[str, Any]:
    npc_life.apply_social_event(
        friend, player_id, "chat", now=day, note="introduced by a friend", entity_type="player",
    )
    npc_life.apply_social_event(
        introducer, player_id, "help", now=day, note="introduced a friend", entity_type="player",
    )
    npc_life.remember_event(
        introducer, kind="social", content=f"Introduced {friend.name} to the player.", day=day,
        subject=player_id, participants=[str(friend.npc_id)], importance=0.5,
    )
    npc_life.remember_event(
        friend, kind="social", content=f"{introducer.name} introduced me to the player.", day=day,
        subject=player_id, participants=[str(introducer.npc_id)], importance=0.5,
    )
    return {"introduced": True, "friend": str(friend.npc_id), "player_id": player_id}


def investigate(state: Any, subject: str, witnesses: Sequence[Any], *, now: float) -> Dict[str, Any]:
    """Chase a subject through witnesses; knowledge stays second-hand."""
    npc_life.trigger_emotion(state, "curiosity", 0.2, reason=f"investigating {subject}", now=now)
    sources: List[str] = []
    for witness in witnesses[:2]:
        if witness is None or str(witness.npc_id) == str(state.npc_id):
            continue
        rumour = npc_conversation.transmit_rumour(witness, state, None, now=now)
        if rumour.get("shared"):
            sources.append(str(witness.npc_id))
    related = [
        memory for memory in (state.memories or [])
        if isinstance(memory, dict) and (
            subject.lower() in str(memory.get("content", "")).lower()
            or subject.lower() in str(memory.get("subject", "")).lower()
        )
    ]
    witnessed = any(memory.get("source") == "witnessed" for memory in related)
    npc_life.remember_event(
        state, kind="knowledge",
        content=f"Investigated {subject}: {len(sources)} account(s), {'confirmed' if witnessed else 'unconfirmed'}.",
        day=now, importance=0.5,
    )
    return {
        "investigated": True, "subject": subject, "sources": sources,
        "accounts": len(related), "verified_first_hand": witnessed,
    }


__all__ = [
    "acquire_goods",
    "coordinate_activities",
    "exchange_goods",
    "introduce_friend_to_player",
    "investigate",
    "invite_activity",
    "organise_gathering",
    "react_to_event_together",
    "recommend_employee",
    "share_professional_opportunity",
    "visit_home",
]
