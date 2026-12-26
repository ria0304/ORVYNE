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

from . import conversation as npc_conversation
from . import goals as npc_goals
from . import life as npc_life
from . import society as npc_society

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


# ── Relationship categories, romance, neighbours ─────────────────────

ROMANCE_THRESHOLD = 0.55
MAX_SOCIAL_GROUPS = 8


def _update_relationship(state: Any, other_id: str, **fields: Any) -> Dict[str, Any]:
    record = dict(_relationship(state, other_id))
    if not record:
        record = dict(npc_life.ensure_relationship(state, other_id))
    record.update(fields)
    relationships = dict(state.relationships or {})
    relationships[other_id] = record
    state.relationships = relationships
    return record


def categorise_relationship(state: Any, other_id: str, category: str, *, label: str = "") -> Dict[str, Any]:
    """Give a relationship an explicit social meaning (romantic, neighbour...)."""
    fields: Dict[str, Any] = {"category": str(category)}
    if label:
        fields["label"] = str(label)
    return _update_relationship(state, other_id, **fields)


def _is_single(state: Any) -> bool:
    return not (state.family or {}).get("partner")


def court(state: Any, other: Any, *, day: float) -> Dict[str, Any]:
    """Try to start a romance; only two single NPCs can become partners."""
    if not _is_single(state) or not _is_single(other):
        npc_life.trigger_emotion(state, "frustration", 0.15, reason="complicated feelings", now=day)
        return {"courted": False, "reason": "taken"}
    other_view = _relationship(other, str(state.npc_id))
    compatibility = npc_life.personality_compatibility(state.personality or {}, other.personality or {})
    attraction = npc_life.clamp(
        0.4 * (compatibility + 1.0) / 2.0
        + 0.3 * float(other_view.get("affection", 0.2))
        + 0.3 * float(other_view.get("trust", 0.3))
    )
    if attraction >= ROMANCE_THRESHOLD:
        for person, partner in ((state, other), (other, state)):
            family = dict(person.family or {})
            family["partner"] = str(partner.npc_id)
            person.family = family
            categorise_relationship(person, str(partner.npc_id), "romantic", label="partner")
            npc_life.apply_social_event(person, str(partner.npc_id), "gift", now=day, note="started a romance")
            npc_life.trigger_emotion(person, "affection", 0.35, reason="new love", now=day)
            npc_goals.remember_friend_event(
                person, friend_id=str(partner.npc_id), what="Started a relationship",
                now=day, valence=0.8,
            )
        return {"courted": True, "started": True, "attraction": round(attraction, 4)}
    npc_life.apply_social_event(state, str(other.npc_id), "chat", now=day, note="spent time together")
    npc_life.trigger_emotion(state, "excitement", 0.1, reason="getting closer", now=day)
    return {"courted": True, "started": False, "attraction": round(attraction, 4)}


def romance_day(state: Any, partner: Any, *, day: float) -> Dict[str, Any]:
    """Maintain a romance: affection, shared time and the occasional rough patch."""
    if (state.family or {}).get("partner") != str(partner.npc_id):
        return {"together": False, "reason": "not-partners"}
    shared = _relationship(state, str(partner.npc_id))
    chemistry = npc_life.clamp(
        0.5 * float(shared.get("affection", 0.3)) + 0.3 * (shared.get("trust", 0.3)) + 0.2 * (shared.get("respect", 0.3))
    )
    if chemistry >= 0.45:
        event, emotion = "gift", "affection"
    else:
        event, emotion = "conflict", "frustration"
    for person, other in ((state, partner), (partner, state)):
        npc_life.apply_social_event(person, str(other.npc_id), event, now=day, note="a day as partners")
        npc_life.trigger_emotion(person, emotion, 0.15, reason="time with my partner", now=day)
    return {"together": True, "chemistry": round(chemistry, 4), "event": event}


