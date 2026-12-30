"""NPC 2.0 physicality, crowds, obstacles and interaction placement.

Focused part of the physical world model; imports the world graph and the life
primitives it needs, and is imported lazily by world.py.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import goals as npc_goals
from . import life as npc_life
from . import world as npc_world


def register_elevator(first: str, second: str) -> Dict[str, Any]:
    """Give an existing indoor edge elevator access instead of stairs."""
    if first not in npc_world.PLACE_GRAPH or second not in npc_world.PLACE_GRAPH:
        return {"registered": False, "reason": "unknown-place"}
    npc_world.ELEVATORS.add(frozenset({first, second}))
    return {"registered": True, "edge": sorted([first, second]), "wait_minutes": npc_world.ELEVATOR_WAIT_MINUTES}


def physical_condition(state: Any) -> Dict[str, Any]:
    """Body and energy decide how this NPC moves right now."""
    needs = state.needs or {}
    emotions = state.emotions or {}
    energy = float(needs.get("energy", 0.7))
    exhaustion = float(emotions.get("exhaustion", 0.0))
    birth_day = (state.family or {}).get("birth_day")
    age = 0.0
    if birth_day is not None:
        age = max(0.0, (float(state.simulated_until or 0.0) - float(birth_day)) / 28.0)
    age_factor = npc_life.clamp(1.0 - max(0.0, age - 60.0) / 60.0, 0.45, 1.0)
    score = npc_life.clamp(0.5 * energy + 0.3 * (1.0 - exhaustion) + 0.2 * age_factor)
    if float(emotions.get("excitement", 0.0)) > 0.5:
        style = "hurried"
    elif score < 0.3:
        style = "slow"
    elif age_factor < 0.5:
        style = "assisted"
    else:
        style = "steady"
    return {
        "score": round(score, 4), "style": style,
        "age_years": round(age, 1) if birth_day is not None else None,
    }


def personal_space(state: Any) -> float:
    """Preferred social distance in metres, from introversion and friendliness."""
    p = state.personality or {}
    return round(npc_life.clamp(
        0.8 + 1.2 * float(p.get("introversion", 0.5)) + 0.3 * (1.0 - float(p.get("friendliness", 0.5))),
        0.5, 2.2,
    ), 3)


def interaction_position(first: Any, second: Any) -> Dict[str, Any]:
    """Where two NPCs stand when they talk to each other."""
    record = (first.relationships or {}).get(str(second.npc_id)) or {}
    closeness = 0.5 * float(record.get("affection", 0.2)) + 0.5 * float(record.get("trust", 0.3))
    distance = npc_life.clamp(personal_space(first) * (1.15 - 0.5 * closeness), 0.5, 2.5)
    return {
        "distance_metres": round(distance, 3), "facing": True,
        "closeness": round(closeness, 3), "space_owner": str(first.npc_id),
    }


def _next_leg(state: Any) -> Optional[Dict[str, Any]]:
    journey = (state.movement or {}).get("journey") or {}
    elapsed = float(journey.get("elapsed", 0.0))
    covered = 0.0
    for leg in journey.get("legs") or []:
        if elapsed < covered + float(leg.get("minutes", 0.0)):
            return leg
        covered += float(leg.get("minutes", 0.0))
    return None


def avoid_collision(state: Any, other: Any, *, now: float) -> Dict[str, Any]:
    """Two NPCs about to share a node: the less assertive one yields."""
    mine = _next_leg(state)
    theirs = _next_leg(other)
    if not mine or not theirs:
        return {"avoided": False, "reason": "not-moving"}
    head_on = mine["from"] == theirs["to"] and mine["to"] == theirs["from"]
    converging = mine["to"] == theirs["to"]
    if not head_on and not converging:
        return {"avoided": False, "reason": "no-conflict"}
    assertiveness = lambda person: (  # noqa: E731
        float((person.personality or {}).get("confidence", 0.5))
        + 0.3 * float((person.personality or {}).get("aggression", 0.5))
    )
    yielder, passer = (state, other) if assertiveness(state) <= assertiveness(other) else (other, state)
    npc_world.ensure_movement(yielder)
    movement = dict(yielder.movement)
    journey = dict(movement.get("journey") or {})
    journey["yield_until"] = round(float(now) + 2.0 / (24.0 * 60.0), 6)
    movement["journey"] = journey
    yielder.movement = movement
    return {
        "avoided": True, "conflict": "head_on" if head_on else "converging",
        "yielder": str(yielder.npc_id), "passer": str(passer.npc_id),
    }


def avoid_obstacle(state: Any, *, place: str, now: float, db: Any = None) -> Dict[str, Any]:
    """Dynamically route around a newly blocked place."""
    npc_world.block_journey(state, place)
    return npc_world.recover_navigation(state, now=now, db=db)


def crowd_navigation(state: Any, others: Sequence[Any], *, destination: str, now: float, mode: str = "walk", db: Any = None) -> Dict[str, Any]:
    """Pick the route that balances travel time against how crowded it is."""
    start = str(state.current_place or "home")
    primary = npc_world.plan_route(start, destination, mode=mode, db=db)
    if not primary.get("reachable"):
        return {"routed": False, "reason": primary.get("reason")}
    counts: Dict[str, int] = {}
    for other in others:
        place = str(getattr(other, "current_place", "") or "")
        if place:
            counts[place] = counts.get(place, 0) + 1
    candidates = [primary] + npc_world.route_alternatives(start, destination, mode=mode, db=db)
    scored = [
        {
            "route": route["route"], "minutes": route["minutes"],
            "crowd": sum(counts.get(place, 0) for place in route["route"]),
            "cost": round(float(route["minutes"]) + 1.5 * sum(counts.get(place, 0) for place in route["route"]), 3),
        }
        for route in candidates
    ]
    best = min(scored, key=lambda entry: (entry["cost"], entry["minutes"], entry["route"]))
    return {
        "routed": True, "route": best["route"], "minutes": best["minutes"],
        "crowd_along_route": best["crowd"], "density_here": counts.get(start, 0),
    }


def prioritise_destination(state: Any, candidates: Sequence[Dict[str, Any]], *, db: Any = None) -> List[Dict[str, Any]]:
    """Rank destinations by urgency, needs, goals and distance."""
    here = str(state.current_place or "home")
    needs = state.needs or {}
    objectives = npc_goals.active_objectives(state)
    ranked: List[Dict[str, Any]] = []
    for candidate in candidates:
        place = str(candidate.get("place") or "plaza")
        urgency = float(candidate.get("urgency", 0.5))
        kind = str(candidate.get("kind") or "")
        need_bonus = {
            "eat": 1.0 - float(needs.get("hunger", 1.0)),
            "rest": 1.0 - float(needs.get("energy", 1.0)),
            "social": 1.0 - float(needs.get("social", 1.0)),
            "shop": 1.0 - float(needs.get("fun", 1.0)),
        }.get(kind, 0.0)
        goal_bonus = 0.0
        for objective in objectives:
            if place in str(objective.get("title", "")) or place == str(objective.get("target", "")):
                goal_bonus = max(goal_bonus, 0.3 * float(objective.get("priority", 0.5)))
        route = npc_world.plan_route(here, place, db=db)
        distance_cost = float(route["minutes"]) / 60.0 if route.get("reachable") else 2.0
        score = urgency + 0.6 * need_bonus + goal_bonus - 0.5 * distance_cost
        ranked.append({
            "place": place, "kind": kind, "score": round(score, 4),
            "reachable": bool(route.get("reachable")),
            "minutes": route.get("minutes"),
        })
    ranked.sort(key=lambda entry: (-entry["score"], entry["place"]))
    return ranked


def idle_animation(state: Any, *, place: Optional[str] = None, hour: Optional[float] = None) -> Dict[str, Any]:
    """A contextual idle animation instead of one generic loop."""
    location = place or str(state.current_place or "home")
    moment = hour if hour is not None else npc_life.hour_of(float(state.simulated_until or 0.0))
    activity = str(state.current_activity or "idle")
    if activity in ("sleep",) or moment < 6.0 or moment >= 22.0:
        clip, duration = "yawn_stretch", 3.5
    elif location in ("cafe", "market", "plaza"):
        clip, duration = "people_watch", 4.0
    elif location == "studio":
        clip, duration = "inspect_work", 5.0
    elif location == "park":
        clip, duration = "look_around", 3.0
    elif location in ("home",):
        clip, duration = "tidy_small", 2.5
    else:
        clip, duration = "shift_weight", 2.0
    return {"clip": clip, "loop": True, "duration_seconds": duration, "place": location, "hour": round(float(moment), 2)}


ANIMATION_TRANSITIONS: Dict[Tuple[str, str], Dict[str, Any]] = {
    ("idle", "walk"): {"blend_seconds": 0.25, "easing": "ease-in"},
    ("walk", "run"): {"blend_seconds": 0.15, "easing": "ease-in-out"},
    ("walk", "talk"): {"blend_seconds": 0.3, "easing": "ease-out"},
    ("talk", "idle"): {"blend_seconds": 0.35, "easing": "ease-out"},
    ("sit", "stand"): {"blend_seconds": 0.4, "easing": "ease-in-out"},
}


def animation_transition(from_clip: str, to_clip: str) -> Dict[str, Any]:
    """Blend parameters between two animation clips."""
    spec = ANIMATION_TRANSITIONS.get((from_clip, to_clip))
    if spec is None:
        spec = {"blend_seconds": 0.2, "easing": "linear"}
    return {"from": from_clip, "to": to_clip, **spec}


def interrupt_movement(state: Any, *, now: float, reason: str = "") -> Dict[str, Any]:
    """Stop a journey but remember the destination as an intention."""
    npc_world.ensure_movement(state)
    movement = dict(state.movement)
    journey = dict(movement.get("journey") or {})
    if not journey:
        return {"interrupted": False, "reason": "no-journey"}
    intention = npc_goals.remember_intention(
        state, activity="wander", place=str(journey.get("destination")),
        reason=reason or "journey interrupted", now=now,
    )
    movement["journey"] = None
    state.movement = movement
    return {"interrupted": True, "destination": journey.get("destination"), "intention": intention}


def can_occupy(state: Any, place: str, *, others: Sequence[Any] = ()) -> Dict[str, Any]:
    """Never walk through walls, furniture or other characters."""
    if place not in npc_world.PLACE_GRAPH:
        return {"allowed": False, "reason": "unknown-place"}
    here = str(state.current_place or "home")
    if place != here and place not in npc_world._node(here).get("neighbours", []):
        return {"allowed": False, "reason": "no-direct-path"}
    occupants = [
        str(getattr(other, "npc_id", ""))
        for other in others
        if other is not state and str(getattr(other, "current_place", "")) == place
    ]
    capacity = 3 if npc_world._indoor(place) else 6
    if len(occupants) >= capacity:
        return {"allowed": False, "reason": "crowded", "occupants": occupants, "capacity": capacity}
    return {"allowed": True, "occupants": occupants, "capacity": capacity}


