"""NPC 2.0 event sourcing, snapshots, budgets and simulation monitoring.

Split out of npc_runtime to keep modules focused; depends on the runtime
primitives and never the other way around.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

from .. import database
from . import life as npc_life
from . import runtime as npc_runtime

MAX_RUNTIME_EVENTS = 50
MAX_CACHE_ENTRIES = 20
DEFAULT_AI_BUDGET = 20

# ── Event-driven updates ──────────────────────────────────────────────

def publish_event(state: Any, event: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """Append an immutable event to the NPC's runtime stream."""
    runtime = dict(state.runtime or {})
    events = [dict(entry) for entry in (runtime.get("events") or []) if isinstance(entry, dict)]
    sequence = int(runtime.get("event_sequence", 0)) + 1
    record = {
        "seq": sequence, "day": round(float(now), 4),
        "type": str(event.get("type") or "event"),
        "payload": dict(event.get("payload") or {}),
        "source": str(event.get("source") or ""),
    }
    events.append(record)
    runtime["events"] = events[-MAX_RUNTIME_EVENTS:]
    runtime["event_sequence"] = sequence
    state.runtime = runtime
    return record


def consume_events(state: Any, *, since: int = 0, limit: int = 20) -> List[Dict[str, Any]]:
    events = [
        dict(entry) for entry in ((state.runtime or {}).get("events") or [])
        if isinstance(entry, dict) and int(entry.get("seq", 0)) > int(since)
    ]
    events.sort(key=lambda entry: int(entry["seq"]))
    return events[: max(0, int(limit))]


def apply_pending_events(
    state: Any,
    *,
    handlers: Dict[str, Callable[[Any, Dict[str, Any]], Any]],
    since: int = 0,
) -> Dict[str, Any]:
    """Apply the event stream to subsystems through registered handlers."""
    applied: List[Dict[str, Any]] = []
    skipped: List[int] = []
    for event in consume_events(state, since=since):
        handler = handlers.get(str(event["type"]))
        if handler is None:
            skipped.append(int(event["seq"]))
            continue
        result = handler(state, event["payload"])
        applied.append({"seq": event["seq"], "type": event["type"], "result": result})
    return {"applied": applied, "skipped": skipped}


# ── Developer tooling: snapshots, budgets, caching, limits ────────────

SNAPSHOT_FIELDS = (
    "needs", "emotions", "mood", "relationships", "memories", "routine", "objectives",
    "history", "career", "finances", "housing", "family", "education", "reputation",
    "story", "movement", "current_activity", "current_place", "activity_started_at",
    "activity_until", "last_decision", "decision_cooldowns", "simulated_until", "version",
)


def snapshot_state(state: Any) -> Dict[str, Any]:
    """A restorable copy of everything the simulation depends on."""
    snapshot: Dict[str, Any] = {"npc_id": str(state.npc_id), "day": round(float(state.simulated_until or 0.0), 4)}
    for field in SNAPSHOT_FIELDS:
        value = getattr(state, field, None)
        if isinstance(value, dict):
            snapshot[field] = {key: (list(item) if isinstance(item, list) else item) for key, item in value.items()}
        elif isinstance(value, list):
            snapshot[field] = [dict(item) if isinstance(item, dict) else item for item in value]
        else:
            snapshot[field] = value
    return snapshot


