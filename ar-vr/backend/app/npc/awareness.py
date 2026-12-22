"""NPC 2.0 environmental, crowd, object and event awareness.

Focused part of the physical world model; imports the world graph and the life
primitives it needs, and is imported lazily by world.py.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from . import life as npc_life
from . import world as npc_world


def recognize_objects(state: Any, place: Optional[str] = None) -> List[Dict[str, Any]]:
    location = place or str(state.current_place or "home")
    recognised: List[Dict[str, Any]] = []
    for object_id, spec in sorted((npc_world.PLACE_OBJECTS.get(location) or {}).items()):
        permission = npc_world.can_use_object(state, location, spec)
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
    indoor = npc_world._indoor(place)
    daylight = 1.0 if 6.0 <= moment < 20.0 else 0.2
    visibility_score = round(daylight * (0.8 if indoor else 1.0), 4)
    noticed_hazards = [hazard for hazard in hazards if hazard in npc_world.HAZARDS and (hazard in place or visibility_score > 0.3)]
    return {
        "place": place, "indoor": indoor, "hour": round(float(moment), 2),
        "weather": weather, "visibility": visibility_score,
        "objects": recognize_objects(state, place),
        "hazards": noticed_hazards,
        "safe_place": npc_world.is_safe_place(place),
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
        if place is not None and npc_world.visibility(here, str(place)) <= 0.0:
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


