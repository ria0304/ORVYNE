"""NPC 2.0 hobby catalogue and pursuit.

Focused part of the life simulation; imports the core primitives it needs and
is imported lazily by life.py to keep the module graph acyclic.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import life as npc_life

HOBBIES: Dict[str, Dict[str, Any]] = {
    "exercise": {"place": "park", "activity": "leisure", "traits": ("discipline", "confidence"), "emotion": ("happiness", 0.10)},
    "running": {"place": "park", "activity": "leisure", "traits": ("discipline", "risk_tolerance"), "emotion": ("excitement", 0.12)},
    "cooking": {"place": "home", "activity": "eat", "traits": ("discipline", "curiosity"), "emotion": ("happiness", 0.14)},
    "reading": {"place": "home", "activity": "leisure", "traits": ("curiosity", "intelligence"), "emotion": ("curiosity", 0.12)},
    "gaming": {"place": "home", "activity": "leisure", "traits": ("competitiveness", "impulsiveness"), "emotion": ("excitement", 0.14)},
    "music": {"place": "studio", "activity": "hobby", "traits": ("curiosity", "humour"), "emotion": ("happiness", 0.12)},
    "dancing": {"place": "plaza", "activity": "socialize", "traits": ("npc_life.extraversion", "impulsiveness"), "emotion": ("excitement", 0.16)},
    "painting": {"place": "studio", "activity": "hobby", "traits": ("curiosity", "patience"), "emotion": ("confidence", 0.10)},
    "photography": {"place": "garden", "activity": "wander", "traits": ("curiosity", "adaptability"), "emotion": ("curiosity", 0.14)},
    "swimming": {"place": "riverside", "activity": "leisure", "traits": ("risk_tolerance", "discipline"), "emotion": ("happiness", 0.12)},
    "sports": {"place": "park", "activity": "socialize", "traits": ("competitiveness", "friendliness"), "emotion": ("excitement", 0.15)},
    "sightseeing": {"place": "plaza", "activity": "wander", "traits": ("curiosity", "adaptability"), "emotion": ("curiosity", 0.12)},
    "watching_performances": {"place": "plaza", "activity": "leisure", "traits": ("humour", "empathy"), "emotion": ("happiness", 0.10)},
    "attending_events": {"place": "plaza", "activity": "socialize", "traits": ("npc_life.extraversion", "curiosity"), "emotion": ("excitement", 0.12)},
    "visiting_friends": {"place": "cafe", "activity": "socialize", "traits": ("friendliness", "empathy"), "emotion": ("affection", 0.12)},
}

OUTDOOR_HOBBIES: Tuple[str, ...] = ("exercise", "running", "photography", "swimming", "sports", "sightseeing", "dancing")

# ── Hobbies ─────────────────────────────────────────────────────────────

def available_hobbies() -> List[str]:
    return sorted(HOBBIES)


def _trait_value(personality: Dict[str, Any], trait: str) -> float:
    if trait == "npc_life.extraversion":
        return npc_life.extraversion(personality)
    return float(personality.get(trait, 0.5))


def choose_hobby(state: Any, *, now: float, weather: str = "clear") -> str:
    """Pick the hobby that best fits interests, personality, mood and weather."""
    identity = state.identity or {}
    personality = state.personality or {}
    emotions = state.emotions or {}
    interests = " ".join(str(item) for item in identity.get("interests") or []).lower()
    needs = state.needs or {}
    best_name = "reading"
    best_score = -1.0
    for hobby, spec in HOBBIES.items():
        score = 0.1
        if hobby.replace("_", " ") in interests or any(word in interests for word in hobby.split("_")):
            score += 0.5
        traits = [_trait_value(personality, trait) for trait in spec["traits"]]
        score += 0.3 * (sum(traits) / len(traits))
        emotion, _amount = spec["emotion"]
        score += 0.15 * float(emotions.get(emotion, 0.0))
        if hobby in OUTDOOR_HOBBIES and weather in ("rain", "storm"):
            score -= 0.5
        if spec["activity"] == "socialize":
            score += 0.4 * (1.0 - float(needs.get("social", 1.0)))
        if spec["activity"] == "eat":
            score += 0.3 * (1.0 - float(needs.get("hunger", 1.0)))
        if float(needs.get("energy", 1.0)) < 0.3 and hobby in ("running", "sports", "swimming"):
            score -= 0.6
        # Deterministic tie-break keeps the choice stable for identical states.
        score += npc_life._unit("hobby", state.npc_id, hobby) * 0.01
        if score > best_score:
            best_score = score
            best_name = hobby
    return best_name


def pursue_hobby(state: Any, hobby: str, *, hours: float = 1.0, now: float, companions: Sequence[Any] = ()) -> Dict[str, Any]:
    """Spend time on a hobby: needs, feeling, practice and a memory."""
    spec = HOBBIES.get(str(hobby))
    if spec is None:
        return {"pursued": False, "reason": "unknown-hobby"}
    hours = max(0.0, float(hours))
    npc_life.apply_activity_effects(state, str(spec["activity"]), hours)
    emotion, amount = spec["emotion"]
    npc_life.trigger_emotion(state, str(emotion), float(amount) * hours, reason=f"{hobby} time", now=now)
    practice = [dict(entry) for entry in ((state.routine or {}).get("hobby_practice") or []) if isinstance(entry, dict)]
    entry = next((item for item in practice if item.get("hobby") == hobby), None)
    if entry is None:
        entry = {"hobby": hobby, "sessions": 0, "hours": 0.0, "first": round(float(now), 4)}
        practice.append(entry)
    entry["sessions"] = int(entry.get("sessions", 0)) + 1
    entry["hours"] = round(float(entry.get("hours", 0.0)) + hours, 3)
    entry["last"] = round(float(now), 4)
    routine = dict(state.routine or {})
    routine["hobby_practice"] = sorted(practice, key=lambda item: str(item.get("hobby")))[:len(HOBBIES)]
    state.routine = routine
    npc_life.remember_event(
        state, kind="event", content=f"Spent {hours:g}h on {hobby.replace('_', ' ')}.",
        day=now, importance=0.35, valence=npc_life.EMOTION_VALENCE.get(str(emotion), 0.0),
    )
    social: Optional[Dict[str, Any]] = None
    if spec["activity"] == "socialize" and companions:
        other = companions[0]
        social = npc_life.npc_interaction(state, other, kind="chat", now=now, note=f"{hobby} together")
    return {
        "pursued": True, "hobby": hobby, "place": spec["place"], "hours": hours,
        "sessions": entry["sessions"], "social": social,
    }


def hobby_practice(state: Any) -> List[Dict[str, Any]]:
    return [dict(entry) for entry in ((state.routine or {}).get("hobby_practice") or []) if isinstance(entry, dict)]


