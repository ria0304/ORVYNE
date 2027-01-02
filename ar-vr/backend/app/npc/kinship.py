"""NPC 2.0 family depth, support and life histories.

Focused part of the society record; depends on the core society
primitives and is imported lazily by society.py where needed.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from . import goals as npc_goals
from . import life as npc_life
from . import society as npc_society
from .relationships import mark_relationship_status

# ── Family depth: extended relations, support and history ──────────────

def family_members(state: Any) -> List[str]:
    family = state.family or {}
    people = (
        list(family.get("parents") or []) + list(family.get("siblings") or [])
        + list(family.get("grandparents") or []) + list(family.get("extended") or [])
        + list(family.get("children") or [])
    )
    if family.get("partner"):
        people.append(str(family["partner"]))
    return list(dict.fromkeys(str(person) for person in people if person))


def family_history(state: Any) -> List[Dict[str, Any]]:
    """Chronological family record from persisted events."""
    npc_society.ensure_society(state)
    events = [dict(event) for event in (state.family or {}).get("events") or [] if isinstance(event, dict)]
    events.sort(key=lambda event: float(event.get("day", 0.0)))
    return events


def life_history(state: Any) -> Dict[str, Any]:
    """A continuous personal history compiled from real persisted records."""
    npc_society.ensure_society(state)
    career = state.career or {}
    entries: List[Dict[str, Any]] = []
    for event in family_history(state):
        entries.append({"day": event.get("day", 0.0), "kind": f"family:{event.get('kind', 'event')}", "detail": event})
    for event in career.get("history") or []:
        entries.append({"day": event.get("day", 0.0), "kind": f"career:{event.get('kind', 'event')}", "detail": event})
    for memory in state.memories or []:
        if not isinstance(memory, dict) or float(memory.get("importance", 0.0)) < 0.6:
            continue
        entries.append({"day": memory.get("day", 0.0), "kind": f"memory:{memory.get('kind', 'event')}", "detail": memory.get("content", "")})
    entries.sort(key=lambda entry: float(entry["day"]))
    return {
        "npc_id": str(state.npc_id), "events": len(entries),
        "first_day": entries[0]["day"] if entries else None,
        "last_day": entries[-1]["day"] if entries else None,
        "recent": entries[-20:],
    }


def family_disagreement(state: Any, relative_id: str, *, day: float, issue: str = "") -> Dict[str, Any]:
    """A family argument; closeness and personality decide how harsh it gets."""
    npc_society.ensure_society(state)
    record = (state.relationships or {}).get(relative_id) or {}
    affection = float(record.get("affection", 0.2)) if isinstance(record, dict) else 0.2
    aggression = float((state.personality or {}).get("aggression", 0.5))
    serious = aggression > 0.55 or affection < 0.25
    npc_life.apply_social_event(state, relative_id, "conflict" if serious else "apology", now=day, note=issue or "a family argument")
    npc_life.trigger_emotion(state, "frustration" if serious else "gratitude", 0.2, reason="family tension", now=day)
    family = dict(state.family)
    events = list(family.get("events") or [])
    events.append({"day": round(float(day), 3), "kind": "disagreement", "with": relative_id, "serious": serious, "issue": str(issue)[:160]})
    family["events"] = events[-30:]
    state.family = family
    return {"serious": serious, "relative": relative_id, "issue": issue}


def family_support(helper: Any, receiver: Any, *, amount: float, day: float) -> Dict[str, Any]:
    """Give money to a relative in need; both sides remember it."""
    npc_society.ensure_society(helper)
    npc_society.ensure_society(receiver)
    moved = npc_society.transfer(helper, receiver, amount, day=day, reason="family support")
    if not moved:
        return {"supported": False, "reason": "cannot-afford"}
    family = dict(helper.family)
    family["support_given"] = round(float(family.get("support_given", 0.0)) + npc_society._money(amount), 2)
    helper.family = family
    receiver_family = dict(receiver.family)
    receiver_family["support_received"] = round(float(receiver_family.get("support_received", 0.0)) + npc_society._money(amount), 2)
    receiver.family = receiver_family
    npc_life.apply_social_event(helper, str(receiver.npc_id), "help", now=day, note="supported family")
    npc_life.apply_social_event(receiver, str(helper.npc_id), "help", now=day, note="was supported by family")
    npc_goals.remember_friend_event(helper, friend_id=str(receiver.npc_id), what="Helped family with money", now=day, valence=0.5)
    npc_goals.remember_friend_event(receiver, friend_id=str(helper.npc_id), what="Family helped me with money", now=day, valence=0.6)
    return {"supported": True, "amount": npc_society._money(amount)}


def family_loan(lender: Any, borrower: Any, *, amount: float, day: float, interest: float = 0.0) -> Dict[str, Any]:
    """A loan inside the family: money moves once and the debt is recorded."""
    npc_society.ensure_society(lender)
    npc_society.ensure_society(borrower)
    if not npc_society.transfer(lender, borrower, amount, day=day, reason="family loan"):
        return {"lent": False}
    borrower_finances = dict(borrower.finances)
    borrower_finances["debt"] = round(npc_society._money(borrower_finances.get("debt")) + npc_society._money(amount) * (1.0 + interest), 2)
    borrower.finances = borrower_finances
    return {"lent": True, "amount": npc_society._money(amount), "owed": round(npc_society._money(amount) * (1.0 + interest), 2)}


def inherit_estate(heir: Any, deceased: Any, *, day: float) -> Dict[str, Any]:
    """A relative's estate passes to the heir; nothing is created from thin air."""
    npc_society.ensure_society(heir)
    npc_society.ensure_society(deceased)
    if str(getattr(heir, "npc_id", "")) == str(getattr(deceased, "npc_id", "")):
        return {"estate": 0.0, "business": {"inherited": False, "reason": "same-person"}}
    deceased_finances = dict(deceased.finances or {})
    estate = round(max(0.0, npc_society._money(deceased_finances.get("wallet"))) + max(0.0, npc_society._money(deceased_finances.get("savings"))), 2)
    # idempotency marker
    marker = str((deceased_finances.get("estate_settled_day") or ""))
    if marker == str(int(day)) and estate == 0.0:
        return {"estate": 0.0, "business": {"inherited": False, "reason": "already-settled"}}
    deceased_finances["wallet"] = 0.0
    deceased_finances["savings"] = 0.0
    deceased_finances["estate_settled_day"] = int(day)
    deceased_finances["estate_heir"] = str(getattr(heir, "npc_id", ""))
    deceased.finances = deceased_finances
    if estate > 0.0:
        npc_society.earn(heir, estate, day=day, reason="inheritance")
    business = npc_society.inherit_business(heir, deceased, day=day)
    try:
        mark_relationship_status(heir, str(getattr(deceased, "npc_id", "")), status="deceased", now=float(day), note="inherited estate")
    except Exception:  # noqa: BLE001,S110
        pass
    try:
        deceased.life_status = "deceased"
    except Exception:  # noqa: BLE001,S110
        pass
    npc_goals.remember_friend_event(heir, friend_id=str(deceased.npc_id), what="Inherited from family", now=day, valence=0.4)
    npc_life.trigger_emotion(heir, "sadness", 0.2, reason="losing family", now=day)
    return {"estate": estate, "business": business}


