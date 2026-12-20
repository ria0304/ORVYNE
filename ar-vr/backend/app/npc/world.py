"""NPC physical world: navigation, perception, objects, vehicles, emergencies.

The backend keeps the authoritative, testable model of where an NPC is and
what it can know or do there. Rendering walks the figures; this module decides
the route, what is visible or audible, which objects may be used, which
vehicle is taken and what an NPC does when something goes wrong.

  - place graph with doors, streets, crosswalks, stairs and bus routes [12, 21]
  - walking / driving / transit routing, alternatives and recovery [12, 21]
  - bounded perception: line of sight, hearing, attention, uncertainty [13]
  - object interaction that respects ownership and job roles [20]
  - vehicle ownership, occupancy, maintenance and breakdown recovery [21]
  - emergency awareness, evacuation, helping and panic spread [22]

Routes and journeys are deterministic; movement state persists on the NPC row.
"""
from __future__ import annotations

import heapq
import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..npc import life as npc_life, society as npc_society

WALK_METRES_PER_MINUTE = 72.0
DRIVE_METRES_PER_MINUTE = 600.0
PARKING_MINUTES = 1.5
BUS_WAIT_MINUTES = 5.0

PLACE_GRAPH: Dict[str, Dict[str, Any]] = {
    "home": {"pos": (-4.6, 0.0), "indoor": True, "neighbours": ["lane", "hill_home"]},
    "lane": {"pos": (-4.6, -6.0), "indoor": False, "neighbours": ["home", "plaza", "studio", "cafe", "boutique", "market"]},
    "plaza": {"pos": (0.0, -6.0), "indoor": False, "neighbours": ["lane", "park", "cafe", "market", "workplace", "garden"]},
    "cafe": {"pos": (6.9, -12.0), "indoor": True, "neighbours": ["lane", "plaza"]},
    "studio": {"pos": (1.9, -24.0), "indoor": True, "neighbours": ["lane", "school"]},
    "boutique": {"pos": (-9.8, -1.4), "indoor": True, "neighbours": ["lane"]},
    "market": {"pos": (-6.8, -19.8), "indoor": False, "neighbours": ["lane", "plaza", "outer_market"]},
    "park": {"pos": (-12.0, -10.0), "indoor": False, "neighbours": ["plaza", "riverside"]},
    "garden": {"pos": (10.0, 2.0), "indoor": False, "neighbours": ["plaza"]},
    "workplace": {"pos": (4.6, -6.0), "indoor": True, "neighbours": ["plaza"]},
    "school": {"pos": (8.0, -20.0), "indoor": True, "neighbours": ["studio"]},
    "outer_market": {"pos": (70.0, -50.0), "indoor": False, "neighbours": ["market"]},
    "hill_home": {"pos": (-90.0, 40.0), "indoor": False, "neighbours": ["home"]},
    "riverside": {"pos": (40.0, 60.0), "indoor": False, "neighbours": ["park"]},
}

TRANSIT_ROUTES: Dict[frozenset, float] = {
    frozenset({"home", "hill_home"}): 10.0,
    frozenset({"market", "outer_market"}): 12.0,
    frozenset({"park", "riverside"}): 15.0,
    frozenset({"home", "plaza"}): 8.0,
}

SAFE_PLACES: Tuple[str, ...] = ("plaza", "park", "home", "cafe")

HAZARDS: Dict[str, Dict[str, Any]] = {
    "fire": {"danger": 0.9, "safe": ["plaza", "park"]},
    "storm": {"danger": 0.5, "safe": ["home", "cafe", "studio"]},
    "crowd_crush": {"danger": 0.8, "safe": ["park", "garden"]},
    "medical": {"danger": 0.6, "safe": ["cafe", "home"]},
}

PLACE_OBJECTS: Dict[str, Dict[str, Dict[str, Any]]] = {
    "home": {
        "bed": {"kind": "bed", "private": True},
        "stove": {"kind": "stove", "private": True},
        "computer": {"kind": "computer", "private": True},
    },
    "cafe": {
        "table": {"kind": "bench", "private": False},
        "coffee_machine": {"kind": "coffee_machine", "private": False},
        "counter": {"kind": "counter", "job": "barista", "private": False},
    },
    "boutique": {
        "counter": {"kind": "counter", "job": "shopkeeper", "private": False},
        "mirror": {"kind": "mirror", "private": False},
    },
    "studio": {
        "easel": {"kind": "easel", "private": False},
        "computer": {"kind": "computer", "private": False},
    },
    "market": {"stall": {"kind": "stall", "private": False}},
    "plaza": {"fountain": {"kind": "fountain", "private": False}, "bench": {"kind": "bench", "private": False}},
    "park": {"bench": {"kind": "bench", "private": False}},
    "workplace": {"desk": {"kind": "desk", "private": False}, "computer": {"kind": "computer", "private": False}},
    "garden": {"bench": {"kind": "bench", "private": False}},
}

OBJECT_EFFECTS: Dict[str, Dict[str, Any]] = {
    "bed": {"activity": "sleep", "emotion": ("happiness", 0.05)},
    "computer": {"activity": "work", "emotion": ("frustration", 0.02)},
    "stove": {"activity": "eat", "emotion": ("happiness", 0.08)},
    "counter": {"activity": "work", "emotion": ("confidence", 0.05)},
    "bench": {"activity": "leisure", "emotion": ("happiness", 0.05)},
    "easel": {"activity": "hobby", "emotion": ("curiosity", 0.10)},
    "mirror": {"activity": "chores", "emotion": ("confidence", 0.08)},
    "fountain": {"activity": "leisure", "emotion": ("happiness", 0.10)},
    "stall": {"activity": "shop", "emotion": ("excitement", 0.05)},
    "desk": {"activity": "work", "emotion": ("confidence", 0.05)},
    "coffee_machine": {"activity": "eat", "emotion": ("happiness", 0.10)},
}

MAX_ARRIVAL_MEMORIES = 40


# ── Graph helpers ───────────────────────────────────────────────────────

def _node(place: str) -> Dict[str, Any]:
    return PLACE_GRAPH.get(place, {"pos": (0.0, 0.0), "indoor": False, "neighbours": []})


def _indoor(place: str) -> bool:
    return bool(_node(place).get("indoor"))


def _distance(a: str, b: str) -> float:
    ax, ay = _node(a)["pos"]
    bx, by = _node(b)["pos"]
    return round(math.hypot(float(ax) - float(bx), float(ay) - float(by)), 3)


def edge_feature(a: str, b: str) -> str:
    if frozenset({a, b}) in TRANSIT_ROUTES:
        return "bus"
    if frozenset({a, b}) in ELEVATORS:
        return "elevator"
    if _indoor(a) != _indoor(b):
        return "door"
    if not _indoor(a) and not _indoor(b):
        return "crosswalk" if _distance(a, b) >= 10.0 else "street"
    return "stairs"


