"""NPC 2.0 vehicles, traffic and transport costs.

Focused part of the physical world model; imports the world graph and the life
primitives it needs, and is imported lazily by world.py.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from . import life as npc_life
from . import society as npc_society
from . import world as npc_world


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
    vehicles = npc_world._vehicles(state)
    target = next((vehicle for vehicle in vehicles if vehicle.get("id") == vehicle_id), None)
    if target is None:
        return {"parked": False, "reason": "unknown-vehicle"}
    target["parked_at"] = str(place)
    npc_world._save_vehicles(state, vehicles)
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
    vehicles = npc_world._vehicles(owner)
    target = next((vehicle for vehicle in vehicles if vehicle.get("id") == vehicle_id), None)
    if target is None:
        return {"shared": False, "reason": "unknown-vehicle"}
    shared = list(target.get("shared_with") or [])
    if str(user.npc_id) not in shared:
        shared.append(str(user.npc_id))
    target["shared_with"] = shared
    npc_world._save_vehicles(owner, vehicles)
    npc_life.apply_social_event(owner, str(user.npc_id), "help", now=day, note="shared a vehicle")
    npc_life.apply_social_event(user, str(owner.npc_id), "help", now=day, note="borrowed a vehicle")
    return {"shared": True, "vehicle_id": vehicle_id, "shared_with": shared}


def carpool(driver: Any, passengers: Sequence[Any], *, destination: str, now: float) -> Dict[str, Any]:
    """Drive several NPCs to the same place in one vehicle."""
    started = npc_world.begin_journey(driver, destination, now=now, mode="drive")
    if not started.get("started"):
        return {"started": False, "reason": started.get("reason")}
    npc_world.ensure_movement(driver)
    movement = dict(driver.movement)
    journey = dict(movement.get("journey") or {})
    vehicle_id = journey.get("vehicle_id")
    boarded: List[str] = []
    if vehicle_id:
        for passenger in passengers:
            outcome = npc_world.board_vehicle(driver, str(vehicle_id), str(passenger.npc_id))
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
    primary = npc_world.plan_route(start, destination, mode=mode)
    if not primary.get("reachable"):
        return {"routed": False, "reason": primary.get("reason")}
    candidates = [primary] + npc_world.route_alternatives(start, destination, mode=mode)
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


