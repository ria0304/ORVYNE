"""NPC 2.0 object, service and persistent world interactions.

Focused part of the physical world model; imports the world graph and the life
primitives it needs, and is imported lazily by world.py.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import life as npc_life, society as npc_society, world as npc_world

EVENT_OBJECTS: Dict[str, Dict[str, Any]] = {
    "stage": {"kind": "bench", "activity": "attend_event", "emotion": ("excitement", 0.10)},
    "food_stall": {"kind": "stall", "activity": "eat", "emotion": ("happiness", 0.08)},
    "lantern": {"kind": "fountain", "activity": "leisure", "emotion": ("curiosity", 0.08)},
    "noticeboard": {"kind": "desk", "activity": "chores", "emotion": ("curiosity", 0.05)},
}

MAX_WORLD_CHANGES = 40
def use_service(state: Any, *, provider: Any, service: str, price: float, day: float) -> Dict[str, Any]:
    """An NPC pays another NPC for a service; money moves exactly once."""
    npc_society.ensure_society(provider)
    cost = round(max(0.0, float(price)), 2)
    if cost > 0.0 and not npc_society.transfer(state, provider, cost, day=day, reason=service):
        return {"used": False, "reason": "cannot-afford"}
    if cost == 0.0:
        npc_society.ensure_society(state)
    npc_life.apply_social_event(state, str(provider.npc_id), "help", now=day, note=f"provided {service}")
    npc_life.apply_social_event(provider, str(state.npc_id), "help", now=day, note=f"received {service}")
    return {"used": True, "service": service, "price": cost}


def interact_with_event_object(state: Any, *, object_kind: str, now: float, hours: float = 0.25) -> Dict[str, Any]:
    """Use an object that only exists during an event (stage, stall, lantern...)."""
    spec = EVENT_OBJECTS.get(str(object_kind))
    if spec is None:
        return {"interacted": False, "reason": "unknown-event-object"}
    npc_life.apply_activity_effects(state, str(spec["activity"]), max(0.0, float(hours)))
    emotion, amount = spec["emotion"]
    npc_life.trigger_emotion(state, str(emotion), float(amount), reason=f"the {object_kind}", now=now)
    npc_life.remember_event(
        state, kind="event", content=f"Spent time at the {object_kind} during the event.",
        day=now, importance=0.3, valence=0.3,
    )
    return {"interacted": True, "object": object_kind, "activity": spec["activity"]}


def make_persistent_change(state: Any, *, place: str, kind: str, detail: str, now: float) -> Dict[str, Any]:
    """Only residents/business owners may change a place, and changes persist."""
    career = state.career or {}
    business = career.get("business") or {}
    authorised = (
        place == str(state.home_place)
        or place == str(career.get("workplace"))
        or place == str(business.get("kind"))
    )
    if not authorised:
        return {"changed": False, "reason": "not-authorised", "place": place}
    npc_world.ensure_movement(state)
    movement = dict(state.movement or {})
    changes = list(movement.get("changes") or [])
    entry = {"day": round(float(now), 3), "place": place, "kind": str(kind), "detail": str(detail)[:200], "by": str(state.npc_id)}
    changes.append(entry)
    movement["changes"] = changes[-MAX_WORLD_CHANGES:]
    state.movement = movement
    return {"changed": True, **entry}