def _edge(a: str, b: str) -> Dict[str, Any]:
    return {"from": a, "to": b, "feature": edge_feature(a, b), "distance": _distance(a, b)}


def _neighbours(place: str) -> List[Tuple[str, Dict[str, Any]]]:
    return [(other, _edge(place, other)) for other in _node(place).get("neighbours", [])]


def _edge_minutes(edge: Dict[str, Any], mode: str) -> Optional[float]:
    feature = str(edge["feature"])
    distance = float(edge["distance"])
    if feature == "elevator":
        return distance / WALK_METRES_PER_MINUTE + ELEVATOR_WAIT_MINUTES
    if mode == "drive":
        if feature in ("street", "crosswalk"):
            return distance / DRIVE_METRES_PER_MINUTE
        if feature == "door":
            return 0.5
        return None
    if mode == "transit":
        if feature == "bus":
            return float(TRANSIT_ROUTES[frozenset({edge["from"], edge["to"]})]) + BUS_WAIT_MINUTES
        return distance / WALK_METRES_PER_MINUTE + (0.3 if feature in ("door", "crosswalk") else 0.0)
    return distance / WALK_METRES_PER_MINUTE + (0.3 if feature in ("door", "crosswalk") else 0.0)


# ── Routing ────────────────────────────────────────────────────────────

def _shortest_path(
    start: str,
    destination: str,
    *,
    mode: str,
    blocked_places: Iterable[str] = (),
    blocked_edges: Iterable[frozenset] = (),
) -> Optional[Dict[str, Any]]:
    if start not in PLACE_GRAPH or destination not in PLACE_GRAPH:
        return None
    blocked = set(blocked_places)
    edges_blocked = set(blocked_edges)
    heap: List[Tuple[float, Tuple[str, ...], str]] = [(0.0, (start,), start)]
    best: Dict[str, float] = {start: 0.0}
    while heap:
        cost, path, node = heapq.heappop(heap)
        if node == destination:
            return {"path": list(path), "minutes": round(cost, 4)}
        if cost > best.get(node, math.inf):
            continue
        for neighbour, edge in _neighbours(node):
            if neighbour in blocked and neighbour != destination:
                continue
            if frozenset({node, neighbour}) in edges_blocked:
                continue
            step = _edge_minutes(edge, mode)
            if step is None:
                continue
            total = cost + step
            if total < best.get(neighbour, math.inf):
                best[neighbour] = total
                heapq.heappush(heap, (total, path + (neighbour,), neighbour))
    return None


def plan_route(
    start: str,
    destination: str,
    *,
    mode: str = "walk",
    avoid: Iterable[str] = (),
    blocked_edges: Iterable[frozenset] = (),
) -> Dict[str, Any]:
    """Shortest feasible route with explicit legs (doors, crossings, buses)."""
    blocked = set(avoid)
    if destination in blocked:
        return {"reachable": False, "reason": "destination-avoided", "route": [], "legs": [], "minutes": None}
    found = _shortest_path(start, destination, mode=mode, blocked_places=blocked, blocked_edges=blocked_edges)
    if found is None:
        return {"reachable": False, "reason": "no-route", "route": [], "legs": [], "minutes": None}
    legs = []
    for a, b in zip(found["path"], found["path"][1:]):
        edge = _edge(a, b)
        legs.append({
            "from": a, "to": b, "feature": edge["feature"], "distance": edge["distance"],
            "minutes": round(float(_edge_minutes(edge, mode) or 0.0), 4),
            "indoor_start": _indoor(a), "indoor_end": _indoor(b),
        })
    return {
        "reachable": True, "mode": mode, "route": found["path"],
        "legs": legs, "minutes": found["minutes"],
    }


def route_alternatives(
    start: str,
    destination: str,
    *,
    mode: str = "walk",
    avoid: Iterable[str] = (),
    limit: int = 2,
) -> List[Dict[str, Any]]:
    """Distinct alternative routes, found by banning one leg of the best route."""
    primary = plan_route(start, destination, mode=mode, avoid=avoid)
    if not primary.get("reachable"):
        return []
    alternatives: Dict[Tuple[str, ...], Dict[str, Any]] = {}
    for leg in primary["legs"]:
        banned = frozenset({leg["from"], leg["to"]})
        candidate = plan_route(start, destination, mode=mode, avoid=avoid, blocked_edges=[banned])
        if candidate.get("reachable") and tuple(candidate["route"]) != tuple(primary["route"]):
            alternatives[tuple(candidate["route"])] = candidate
    ordered = sorted(alternatives.values(), key=lambda route: (route["minutes"], route["route"]))
    return ordered[: max(0, int(limit))]


def nearest_reachable(start: str, destination: str, *, blocked: Iterable[str] = ()) -> Optional[str]:
    """Closest place to the destination that can still be reached (recovery)."""
    blocked_set = set(blocked)
    frontier = [start]
    visited = {start}
    best: Optional[Tuple[float, str]] = None
    while frontier:
        node = frontier.pop(0)
        if node != start:
            distance = _distance(node, destination)
            if best is None or distance < best[0]:
                best = (distance, node)
        for neighbour, _edge_value in _neighbours(node):
            if neighbour in visited or neighbour in blocked_set:
                continue
            visited.add(neighbour)
            frontier.append(neighbour)
    return best[1] if best else None


# ── Movement / journeys ────────────────────────────────────────────────

def ensure_movement(state: Any) -> None:
    if not state.movement:
        state.movement = {"journey": None, "arrivals": []}


def choose_transport_mode(state: Any, destination: str, *, weather: str = "clear") -> str:
    walk = plan_route(str(state.current_place or "home"), destination, mode="walk")
    walk_minutes = float(walk["minutes"]) if walk.get("reachable") else 0.0
    vehicle = best_vehicle(state)
    if walk_minutes <= 12.0:
        return "walk"
    if vehicle is not None and walk_minutes > 12.0:
        return "drive"
    transit = plan_route(str(state.current_place or "home"), destination, mode="transit")
    if transit.get("reachable") and weather in ("rain", "storm"):
        return "transit"
    if float((state.personality or {}).get("risk_tolerance", 0.5)) > 0.7 and walk_minutes < 20.0 and vehicle:
        return "drive"
    return "walk"