def break_up(state: Any, partner: Any, *, day: float) -> Dict[str, Any]:
    """End a romance; both keep a memory of it and it hurts."""
    was_partner = (state.family or {}).get("partner") == str(partner.npc_id)
    for person, other in ((state, partner), (partner, state)):
        family = dict(person.family or {})
        if family.get("partner") == str(other.npc_id):
            family["partner"] = None
        person.family = family
        npc_life.apply_social_event(person, str(other.npc_id), "betrayal" if not was_partner else "conflict", now=day, note="a break-up")
        npc_life.trigger_emotion(person, "sadness", 0.35, reason="a break-up", now=day)
        npc_goals.remember_friend_event(
            person, friend_id=str(other.npc_id), what="Broke up", now=day, valence=-0.7,
        )
    return {"broke_up": True, "was_partner": was_partner}


def neighbour_day(state: Any, neighbour: Any, *, day: float) -> Dict[str, Any]:
    """Everyday neighbourliness: borrow, chat or clash depending on fit."""
    other_id = str(neighbour.npc_id)
    categorise_relationship(state, other_id, "neighbour", label="neighbour")
    compatibility = npc_life.personality_compatibility(state.personality or {}, neighbour.personality or {})
    event = "help" if compatibility >= 0.2 else ("chat" if compatibility >= -0.3 else "conflict")
    npc_life.npc_interaction(state, neighbour, kind=event, now=day, note="neighbourly life")
    if event == "help":
        npc_life.trigger_emotion(state, "gratitude", 0.1, reason="a kind neighbour", now=day)
    return {"neighbour": other_id, "event": event, "compatibility": compatibility}


def jealousy_between(state: Any, rival: Any, *, focus_id: str, day: float) -> Dict[str, Any]:
    """Jealousy when someone else is as close to a person I care for."""
    mine = float(_relationship(state, focus_id).get("affection", 0.0))
    theirs = float(_relationship(rival, focus_id).get("affection", 0.0))
    amount = npc_life.clamp(0.2 + (theirs - mine))
    npc_life.trigger_emotion(state, "jealousy", amount, reason=f"{rival.name} and {focus_id}", now=day)
    escalated = amount > 0.5
    npc_life.apply_social_event(state, str(rival.npc_id), "conflict" if escalated else "ignore", now=day, note="jealousy")
    npc_life.remember_event(
        state, kind="emotional", content=f"Felt jealous about {focus_id} and {rival.name}.",
        day=day, subject=str(rival.npc_id), participants=[str(rival.npc_id), focus_id], valence=-0.5,
    )
    return {"jealous": True, "amount": round(amount, 4), "escalated": escalated}


# ── Social groups and friend circles ──────────────────────────────────

def _groups(state: Any) -> List[Dict[str, Any]]:
    return [dict(group) for group in ((state.routine or {}).get("social_groups") or []) if isinstance(group, dict)]


def _store_groups(state: Any, groups: List[Dict[str, Any]]) -> None:
    routine = dict(state.routine or {})
    routine["social_groups"] = groups[-MAX_SOCIAL_GROUPS:]
    state.routine = routine


def form_social_group(members: Sequence[Any], *, name: str, kind: str = "friends", day: float) -> Dict[str, Any]:
    """Create a named group that every member carries in their social life."""
    people = [person for person in members if person is not None]
    if len(people) < 2:
        return {"formed": False, "reason": "need-two-members"}
    member_ids = sorted({str(person.npc_id) for person in people})
    group = {
        "id": f"group-{_seed('group', name, ','.join(member_ids)) % 10**10:010d}",
        "name": str(name)[:80], "kind": str(kind), "members": member_ids,
        "formed": round(float(day), 3),
    }
    for person in people:
        groups = _groups(person)
        groups = [existing for existing in groups if existing.get("id") != group["id"]]
        groups.append({**group, "role": "founder" if str(person.npc_id) == member_ids[0] else "member"})
        _store_groups(person, groups)
    return {"formed": True, "group": group}


