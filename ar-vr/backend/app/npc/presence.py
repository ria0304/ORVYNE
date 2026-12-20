"""NPC 2.0 multi-gateway presence, handoff and conflict resolution.

Split out of npc_runtime to keep modules focused; depends on the runtime
primitives and never the other way around.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

from ..npc import life as npc_life, runtime as npc_runtime

# ── Multi-gateway presence, handoff and conflict resolution ───────────

def presence_update(
    state: Any,
    gateway_id: str,
    *,
    now: Optional[float] = None,
    region: str = "",
    ttl: float = 60.0,
) -> Dict[str, Any]:
    """Record that a gateway is currently serving this NPC."""
    moment = npc_runtime._epoch(now)
    runtime = dict(state.runtime or {})
    gateways = {
        str(key): dict(value) for key, value in (runtime.get("gateways") or {}).items()
        if isinstance(value, dict) and float(value.get("until", 0.0)) > moment
    }
    gateways[str(gateway_id)] = {
        "seen": round(moment, 3), "until": round(moment + max(1.0, float(ttl)), 3),
        "region": str(region),
    }
    runtime["gateways"] = gateways
    state.runtime = runtime
    return {"gateway": gateway_id, "present": True, "gateways": sorted(gateways)}


def presence_list(state: Any, *, now: Optional[float] = None) -> List[Dict[str, Any]]:
    moment = npc_runtime._epoch(now)
    entries = []
    for gateway, record in ((state.runtime or {}).get("gateways") or {}).items():
        if not isinstance(record, dict) or float(record.get("until", 0.0)) <= moment:
            continue
        entries.append({"gateway": gateway, **record})
    entries.sort(key=lambda entry: str(entry["gateway"]))
    return entries


def handoff_npc(
    db: Any,
    npc_id: str,
    *,
    from_gateway: str,
    to_gateway: str,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Move simulation ownership from one gateway to another exactly once."""
    status = npc_runtime.lease_status(db, npc_id, now=now)
    if status["owner"] != from_gateway:
        return {"handed_off": False, "reason": "not-the-owner", "owner": status["owner"]}
    released = npc_runtime.release_lease(db, npc_id, from_gateway)
    acquired = npc_runtime.acquire_lease(db, npc_id, to_gateway, now=now)
    return {
        "handed_off": bool(released["released"] and acquired["acquired"]),
        "from": from_gateway, "to": to_gateway, "lease": acquired,
    }


def region_of(place: str) -> str:
    """Coarse region grouping used for cross-region handoff planning."""
    value = str(place or "").lower()
    if value in ("outer_market", "hill_home", "riverside"):
        return "outer"
    if value in ("market", "plaza", "lane"):
        return "centre"
    return "inner"


def handoff_region(state: Any, destination: str, *, now: float) -> Dict[str, Any]:
    """Record a region crossing so the owning gateway can be chosen by region."""
    current = region_of(str(state.current_place or "home"))
    target = region_of(str(destination))
    crossing = current != target
    if crossing:
        runtime = dict(state.runtime or {})
        history = list(runtime.get("region_history") or [])
        history.append({"day": round(float(now), 3), "from": current, "to": target, "destination": destination})
        runtime["region_history"] = history[-20:]
        state.runtime = runtime
        npc_life.remember_event(
            state, kind="location", content=f"Travelling from the {current} area to the {target} area.",
            day=now, importance=0.3,
        )
    return {"crossing": crossing, "from": current, "to": target, "destination": destination}


def resolve_state_conflict(local: Any, remote: Any) -> Dict[str, Any]:
    """Decide which copy of an NPC is authoritative after a partition.

    Version wins; if versions tie, the further simulated copy wins; if those
    tie too, the lexicographically smaller gateway snapshot is chosen so every
    gateway reaches the same answer.
    """
    local_version = int(local.get("version", 0))
    remote_version = int(remote.get("version", 0))
    if local_version != remote_version:
        winner = "local" if local_version > remote_version else "remote"
        reason = "version"
    else:
        local_time = float(local.get("simulated_until", 0.0))
        remote_time = float(remote.get("simulated_until", 0.0))
        if local_time != remote_time:
            winner = "local" if local_time > remote_time else "remote"
            reason = "simulated_until"
        else:
            winner = "local" if str(local) <= str(remote) else "remote"
            reason = "stable-tiebreak"
    return {"winner": winner, "reason": reason, "version": max(local_version, remote_version)}


def merge_states(local: Any, remote: Any) -> Dict[str, Any]:
    """Merge two NPC views: memory and relationships are unioned, not lost."""
    conflict = resolve_state_conflict(local, remote)
    authoritative = local if conflict["winner"] == "local" else remote
    other = remote if conflict["winner"] == "local" else local
    memories: Dict[str, Dict[str, Any]] = {}
    for source in (other, authoritative):
        for memory in source.get("memories") or []:
            if isinstance(memory, dict) and memory.get("id"):
                memories[str(memory["id"])] = dict(memory)
    relationships: Dict[str, Dict[str, Any]] = {}
    for source in (other, authoritative):
        for other_id, record in (source.get("relationships") or {}).items():
            if not isinstance(record, dict):
                continue
            existing = relationships.get(other_id)
            if existing is None:
                relationships[other_id] = dict(record)
                continue
            merged = dict(existing)
            for key in ("trust", "respect", "affection"):
                if key in existing or key in record:
                    merged[key] = round(max(float(existing.get(key, 0.0)), float(record.get(key, 0.0))), 4)
            merged["interactions"] = max(int(existing.get("interactions", 0)), int(record.get("interactions", 0)))
            merged["kind"] = str(record.get("kind") or existing.get("kind") or "stranger")
            relationships[other_id] = merged
    history = list(other.get("history") or []) + list(authoritative.get("history") or [])
    return {
        "conflict": conflict,
        "version": int(authoritative.get("version", 0)),
        "simulated_until": float(authoritative.get("simulated_until", 0.0)),
        "current_activity": authoritative.get("current_activity"),
        "current_place": authoritative.get("current_place"),
        "memories": list(memories.values()),
        "relationships": relationships,
        "history": history[-npc_life.MAX_LIFE_HISTORY:],
    }


def sync_movement(primary: Any, replica: Any) -> Dict[str, Any]:
    """Copy the authoritative movement state to another gateway view."""
    replica.movement = dict(primary.movement or {})
    replica.current_place = primary.current_place
    replica.current_activity = primary.current_activity
    replica.activity_started_at = primary.activity_started_at
    replica.activity_until = primary.activity_until
    return {
        "synced": True, "npc_id": str(primary.npc_id),
        "place": primary.current_place, "journey": (primary.movement or {}).get("journey") is not None,
    }


def recover_simulation(
    db: Any,
    npc_id: str,
    gateway_id: str,
    *,
    game_time: float,
    now: Optional[float] = None,
    weather: str = "clear",
    daily_hook: Optional[Callable[[Any, float], None]] = None,
) -> Dict[str, Any]:
    """Take over after a crash: clear a stale lease, then simulate the gap."""
    status = npc_runtime.lease_status(db, npc_id, now=now)
    if status["active"] and status["owner"] != gateway_id:
        return {"recovered": False, "reason": "lease-active", "owner": status["owner"]}
    if status["owner"] and status["owner"] != gateway_id:
        npc_runtime.release_lease(db, npc_id, str(status["owner"]))
    outcome = npc_runtime.simulate_with_lease(
        db, npc_id, gateway_id, game_time=game_time, now=now, weather=weather, daily_hook=daily_hook,
    )
    return {"recovered": True, "stale_owner": status["owner"], **outcome}