def begin_journey(
    state: Any,
    destination: str,
    *,
    now: float,
    mode: Optional[str] = None,
    weather: str = "clear",
    avoid: Iterable[str] = (),
) -> Dict[str, Any]:
    ensure_movement(state)
    start = str(state.current_place or state.home_place or "home")
    chosen = mode or choose_transport_mode(state, destination, weather=weather)
    route = plan_route(start, destination, mode=chosen, avoid=avoid)
    if not route.get("reachable"):
        return {"started": False, "reason": route.get("reason"), "mode": chosen}
    movement = dict(state.movement)
    vehicle = best_vehicle(state) if chosen == "drive" else None
    movement["journey"] = {
        "destination": destination,
        "origin": start,
        "mode": chosen,
        "path": route["route"],
        "legs": route["legs"],
        "minutes": route["minutes"],
        "elapsed": 0.0,
        "started_at": round(float(now), 4),
        "vehicle_id": vehicle["id"] if vehicle else None,
        "blocked": [],
        "transport": transport_cost(mode=chosen, minutes=float(route["minutes"])),
        "driver": driver_behaviour(state) if chosen == "drive" else None,
    }
    state.movement = movement
    if vehicle is not None:
        board_vehicle(state, str(vehicle["id"]), str(state.npc_id))
    return {"started": True, **movement["journey"]}


def movement_speed(state: Any) -> float:
    """Emotional walking speed: excited hurries, exhaustion drags."""
    emotions = state.emotions or {}
    personality = state.personality or {}
    factor = (
        1.0
        + 0.10 * (float(personality.get("discipline", 0.5)) - 0.5)
        - 0.05 * float(personality.get("introversion", 0.5))
        + 0.20 * float(emotions.get("excitement", 0.0))
        + 0.15 * float(emotions.get("anxiety", 0.0))
        - 0.20 * float(emotions.get("exhaustion", 0.0))
        - 0.10 * float(emotions.get("sadness", 0.0))
    )
    condition = physical_condition(state)
    factor *= 0.7 + 0.5 * float(condition["score"])
    return round(npc_life.clamp(factor, 0.6, 1.4), 4)


def _place_along(journey: Dict[str, Any], elapsed: float) -> str:
    covered = 0.0
    place = str((journey.get("path") or ["home"])[0])
    for leg in journey.get("legs") or []:
        if elapsed < covered + float(leg.get("minutes", 0.0)):
            return str(leg["from"])
        covered += float(leg.get("minutes", 0.0))
        place = str(leg["to"])
    return place


def advance_movement(state: Any, *, hours: float, now: float = 0.0) -> Dict[str, Any]:
    """Progress the current journey; recovers when the route becomes blocked."""
    ensure_movement(state)
    movement = dict(state.movement)
    journey = dict(movement.get("journey") or {})
    if not journey:
        return {"moved": False, "reason": "no-journey"}
    blocked = set(journey.get("blocked") or [])
    if blocked & set((journey.get("path") or [])[1:]):
        recovery = recover_navigation(state, now=now)
        movement = dict(state.movement)
        journey = dict(movement.get("journey") or {})
        if not recovery.get("rerouted"):
            return {"moved": False, "stranded": True, "nearest": recovery.get("nearest")}
    if float(journey.get("yield_until", 0.0)) > float(now):
        return {"moved": False, "waiting": True, "until": journey["yield_until"]}
    journey.pop("yield_until", None)
    elapsed = float(journey.get("elapsed", 0.0)) + max(0.0, float(hours)) * 60.0 * movement_speed(state)
    minutes = float(journey.get("minutes", 0.0))
    if elapsed >= minutes:
        destination = str(journey.get("destination"))
        state.current_place = destination
        if journey.get("vehicle_id"):
            exit_vehicle(state, str(journey["vehicle_id"]), str(state.npc_id))
            park_vehicle(state, str(journey["vehicle_id"]), place=destination)
        arrivals = list(movement.get("arrivals") or [])
        arrivals.append({"day": round(float(now), 3), "place": destination, "mode": journey.get("mode")})
        movement["arrivals"] = arrivals[-MAX_ARRIVAL_MEMORIES:]
        movement["journey"] = None
        state.movement = movement
        npc_life.remember_event(
            state, kind="location", content=f"Arrived at {destination}.", day=now, importance=0.3,
        )
        return {"moved": True, "arrived": True, "place": destination}
    journey["elapsed"] = round(elapsed, 4)
    place = _place_along(journey, elapsed)
    state.current_place = place
    movement["journey"] = journey
    state.movement = movement
    return {"moved": True, "arrived": False, "place": place, "remaining": round(minutes - elapsed, 3)}


def block_journey(state: Any, place: str) -> None:
    ensure_movement(state)
    movement = dict(state.movement)
    journey = dict(movement.get("journey") or {})
    blocked = list(journey.get("blocked") or [])
    if place not in blocked:
        blocked.append(place)
    journey["blocked"] = blocked
    movement["journey"] = journey
    state.movement = movement


def recover_navigation(state: Any, *, now: float) -> Dict[str, Any]:
    """Replan around blocked places; if impossible, strand safely and remember it."""
    ensure_movement(state)
    movement = dict(state.movement)
    journey = dict(movement.get("journey") or {})
    if not journey:
        return {"rerouted": False, "reason": "no-journey"}
    destination = str(journey.get("destination"))
    blocked = list(journey.get("blocked") or [])
    start = str(state.current_place or journey.get("origin") or "home")
    route = plan_route(start, destination, mode=str(journey.get("mode", "walk")), avoid=blocked)
    if route.get("reachable"):
        journey.update({
            "path": route["route"], "legs": route["legs"], "minutes": route["minutes"],
            "origin": start, "elapsed": 0.0, "blocked": blocked,
        })
        movement["journey"] = journey
        state.movement = movement
        npc_life.remember_event(
            state, kind="episodic", content=f"Had to find another way to {destination}.", day=now, importance=0.4,
        )
        return {"rerouted": True, "route": route["route"]}
    nearest = nearest_reachable(start, destination, blocked=blocked)
    movement["journey"] = None
    state.movement = movement
    npc_life.trigger_emotion(state, "frustration", 0.25, reason="getting lost", now=now)
    npc_life.remember_event(
        state, kind="episodic", content=f"Could not reach {destination}; ended up near {nearest}.",
        day=now, importance=0.5,
    )
    return {"rerouted": False, "nearest": nearest}


# ── Perception ────────────────────────────────────────────────────────

def visibility(observer_place: str, target_place: str) -> float:
    """Certainty of seeing a target place from the observer's place."""
    if observer_place == target_place:
        return 1.0
    adjacent = target_place in _node(observer_place).get("neighbours", [])
    if adjacent:
        feature = edge_feature(observer_place, target_place)
        if feature == "door":
            return 0.5
        if not _indoor(observer_place) and not _indoor(target_place):
            return 0.9
        return 0.6
    if not _indoor(observer_place) and not _indoor(target_place) and _distance(observer_place, target_place) <= 15.0:
        return 0.6
    return 0.0


