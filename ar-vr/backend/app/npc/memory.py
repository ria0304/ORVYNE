"""NPC memory: typed, decaying, shareable memories with privacy rules.

A memory belongs to exactly one NPC. Sharing copies it as hearsay, never as
first-hand experience, and private memories never leave their owner.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .primitives import _tokens, _unit, clamp

MEMORY_KINDS: Tuple[str, ...] = (
    "episodic", "social", "emotional", "location", "event", "interaction",
    "relationship", "knowledge",
)

MEMORY_KIND_BASE_IMPORTANCE: Dict[str, float] = {
    "episodic": 0.30, "social": 0.45, "emotional": 0.60, "location": 0.25,
    "event": 0.55, "interaction": 0.40, "relationship": 0.50, "knowledge": 0.35,
}

MAX_MEMORIES = 120
MEMORY_FADE_STRENGTH = 0.05

# ── Memory ──────────────────────────────────────────────────────────────

def make_memory(
    *,
    kind: str,
    content: str,
    day: float,
    subject: str = "",
    participants: Iterable[str] = (),
    importance: float = 0.4,
    valence: float = 0.0,
    source: str = "witnessed",
    shareable: bool = False,
) -> Dict[str, Any]:
    """Build a memory record.

    ``source`` is ``witnessed`` for things the NPC saw itself, ``told`` for
    direct testimony and ``rumour`` for second-hand hearsay. Only witnessed
    memories may be claimed as personal experience.
    """
    people = list(dict.fromkeys(str(person) for person in participants))
    memory_id = hashlib.sha256(
        f"{kind}|{content}|{day}|{subject}|{','.join(people)}".encode("utf-8")
    ).hexdigest()[:16]
    return {
        "id": memory_id,
        "kind": kind if kind in MEMORY_KINDS else "episodic",
        "content": str(content)[:400],
        "subject": str(subject),
        "participants": people,
        "importance": round(clamp(importance), 4),
        "valence": round(clamp(valence, -1.0, 1.0), 4),
        "day": round(float(day), 4),
        "source": source if source in ("witnessed", "told", "rumour", "inferred") else "witnessed",
        "shareable": bool(shareable),
        "experienced": source == "witnessed",
        "base_strength": 1.0,
        "reinforced_at": round(float(day), 4),
        "reinforcements": 0,
        "last_recalled": round(float(day), 4),
    }


def memory_strength(memory: Dict[str, Any], now: float) -> float:
    importance = float(memory.get("importance", 0.4))
    age = max(0.0, float(now) - float(memory.get("reinforced_at", memory.get("day", now))))
    retention = math.exp(-age / (2.0 + 12.0 * importance))
    return clamp(float(memory.get("base_strength", 1.0)) * retention)


def remember(state: Any, memory: Dict[str, Any], *, now: Optional[float] = None) -> Dict[str, Any]:
    """Store a memory, reinforcing an identical one instead of duplicating it."""
    memories = [m for m in (state.memories or []) if isinstance(m, dict)]
    existing = next((m for m in memories if m.get("id") == memory.get("id")), None)
    if existing is not None:
        reinforce_memory(state, existing["id"], now=now if now is not None else float(memory.get("day", 0.0)))
        return {"stored": False, "reinforced": True, "memory_id": existing["id"]}

    p = getattr(state, "personality", None) or {}
    importance = float(memory.get("importance", 0.4))
    if memory.get("participants"):
        importance += 0.10 * float(p.get("empathy", 0.5))
    importance += 0.05 * abs(float(memory.get("valence", 0.0)))
    memory = {**memory, "importance": round(clamp(importance), 4)}
    memories.append(memory)
    if len(memories) > MAX_MEMORIES:
        memories.sort(key=lambda m: float(m.get("importance", 0.0)) * float(m.get("base_strength", 1.0)), reverse=True)
        memories = memories[:MAX_MEMORIES]
    state.memories = memories
    return {"stored": True, "reinforced": False, "memory_id": memory["id"]}


def remember_event(
    state: Any,
    *,
    kind: str,
    content: str,
    day: Optional[float],
    subject: str = "",
    participants: Iterable[str] = (),
    importance: Optional[float] = None,
    valence: float = 0.0,
    source: str = "witnessed",
    shareable: bool = False,
) -> Dict[str, Any]:
    base = MEMORY_KIND_BASE_IMPORTANCE.get(kind, 0.35)
    day_value = 0.0 if day is None else float(day)
    memory = make_memory(
        kind=kind,
        content=content,
        day=day_value,
        subject=subject,
        participants=participants,
        importance=base if importance is None else importance,
        valence=valence,
        source=source,
        shareable=shareable,
    )
    return remember(state, memory, now=day_value)


def reinforce_memory(state: Any, memory_id: str, *, now: float) -> bool:
    memories = [m for m in (state.memories or []) if isinstance(m, dict)]
    for memory in memories:
        if memory.get("id") != memory_id:
            continue
        memory["base_strength"] = round(min(1.5, float(memory.get("base_strength", 1.0)) + 0.25), 4)
        memory["reinforced_at"] = round(float(now), 4)
        memory["reinforcements"] = int(memory.get("reinforcements", 0)) + 1
        state.memories = memories
        return True
    return False


def recall(
    state: Any,
    context: str,
    *,
    now: float,
    limit: int = 5,
    kinds: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Context-based retrieval over this NPC's own memories.

    Scoring combines topic relevance, importance, current strength and
    recency; the result is deterministic and never includes memories that
    belong to someone else's private store.
    """
    query = _tokens(context)
    allowed = set(kinds) if kinds else None
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        if allowed is not None and memory.get("kind") not in allowed:
            continue
        haystack = _tokens(f"{memory.get('content', '')} {memory.get('subject', '')}")
        overlap = len(query & haystack) / len(query) if query else 0.0
        strength = memory_strength(memory, now)
        recency = math.exp(-max(0.0, now - float(memory.get("day", now))) / 7.0)
        score = (
            0.45 * overlap
            + 0.30 * float(memory.get("importance", 0.0))
            + 0.20 * strength
            + 0.05 * recency
        )
        scored.append((score, memory))
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("id"))))
    recalled: List[Dict[str, Any]] = []
    touched = False
    for score, memory in scored[: max(0, int(limit))]:
        if score <= 0.0:
            continue
        memory["last_recalled"] = round(float(now), 4)
        recalled.append({**memory, "score": round(score, 4), "strength": round(memory_strength(memory, now), 4)})
        touched = True
    if touched:
        state.memories = [m for m in state.memories or [] if isinstance(m, dict)]
    return recalled


