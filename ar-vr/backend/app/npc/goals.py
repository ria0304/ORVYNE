"""NPC 2.0 goals, promises, intentions, risk and opportunity.

Focused part of the life simulation; imports the core primitives it needs and
is imported lazily by life.py to keep the module graph acyclic.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence

from . import life as npc_life


def _tokens(text: str) -> set:
    return {word for word in "".join(ch if ch.isalnum() else " " for ch in str(text).lower()).split() if len(word) > 2}


# ── Personal objectives, promises and intentions ────────────────────────

MAX_OBJECTIVES = 16
MAX_HABITS = 16
MAX_ROUTINE_CHANGES = 20


def _objective_entries(state: Any) -> List[Dict[str, Any]]:
    return [entry for entry in (state.objectives or []) if isinstance(entry, dict)]


def _store_objectives(state: Any, entries: Sequence[Dict[str, Any]]) -> None:
    state.objectives = [dict(entry) for entry in entries][-MAX_OBJECTIVES:]


def _objective_id(kind: str, title: str) -> str:
    return hashlib.sha256(f"{kind}|{title}".encode("utf-8")).hexdigest()[:12]


def _update_objective(state: Any, objective_id: str, **fields: Any) -> Dict[str, Any]:
    entries = _objective_entries(state)
    for entry in entries:
        if entry.get("id") != objective_id:
            continue
        entry.update(fields)
        _store_objectives(state, entries)
        return dict(entry)
    return {}


def set_objective(
    state: Any,
    title: str,
    *,
    kind: str = "personal",
    target: str = "",
    priority: float = 0.5,
    steps: float = 1.0,
    now: float = 0.0,
    reason: str = "",
) -> Dict[str, Any]:
    """Create (or reactivate) a personal goal in the bounded objective ledger."""
    entries = _objective_entries(state)
    objective_id = _objective_id(kind, title)
    existing = next((entry for entry in entries if entry.get("id") == objective_id), None)
    if existing is not None and existing.get("status") == "active":
        return {"created": False, "objective": dict(existing)}
    if existing is not None:
        existing.update({"status": "active", "updated": round(float(now), 4), "blocked_by": None})
        _store_objectives(state, entries)
        return {"created": False, "reactivated": True, "objective": dict(existing)}
    objective = {
        "id": objective_id,
        "kind": kind,
        "title": str(title)[:160],
        "target": str(target),
        "priority": round(npc_life.clamp(priority), 4),
        "steps": max(0.001, float(steps)),
        "done": 0.0,
        "progress": 0.0,
        "status": "active",
        "reason": str(reason)[:200],
        "created": round(float(now), 4),
        "updated": round(float(now), 4),
        "blocked_by": None,
    }
    entries.append(objective)
    _store_objectives(state, entries)
    return {"created": True, "objective": dict(objective)}


def progress_objective(state: Any, objective_id: str, amount: float = 1.0, *, now: float = 0.0) -> Dict[str, Any]:
    """Advance one goal; reaching its step count completes it and records it."""
    entries = _objective_entries(state)
    for entry in entries:
        if entry.get("id") != objective_id or entry.get("status") != "active":
            continue
        entry["done"] = round(float(entry.get("done", 0.0)) + max(0.0, float(amount)), 4)
        entry["progress"] = round(npc_life.clamp(float(entry["done"]) / float(entry.get("steps", 1.0))), 4)
        entry["updated"] = round(float(now), 4)
        completed = float(entry["progress"]) >= 1.0
        if completed:
            entry["status"] = "done"
            entry["completed"] = round(float(now), 4)
        _store_objectives(state, entries)
        if completed:
            npc_life.remember_event(
                state, kind="event", content=f"Reached my goal: {entry['title']}.",
                day=now, importance=0.7, valence=0.6,
            )
            npc_life.trigger_emotion(state, "confidence", 0.2, reason="a goal completed", now=now)
        return {
            "objective_id": objective_id, "progress": entry["progress"],
            "completed": completed, "status": entry["status"],
        }
    return {"objective_id": objective_id, "progress": 0.0, "completed": False, "status": "missing"}


def abandon_objective(state: Any, objective_id: str, *, reason: str = "", now: float = 0.0) -> Dict[str, Any]:
    """Give up on a goal deliberately; the reason is kept for later reflection."""
    entries = _objective_entries(state)
    for entry in entries:
        if entry.get("id") != objective_id or entry.get("status") != "active":
            continue
        entry["status"] = "abandoned"
        entry["abandoned_reason"] = str(reason)[:200]
        entry["updated"] = round(float(now), 4)
        _store_objectives(state, entries)
        npc_life.remember_event(
            state, kind="event", content=f"Gave up on: {entry['title']} ({reason or 'moved on'}).",
            day=now, importance=0.45, valence=-0.3,
        )
        npc_life.trigger_emotion(state, "disappointment", 0.15, reason="an abandoned goal", now=now)
        return {"objective_id": objective_id, "status": "abandoned"}
    return {"objective_id": objective_id, "status": "missing"}


def active_objectives(state: Any, *, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    entries = [entry for entry in _objective_entries(state) if entry.get("status") == "active"]
    if kind is not None:
        entries = [entry for entry in entries if entry.get("kind") == kind]
    entries.sort(key=lambda entry: (-float(entry.get("priority", 0.5)), str(entry.get("id"))))
    return [dict(entry) for entry in entries]


def conflicting_objectives(state: Any) -> List[Dict[str, Any]]:
    """Groups of active goals that compete for the same target or resource."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for entry in active_objectives(state):
        target = str(entry.get("target") or "")
        if target:
            groups.setdefault(target, []).append(entry)
    return [
        {"target": target, "objective_ids": [entry["id"] for entry in group], "titles": [entry["title"] for entry in group]}
        for target, group in groups.items() if len(group) > 1
    ]