def _attention_score(entry: Dict[str, Any], state: Any, danger: bool) -> float:
    score = 0.2
    if danger:
        score += 1.0
    if entry.get("certainty", 0.0) >= 0.9:
        score += 0.4
    record = (state.relationships or {}).get(entry["npc_id"]) or {}
    if record:
        score += 0.3 + 0.3 * float(record.get("affection", 0.0))
        if record.get("kind") in ("enemy", "rival"):
            score += 0.4
    return round(score, 4)


def perceive(
    state: Any,
    others: Sequence[Dict[str, Any]],
    *,
    now: float,
    danger: bool = False,
) -> Dict[str, Any]:
    """What this NPC can see or hear right now, with uncertainty.

    ``others`` are lightweight dicts with ``npc_id`` and ``place`` (plus an
    optional ``loudness``). Walls, doors and distance decide what is possible:
    an NPC never learns about someone it could not perceive.
    """
    observer_place = str(state.current_place or "home")
    seen: List[Dict[str, Any]] = []
    heard: List[Dict[str, Any]] = []
    for other in others:
        other_id = str(other.get("npc_id") or "")
        if not other_id or other_id == str(state.npc_id):
            continue
        place = str(other.get("place") or "")
        certainty = visibility(observer_place, place)
        if certainty >= 0.5:
            entry = {"npc_id": other_id, "place": place, "certainty": certainty,
                     "attention": _attention_score({"npc_id": other_id, "certainty": certainty}, state, danger)}
            seen.append(entry)
            continue
        loudness = float(other.get("loudness", 0.5))
        distance = _distance(observer_place, place)
        if distance <= 8.0 * max(0.1, loudness):
            heard.append({"npc_id": other_id, "place": place, "certainty": 0.3, "distance": distance})
    seen.sort(key=lambda entry: (-entry["attention"], entry["npc_id"]))
    return {
        "npc_id": str(state.npc_id),
        "place": observer_place,
        "seen": seen,
        "heard": heard,
        "attention": seen[0]["npc_id"] if seen else (heard[0]["npc_id"] if heard else None),
    }


def remember_perception(state: Any, perceived: Dict[str, Any], *, now: float) -> int:
    """Store what was seen (certain) and heard (uncertain) as memories."""
    stored = 0
    for entry in perceived.get("seen") or []:
        npc_life.remember_event(
            state, kind="location", content=f"Saw {entry['npc_id']} at {entry['place']}.",
            day=now, subject=str(entry["npc_id"]), importance=0.3,
        )
        stored += 1
    for entry in perceived.get("heard") or []:
        memory = npc_life.make_memory(
            kind="location", content=f"Heard {entry['npc_id']} somewhere nearby.",
            day=now, subject=str(entry["npc_id"]), importance=0.2, source="inferred",
        )
        memory["uncertain"] = True
        npc_life.remember(state, memory, now=now)
        stored += 1
    return stored


# ── Objects ────────────────────────────────────────────────────────────

def object_spec(place: str, object_id: str) -> Optional[Dict[str, Any]]:
    return (PLACE_OBJECTS.get(place) or {}).get(object_id)


def can_use_object(state: Any, place: str, spec: Dict[str, Any]) -> Dict[str, Any]:
    """Ownership and role rules for using an object."""
    if spec.get("private") and str(state.home_place) != place:
        return {"allowed": False, "reason": "private-home"}
    job = spec.get("job")
    if job:
        career = state.career or {}
        employed_here = str(career.get("workplace")) == place and str(career.get("occupation")) == str(job)
        return {"allowed": True, "role": "employee" if employed_here else "customer"}
    return {"allowed": True, "role": "resident" if spec.get("private") else "public"}


def interact_with_object(
    state: Any,
    *,
    object_id: str,
    now: float,
    place: Optional[str] = None,
    hours: float = 0.5,
) -> Dict[str, Any]:
    location = place or str(state.current_place or "home")
    spec = object_spec(location, object_id)
    if spec is None:
        return {"interacted": False, "reason": "unknown-object"}
    permission = can_use_object(state, location, spec)
    if not permission["allowed"]:
        return {"interacted": False, **permission}
    effect = OBJECT_EFFECTS.get(str(spec["kind"]), {"activity": "leisure", "emotion": ("happiness", 0.05)})
    activity = str(effect["activity"])
    npc_life.apply_activity_effects(state, activity, max(0.0, float(hours)))
    emotion, amount = effect["emotion"]
    npc_life.trigger_emotion(state, str(emotion), float(amount), reason=f"using the {object_id}", now=now)
    npc_life.remember_event(
        state, kind="interaction", content=f"Used the {object_id} at {location}.", day=now,
        subject=location, importance=0.25,
    )
    return {"interacted": True, "activity": activity, "role": permission["role"], "place": location}


# ── Vehicles ──────────────────────────────────────────────────────────

def _vehicles(state: Any) -> List[Dict[str, Any]]:
    housing = state.housing or {}
    return [dict(vehicle) for vehicle in (housing.get("vehicles") or []) if isinstance(vehicle, dict)]


def _save_vehicles(state: Any, vehicles: List[Dict[str, Any]]) -> None:
    housing = dict(state.housing or {})
    housing["vehicles"] = vehicles
    state.housing = housing


def best_vehicle(state: Any) -> Optional[Dict[str, Any]]:
    usable = [vehicle for vehicle in _vehicles(state)
              if float(vehicle.get("condition", 0.0)) > 0.2 and float(vehicle.get("fuel", 0.0)) > 0.1]
    if not usable:
        return None
    return max(usable, key=lambda vehicle: (float(vehicle.get("condition", 0.0)), str(vehicle.get("id"))))


def buy_vehicle(state: Any, *, kind: str = "bicycle", price: float = 40.0, now: float = 0.0) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    vehicles = _vehicles(state)
    if any(vehicle.get("kind") == kind for vehicle in vehicles):
        return {"bought": False, "reason": "already-owned"}
    if not npc_society.spend(state, price, day=now, reason=f"bought a {kind}"):
        return {"bought": False, "reason": "cannot-afford"}
    vehicle = {
        "id": f"{state.npc_id}:vehicle:{kind}", "kind": kind, "fuel": 1.0,
        "condition": 1.0, "parked_at": str(state.home_place or "home"), "occupants": [],
    }
    _save_vehicles(state, vehicles + [vehicle])
    npc_life.trigger_emotion(state, "excitement", 0.2, reason=f"buying a {kind}", now=now)
    return {"bought": True, "vehicle": vehicle}


