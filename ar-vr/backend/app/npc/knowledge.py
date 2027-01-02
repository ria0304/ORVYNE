"""NPC 2.0 conversation history, events, storytelling and humour.

Split out of npc_conversation to keep modules focused; knowledge stays
per-NPC and every claim keeps its source.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from . import conversation as npc_conversation
from . import life as npc_life


def _words(text: Any) -> set:
    return {word for word in "".join(ch if ch.isalnum() else " " for ch in str(text).lower()).split() if len(word) > 2}


def conversation_history(state: Any, *, other_id: Optional[str] = None, limit: int = 10) -> List[Dict[str, Any]]:
    """Past conversations this NPC actually had, newest first."""
    entries: List[Dict[str, Any]] = []
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        record = memory.get("conversation")
        if not isinstance(record, dict):
            continue
        if other_id is not None and record.get("with") != str(other_id):
            continue
        entries.append({**record, "day": float(memory.get("day", 0.0)), "memory_id": memory.get("id")})
    entries.sort(key=lambda entry: (-entry["day"], str(entry.get("memory_id"))))
    return entries[: max(0, int(limit))]


def recent_events(state: Any, *, now: float, window_days: float = 3.0, limit: int = 3) -> List[Dict[str, Any]]:
    """Events the NPC recently lived through, eligible for conversation."""
    entries: List[Dict[str, Any]] = [
        {
            "memory_id": memory.get("id"), "content": str(memory.get("content", "")),
            "day": float(memory.get("day", 0.0)), "valence": float(memory.get("valence", 0.0)),
        }
        for memory in state.memories or []
        if isinstance(memory, dict) and memory.get("kind") == "event"
        and float(now) - float(memory.get("day", now)) <= float(window_days)
    ]
    entries.sort(key=lambda entry: (-float(entry["day"]), str(entry["memory_id"])))
    return entries[: max(0, int(limit))]


def tell_story(speaker: Any, listener: Any, *, now: float) -> Dict[str, Any]:
    """Turn a real experienced memory into a short spoken story."""
    candidates = [
        memory for memory in speaker.memories or []
        if isinstance(memory, dict)
        and memory.get("kind") in ("event", "emotional", "relationship")
        and memory.get("source") == "witnessed"
    ]
    if not candidates:
        return {"told": False}
    candidates.sort(key=lambda memory: (-float(memory.get("importance", 0.0)), str(memory.get("id"))))
    memory = candidates[0]
    valence = float(memory.get("valence", 0.0))
    ending = "It still makes me smile." if valence > 0.1 else ("I still think about it." if valence < -0.1 else "Funny how those days stay with you.")
    text = f"Let me tell you something: {npc_life.describe_memory(memory)} {ending}"
    npc_life.apply_social_event(speaker, str(listener.npc_id), "chat", now=now, note="told a story")
    npc_life.remember_event(
        listener, kind="social", content=f"{speaker.name} told me a story.", day=now,
        subject=str(speaker.npc_id), participants=[str(speaker.npc_id)], importance=0.35, valence=0.2,
    )
    return {"told": True, "memory_id": memory.get("id"), "text": text}


JOKES: Sequence[str] = (
    "Why did the lamp go to the market? It needed a light lunch.",
    "I told my plant a joke. It didn't laugh, but it grew on me.",
    "The bakery queue was so long I started aging like the bread.",
    "My budget is like a garden: careful at first, then suddenly full of weeds.",
    "I asked the street musician to play something quieter. Now I can't hear anything.",
)


def tell_joke(speaker: Any, listener: Any, *, now: float) -> Dict[str, Any]:
    """Humour lands based on the teller, the listener and the relationship."""
    humour = float((speaker.personality or {}).get("humour", 0.5))
    listener_humour = float((listener.personality or {}).get("humour", 0.5))
    warmth = float(((listener.relationships or {}).get(str(speaker.npc_id)) or {}).get("affection", 0.2))
    seed = npc_conversation._seed("joke", speaker.npc_id, listener.npc_id, int(now * 1440))
    joke = JOKES[seed % len(JOKES)]
    laughed = humour * 0.5 + warmth * 0.3 + listener_humour * 0.2 >= 0.55
    reaction = "Ha! That's terrible." if laughed else "A polite smile."
    npc_life.trigger_emotion(speaker, "happiness", 0.05, reason="telling a joke", now=now, remember=False)
    npc_life.trigger_emotion(listener, "happiness", 0.08 if laughed else 0.02, reason="a joke", now=now, remember=False)
    return {"joke": joke, "reaction": reaction, "laughed": laughed, "teller": str(speaker.npc_id)}