def join_group(state: Any, group: Dict[str, Any], *, day: float) -> Dict[str, Any]:
    groups = [existing for existing in _groups(state) if existing.get("id") != group.get("id")]
    groups.append({**group, "role": "member", "joined": round(float(day), 3)})
    _store_groups(state, groups)
    for member in group.get("members") or []:
        if member != str(state.npc_id):
            npc_life.apply_social_event(state, str(member), "chat", now=day, note="joined their group")
    updated = {**group, "members": sorted(set(list(group.get("members") or []) + [str(state.npc_id)]))}
    return {"joined": True, "group": updated}


def group_day(state: Any, members: Sequence[Any], *, day: float, name: str = "") -> Dict[str, Any]:
    """One day of group life: gather, coordinate or just chat."""
    group = next((entry for entry in _groups(state) if not name or entry.get("name") == name), None)
    if group is None:
        return {"active": False, "reason": "no-group"}
    present = [person for person in members if person is not None and str(person.npc_id) in (group.get("members") or [])]
    if len(present) < 2:
        return {"active": False, "reason": "not-enough-members"}
    roll = _unit("group-day", group.get("id"), int(day))
    if roll < 0.4:
        outcome = organise_gathering(present[0], present[1:], day=day)
        action = "gathering"
    elif roll < 0.7:
        outcome = coordinate_activities(present[0], present[1], day=day)
        action = "coordinated"
    else:
        outcome = npc_conversation.group_converse(present, now=day)
        action = "conversed"
    return {"active": True, "action": action, "group": group.get("name"), "outcome": outcome}


def friend_circle(state: Any, others: Sequence[Any] = ()) -> Dict[str, Any]:
    """Connected component of friendships around this NPC."""
    people = [state] + [person for person in others if person is not None and person is not state]
    ids = {str(person.npc_id): person for person in people}
    adjacency: Dict[str, set] = {npc_id: set() for npc_id in ids}
    for person in people:
        me = str(person.npc_id)
        for other_id, record in (person.relationships or {}).items():
            if other_id not in ids or not isinstance(record, dict):
                continue
            if float(record.get("trust", 0.0)) >= 0.45 and float(record.get("affection", 0.0)) >= 0.3:
                adjacency[me].add(other_id)
                adjacency[other_id].add(me)
    start = str(state.npc_id)
    seen = {start}
    queue = [start]
    while queue:
        current = queue.pop()
        for neighbour in sorted(adjacency.get(current, ())):
            if neighbour not in seen:
                seen.add(neighbour)
                queue.append(neighbour)
    members = sorted(seen)
    return {
        "circle": members,
        "size": len(members),
        "groups": _groups(state),
    }


# ── Reconcile and compete ─────────────────────────────────────────────

def reconcile(first: Any, second: Any, *, day: float, mediator: Any = None) -> Dict[str, Any]:
    """Make up after a quarrel; a trusted mediator helps."""
    view = _relationship(first, str(second.npc_id))
    willingness = npc_life.clamp(
        0.35 + 0.3 * float(view.get("trust", 0.3)) + 0.2 * float(view.get("affection", 0.2))
        + (0.2 if mediator is not None else 0.0)
    )
    if willingness < 0.5:
        return {"reconciled": False, "willingness": round(willingness, 4)}
    for actor, other in ((first, second), (second, first)):
        npc_life.apply_social_event(actor, str(other.npc_id), "reconcile", now=day, note="made up")
        npc_life.trigger_emotion(actor, "gratitude", 0.2, reason="making up", now=day)
        npc_life.remember_event(
            actor, kind="social", content=f"Made up with {other.name}.", day=day,
            subject=str(other.npc_id), participants=[str(other.npc_id)], importance=0.55, valence=0.5,
        )
    return {"reconciled": True, "willingness": round(willingness, 4), "mediator": str(mediator.npc_id) if mediator is not None else None}