def board_vehicle(state: Any, vehicle_id: str, occupant_id: str) -> Dict[str, Any]:
    vehicles = _vehicles(state)
    for vehicle in vehicles:
        if vehicle.get("id") != vehicle_id:
            continue
        occupants = list(vehicle.get("occupants") or [])
        if occupant_id in occupants:
            return {"boarded": False, "reason": "already-aboard", "occupants": occupants}
        occupants.append(occupant_id)
        vehicle["occupants"] = occupants
        _save_vehicles(state, vehicles)
        return {"boarded": True, "occupants": occupants}
    return {"boarded": False, "reason": "unknown-vehicle"}


def exit_vehicle(state: Any, vehicle_id: str, occupant_id: str) -> Dict[str, Any]:
    vehicles = _vehicles(state)
    for vehicle in vehicles:
        if vehicle.get("id") != vehicle_id:
            continue
        occupants = [person for person in (vehicle.get("occupants") or []) if person != occupant_id]
        vehicle["occupants"] = occupants
        _save_vehicles(state, vehicles)
        return {"exited": True, "occupants": occupants}
    return {"exited": False, "reason": "unknown-vehicle"}


def service_vehicle(state: Any, vehicle_id: str, *, now: float, cost: float = 15.0) -> Dict[str, Any]:
    vehicles = _vehicles(state)
    target = next((vehicle for vehicle in vehicles if vehicle.get("id") == vehicle_id), None)
    if target is None:
        return {"serviced": False, "reason": "unknown-vehicle"}
    if not npc_society.spend(state, cost, day=now, reason="vehicle service"):
        return {"serviced": False, "reason": "cannot-afford"}
    target["condition"] = 1.0
    target["fuel"] = 1.0
    _save_vehicles(state, vehicles)
    return {"serviced": True, "cost": cost}


def vehicle_breakdown(state: Any, vehicle_id: str, *, now: float) -> Dict[str, Any]:
    vehicles = _vehicles(state)
    target = next((vehicle for vehicle in vehicles if vehicle.get("id") == vehicle_id), None)
    if target is None:
        return {"broken_down": False, "reason": "unknown-vehicle"}
    target["condition"] = 0.0
    stranded = list(target.get("occupants") or [])
    target["occupants"] = []
    _save_vehicles(state, vehicles)
    ensure_movement(state)
    movement = dict(state.movement)
    journey = dict(movement.get("journey") or {})
    cleared_journey = None
    if journey.get("vehicle_id") == vehicle_id:
        cleared_journey = {"destination": journey.get("destination"), "origin": journey.get("origin")}
        movement["journey"] = None
        state.movement = movement
    npc_life.trigger_emotion(state, "frustration", 0.3, reason="a vehicle breakdown", now=now)
    npc_life.remember_event(
        state, kind="episodic", content=f"The {target.get('kind')} broke down.",
        day=now, importance=0.5, valence=-0.4,
    )
    return {"broken_down": True, "stranded": stranded, "interrupted": cleared_journey}


# ── Emergencies ────────────────────────────────────────────────────────

def respond_to_emergency(
    state: Any,
    hazard: str,
    *,
    place: Optional[str] = None,
    others: Sequence[Any] = (),
    now: float,
) -> Dict[str, Any]:
    """React to danger: evacuate, help, or freeze; panic can spread."""
    spec = HAZARDS.get(hazard, {"danger": 0.5, "safe": list(SAFE_PLACES)})
    danger = float(spec["danger"])
    here = place or str(state.current_place or "home")
    npc_life.trigger_emotion(state, "fear", danger * 0.6, reason=f"{hazard} at {here}", now=now)
    # Panic propagation from the crowd (average fear of others).
    crowd_fear = 0.0
    if others:
        values = [float((getattr(other, "emotions", {}) or {}).get("fear", 0.0)) for other in others]
        crowd_fear = sum(values) / len(values)
        if crowd_fear > 0.3:
            npc_life.emotional_contagion(state, {"fear": crowd_fear}, hours=0.5)
    personality = state.personality or {}
    fear = float((state.emotions or {}).get("fear", 0.0))
    courage = npc_life.clamp(
        float(personality.get("confidence", 0.5))
        + 0.3 * float(personality.get("empathy", 0.5))
        + 0.4 * (1.0 - fear)
        - 0.2 * float(personality.get("introversion", 0.5))
    )
    action = "freeze"
    evacuating_to = None
    assistance = False
    first_aid_result = None
    if courage > 0.55:
        action = "help"
        assistance = bool(personality.get("honesty", 0.5) > 0.4 or courage > 0.7)
        victim = next(iter(others), None)
        if victim is not None:
            first_aid_result = first_aid(state, victim, now=now)
    else:
        safe_places = [candidate for candidate in spec["safe"] if candidate in PLACE_GRAPH and candidate != here]
        best = None
        for candidate in safe_places:
            route = plan_route(here, candidate, mode="walk", avoid=[here])
            if route.get("reachable") and (best is None or float(route["minutes"]) < best[0]):
                best = (float(route["minutes"]), candidate)
        if best is not None:
            started = begin_journey(state, best[1], now=now, mode="walk", avoid=[here])
            if started.get("started"):
                action = "evacuate"
                evacuating_to = best[1]
    npc_life.remember_event(
        state, kind="event", content=f"There was a {hazard} at {here}.",
        day=now, importance=0.8, valence=-0.6,
    )
    return {
        "hazard": hazard, "place": here, "action": action, "courage": round(courage, 4),
        "fear": round(float((state.emotions or {}).get("fear", 0.0)), 4),
        "evacuating_to": evacuating_to, "assistance_requested": assistance,
        "panic_from_crowd": round(crowd_fear, 4), "first_aid": first_aid_result,
    }


def first_aid(helper: Any, victim: Any, *, now: float) -> Dict[str, Any]:
    npc_society.ensure_society(helper)
    skills = (helper.career or {}).get("skills") or {}
    skill = float(skills.get("care", 0.2 + 0.4 * float((helper.personality or {}).get("empathy", 0.5))))
    success = skill + 0.2 >= 0.4
    if success:
        emotions = dict(victim.emotions or {})
        emotions["fear"] = round(max(0.0, float(emotions.get("fear", 0.0)) * 0.6), 4)
        victim.emotions = emotions
        npc_life.trigger_emotion(victim, "gratitude", 0.3, reason=f"{helper.name} helped me", now=now)
    npc_life.apply_social_event(victim, str(helper.npc_id), "help", now=now, note="first aid")
    npc_life.remember_event(
        helper, kind="event", content=f"Helped {victim.name} after an accident.", day=now, importance=0.6,
    )
    return {"success": success, "helper": str(helper.npc_id), "victim": str(victim.npc_id), "skill": round(skill, 4)}