def decay_memories(state: Any, now: float) -> int:
    """Drop memories that faded below the retention floor; returns count kept."""
    kept = [
        m for m in (state.memories or [])
        if isinstance(m, dict) and memory_strength(m, now) >= MEMORY_FADE_STRENGTH
    ]
    state.memories = kept
    return len(kept)


def summarize_memories(
    state: Any,
    now: float,
    *,
    min_age_days: float = 2.0,
    group_size: int = 3,
) -> List[Dict[str, Any]]:
    """Merge clusters of old, faded memories of the same kind into summaries."""
    memories = [m for m in (state.memories or []) if isinstance(m, dict)]
    faded = [
        m for m in memories
        if (now - float(m.get("day", now))) >= min_age_days and memory_strength(m, now) < 0.35
    ]
    by_kind: Dict[str, List[Dict[str, Any]]] = {}
    for memory in faded:
        by_kind.setdefault(str(memory.get("kind", "episodic")), []).append(memory)
    summaries: List[Dict[str, Any]] = []
    for kind, group in by_kind.items():
        if len(group) < group_size:
            continue
        ids = [str(m.get("id")) for m in group]
        days = [float(m.get("day", now)) for m in group]
        summary = make_memory(
            kind=kind,
            content=f"{len(group)} older {kind} memories from days {int(min(days))}-{int(max(days))}.",
            day=max(days),
            importance=max(float(m.get("importance", 0.0)) for m in group) * 0.8,
            valence=sum(float(m.get("valence", 0.0)) for m in group) / len(group),
            source="inferred",
        )
        summary["summary_of"] = ids
        summary["base_strength"] = 0.55
        memories = [m for m in memories if m.get("id") not in ids] + [summary]
        summaries.append(summary)
    state.memories = memories
    return summaries


def share_memory(
    source_state: Any,
    target_state: Any,
    memory_id: str,
    *,
    now: float,
    as_rumour: bool = True,
) -> Optional[Dict[str, Any]]:
    """Share one memory with another NPC, honouring privacy.

    Private memories are never copied. Shared memories arrive as ``told`` or
    ``rumour`` with ``experienced=False`` and a weaker, valence-drifted form,
    so the receiver can never claim to have witnessed it.
    """
    origin = next(
        (m for m in (source_state.memories or []) if isinstance(m, dict) and m.get("id") == memory_id),
        None,
    )
    if origin is None or not origin.get("shareable"):
        return None
    distortion = 0.85 + 0.3 * _unit("rumour-distortion", source_state.npc_id, target_state.npc_id, memory_id)
    content = str(origin.get("content", ""))
    if as_rumour:
        content = f"I heard that {content[:1].lower()}{content[1:]}" if content else content
    shared = make_memory(
        kind=str(origin.get("kind", "social")),
        content=content,
        day=now,
        subject=str(origin.get("subject", "")),
        participants=[],
        importance=clamp(float(origin.get("importance", 0.4)) * 0.8 * distortion),
        valence=clamp(float(origin.get("valence", 0.0)) * 0.8 * distortion, -1.0, 1.0),
        source="rumour" if as_rumour else "told",
        shareable=False,
    )
    shared["origin_npc_id"] = str(source_state.npc_id)
    shared["told_by"] = str(source_state.npc_id)
    remember(target_state, shared, now=now)
    return shared


def describe_memory(memory: Dict[str, Any]) -> str:
    """First-person phrasing that never overclaims unexperienced memories."""
    content = str(memory.get("content", "")).strip()
    source = str(memory.get("source", "witnessed"))
    if source == "witnessed":
        return content
    if source == "told":
        return f"Someone told me {content[:1].lower()}{content[1:]}" if content else ""
    if source == "rumour":
        return f"I heard a rumour that {content[:1].lower()}{content[1:]}" if content else ""
    return f"I gathered that {content[:1].lower()}{content[1:]}" if content else ""