def resolve_objective_conflicts(state: Any, *, now: float = 0.0) -> Dict[str, Any]:
    """Highest priority wins; the rest are marked blocked instead of all pursued."""
    conflicts = conflicting_objectives(state)
    entries = _objective_entries(state)
    by_id = {str(entry.get("id")): entry for entry in entries}
    resolved: List[Dict[str, Any]] = []
    for conflict in conflicts:
        ordered = sorted(
            (by_id[oid] for oid in conflict["objective_ids"] if oid in by_id),
            key=lambda entry: (-float(entry.get("priority", 0.5)), str(entry.get("id"))),
        )
        if not ordered:
            continue
        winner = ordered[0]
        for loser in ordered[1:]:
            loser["blocked_by"] = winner["id"]
            loser["updated"] = round(float(now), 4)
            resolved.append({"objective": loser["id"], "blocked_by": winner["id"], "target": conflict["target"]})
    if resolved:
        _store_objectives(state, entries)
    return {"conflicts": conflicts, "resolved": resolved}


def review_objectives(state: Any, *, now: float = 0.0, stale_days: float = 30.0) -> List[Dict[str, Any]]:
    """Abandon goals that stopped moving or stayed blocked for too long."""
    dropped: List[Dict[str, Any]] = []
    for entry in active_objectives(state):
        age = float(now) - float(entry.get("updated", entry.get("created", now)))
        if float(entry.get("progress", 0.0)) <= 0.0 and age >= stale_days:
            dropped.append(abandon_objective(state, str(entry["id"]), reason="it stopped mattering", now=now))
        elif entry.get("blocked_by") and age >= stale_days / 3.0:
            dropped.append(abandon_objective(state, str(entry["id"]), reason="blocked for too long", now=now))
    return dropped


def assess_risk(state: Any, action: str, *, stakes: float = 0.5, now: float = 0.0) -> Dict[str, Any]:
    """Estimate the risk of an action against this NPC's appetite for it."""
    p = state.personality or {}
    emotions = state.emotions or {}
    query = _tokens(action)
    failures = 0
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        if float(memory.get("valence", 0.0)) < -0.3 and query & _tokens(str(memory.get("content", ""))):
            failures += 1
    risk = npc_life.clamp(float(stakes) * (0.55 + 0.10 * min(5, failures)))
    appetite = npc_life.clamp(
        0.45 * float(p.get("risk_tolerance", 0.5))
        + 0.20 * float(p.get("confidence", 0.5))
        + 0.15 * float(p.get("ambition", 0.5))
        - 0.20 * float(emotions.get("anxiety", 0.0))
        - 0.10 * float(emotions.get("fear", 0.0))
        + 0.10 * npc_life.clamp(float(state.mood or 0.0), -1.0, 1.0)
    )
    return {
        "action": action, "risk": round(risk, 4), "appetite": round(appetite, 4),
        "proceed": bool(appetite >= risk * 0.8), "past_failures": failures,
    }


