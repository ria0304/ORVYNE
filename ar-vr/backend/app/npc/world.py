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

from . import life as npc_life
from . import society as npc_society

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


def _navigation() -> Any:
    from . import navigation as npc_navigation
    return npc_navigation


def _transit() -> Any:
    from . import transit as npc_transit
    return npc_transit


# ── Graph helpers ───────────────────────────────────────────────────────

def _node(place: str) -> Dict[str, Any]:
    return PLACE_GRAPH.get(place, {"pos": (0.0, 0.0), "indoor": False, "neighbours": []})


def _session_for(state: Any) -> Any:
    """Return the session owning a persistent NPC row, else ``None``.

    Lets journey planning/recovery use the authoritative world navigation graph
    whenever the NPC is attached to a database session (request handler or job
    worker), while transient in-memory simulations keep using the local graph.
    """
    try:
        from sqlalchemy.orm import object_session

        return object_session(state)
    except Exception:  # noqa: BLE001 - non-persistent / detached state
        return None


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
    db: Any = None,
) -> Dict[str, Any]:
    """Shortest feasible route with explicit legs (doors, crossings, buses)."""
    if db is not None:
        from ..world import navigation_graph

        world_route = navigation_graph.plan_world_route(
            db, start, destination, mode=mode, avoid=avoid,
            blocked_edges=blocked_edges,
        )
        if world_route.get("reachable"):
            return {
                "reachable": True,
                "reason": world_route.get("reason"),
                "mode": mode,
                "route": world_route.get("route", []),
                "legs": world_route.get("legs", []),
                "minutes": world_route.get("minutes"),
                "world_graph": True,
                "revision": world_route.get("revision"),
            }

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
    db: Any = None,
) -> List[Dict[str, Any]]:
    """Distinct alternative routes, found by banning one leg of the best route."""
    primary = plan_route(start, destination, mode=mode, avoid=avoid, db=db)
    if not primary.get("reachable"):
        return []
    alternatives: Dict[Tuple[str, ...], Dict[str, Any]] = {}
    for leg in primary["legs"]:
        if primary.get("world_graph"):
            banned: Any = str(leg.get("edge_id") or "")
        else:
            banned = frozenset({leg["from"], leg["to"]})
        candidate = plan_route(start, destination, mode=mode, avoid=avoid, blocked_edges=[banned], db=db)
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
    route = plan_route(start, destination, mode=chosen, avoid=avoid, db=_session_for(state))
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
        "transport": _transit().transport_cost(mode=chosen, minutes=float(route["minutes"])),
        "driver": _transit().driver_behaviour(state) if chosen == "drive" else None,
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
    from . import navigation as npc_navigation
    condition = npc_navigation.physical_condition(state)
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
        recovery = recover_navigation(state, now=now, db=_session_for(state))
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
            _transit().park_vehicle(state, str(journey["vehicle_id"]), place=destination)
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


def recover_navigation(state: Any, *, now: float, db: Any = None) -> Dict[str, Any]:
    """Replan around blocked places; if impossible, strand safely and remember it."""
    ensure_movement(state)
    movement = dict(state.movement)
    journey = dict(movement.get("journey") or {})
    if not journey:
        return {"rerouted": False, "reason": "no-journey"}
    destination = str(journey.get("destination"))
    blocked = list(journey.get("blocked") or [])
    start = str(state.current_place or journey.get("origin") or "home")
    route = plan_route(start, destination, mode=str(journey.get("mode", "walk")), avoid=blocked, db=db)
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
        "changes": list(movement.get("changes") or [])[-5:],
        "vehicles": _vehicles(state),
        "condition": _navigation().physical_condition(state),
    }


ELEVATOR_WAIT_MINUTES = 2.0
# Vertical access edges registered by the world (indoor-indoor by default = stairs).
ELEVATORS: set = set()
__all__ = [
    "HAZARDS", "OBJECT_EFFECTS", "PLACE_GRAPH", "PLACE_OBJECTS", "SAFE_PLACES", "TRANSIT_ROUTES", "advance_movement",
    "begin_journey", "best_vehicle", "block_journey", "board_vehicle", "buy_vehicle", "can_use_object",
    "choose_transport_mode", "edge_feature", "ensure_movement", "exit_vehicle", "first_aid", "interact_with_object",
    "is_safe_place", "movement_payload", "movement_speed", "nearest_reachable", "object_spec", "perceive",
    "plan_route", "recover_after_stress", "recover_navigation", "remember_perception", "respond_to_emergency",
    "route_alternatives", "service_vehicle", "vehicle_breakdown", "visibility",
]
