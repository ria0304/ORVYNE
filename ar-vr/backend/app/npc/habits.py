"""NPC 2.0 personal habits and routine evolution.

Focused part of the life simulation; imports the core primitives it needs and
is imported lazily by life.py to keep the module graph acyclic.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from . import life as npc_life

MAX_HABITS = 16
MAX_ROUTINE_CHANGES = 20


# ── Habits and routine evolution ───────────────────────────────────────

def _habit_entries(state: Any) -> List[Dict[str, Any]]:
    return [entry for entry in ((state.routine or {}).get("habits") or []) if isinstance(entry, dict)]


def _store_habits(state: Any, habits: Sequence[Dict[str, Any]]) -> None:
    routine = dict(state.routine or {})
    routine["habits"] = [dict(entry) for entry in habits][-MAX_HABITS:]
    state.routine = routine


def record_habit(state: Any, activity: str, *, hour: float, place: str = "", now: float = 0.0, amount: float = 0.08) -> Dict[str, Any]:
    """Strengthen the habit for doing ``activity`` around this hour."""
    habits = _habit_entries(state)
    bucket = int(float(hour)) % 24
    entry = next(
        (item for item in habits if item.get("activity") == activity and int(item.get("hour", -1)) == bucket),
        None,
    )
    if entry is None:
        entry = {
            "activity": activity, "hour": bucket, "place": place, "strength": 0.0,
            "occurrences": 0, "formed": round(float(now), 4), "last": round(float(now), 4),
        }
        habits.append(entry)
    entry["strength"] = round(npc_life.clamp(float(entry["strength"]) + float(amount) * (1.0 - float(entry["strength"]))), 4)
    entry["occurrences"] = int(entry.get("occurrences", 0)) + 1
    entry["last"] = round(float(now), 4)
    if place:
        entry["place"] = place
    _store_habits(state, habits)
    return dict(entry)


def habit_strength(state: Any, activity: str, hour: float) -> float:
    """How strongly this NPC habitually does ``activity`` at this hour."""
    bucket = int(float(hour)) % 24
    best = 0.0
    for entry in _habit_entries(state):
        if entry.get("activity") != activity:
            continue
        recorded = int(entry.get("hour", 0))
        distance = min((bucket - recorded) % 24, (recorded - bucket) % 24)
        proximity = 1.0 if distance == 0 else max(0.0, 1.0 - distance / 3.0)
        best = max(best, float(entry.get("strength", 0.0)) * proximity)
    return round(best, 4)


def decay_habits(state: Any, *, days: float = 1.0, now: float = 0.0) -> int:
    kept: List[Dict[str, Any]] = []
    for entry in _habit_entries(state):
        idle = max(0.0, float(now) - float(entry.get("last", now)))
        strength = float(entry.get("strength", 0.0)) - (0.02 * days if idle >= 2.0 else 0.0)
        if strength >= 0.05:
            kept.append({**entry, "strength": round(strength, 4)})
    _store_habits(state, kept)
    return len(kept)


def drop_habit(state: Any, activity: str) -> bool:
    habits = _habit_entries(state)
    kept = [entry for entry in habits if entry.get("activity") != activity]
    _store_habits(state, kept)
    return len(kept) != len(habits)


def _merge_plan(plan: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    for segment in sorted(plan, key=lambda item: float(item.get("from", 0.0))):
        if (
            merged
            and merged[-1]["activity"] == segment["activity"]
            and merged[-1]["place"] == segment["place"]
            and float(merged[-1]["to"]) == float(segment["from"])
        ):
            merged[-1]["to"] = segment["to"]
        else:
            merged.append(dict(segment))
    return merged


def evolve_routine(
    state: Any,
    *,
    activity: str,
    place: str,
    from_hour: float,
    to_hour: float,
    days: Sequence[str] = ("weekday",),
    reason: str = "",
    now: float = 0.0,
) -> Dict[str, Any]:
    """Replace a time window in the routine: a new job, hobby or social group."""
    if float(to_hour) <= float(from_hour):
        return {"changed": [], "reason": "empty window"}
    routine = dict(state.routine or {})
    changed: List[str] = []
    for day in days:
        plan = list(routine.get(day) or [])
        if not plan:
            continue
        rebuilt: List[Dict[str, Any]] = []
        for segment in plan:
            start, end = float(segment["from"]), float(segment["to"])
            if end <= from_hour or start >= to_hour:
                rebuilt.append(dict(segment))
                continue
            if start < from_hour:
                rebuilt.append({**segment, "to": from_hour})
            if end > to_hour:
                rebuilt.append({**segment, "from": to_hour})
        rebuilt.append({"from": round(float(from_hour), 2), "to": round(float(to_hour), 2), "activity": activity, "place": place})
        routine[day] = _merge_plan(rebuilt)
        changed.append(day)
    if not changed:
        return {"changed": [], "reason": "no routine days matched"}
    changes = list(routine.get("changes") or [])
    changes.append({
        "day": round(float(now), 4), "kind": "develop", "activity": activity, "place": place,
        "window": [round(float(from_hour), 2), round(float(to_hour), 2)], "days": changed,
        "reason": str(reason)[:200],
    })
    routine["changes"] = changes[-MAX_ROUTINE_CHANGES:]
    state.routine = routine
    npc_life.remember_event(
        state, kind="event", content=f"My routine changed: {reason or activity}.",
        day=now, importance=0.5, valence=0.2,
    )
    return {"changed": changed, "routine_changes": len(routine["changes"])}


def abandon_routine(state: Any, activity: str, *, now: float = 0.0, reason: str = "") -> Dict[str, Any]:
    """Retire an old routine entirely and forget the matching habit."""
    routine = dict(state.routine or {})
    touched = 0
    for day in ("weekday", "weekend", "holiday"):
        plan: List[Dict[str, Any]] = []
        for segment in routine.get(day) or []:
            if segment.get("activity") == activity:
                plan.append({**segment, "activity": "leisure", "place": "home"})
                touched += 1
            else:
                plan.append(dict(segment))
        routine[day] = _merge_plan(plan)
    if touched == 0:
        return {"abandoned": False, "reason": "no such routine"}
    changes = list(routine.get("changes") or [])
    changes.append({"day": round(float(now), 4), "kind": "abandon", "activity": activity, "reason": str(reason)[:200]})
    routine["changes"] = changes[-MAX_ROUTINE_CHANGES:]
    state.routine = routine
    dropped_habit = drop_habit(state, activity)
    npc_life.remember_event(
        state, kind="event", content=f"I stopped my old routine: {activity} ({reason or 'time to move on'}).",
        day=now, importance=0.5, valence=-0.1,
    )
    return {"abandoned": True, "segments": touched, "habit_dropped": dropped_habit}


