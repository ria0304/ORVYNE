"""NPC 2.0 housing and domestic life.

Focused part of the society record; depends on the core society
primitives and is imported lazily by society.py where needed.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import economy as npc_economy, life as npc_life, society as npc_society


# ── Housing ────────────────────────────────────────────────────────────

def move_home(state: Any, place: str, *, day: float, owned: bool = False, rent_per_day: Optional[float] = None) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    housing = dict(state.housing)
    old_place = str(housing.get("place"))
    old_roommates = list(housing.get("roommates") or [])
    rent = 0.0 if owned else npc_society._money(rent_per_day if rent_per_day is not None else housing.get("rent_per_day", 20.0))
    history = list(housing.get("history") or [])
    history.append({"day": round(float(day), 3), "from": old_place, "to": place, "owned": owned})
    housing.update({
        "place": place, "type": "owned" if owned else "rented",
        "rent_per_day": rent, "moved_in_day": int(day),
        "roommates": [], "household_size": 1, "history": history[-20:],
    })
    state.housing = housing
    state.home_place = place
    finances = dict(state.finances)
    finances["rent_per_day"] = rent
    state.finances = finances
    npc_life.remember_event(
        state, kind="location", content=f"Moved to a new home at {place}.", day=day,
        importance=0.7, valence=0.4,
    )
    npc_society._record(state, {"day": round(float(day), 3), "kind": "moved_home", "from": old_place, "to": place})
    return {"moved": True, "from": old_place, "to": place, "former_roommates": old_roommates}


def add_roommate(state: Any, other_id: str, *, day: float) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    housing = dict(state.housing)
    roommates = list(housing.get("roommates") or [])
    if other_id not in roommates:
        roommates.append(other_id)
    housing["roommates"] = roommates
    housing["household_size"] = len(roommates) + 1
    state.housing = housing
    npc_life.apply_social_event(state, other_id, "chat", now=day, note="became roommates", entity_type="npc")
    npc_society._record(state, {"day": round(float(day), 3), "kind": "roommate_added", "npc_id": other_id})
    return {"roommates": roommates, "household_size": housing["household_size"]}


def remove_roommate(state: Any, other_id: str, *, day: float) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    housing = dict(state.housing)
    roommates = [person for person in (housing.get("roommates") or []) if person != other_id]
    housing["roommates"] = roommates
    housing["household_size"] = len(roommates) + 1
    state.housing = housing
    npc_society._record(state, {"day": round(float(day), 3), "kind": "roommate_removed", "npc_id": other_id})
    return {"roommates": roommates, "household_size": housing["household_size"]}


def maintain_home(state: Any, days: float = 1.0) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    housing = dict(state.housing)
    occupants = 1 + len(housing.get("roommates") or [])
    condition = npc_life.clamp(float(housing.get("condition", 0.8)) - 0.01 * max(0.0, days) * (1.0 + 0.2 * occupants))
    repaired = False
    if condition < 0.35 and npc_society.spend(state, 20.0, day=float(state.simulated_until or 0.0), reason="home repair"):
        condition = 0.8
        repaired = True
    housing["condition"] = round(condition, 4)
    state.housing = housing
    return {"condition": housing["condition"], "repaired": repaired}


# ── Housing and domestic life ──────────────────────────────────────────

def household_members(state: Any) -> List[str]:
    """Everyone who lives in this NPC's home, with stable identities."""
    npc_society.ensure_society(state)
    members: List[str] = []
    for person in (state.housing or {}).get("roommates") or []:
        members.append(str(person))
    family = state.family or {}
    if family.get("partner"):
        members.append(str(family["partner"]))
    for child in family.get("children") or []:
        members.append(str(child))
    return list(dict.fromkeys(members))


def domestic_schedule(state: Any, now: float) -> Dict[str, Any]:
    """What domestic life looks like at this moment."""
    npc_society.ensure_society(state)
    routine = npc_life.routine_at(state, now)
    housing = state.housing or {}
    tasks: List[str] = []
    if routine["place"] == housing.get("place", "home"):
        if npc_life.hour_of(now) < 8:
            tasks.append("breakfast")
        elif npc_life.hour_of(now) >= 18:
            tasks.append("dinner")
        if float(housing.get("condition", 0.8)) < 0.6:
            tasks.append("tidying")
    return {"routine": routine, "home_tasks": tasks, "household": household_members(state)}


def cook(state: Any, *, day: float, servings: int = 1) -> Dict[str, Any]:
    """Cook at home from the household inventory; shopping replaces missing food."""
    npc_society.ensure_society(state)
    housing = dict(state.housing)
    inventory = list(housing.get("inventory") or [])
    ingredients = [item for item in inventory if item in ("bread", "vegetables", "rice", "tea", "flour")]
    bought = 0.0
    if len(ingredients) < servings:
        price = round(4.0 * servings, 2)
        if not npc_society.spend(state, price, day=day, reason="groceries"):
            return {"cooked": False, "reason": "cannot-afford-groceries"}
        bought = price
        ingredients = ingredients + ["vegetables"] * servings
    used = ingredients[:servings]
    for item in used:
        inventory.remove(item)
    housing["inventory"] = inventory
    state.housing = housing
    npc_society.learn_skill(state, "cooking", 0.01 * servings)
    npc_life.apply_activity_effects(state, "eat", 0.5)
    npc_life.trigger_emotion(state, "happiness", 0.05, reason="a home-cooked meal", now=day)
    return {"cooked": True, "servings": servings, "used": used, "spent": bought}


