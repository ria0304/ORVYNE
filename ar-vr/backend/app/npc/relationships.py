"""NPC relationship graph: trust, respect, affection and their history.

Relationships are directional per NPC and decay with neglect; kind is derived
from the numbers instead of being set by hand.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

from .primitives import clamp

MAX_RELATIONSHIP_HISTORY = 30
MAX_RELATIONSHIP_MILESTONES = 20

SOCIAL_EVENT_DELTAS: Dict[str, Tuple[float, float, float]] = {
    # (trust, respect, affection)
    "chat": (0.010, 0.005, 0.020),
    "help": (0.060, 0.080, 0.040),
    "gift": (0.020, 0.000, 0.070),
    "insult": (-0.120, -0.080, -0.100),
    "betrayal": (-0.350, -0.250, -0.300),
    "apology": (0.080, 0.030, 0.050),
    "promise_kept": (0.100, 0.080, 0.030),
    "promise_broken": (-0.180, -0.100, -0.080),
    "work_together": (0.040, 0.060, 0.010),
    "conflict": (-0.100, -0.060, -0.060),
    "reconcile": (0.100, 0.050, 0.080),
    "gossip": (0.010, 0.000, 0.010),
    "ignore": (-0.040, -0.010, -0.030),
}

RELATIONSHIP_TIERS: Tuple[Tuple[str, float, float], ...] = (
    ("close_friend", 0.70, 0.70),
    ("friend", 0.50, 0.45),
    ("acquaintance", 0.0, 0.0),
)


# ── Persistent milestones ───────────────────────────────────────────────
# Milestones are durable kind transitions that are recorded once per change,
# capped and decay-driven. They appear in the social network and provide
# long-term relationship memory beyond trust/respect/affection scores.
MAX_RELATIONSHIP_MILESTONES = 20

MILESTONE_KINDS: Tuple[str, ...] = (
    "first_chat",
    "first_gift",
    "first_help",
    "first_conflict",
    "reconciled",
    "estranged",
    "married",     # NPC-to-NPC only
    "partnership", # NPC-to-NPC only
    "business_partner",
)


def _add_milestone(
    record: Dict[str, Any],
    milestone_kind: str,
    now_epoch: float,
) -> Dict[str, Any]:
    """Add a milestone to a relationship record, capped and deduped."""
    milestones: List[Dict[str, Any]] = record.get("milestones", [])
    # Check for duplicate (same kind within 24h)
    day_ms = 86400.0
    for m in milestones:
        if m.get("kind") == milestone_kind:
            if now_epoch - float(m.get("at_epoch", 0)) < day_ms:
                return record  # Duplicate within 24h, skip
    # Add new milestone, capped
    milestones.append({
        "kind": milestone_kind,
        "at_epoch": now_epoch,
    })
    milestones = milestones[-MAX_RELATIONSHIP_MILESTONES:]
    record["milestones"] = milestones
    return record


def relationship_has_milestone(
    record: Dict[str, Any],
    milestone_kind: str,
    window_days: int = 30,
) -> bool:
    """Check if a relationship has a specific milestone within a window."""
    milestones: List[Dict[str, Any]] = record.get("milestones", [])
    now_epoch = time.time()
    for m in milestones:
        if m.get("kind") == milestone_kind:
            if now_epoch - float(m.get("at_epoch", 0)) <= window_days * 86400.0:
                return True
    return False


# ── Relationships ────────────────────────────────────────────────────────

def _new_relationship(*, entity_type: str = "npc", category: str = "social") -> Dict[str, Any]:
    return {
        "entity_type": entity_type,
        "category": category,
        "kind": "stranger",
        "trust": 0.30,
        "respect": 0.30,
        "affection": 0.20,
        "compatibility": 0.0,
        "interactions": 0,
        "last_interaction": None,
        "history": [],
        "milestones": [],
    }


def relationship_kind(record: Dict[str, Any]) -> str:
    trust = float(record.get("trust", 0.0))
    respect = float(record.get("respect", 0.0))
    affection = float(record.get("affection", 0.0))
    interactions = int(record.get("interactions", 0))
    if trust < 0.20 and affection < 0.15:
        return "enemy"
    if trust < 0.30 and affection < 0.25:
        return "rival"
    if respect >= 0.55 and affection < 0.20 and trust < 0.50:
        return "rival"
    for name, min_trust, min_affection in RELATIONSHIP_TIERS:
        if trust >= min_trust and affection >= min_affection:
            if name == "acquaintance" and interactions == 0:
                return "stranger"
            return name
    return "stranger"


def ensure_relationship(
    state: Any,
    other_id: str,
    *,
    entity_type: str = "npc",
    category: str = "social",
    other_personality: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    relationships = dict(state.relationships or {})
    record = relationships.get(other_id)
    if not isinstance(record, dict):
        record = _new_relationship(entity_type=entity_type, category=category)
        if other_personality is not None:
            record["compatibility"] = personality_compatibility(state.personality or {}, other_personality)
        relationships[other_id] = record
        state.relationships = relationships
    return record


def personality_compatibility(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    """Similarity in the traits that matter for getting along, in [-1, 1]."""
    keys = ("friendliness", "honesty", "empathy", "humour", "patience", "adaptability", "trustfulness")
    diffs = [abs(float(a.get(key, 0.5)) - float(b.get(key, 0.5))) for key in keys]
    similarity = 1.0 - (sum(diffs) / len(diffs))
    return round(clamp(2.0 * similarity - 1.0, -1.0, 1.0), 4)


def _record_milestone(record: Dict[str, Any], *, kind: str, now: float, event: str) -> None:
    """Keep durable kind transitions separate from the bounded event history."""
    if kind in ("stranger", "acquaintance"):
        return
    milestones = [entry for entry in (record.get("milestones") or []) if isinstance(entry, dict)]
    if milestones and str(milestones[-1].get("kind")) == kind:
        return
    milestones.append({
        "kind": kind, "day": round(float(now), 4), "event": str(event)[:80],
    })
    record["milestones"] = milestones[-MAX_RELATIONSHIP_MILESTONES:]


def apply_social_event(
    state: Any,
    other_id: str,
    event: str,
    *,
    magnitude: float = 1.0,
    now: float = 0.0,
    note: str = "",
    entity_type: str = "npc",
    other_personality: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Apply one social event to a relationship and recompute its kind."""
    record = dict(ensure_relationship(
        state, other_id, entity_type=entity_type, other_personality=other_personality,
    ))
    deltas = SOCIAL_EVENT_DELTAS.get(event, (0.0, 0.0, 0.0))
    p = state.personality or {}
    positive = sum(deltas) > 0
    if positive:
        scale = 0.7 + 0.6 * float(p.get("trustfulness", 0.5))
    else:
        scale = 0.7 + 0.6 * float(p.get("aggression", 0.5))
    scale *= max(0.0, float(magnitude))
    record["trust"] = round(clamp(float(record.get("trust", 0.3)) + deltas[0] * scale), 4)
    record["respect"] = round(clamp(float(record.get("respect", 0.3)) + deltas[1] * scale), 4)
    record["affection"] = round(clamp(float(record.get("affection", 0.2)) + deltas[2] * scale), 4)
    record["interactions"] = int(record.get("interactions", 0)) + 1
    record["last_interaction"] = round(float(now), 4)
    history = list(record.get("history") or [])
    history.append({
        "day": round(float(now), 4), "event": event, "magnitude": float(magnitude),
        "note": str(note)[:200],
    })
    record["history"] = history[-MAX_RELATIONSHIP_HISTORY:]
    previous_kind = str(record.get("kind", "stranger"))
    record["kind"] = relationship_kind(record)
    if record["kind"] != previous_kind:
        _record_milestone(record, kind=record["kind"], now=now, event=event)
    relationships = dict(state.relationships or {})
    relationships[other_id] = record
    state.relationships = relationships
    return {
        "other_id": other_id, "event": event, "kind": record["kind"],
        "kind_changed": record["kind"] != previous_kind,
        "trust": record["trust"], "respect": record["respect"], "affection": record["affection"],
    }