CONTEST_TRAITS: Dict[str, str] = {
    "skill": "", "charm": "friendliness", "wit": "humour", "nerve": "confidence", "craft": "discipline",
}


def compete(first: Any, second: Any, *, contest: str = "skill", day: float) -> Dict[str, Any]:
    """A friendly (or not) contest with a real, deterministic winner."""
    trait = CONTEST_TRAITS.get(contest, "")

    def score(state: Any) -> float:
        if contest == "skill":
            skills = (state.career or {}).get("skills") or {}
            return sum(float(value) for value in skills.values()) / len(skills) if skills else 0.3
        return float((state.personality or {}).get(trait, 0.5))

    first_score = score(first)
    second_score = score(second)
    if abs(first_score - second_score) < 1e-9:
        first_score += _unit("tie", first.npc_id, second.npc_id, contest, int(day)) * 0.001
        second_score += (1.0 - _unit("tie", first.npc_id, second.npc_id, contest, int(day))) * 0.001
    winner, loser = (first, second) if first_score > second_score else (second, first)
    npc_life.trigger_emotion(winner, "confidence", 0.2, reason=f"won a {contest} contest", now=day)
    npc_life.trigger_emotion(loser, "frustration", 0.15, reason=f"lost a {contest} contest", now=day)
    npc_life.apply_social_event(winner, str(loser.npc_id), "chat", now=day, note="a friendly contest")
    npc_life.apply_social_event(loser, str(winner.npc_id), "chat", now=day, note="a friendly contest")
    return {
        "contest": contest, "winner": str(winner.npc_id), "loser": str(loser.npc_id),
        "scores": {str(first.npc_id): round(first_score, 4), str(second.npc_id): round(second_score, 4)},
    }


# ── Advanced: the living social ecosystem ─────────────────────────────

def social_ecosystem(states: Sequence[Any], *, day: float) -> Dict[str, Any]:
    """Run one day of social life across a population without a player.

    Neighbours interact, couples maintain their romance and a small circle
    forms and meets. Every act goes through the same relationship and memory
    primitives as a player-triggered one, so nothing here is special-cased.
    """
    people = sorted([state for state in states if state is not None], key=lambda state: str(state.npc_id))
    if len(people) < 2:
        return {"day": int(day), "people": len(people), "interactions": []}
    interactions: List[Dict[str, Any]] = []
    for index, state in enumerate(people):
        other = people[(index + 1) % len(people)]
        if other is state:
            continue
        interactions.append({"kind": "neighbour", **neighbour_day(state, other, day=day)})
        partner_id = (state.family or {}).get("partner")
        if partner_id:
            partner = next((person for person in people if str(person.npc_id) == str(partner_id)), None)
            if partner is not None:
                interactions.append({"kind": "romance", **romance_day(state, partner, day=day)})
    if len(people) >= 3:
        trio = people[:3]
        group = form_social_group(trio, name=f"Day {int(day)} circle", day=day)
        if group.get("formed"):
            interactions.append({"kind": "group", **group_day(trio[0], trio, day=day, name=group["group"]["name"])})
    return {
        "day": int(day), "people": len(people), "interactions": interactions,
        "friend_circles": {str(person.npc_id): friend_circle(person, people)["size"] for person in people},
    }


__all__ = [
    "acquire_goods",
    "break_up",
    "categorise_relationship",
    "compete",
    "coordinate_activities",
    "court",
    "exchange_goods",
    "form_social_group",
    "friend_circle",
    "group_day",
    "introduce_friend_to_player",
    "investigate",
    "invite_activity",
    "jealousy_between",
    "join_group",
    "neighbour_day",
    "organise_gathering",
    "react_to_event_together",
    "recommend_employee",
    "reconcile",
    "romance_day",
    "share_professional_opportunity",
    "social_ecosystem",
    "visit_home",
]