def home_decor_preferences(state: Any) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    housing = state.housing or {}
    personality = state.personality or {}
    identity = state.identity or {}
    return {
        "style": (housing.get("decor") or {}).get("style", "warm"),
        "colour": (housing.get("decor") or {}).get("colour", "cream"),
        "likes_plants": float(personality.get("curiosity", 0.5)) > 0.5,
        "likes_books": "reading" in (identity.get("interests") or []),
        "clutter_tolerance": round(float(personality.get("adaptability", 0.5)), 3),
    }


def buy_furniture(state: Any, item: str, *, price: float, day: float) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    if not npc_society.spend(state, price, day=day, reason=f"bought {item}"):
        return {"bought": False, "reason": "cannot-afford"}
    housing = dict(state.housing)
    furniture = list(housing.get("furniture") or [])
    if item not in furniture:
        furniture.append(item)
    housing["furniture"] = furniture
    housing["condition"] = round(npc_life.clamp(float(housing.get("condition", 0.8)) + 0.02), 4)
    state.housing = housing
    npc_life.trigger_emotion(state, "happiness", 0.08, reason=f"new {item}", now=day)
    return {"bought": True, "item": item, "furniture": furniture}


def household_inventory(state: Any) -> List[str]:
    npc_society.ensure_society(state)
    return list((state.housing or {}).get("inventory") or [])


def household_dispute(state: Any, other_id: str, *, day: float, issue: str = "") -> Dict[str, Any]:
    """Tension at home escalates when compatibility is low and the house is worn."""
    npc_society.ensure_society(state)
    housing = state.housing or {}
    record = (state.relationships or {}).get(other_id) or {}
    compatibility = float(record.get("compatibility", 0.0)) if isinstance(record, dict) else 0.0
    crowding = npc_life.clamp(len(household_members(state)) / 4.0)
    strain = npc_life.clamp(
        0.4 * crowding + 0.4 * (1.0 - float(housing.get("condition", 0.8)))
        + 0.2 * float((state.emotions or {}).get("frustration", 0.0))
    )
    serious = strain > 0.55 or compatibility < -0.2
    event = "conflict" if serious else "chat"
    npc_life.apply_social_event(state, other_id, event, now=day, note=issue or "household tension")
    npc_life.trigger_emotion(state, "frustration" if serious else "affection", 0.2, reason="life at home", now=day)
    updated = dict(state.housing)
    disputes = list(updated.get("disputes") or [])
    disputes.append({"day": round(float(day), 3), "with": other_id, "serious": serious, "issue": str(issue)[:160]})
    updated["disputes"] = disputes[-20:]
    state.housing = updated
    return {"serious": serious, "strain": round(strain, 4), "compatibility": compatibility, "event": event}


def allow_entry(state: Any, visitor_id: str, *, hour: float = 18.0) -> bool:
    """Home privacy: trusted people are let in, especially outside quiet hours."""
    npc_society.ensure_society(state)
    trust = float(((state.relationships or {}).get(visitor_id) or {}).get("trust", 0.2))
    privacy = float((state.housing or {}).get("privacy", 0.5))
    quiet = 1.0 if (hour < 8 or hour >= 22) else 0.0
    return trust >= privacy * 0.8 + quiet * 0.3


def receive_visitor(state: Any, visitor_id: str, *, day: float, hour: float = 18.0) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    if not allow_entry(state, visitor_id, hour=hour):
        npc_life.apply_social_event(state, visitor_id, "ignore", now=day, note="turned away at the door")
        return {"admitted": False, "reason": "privacy"}
    housing = dict(state.housing)
    visitors = list(housing.get("visitors") or [])
    visitors.append({"day": round(float(day), 3), "npc_id": visitor_id})
    housing["visitors"] = visitors[-20:]
    state.housing = housing
    npc_life.apply_social_event(state, visitor_id, "chat", now=day, note="visited my home")
    npc_life.trigger_emotion(state, "affection", 0.08, reason="a visitor", now=day)
    return {"admitted": True, "visitor": visitor_id}


def neighbourhood_attachment(state: Any) -> Dict[str, Any]:
    """How rooted the NPC is where they live, from time, ties and memories."""
    npc_society.ensure_society(state)
    housing = state.housing or {}
    place = str(housing.get("place", "plaza"))
    days = max(0.0, float(state.simulated_until or 0.0) - float(housing.get("moved_in_day", 0)))
    ties = sum(
        1 for record in (state.relationships or {}).values()
        if isinstance(record, dict) and float(record.get("trust", 0.0)) > 0.4
    )
    place_memories = sum(
        1 for memory in (state.memories or [])
        if isinstance(memory, dict) and memory.get("kind") == "location" and memory.get("subject") == place
    )
    score = npc_life.clamp(0.3 * npc_life.clamp(days / 28.0) + 0.4 * npc_life.clamp(ties / 5.0) + 0.3 * npc_life.clamp(place_memories / 10.0))
    return {"place": place, "score": round(score, 4), "days": round(days, 2), "ties": ties}


def consider_moving(state: Any, *, day: float) -> Dict[str, Any]:
    """Stay or move, weighing attachment against money, space and condition."""
    attachment = neighbourhood_attachment(state)
    stability = npc_economy.financial_stability(state)
    housing = state.housing or {}
    space = npc_life.clamp(len(household_members(state)) / 4.0)
    reasons: List[str] = []
    pull = 0.6 * float(attachment["score"]) + 0.2 * (1.0 - space)
    if float(stability["score"]) < 0.4:
        pull -= 0.2
        reasons.append("money is tight")
    if float(housing.get("condition", 0.8)) < 0.4:
        pull -= 0.2
        reasons.append("the home is worn out")
    if space > 0.6:
        pull -= 0.1
        reasons.append("it is crowded")
    move = pull < 0.35
    return {"move": move, "pull": round(pull, 4), "attachment": attachment, "reasons": reasons}


