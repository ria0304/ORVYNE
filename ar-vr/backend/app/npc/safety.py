"""NPC 2.0 safety checks and emergency services.

Focused part of the physical world model; imports the world graph and the life
primitives it needs, and is imported lazily by world.py.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from . import life as npc_life
from . import navigation as npc_navigation
from . import world as npc_world

EMERGENCY_SERVICES: Dict[str, Dict[str, Any]] = {
    "fire": {"role": None, "services": ("fire", "security"), "eta_minutes": 6.0},
    "medical": {"role": "doctor", "services": ("medical", "nurse"), "eta_minutes": 5.0},
    "storm": {"role": None, "services": ("security",), "eta_minutes": 15.0},
    "crowd_crush": {"role": None, "services": ("security",), "eta_minutes": 4.0},
}

def can_enter_place(
    state: Any,
    place: str,
    *,
    hazard: Optional[str] = None,
    others: Sequence[Any] = (),
) -> Dict[str, Any]:
    """Refuse unsafe, unreachable or overfull places before entering."""
    occupancy = npc_navigation.can_occupy(state, place, others=others)
    if not occupancy["allowed"]:
        return {**occupancy, "place": place}
    if hazard and hazard in npc_world.HAZARDS:
        spec = npc_world.HAZARDS[hazard]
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