def recover_after_stress(state: Any, *, hours: float) -> Dict[str, Any]:
    npc_life.decay_emotions(state, max(0.0, float(hours)))
    emotions = dict(state.emotions or {})
    emotions["fear"] = round(max(0.0, float(emotions.get("fear", 0.0)) - 0.05 * hours), 4)
    emotions["anxiety"] = round(max(0.0, float(emotions.get("anxiety", 0.0)) - 0.04 * hours), 4)
    state.emotions = emotions
    return {"fear": emotions["fear"], "anxiety": emotions["anxiety"], "dominant": npc_life.dominant_emotion(state)}


def is_safe_place(place: str) -> bool:
    return place in SAFE_PLACES


def movement_payload(state: Any) -> Dict[str, Any]:
    ensure_movement(state)
    movement = state.movement or {}
    return {
        "npc_id": str(state.npc_id),
        "place": str(state.current_place),
        "journey": movement.get("journey"),
        "arrivals": list(movement.get("arrivals") or [])[-5:],
        "vehicles": _vehicles(state),
    }


ELEVATOR_WAIT_MINUTES = 2.0
# Vertical access edges registered by the world (indoor-indoor by default = stairs).
ELEVATORS: set = set()

EVENT_OBJECTS: Dict[str, Dict[str, Any]] = {
    "stage": {"kind": "bench", "activity": "attend_event", "emotion": ("excitement", 0.10)},
    "food_stall": {"kind": "stall", "activity": "eat", "emotion": ("happiness", 0.08)},
    "lantern": {"kind": "fountain", "activity": "leisure", "emotion": ("curiosity", 0.08)},
    "noticeboard": {"kind": "desk", "activity": "chores", "emotion": ("curiosity", 0.05)},
}

EMERGENCY_SERVICES: Dict[str, Dict[str, Any]] = {
    "fire": {"role": None, "services": ("fire", "security"), "eta_minutes": 6.0},
    "medical": {"role": "doctor", "services": ("medical", "nurse"), "eta_minutes": 5.0},
    "storm": {"role": None, "services": ("security",), "eta_minutes": 15.0},
    "crowd_crush": {"role": None, "services": ("security",), "eta_minutes": 4.0},
}

MAX_WORLD_CHANGES = 40


def register_elevator(first: str, second: str) -> Dict[str, Any]:
    """Give an existing indoor edge elevator access instead of stairs."""
    if first not in PLACE_GRAPH or second not in PLACE_GRAPH:
        return {"registered": False, "reason": "unknown-place"}
    ELEVATORS.add(frozenset({first, second}))
    return {"registered": True, "edge": sorted([first, second]), "wait_minutes": ELEVATOR_WAIT_MINUTES}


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
    ensure_movement(yielder)
    movement = dict(yielder.movement)
    journey = dict(movement.get("journey") or {})
    journey["yield_until"] = round(float(now) + 2.0 / (24.0 * 60.0), 6)
    movement["journey"] = journey
    yielder.movement = movement
    return {
        "avoided": True, "conflict": "head_on" if head_on else "converging",
        "yielder": str(yielder.npc_id), "passer": str(passer.npc_id),
    }


def avoid_obstacle(state: Any, *, place: str, now: float) -> Dict[str, Any]:
    """Dynamically route around a newly blocked place."""
    block_journey(state, place)
    return recover_navigation(state, now=now)


def crowd_navigation(state: Any, others: Sequence[Any], *, destination: str, now: float, mode: str = "walk") -> Dict[str, Any]:
    """Pick the route that balances travel time against how crowded it is."""
    start = str(state.current_place or "home")
    primary = plan_route(start, destination, mode=mode)
    if not primary.get("reachable"):
        return {"routed": False, "reason": primary.get("reason")}
    counts: Dict[str, int] = {}
    for other in others:
        place = str(getattr(other, "current_place", "") or "")
        if place:
            counts[place] = counts.get(place, 0) + 1
    candidates = [primary] + route_alternatives(start, destination, mode=mode)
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