def caregiving(state: Any, dependent_id: str, *, day: float, hours: float = 2.0) -> Dict[str, Any]:
    """Look after a child or older relative; costs energy but deepens the bond."""
    npc_society.ensure_society(state)
    hours = max(0.0, float(hours))
    npc_life.apply_activity_effects(state, "chores", hours)
    npc_life.apply_social_event(state, dependent_id, "help", now=day, note="caregiving")
    npc_life.trigger_emotion(state, "affection", 0.1 * hours, reason="caring for family", now=day)
    family = dict(state.family)
    responsibilities = dict(family.get("responsibilities") or {})
    responsibilities[dependent_id] = round(float(responsibilities.get(dependent_id, 0.0)) + hours, 2)
    family["responsibilities"] = responsibilities
    state.family = family
    return {"cared_for": dependent_id, "hours": hours, "responsibilities": responsibilities}


def intergenerational_time(state: Any, relative: Any, *, day: float) -> Dict[str, Any]:
    """Time shared between generations: stories, advice and skills."""
    npc_society.ensure_society(state)
    npc_society.ensure_society(relative)
    older = state if npc_society.age_years(state, day) >= npc_society.age_years(relative, day) else relative
    younger = relative if older is state else state
    skills = list(((older.career or {}).get("skills") or {}).keys())
    taught = None
    if skills:
        taught = npc_society.teach(older, younger, skills[0], day=day)
    npc_life.apply_social_event(younger, str(older.npc_id), "help", now=day, note="learned from family")
    npc_life.apply_social_event(older, str(younger.npc_id), "chat", now=day, note="shared family stories")
    npc_life.trigger_emotion(younger, "gratitude", 0.15, reason="family wisdom", now=day)
    npc_life.trigger_emotion(older, "affection", 0.15, reason="time with family", now=day)
    return {"older": str(older.npc_id), "younger": str(younger.npc_id), "teaching": taught}


def family_reputation(state: Any, relatives: Sequence[Any] = ()) -> Dict[str, Any]:
    """The family's shared standing, averaged from real member reputations."""
    members = list(relatives) + [state]
    scores = []
    for member in members:
        self_rep = ((getattr(member, "reputation", None) or {}).get("self") or {})
        scores.append(float(self_rep.get("standing", 0.5)))
    score = round(sum(scores) / len(scores), 4) if scores else 0.5
    family = dict(state.family or {})
    family["reputation"] = score
    state.family = family
    return {"score": score, "members": len(scores), "label": "well regarded" if score >= 0.65 else ("ordinary" if score >= 0.4 else "poorly regarded")}


def sync_family_life_stages(db: Any, state: Any, *, now: float) -> Dict[str, Any]:
    """Advance every relative's life stage from their own persisted age."""
    stages: Dict[str, Any] = {}
    for relative_id in family_members(state):
        relative = npc_life.load_or_create(db, relative_id)
        npc_society.ensure_society(relative)
        stages[relative_id] = npc_society.life_stage(relative, now)
    return stages