def restore_snapshot(state: Any, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Restore a snapshot only if it is not older than the live state."""
    current = int(state.version or 0)
    saved = int(snapshot.get("version", 0))
    if saved < current:
        return {"restored": False, "reason": "snapshot-is-older", "current": current, "snapshot": saved}
    for field in SNAPSHOT_FIELDS:
        if field in snapshot:
            setattr(state, field, snapshot[field])
    return {"restored": True, "version": int(state.version or 0)}


def event_history(state: Any, *, since: int = 0) -> List[Dict[str, Any]]:
    return consume_events(state, since=since, limit=MAX_RUNTIME_EVENTS)


def replay_from_snapshot(snapshot: Dict[str, Any], events: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Reconstruct the past from a snapshot plus the event log (no live mutation)."""
    view = {field: snapshot.get(field) for field in SNAPSHOT_FIELDS}
    applied = 0
    for event in events:
        payload = event.get("payload") or {}
        kind = str(event.get("type"))
        if kind == "activity" and payload.get("activity"):
            view["current_activity"] = payload["activity"]
            view["current_place"] = payload.get("place", view.get("current_place"))
        elif kind == "mood" and payload.get("mood") is not None:
            view["mood"] = float(payload["mood"])
        elif kind == "relationship" and payload.get("other_id"):
            relationships = dict(view.get("relationships") or {})
            relationships[payload["other_id"]] = {
                "kind": payload.get("kind", "acquaintance"),
                "trust": float(payload.get("trust", 0.3)),
                "respect": float(payload.get("respect", 0.3)),
                "affection": float(payload.get("affection", 0.2)),
            }
            view["relationships"] = relationships
        elif kind == "version" and payload.get("version") is not None:
            view["version"] = int(payload["version"])
        else:
            continue
        applied += 1
    return {"view": view, "applied": applied, "skipped": len(events) - applied}


def measure(state: Any, name: str, action: Callable[[], Any]) -> Dict[str, Any]:
    """Run an action and record how long it took as a runtime metric."""
    started = time.perf_counter()
    result = action()
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
    runtime = dict(state.runtime or {})
    metrics = dict(runtime.get("metrics") or {})
    timings = dict(metrics.get("timings") or {})
    history = list(timings.get(name) or [])
    history.append(elapsed_ms)
    timings[name] = history[-20:]
    metrics["timings"] = timings
    runtime["metrics"] = metrics
    state.runtime = runtime
    return {"name": name, "elapsed_ms": elapsed_ms, "result": result}


def ai_budget(state: Any, *, now: float, limit: int = DEFAULT_AI_BUDGET) -> Dict[str, Any]:
    """Per-day budget for expensive AI calls."""
    runtime = dict(state.runtime or {})
    budget = dict(runtime.get("ai_budget") or {})
    day = int(now)
    if int(budget.get("day", -1)) != day:
        budget = {"day": day, "used": 0, "limit": max(1, int(limit))}
        runtime["ai_budget"] = budget
        state.runtime = runtime
    remaining = max(0, int(budget["limit"]) - int(budget["used"]))
    return {"day": day, "used": int(budget["used"]), "limit": int(budget["limit"]), "remaining": remaining}


def consume_ai_budget(state: Any, *, now: float, cost: int = 1, limit: int = DEFAULT_AI_BUDGET) -> Dict[str, Any]:
    status = ai_budget(state, now=now, limit=limit)
    if status["remaining"] < int(cost):
        return {**status, "allowed": False, "reason": "budget-exhausted"}
    runtime = dict(state.runtime or {})
    budget = dict(runtime.get("ai_budget") or {})
    budget["used"] = int(budget.get("used", 0)) + int(cost)
    runtime["ai_budget"] = budget
    state.runtime = runtime
    return {**status, "used": budget["used"], "remaining": status["remaining"] - int(cost), "allowed": True}


def cache_set(state: Any, key: str, value: Any, *, now: float, ttl_days: float = 1.0) -> Dict[str, Any]:
    runtime = dict(state.runtime or {})
    cache = dict(runtime.get("cache") or {})
    cache[str(key)] = {"value": value, "expires": round(float(now) + max(0.0, float(ttl_days)), 4)}
    ordered = sorted(cache.items(), key=lambda item: float(item[1].get("expires", 0.0)))
    runtime["cache"] = dict(ordered[-MAX_CACHE_ENTRIES:])
    state.runtime = runtime
    return {"cached": True, "key": key, "entries": len(runtime["cache"])}


def cache_get(state: Any, key: str, *, now: float) -> Dict[str, Any]:
    cache = dict((state.runtime or {}).get("cache") or {})
    entry = cache.get(str(key))
    if not isinstance(entry, dict) or float(entry.get("expires", 0.0)) <= float(now):
        return {"hit": False, "key": key, "value": None}
    return {"hit": True, "key": key, "value": entry.get("value")}


def rate_limit(
    state: Any,
    name: str,
    *,
    now: Optional[float] = None,
    limit: int = 5,
    window_seconds: float = 60.0,
) -> Dict[str, Any]:
    """A small fixed-window limiter for expensive or spammy operations."""
    moment = npc_runtime._epoch(now)
    runtime = dict(state.runtime or {})
    buckets = dict(runtime.get("rate_limits") or {})
    bucket = dict(buckets.get(str(name)) or {})
    if moment - float(bucket.get("window_start", 0.0)) >= float(window_seconds):
        bucket = {"window_start": moment, "count": 0}
    allowed = int(bucket.get("count", 0)) < int(limit)
    if allowed:
        bucket["count"] = int(bucket.get("count", 0)) + 1
    buckets[str(name)] = bucket
    runtime["rate_limits"] = buckets
    state.runtime = runtime
    return {
        "allowed": allowed, "name": name, "count": bucket["count"], "limit": int(limit),
        "reset_in": round(max(0.0, float(window_seconds) - (moment - float(bucket["window_start"]))), 3),
    }


def inspect_schedule(state: Any, *, now: float, hours: float = 24.0) -> Dict[str, Any]:
    """Upcoming routine segments for debugging a day plan."""
    upcoming: List[Dict[str, Any]] = []
    step = 1.0
    moment = float(now)
    end = float(now) + max(1.0, float(hours)) / 24.0
    previous = None
    while moment <= end:
        segment = npc_life.routine_at(state, moment)
        key = (segment["activity"], segment["place"], segment["day_kind"])
        if key != previous:
            upcoming.append({"day": round(moment, 3), "hour": round(npc_life.hour_of(moment), 2), **segment})
            previous = key
        moment += step / 24.0
    return {"npc_id": str(state.npc_id), "segments": upcoming}


def health_report(db: Any, *, now: float) -> Dict[str, Any]:
    """One monitoring payload across every NPC row."""
    rows = db.query(database.NpcLifeState).all()
    stuck = [report for row in rows if (report := npc_runtime.detect_stuck(row, now=now))["stuck"]]
    duplicates = npc_runtime.detect_duplicates(db)
    leases = [npc_runtime.lease_status(db, str(row.npc_id), now=now) for row in rows if row.sim_owner]
    return {
        "npcs": len(rows), "stuck": stuck, "duplicates": duplicates,
        "active_leases": [lease for lease in leases if lease["active"]],
        "healthy": not stuck and not duplicates,
    }


def consistency_check(states: Sequence[Any]) -> Dict[str, Any]:
    """Detect divergent copies of the same NPC across sessions/gateways."""
    seen: Dict[str, List[Dict[str, Any]]] = {}
    for state in states:
        signature = hashlib.sha256(str({
            "version": int(state.version or 0),
            "activity": state.current_activity,
            "place": state.current_place,
            "mood": round(float(state.mood or 0.0), 4),
        }).encode("utf-8")).hexdigest()[:16]
        seen.setdefault(str(state.npc_id), []).append({"signature": signature, "version": int(state.version or 0)})
    divergent = [
        {"npc_id": npc_id, "copies": copies}
        for npc_id, copies in sorted(seen.items())
        if len({copy["signature"] for copy in copies}) > 1
    ]
    return {"checked": len(states), "divergent": divergent, "consistent": not divergent}


def load_test(
    states: Sequence[Any],
    *,
    now: float,
    budget: int = 8,
    rounds: int = 3,
    daily_hook: Optional[Callable[[Any, float], None]] = None,
) -> Dict[str, Any]:
    """Run repeated bounded simulation ticks and summarise the cost."""
    started = time.perf_counter()
    totals: Dict[str, Any] = {"rounds": [], "steps": 0}
    for index in range(max(1, int(rounds))):
        outcome = npc_runtime.simulate_batch(
            states, now=float(now) + index / 24.0, budget=budget, daily_hook=daily_hook,
        )
        totals["steps"] += int(outcome["total_steps"])
        totals["rounds"].append({"round": index, "selected": len(outcome["selected"]), "steps": outcome["total_steps"]})
    elapsed = round(time.perf_counter() - started, 4)
    return {
        **totals, "npcs": len(states), "elapsed_seconds": elapsed,
        "steps_per_second": round(totals["steps"] / elapsed, 3) if elapsed > 0 else None,
    }


