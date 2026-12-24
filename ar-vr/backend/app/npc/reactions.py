"""NPC 2.0 reactions to unexpected and local events.

Focused part of the life simulation; imports the core primitives it needs and
is imported lazily by life.py to keep the module graph acyclic.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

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




# ── World environment integration ───────────────────────────────────────

def _event_label(event: Any) -> str:
    if isinstance(event, str):
        return event.strip()[:160]
    if not isinstance(event, dict):
        return ""
    for key in ("title", "label", "content", "text", "hint", "type", "kind"):
        value = event.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:160]
    return ""


def _event_key(event: Any, label: str) -> str:
    if isinstance(event, dict):
        for key in ("id", "event_id"):
            value = event.get(key)
            if value not in (None, ""):
                return f"{key}:{value}"[:160]
        created = event.get("day")
        if created is not None:
            return f"{event.get('type') or label}:{created}"[:160]
    return label.lower()[:160]


def _event_place(event: Any) -> str:
    if isinstance(event, dict):
        for key in ("place", "venue", "district", "location"):
            value = event.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:40]
    return ""


def _event_severity(event: Any, classification: Dict[str, Any]) -> float:
    if isinstance(event, dict):
        for key in ("severity", "intensity", "importance"):
            value = event.get(key)
            if isinstance(value, (int, float)):
                return npc_life.clamp(float(value))
    return 0.7 if classification["danger"] else 0.5


def apply_world_environment(
    state: Any,
    *,
    weather: str = "clear",
    events: Iterable[Any] = (),
    now: float = 0.0,
) -> List[Dict[str, Any]]:
    """React to the shared world's weather/event state exactly once per change.

    The NPC runtime calls this after advancing a life state so world state in
    ``WorldStates`` (weather, scheduled events, player/community hints) feeds
    the existing reaction layer instead of only surface signs. Seen event
    fingerprints and the last observed weather live under ``state.runtime`` so
    repeated sweeps are idempotent and survive gateway restarts.
    """
    runtime = dict(state.runtime or {})
    environment = dict(runtime.get("environment") or {})
    seen: List[str] = [str(key) for key in (environment.get("seen_events") or [])]
    last_weather = str(environment.get("last_weather") or "").lower()
    current_weather = str(weather or "clear").strip().lower() or "clear"
    reactions: List[Dict[str, Any]] = []

    if current_weather in ("rain", "storm") and current_weather != last_weather:
        dangerous = current_weather == "storm"
        label = "A storm rolled in." if dangerous else "Rain started falling."
        outcome = react_to_event(
            state, event=label, severity=0.65 if dangerous else 0.35, now=now,
        )
        reactions.append({**outcome, "kind": "weather"})
    elif current_weather == "clear" and last_weather in ("rain", "storm", "fog", "cloudy"):
        outcome = react_to_event(state, event="The sky cleared.", severity=0.3, now=now)
        reactions.append({**outcome, "kind": "weather"})

    for raw in events or ():
        label = _event_label(raw)
        if not label:
            continue
        key = _event_key(raw, label)
        if key in seen:
            continue
        seen.append(key)
        classification = _classify_event(label)
        place = _event_place(raw)
        if classification["valence"] >= 0.5:
            outcome = consider_local_event(
                state, {"title": label, "place": place or "plaza"}, now=now,
            )
        else:
            outcome = react_to_event(
                state, event=label, severity=_event_severity(raw, classification),
                now=now, place=place,
            )
        reactions.append({**outcome, "kind": "event", "key": key})

    environment["last_weather"] = current_weather
    environment["seen_events"] = seen[-50:]
    environment["last_reacted_at"] = round(float(now), 5)
    if reactions:
        history = list(environment.get("reactions") or [])
        history.extend({
            "kind": entry.get("kind"),
            "event": entry.get("event"),
            "at": round(float(now), 5),
        } for entry in reactions)
        environment["reactions"] = history[-20:]
    runtime["environment"] = environment
    state.runtime = runtime
    return reactions