def prioritise_destination(state: Any, candidates: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rank destinations by urgency, needs, goals and distance."""
    here = str(state.current_place or "home")
    needs = state.needs or {}
    objectives = npc_life.active_objectives(state)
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
        route = plan_route(here, place)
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
    ensure_movement(state)
    movement = dict(state.movement)
    journey = dict(movement.get("journey") or {})
    if not journey:
        return {"interrupted": False, "reason": "no-journey"}
    intention = npc_life.remember_intention(
        state, activity="wander", place=str(journey.get("destination")),
        reason=reason or "journey interrupted", now=now,
    )
    movement["journey"] = None
    state.movement = movement
    return {"interrupted": True, "destination": journey.get("destination"), "intention": intention}


def can_occupy(state: Any, place: str, *, others: Sequence[Any] = ()) -> Dict[str, Any]:
    """Never walk through walls, furniture or other characters."""
    if place not in PLACE_GRAPH:
        return {"allowed": False, "reason": "unknown-place"}
    here = str(state.current_place or "home")
    if place != here and place not in _node(here).get("neighbours", []):
        return {"allowed": False, "reason": "no-direct-path"}
    occupants = [
        str(getattr(other, "npc_id", ""))
        for other in others
        if other is not state and str(getattr(other, "current_place", "")) == place
    ]
    capacity = 3 if _indoor(place) else 6
    if len(occupants) >= capacity:
        return {"allowed": False, "reason": "crowded", "occupants": occupants, "capacity": capacity}
    return {"allowed": True, "occupants": occupants, "capacity": capacity}


# ── Awareness ─────────────────────────────────────────────────────────

def recognize_objects(state: Any, place: Optional[str] = None) -> List[Dict[str, Any]]:
    location = place or str(state.current_place or "home")
    recognised: List[Dict[str, Any]] = []
    for object_id, spec in sorted((PLACE_OBJECTS.get(location) or {}).items()):
        permission = can_use_object(state, location, spec)
        recognised.append({
            "object_id": object_id, "kind": spec.get("kind"),
            "allowed": permission.get("allowed"), "role": permission.get("role"),
        })
    return recognised


def perceive_environment(
    state: Any,
    *,
    weather: str = "clear",
    hour: Optional[float] = None,
    hazards: Sequence[str] = (),
) -> Dict[str, Any]:
    """Environmental awareness: light, weather, objects and danger."""
    place = str(state.current_place or "home")
    moment = hour if hour is not None else npc_life.hour_of(float(state.simulated_until or 0.0))
    indoor = _indoor(place)
    daylight = 1.0 if 6.0 <= moment < 20.0 else 0.2
    visibility_score = round(daylight * (0.8 if indoor else 1.0), 4)
    noticed_hazards = [hazard for hazard in hazards if hazard in HAZARDS and (hazard in place or visibility_score > 0.3)]
    return {
        "place": place, "indoor": indoor, "hour": round(float(moment), 2),
        "weather": weather, "visibility": visibility_score,
        "objects": recognize_objects(state, place),
        "hazards": noticed_hazards,
        "safe_place": is_safe_place(place),
    }


def crowd_awareness(state: Any, others: Sequence[Any]) -> Dict[str, Any]:
    """How many people are around, who is familiar and what the mood is."""
    here = str(state.current_place or "home")
    nearby = [other for other in others if str(getattr(other, "current_place", "")) == here and other is not state]
    moods = [float(getattr(other, "mood", 0.0) or 0.0) for other in nearby]
    familiar = [
        other for other in nearby
        if ((state.relationships or {}).get(str(getattr(other, "npc_id", ""))) or {}).get("kind") in ("friend", "close_friend")
    ]
    return {
        "place": here, "density": len(nearby),
        "average_mood": round(sum(moods) / len(moods), 4) if moods else 0.0,
        "familiar": [str(getattr(other, "npc_id", "")) for other in familiar],
        "strangers": len(nearby) - len(familiar),
    }


def perceive_events(state: Any, events: Sequence[Dict[str, Any]], *, now: float, window_days: float = 2.0) -> List[Dict[str, Any]]:
    """Only events this NPC could actually see, hear about or recently lived."""
    here = str(state.current_place or "home")
    noticed: List[Dict[str, Any]] = []
    for event in events:
        place = event.get("place")
        day = float(event.get("day", now))
        if place is not None and visibility(here, str(place)) <= 0.0:
            continue
        if abs(float(now) - day) > window_days * 2.0:
            continue
        noticed.append(dict(event))
    noticed.sort(key=lambda event: (-float(event.get("importance", 0.0)), str(event.get("id", ""))))
    return noticed


def detect_suspicious(state: Any, others: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag behaviour that looks off, based on real reputation and history."""
    here = str(state.current_place or "home")
    flagged: List[Dict[str, Any]] = []
    for other in others:
        other_id = str(other.get("npc_id") or "")
        if not other_id or other_id == str(state.npc_id):
            continue
        if str(other.get("place") or here) != here:
            continue
        record = (state.relationships or {}).get(other_id) or {}
        suspicion = 0.1
        if isinstance(record, dict) and record.get("kind") in ("enemy", "rival"):
            suspicion += 0.4
        suspicion += 0.5 * (1.0 - float(other.get("reputation", 0.5)))
        behaviour = str(other.get("behaviour") or "")
        if behaviour in ("loitering", "following", "arguing", "shouting"):
            suspicion += 0.3
        if behaviour in ("helping", "working", "chatting"):
            suspicion -= 0.2
        if suspicion >= 0.5:
            flagged.append({
                "npc_id": other_id, "suspicion": round(npc_life.clamp(suspicion), 4),
                "behaviour": behaviour, "reason": "known trouble" if isinstance(record, dict) and record.get("kind") in ("enemy", "rival") else behaviour or "low reputation",
            })
    flagged.sort(key=lambda entry: (-entry["suspicion"], entry["npc_id"]))
    return flagged


# ── World interaction and persistent changes ─────────────────────────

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
    ensure_movement(state)
    movement = dict(state.movement or {})
    changes = list(movement.get("changes") or [])
    entry = {"day": round(float(now), 3), "place": place, "kind": str(kind), "detail": str(detail)[:200], "by": str(state.npc_id)}
    changes.append(entry)
    movement["changes"] = changes[-MAX_WORLD_CHANGES:]
    state.movement = movement
    return {"changed": True, **entry}


# ── Transportation ───────────────────────────────────────────────────

def vehicle_preference(state: Any) -> Dict[str, Any]:
    p = state.personality or {}
    ext = npc_life.extraversion(p)
    scores = {
        "bicycle": round(0.3 + 0.4 * float(p.get("discipline", 0.5)) + 0.2 * (1.0 - ext), 4),
        "car": round(0.2 + 0.4 * ext + 0.3 * float(p.get("risk_tolerance", 0.5)), 4),
        "transit": round(0.3 + 0.3 * float(p.get("introversion", 0.5)) + 0.2 * float(p.get("patience", 0.5)), 4),
    }
    preferred = max(scores, key=lambda key: (scores[key], key))
    return {"preferred": preferred, "scores": scores}


def park_vehicle(state: Any, vehicle_id: str, *, place: str) -> Dict[str, Any]:
    vehicles = _vehicles(state)
    target = next((vehicle for vehicle in vehicles if vehicle.get("id") == vehicle_id), None)
    if target is None:
        return {"parked": False, "reason": "unknown-vehicle"}
    target["parked_at"] = str(place)
    _save_vehicles(state, vehicles)
    return {"parked": True, "place": place}


def driver_behaviour(state: Any) -> Dict[str, Any]:
    p = state.personality or {}
    emotions = state.emotions or {}
    assertiveness = npc_life.clamp(
        0.5 * float(p.get("risk_tolerance", 0.5)) + 0.3 * float(p.get("confidence", 0.5)) + 0.2 * float(p.get("aggression", 0.5))
    )
    caution = npc_life.clamp(0.6 * float(p.get("discipline", 0.5)) + 0.4 * float(emotions.get("anxiety", 0.0)))
    if assertiveness > 0.7 and caution < 0.5:
        style = "assertive"
    elif caution > 0.6:
        style = "cautious"
    elif assertiveness > 0.7:
        style = "reckless"
    else:
        style = "steady"
    speed = {"cautious": 0.85, "steady": 1.0, "assertive": 1.15, "reckless": 1.35}[style]
    return {"style": style, "speed_factor": speed, "caution": round(caution, 4)}


def share_vehicle(owner: Any, user: Any, *, vehicle_id: str, day: float) -> Dict[str, Any]:
    vehicles = _vehicles(owner)
    target = next((vehicle for vehicle in vehicles if vehicle.get("id") == vehicle_id), None)
    if target is None:
        return {"shared": False, "reason": "unknown-vehicle"}
    shared = list(target.get("shared_with") or [])
    if str(user.npc_id) not in shared:
        shared.append(str(user.npc_id))
    target["shared_with"] = shared
    _save_vehicles(owner, vehicles)
    npc_life.apply_social_event(owner, str(user.npc_id), "help", now=day, note="shared a vehicle")
    npc_life.apply_social_event(user, str(owner.npc_id), "help", now=day, note="borrowed a vehicle")
    return {"shared": True, "vehicle_id": vehicle_id, "shared_with": shared}


def carpool(driver: Any, passengers: Sequence[Any], *, destination: str, now: float) -> Dict[str, Any]:
    """Drive several NPCs to the same place in one vehicle."""
    started = begin_journey(driver, destination, now=now, mode="drive")
    if not started.get("started"):
        return {"started": False, "reason": started.get("reason")}
    ensure_movement(driver)
    movement = dict(driver.movement)
    journey = dict(movement.get("journey") or {})
    vehicle_id = journey.get("vehicle_id")
    boarded: List[str] = []
    if vehicle_id:
        for passenger in passengers:
            outcome = board_vehicle(driver, str(vehicle_id), str(passenger.npc_id))
            if outcome.get("boarded"):
                boarded.append(str(passenger.npc_id))
    journey["passengers"] = boarded
    movement["journey"] = journey
    driver.movement = movement
    return {"started": True, "destination": destination, "vehicle_id": vehicle_id, "passengers": boarded}


def traffic_level(hour: float) -> float:
    moment = float(hour) % 24.0
    return 1.0 if 7.5 <= moment <= 9.5 or 16.5 <= moment <= 18.5 else 0.4


def traffic_delay(*, minutes: float, hour: float, weather: str = "clear") -> Dict[str, Any]:
    level = traffic_level(hour)
    factor = 1.0 + 0.5 * level + (0.3 if weather in ("rain", "storm") else 0.0)
    base = max(0.0, float(minutes))
    return {
        "base_minutes": round(base, 2), "traffic": level,
        "adjusted_minutes": round(base * factor, 2), "delay_minutes": round(base * (factor - 1.0), 2),
    }


def traffic_aware_route(
    start: str,
    destination: str,
    *,
    hour: float,
    mode: str = "walk",
    weather: str = "clear",
) -> Dict[str, Any]:
    primary = plan_route(start, destination, mode=mode)
    if not primary.get("reachable"):
        return {"routed": False, "reason": primary.get("reason")}
    candidates = [primary] + route_alternatives(start, destination, mode=mode)
    scored = [
        {**route, **traffic_delay(minutes=float(route["minutes"]), hour=hour, weather=weather)}
        for route in candidates
    ]
    scored.sort(key=lambda route: (route["adjusted_minutes"], route["route"]))
    return {"routed": True, "best": scored[0], "alternatives": scored[1:3]}


def transport_cost(*, mode: str, minutes: float) -> Dict[str, Any]:
    fare = 0.0
    if mode == "transit":
        fare = round(2.5 + 0.05 * max(0.0, float(minutes)), 2)
    elif mode == "drive":
        fare = round(0.1 * max(0.0, float(minutes)), 2)
    return {"mode": mode, "minutes": round(float(minutes), 2), "cost": fare}


def pay_transport(state: Any, *, mode: str, minutes: float, day: float) -> Dict[str, Any]:
    cost = transport_cost(mode=mode, minutes=minutes)
    if cost["cost"] <= 0.0:
        return {"paid": True, **cost}
    paid = npc_society.spend(state, cost["cost"], day=day, reason=f"{mode} fare")
    return {"paid": paid, **cost}


# ── Safety and emergency services ────────────────────────────────────

def can_enter_place(
    state: Any,
    place: str,
    *,
    hazard: Optional[str] = None,
    others: Sequence[Any] = (),
) -> Dict[str, Any]:
    """Refuse unsafe, unreachable or overfull places before entering."""
    occupancy = can_occupy(state, place, others=others)
    if not occupancy["allowed"]:
        return {**occupancy, "place": place}
    if hazard and hazard in HAZARDS:
        spec = HAZARDS[hazard]
        if place not in spec["safe"] and float(spec["danger"]) >= 0.6:
            return {"allowed": False, "reason": "unsafe", "place": place, "hazard": hazard}
    return {"allowed": True, "place": place, **occupancy}


def call_emergency_services(
    state: Any,
    hazard: str,
    *,
    now: float,
    responders: Sequence[Any] = (),
) -> Dict[str, Any]:
    """Call for help; matching professional NPCs respond when available."""
    spec = EMERGENCY_SERVICES.get(hazard, {"role": None, "services": ("security",), "eta_minutes": 10.0})
    available: List[Dict[str, Any]] = []
    for responder in responders:
        career = responder.career or {}
        status = str(career.get("status"))
        occupation = str(career.get("occupation"))
        if status not in ("employed", "business_owner"):
            continue
        if spec["role"] and occupation != spec["role"] and occupation not in spec["services"]:
            continue
        available.append({
            "npc_id": str(responder.npc_id), "occupation": occupation,
            "eta_minutes": round(float(spec["eta_minutes"]) * (1.0 + 0.1 * len(available)), 2),
        })
    npc_life.trigger_emotion(state, "anxiety", 0.15, reason="waiting for help", now=now)
    npc_life.remember_event(
        state, kind="event", content=f"Called emergency services about the {hazard}.",
        day=now, importance=0.6, valence=-0.4,
    )
    return {
        "called": True, "hazard": hazard, "services": list(spec["services"]),
        "responders": available, "eta_minutes": spec["eta_minutes"] if available else None,
    }


def movement_payload(state: Any) -> Dict[str, Any]:
    ensure_movement(state)
    movement = state.movement or {}
    return {
        "npc_id": str(state.npc_id),
        "place": str(state.current_place),
        "journey": movement.get("journey"),
        "arrivals": list(movement.get("arrivals") or [])[-5:],
        "changes": list(movement.get("changes") or [])[-5:],
        "vehicles": _vehicles(state),
        "condition": physical_condition(state),
    }


__all__ = [
    "EMERGENCY_SERVICES", "EVENT_OBJECTS", "HAZARDS", "OBJECT_EFFECTS", "PLACE_GRAPH", "PLACE_OBJECTS", "SAFE_PLACES", "TRANSIT_ROUTES",
    "advance_movement", "animation_transition", "avoid_collision", "avoid_obstacle", "begin_journey", "best_vehicle", "block_journey", "board_vehicle",
    "buy_vehicle", "call_emergency_services", "can_enter_place", "can_occupy", "can_use_object", "carpool", "choose_transport_mode",
    "crowd_awareness", "crowd_navigation", "detect_suspicious", "driver_behaviour", "edge_feature", "ensure_movement",
    "exit_vehicle", "first_aid", "idle_animation", "interact_with_event_object", "interact_with_object",
    "interaction_position", "interrupt_movement", "is_safe_place", "make_persistent_change", "movement_payload",
    "movement_speed", "nearest_reachable", "object_spec", "park_vehicle", "pay_transport", "perceive",
    "perceive_environment", "perceive_events", "personal_space", "physical_condition", "plan_route",
    "prioritise_destination", "recognize_objects", "recover_after_stress", "recover_navigation",
    "register_elevator", "remember_perception", "respond_to_emergency", "route_alternatives",
    "service_vehicle", "share_vehicle", "traffic_aware_route", "traffic_delay", "traffic_level",
    "transport_cost", "use_service", "vehicle_breakdown", "vehicle_preference", "visibility",
]