def assess_opportunity(state: Any, opportunity: Dict[str, Any], *, now: float = 0.0) -> Dict[str, Any]:
    """Weigh an opportunity by value, goal relevance, curiosity and risk."""
    title = str(opportunity.get("title") or opportunity.get("kind") or "opportunity")
    value = npc_life.clamp(float(opportunity.get("value", 0.5)))
    stakes = npc_life.clamp(float(opportunity.get("stakes", 0.3)))
    risk = assess_risk(state, title, stakes=stakes, now=now)
    query = _tokens(title)
    match = 0.0
    for objective in active_objectives(state):
        if query & _tokens(f"{objective.get('title', '')} {objective.get('target', '')}"):
            match = max(match, float(objective.get("priority", 0.5)))
    curiosity = float((state.personality or {}).get("curiosity", 0.5))
    score = value * (0.6 + 0.4 * match) * (0.7 + 0.3 * curiosity) - 0.3 * risk["risk"]
    return {
        "opportunity": title, "value": round(value, 4), "goal_match": round(match, 4),
        "score": round(score, 4), "pursue": bool(score > 0.1 and risk["proceed"]), "risk": risk,
    }


# ── Intentions: remembering where you were going ───────────────────────

def remember_intention(
    state: Any,
    *,
    activity: str,
    place: str,
    until: Optional[float] = None,
    reason: str = "",
    now: float = 0.0,
) -> Dict[str, Any]:
    routine = dict(state.routine or {})
    routine["intention"] = {
        "activity": str(activity),
        "place": str(place),
        "until": None if until is None else round(float(until), 4),
        "reason": str(reason)[:200],
        "saved": round(float(now), 4),
    }
    state.routine = routine
    return dict(routine["intention"])


def current_intention(state: Any) -> Optional[Dict[str, Any]]:
    intention = (state.routine or {}).get("intention")
    return dict(intention) if isinstance(intention, dict) else None


def clear_intention(state: Any) -> Optional[Dict[str, Any]]:
    routine = dict(state.routine or {})
    intention = routine.pop("intention", None)
    state.routine = routine
    return dict(intention) if isinstance(intention, dict) else None


def interrupt_activity(
    state: Any,
    *,
    now: float,
    reason: str = "",
    reaction: Optional[str] = None,
    place: Optional[str] = None,
) -> Dict[str, Any]:
    """Pause what the NPC was doing, saving it so it can be resumed."""
    previous = {
        "activity": str(state.current_activity or "idle"),
        "place": str(state.current_place or "home"),
    }
    intention = remember_intention(
        state, activity=previous["activity"], place=previous["place"],
        until=float(state.activity_until or now), reason=reason, now=now,
    )
    if reaction is not None:
        state.current_activity = str(reaction)
        state.current_place = str(place or npc_life._default_place(state, reaction))
        state.activity_started_at = float(now)
        state.activity_until = round(float(now) + npc_life._activity_duration(reaction, state.personality or {}) / 24.0, 4)
    return {"interrupted": previous, "intention": intention, "reaction": reaction}


def resume_intention(state: Any, *, now: float) -> Dict[str, Any]:
    """Return to the saved plan after an interruption, if it is still feasible."""
    intention = current_intention(state)
    if intention is None:
        return {"resumed": False, "reason": "no saved intention"}
    hour = npc_life.hour_of(now)
    place = str(intention.get("place") or "home")
    if place != "home" and not npc_life._place_available(place, hour):
        return {"resumed": False, "reason": f"{place} is closed"}
    activity = str(intention.get("activity") or "idle")
    state.current_activity = activity
    state.current_place = place
    state.activity_started_at = float(now)
    state.activity_until = round(float(now) + npc_life._activity_duration(activity, state.personality or {}) / 24.0, 4)
    clear_intention(state)
    history = list(state.history or [])
    history.append({"day": round(float(now), 3), "kind": "intention_resumed", "activity": activity, "place": place})
    state.history = history[-npc_life.MAX_LIFE_HISTORY:]
    return {"resumed": True, "activity": activity, "place": place}


# ── Memory helpers for specific kinds of remembering ────────────────────

def remember_location_visit(state: Any, place: str, *, now: float, note: str = "") -> Dict[str, Any]:
    """Location-based memory: what this place means to this NPC."""
    return npc_life.remember_event(
        state, kind="location", content=note or f"Spent time at the {place}.",
        day=now, subject=str(place), importance=0.3,
    )


def make_promise(state: Any, *, to_id: str, what: str, due: Optional[float] = None, now: float) -> Dict[str, Any]:
    """Store a promise as a tracked goal plus a social memory."""
    result = set_objective(
        state, f"Keep my promise to {to_id}: {what}", kind="promise",
        target=str(to_id), priority=0.7, now=now, reason="a promise",
    )
    objective = result["objective"]
    if due is not None:
        objective = _update_objective(state, objective["id"], due=round(float(due), 4))
    npc_life.remember_event(
        state, kind="social", content=f"Promised {to_id}: {what}", day=now,
        subject=str(to_id), participants=[str(to_id)], importance=0.6,
        valence=0.3, shareable=False,
    )
    return {"objective": objective, "due": None if due is None else round(float(due), 4)}