def prune_invalid_relationships(state: Any, *, valid_ids: Optional[set[str]] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Remove/normalize invalid relationship entries (missing ids, self-links, bad records)."""
    relationships = dict(state.relationships or {})
    removed: List[str] = []
    cleaned = 0
    self_id = str(getattr(state, "npc_id", ""))
    for other_id, record in list(relationships.items()):
        oid = str(other_id or "")
        if not oid or oid == self_id:
            relationships.pop(other_id, None)
            removed.append(oid)
            continue
        if valid_ids is not None and oid not in valid_ids:
            relationships.pop(other_id, None)
            removed.append(oid)
            continue
        if not isinstance(record, dict):
            relationships[oid] = _new_relationship(entity_type="npc")
            cleaned += 1
            continue
        status = str(record.get("status") or "active")
        if status in {"dead", "deceased", "removed"}:
            relationships.pop(other_id, None)
            removed.append(oid)
            continue
        for key in ("trust", "affection", "respect", "familiarity", "gratitude", "resentment"):
            if key in record:
                record[key] = round(clamp(float(record.get(key, 0.0))), 4)
        record["history"] = list(record.get("history") or [])[-MAX_RELATIONSHIP_HISTORY:]
        if now is not None:
            record["last_validated"] = round(float(now), 3)
        relationships[oid] = record
    state.relationships = relationships
    return {"removed": removed, "cleaned": cleaned, "remaining": len(relationships)}


def mark_relationship_status(state: Any, other_id: str, *, status: str, now: float, note: str = "") -> Dict[str, Any]:
    relationships = dict(state.relationships or {})
    record = ensure_relationship(state, str(other_id))
    record["status"] = str(status)
    history = list(record.get("history") or [])
    history.append({"at": round(float(now), 3), "event": "status", "note": note or status, "status": str(status)})
    record["history"] = history[-MAX_RELATIONSHIP_HISTORY:]
    relationships[str(other_id)] = record
    state.relationships = relationships
    return {"other_id": str(other_id), "status": str(status)}


def decay_relationships(state: Any, now: float, *, days_since: float = 1.0) -> List[Dict[str, Any]]:
    """Slowly drift neglected relationships back toward neutral."""
    relationships = dict(state.relationships or {})
    changes: List[Dict[str, Any]] = []
    for other_id, record in list(relationships.items()):
        if not isinstance(record, dict):
            relationships.pop(other_id, None)
            continue
        status = str(record.get("status") or "active")
        if status in {"dead", "deceased", "removed"}:
            relationships.pop(other_id, None)
            changes.append({"other_id": other_id, "from": status, "to": "removed", "day": round(now, 3)})
            continue
        last = record.get("last_interaction")
        if last is None or now - float(last) < 3.0:
            continue
        updated = dict(record)
        for key in ("trust", "affection"):
            value = float(updated.get(key, 0.3))
            target = 0.3
            # Decay rate increases with time since last interaction:
            # - 0.002 per day for recent neglect (1-7 days)
            # - 0.010 per day for extended neglect (30+ days)
            step = 0.002 * min(days_since, 7.0) + 0.001 * max(0, days_since - 7.0)
            # Additional step based on how long it's been since last interaction
            last = record.get("last_interaction")
            if last is not None:
                days_idle = max(1.0, now - float(last))
                step += 0.0001 * days_idle
            if value > target:
                updated[key] = round(max(target, value - step), 4)
        previous = str(updated.get("kind", "stranger"))
        updated["kind"] = relationship_kind(updated)
        if updated["kind"] != previous:
            _record_milestone(updated, kind=updated["kind"], now=now, event="drifted with time")
        relationships[other_id] = updated
        if updated["kind"] != previous:
            changes.append({"other_id": other_id, "from": previous, "to": updated["kind"], "day": round(now, 3)})
    state.relationships = relationships
    return changes


def social_network(state: Any) -> Dict[str, Any]:
    """Compact view of this NPC's relationships for debugging and UI."""
    counts: Dict[str, int] = {}
    people: List[Dict[str, Any]] = []
    for other_id, record in (state.relationships or {}).items():
        if not isinstance(record, dict):
            continue
        kind = str(record.get("kind", "stranger"))
        counts[kind] = counts.get(kind, 0) + 1
        people.append({
            "id": other_id,
            "kind": kind,
            "category": record.get("category", "social"),
            "trust": round(float(record.get("trust", 0.0)), 3),
            "affection": round(float(record.get("affection", 0.0)), 3),
            "respect": round(float(record.get("respect", 0.0)), 3),
            "milestones": list(record.get("milestones") or [])[-3:],
        })
    people.sort(key=lambda item: (-(item["trust"] + item["affection"]), item["id"]))
    return {"counts": counts, "people": people[:20]}


def _chosen_hobby(state: Any, *, now: float, weather: str = "clear") -> str:
    from . import hobbies as npc_hobbies
    return npc_hobbies.choose_hobby(state, now=now, weather=weather)


def _active_objectives(state: Any, *, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    from . import goals as npc_goals
    return npc_goals.active_objectives(state, kind=kind)


def _habit_entries(state: Any) -> List[Dict[str, Any]]:
    from . import habits as npc_habits
    return npc_habits._habit_entries(state)


def _current_intention(state: Any) -> Optional[Dict[str, Any]]:
    from . import goals as npc_goals
    return npc_goals.current_intention(state)




def relationship_milestones(state: Any, other_id: str) -> List[Dict[str, Any]]:
    record = (state.relationships or {}).get(str(other_id)) or {}
    return [dict(entry) for entry in (record.get("milestones") or []) if isinstance(entry, dict)]
