"""NPC 2.0 reactions to unexpected and local events.

Focused part of the life simulation; imports the core primitives it needs and
is imported lazily by life.py to keep the module graph acyclic.
"""
from __future__ import annotations

from typing import Any, Dict

from . import goals as npc_goals
from . import life as npc_life

# ── Reacting to events ──────────────────────────────────────────────────

def _classify_event(event: str) -> Dict[str, Any]:
    text = str(event).lower()
    if any(word in text for word in ("fire", "accident", "collapse", "emergency", "danger", "injur", "storm", "flood")):
        return {"valence": -0.8, "emotion": "fear", "danger": True}
    if any(word in text for word in ("argument", "fight", "conflict", "insult", "theft", "stolen")):
        return {"valence": -0.5, "emotion": "anger", "danger": False}
    if any(word in text for word in ("loss", "died", "death", "sick", "hospital", "bad news")):
        return {"valence": -0.7, "emotion": "sadness", "danger": False}
    if any(word in text for word in ("festival", "celebration", "party", "concert", "opening", "market day", "parade")):
        return {"valence": 0.7, "emotion": "excitement", "danger": False}
    if any(word in text for word in ("won", "prize", "promotion", "good news", "birth")):
        return {"valence": 0.6, "emotion": "happiness", "danger": False}
    return {"valence": 0.0, "emotion": "curiosity", "danger": False}


def react_to_event(state: Any, *, event: str, severity: float = 0.5, now: float, place: str = "") -> Dict[str, Any]:
    """Respond to something unexpected: feel, decide, maybe drop everything.

    The reaction is a deterministic function of personality (bravery for
    danger, npc_life.extraversion for celebrations) and event severity; a strong event
    interrupts the current activity but saves it as an intention first.
    """
    classification = _classify_event(event)
    p = state.personality or {}
    severity = npc_life.clamp(severity)
    attention = npc_life.clamp(0.4 + 0.4 * float(p.get("curiosity", 0.5)) + 0.2 * severity)
    emotion_result = npc_life.trigger_emotion(
        state, classification["emotion"], severity * attention, reason=event, now=now,
    )
    if classification["danger"]:
        bravery = npc_life.clamp(
            0.45 * float(p.get("confidence", 0.5))
            + 0.35 * float(p.get("emotional_stability", 0.5))
            + 0.20 * float(p.get("empathy", 0.5))
        )
        response = "help" if bravery >= 0.55 and severity >= 0.4 else "shelter"
    elif classification["valence"] >= 0.5:
        response = "celebrate" if npc_life.extraversion(p) >= 0.5 else "attend_event"
    elif classification["valence"] <= -0.5:
        response = "mourn"
    else:
        response = "attend_event" if npc_life.extraversion(p) >= 0.5 else "wander"
    interrupted = False
    if severity >= 0.4 and state.current_activity not in npc_life.REACTION_ACTIVITIES:
        npc_goals.interrupt_activity(state, now=now, reason=f"reacted to {event}", reaction=response, place=place or None)
        interrupted = True
    npc_life.remember_event(
        state, kind="event", content=f"Witnessed: {event}", day=now,
        importance=round(0.4 + 0.3 * severity, 4), valence=classification["valence"],
    )
    return {
        "event": event, "emotion": emotion_result, "response": response,
        "interrupted": interrupted, "valence": classification["valence"],
    }


def consider_local_event(
    state: Any,
    event: Dict[str, Any],
    *,
    now: float,
    distance: float = 0.0,
) -> Dict[str, Any]:
    """Decide whether to attend a local event, and remember to go if so."""
    title = str(event.get("title") or event.get("kind") or "a local event")
    place = str(event.get("place") or "plaza")
    classification = _classify_event(title)
    p = state.personality or {}
    social_gap = 1.0 - float((state.needs or {}).get("social", 1.0))
    pull = (
        0.45 * npc_life.extraversion(p)
        + 0.25 * float(p.get("curiosity", 0.5))
        + 0.30 * npc_life.clamp(social_gap)
        - 0.25 * npc_life.clamp(float(distance) / 10.0)
    )
    pull += 0.15 if classification["valence"] > 0 else -0.10
    attend = pull >= 0.45
    if attend:
        activity = "attend_event" if classification["valence"] >= 0 else "mourn"
        npc_goals.remember_intention(
            state, activity=activity, place=place,
            reason=f"wanted to see {title}", now=now,
        )
        npc_life.trigger_emotion(
            state, "excitement" if classification["valence"] >= 0 else "sadness",
            0.15, reason=title, now=now,
        )
    else:
        npc_life.trigger_emotion(state, "disappointment", 0.05, reason=f"skipped {title}", now=now, remember=False)
    npc_life.remember_event(
        state, kind="event", content=f"Heard about {title}.", day=now,
        importance=0.35, valence=classification["valence"],
    )
    return {"event": title, "attend": attend, "pull": round(pull, 4), "place": place}