def settle_promise(state: Any, promise_id: str, *, kept: bool, now: float, note: str = "") -> Dict[str, Any]:
    """Mark a promise kept or broken and let the relationship feel it."""
    entry = _update_objective(
        state, promise_id, status="done" if kept else "abandoned",
        outcome="kept" if kept else "broken", updated=round(float(now), 4),
    )
    if not entry:
        return {"promise_id": promise_id, "settled": False}
    other = str(entry.get("target", ""))
    if other:
        npc_life.apply_social_event(state, other, "promise_kept" if kept else "promise_broken", now=now)
    npc_life.trigger_emotion(
        state, "confidence" if kept else "disappointment",
        0.2 if kept else 0.3, reason="a promise kept" if kept else "a broken promise", now=now,
    )
    npc_life.remember_event(
        state, kind="social",
        content=f"{'Kept' if kept else 'Broke'} my promise to {other}: {note or entry.get('title', '')}",
        day=now, subject=other, participants=[other] if other else (),
        importance=0.6, valence=0.4 if kept else -0.5,
    )
    return {"promise_id": promise_id, "settled": True, "kept": kept, "to": other}


def open_promises(state: Any, *, other_id: Optional[str] = None) -> List[Dict[str, Any]]:
    promises = active_objectives(state, kind="promise")
    if other_id is not None:
        promises = [entry for entry in promises if entry.get("target") == str(other_id)]
    return promises


def remember_player_decision(
    state: Any,
    *,
    player_id: str,
    decision: str,
    outcome: str = "",
    now: float,
) -> Dict[str, Any]:
    """Remember a choice the player made so later dialogue can reference it."""
    valence = 0.3 if outcome in ("good", "kept", "helped") else (-0.3 if outcome in ("bad", "broken", "harmed") else 0.0)
    result = npc_life.remember_event(
        state, kind="interaction",
        content=f"The player decided: {decision}" + (f" ({outcome})" if outcome else ""),
        day=now, subject=str(player_id), participants=[str(player_id)],
        importance=0.5, valence=valence, shareable=False,
    )
    memories = [memory for memory in (state.memories or []) if isinstance(memory, dict)]
    for memory in memories:
        if memory.get("id") == result["memory_id"]:
            memory["player_decision"] = {
                "player": str(player_id), "decision": str(decision)[:200],
                "outcome": str(outcome), "day": round(float(now), 4),
            }
    state.memories = memories
    return result


def recall_player_decisions(state: Any, *, player_id: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        record = memory.get("player_decision")
        if not isinstance(record, dict):
            continue
        if player_id is not None and record.get("player") != str(player_id):
            continue
        entries.append(dict(record))
    entries.sort(key=lambda record: -float(record.get("day", 0.0)))
    return entries[: max(0, int(limit))]


def remember_friend_event(
    state: Any,
    *,
    friend_id: str,
    what: str,
    now: float,
    valence: float = 0.3,
) -> Dict[str, Any]:
    """Events involving friends matter more the closer the friendship is."""
    record = (state.relationships or {}).get(friend_id)
    affection = float(record.get("affection", 0.1)) if isinstance(record, dict) else 0.1
    return npc_life.remember_event(
        state, kind="social", content=f"{what} ({friend_id})", day=now,
        subject=str(friend_id), participants=[str(friend_id)],
        importance=round(0.35 + 0.4 * affection, 4), valence=valence, shareable=True,
    )


# ── Memory and goal influences on decisions ────────────────────────────

def _objective_bias(state: Any, activity: str, place: str) -> float:
    query = _tokens(f"{activity} {place}")
    total = 0.0
    for objective in active_objectives(state):
        if query & _tokens(f"{objective.get('title', '')} {objective.get('target', '')} {objective.get('kind', '')}"):
            total += 0.2 * float(objective.get("priority", 0.5))
    return round(min(0.4, total), 4)


def _memory_bias(state: Any, activity: str, now: float) -> float:
    hits = npc_life.recall(state, activity, now=now, limit=2)
    if not hits:
        return 0.0
    total = sum(float(hit.get("valence", 0.0)) * float(hit.get("importance", 0.0)) for hit in hits)
    return round(npc_life.clamp(total * 0.15, -0.2, 0.2), 4)


