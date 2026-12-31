"""NPC relationship graph: trust, respect, affection and their history.

Relationships are directional per NPC and decay with neglect; kind is derived
from the numbers instead of being set by hand.

Roadmap enhancements (sections in brackets):
  - evolving relationships with sustained interaction patterns [7]
  - conflict tracking with escalation/de-escalation [8]
  - social network analysis for group dynamics [9]
  - long-term milestone consequences on behaviour [10]
  - relationship-aware decision making for NPCs [11]
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from .primitives import clamp

MAX_RELATIONSHIP_HISTORY = 30
MAX_RELATIONSHIP_MILESTONES = 20

# New: relationship evolution patterns
RELATIONSHIP_DECAY_DAYS = 14.0  # how many days of neglect before significant decay
CONFLICT_ESCALATION_THRESHOLD = 0.6  # trust+affection below this = conflict state
CONFLICT_RESOLUTION_THRESHOLD = 0.7  # trust+affection above this = resolved

# All relationship time values are fractional *simulation days* (the same
# clock as NpcLifeState.simulated_until). Milestone de-duplication and windows
# are therefore expressed in days, not wall-clock seconds.
MILESTONE_DUPLICATE_DAYS = 7.0
MILESTONE_WINDOW_DAYS = 30.0


def _milestone_day(milestone: Any) -> float:
    """Read a milestone's simulation day from the current or legacy key."""
    if not isinstance(milestone, dict):
        return 0.0
    value = milestone.get("at_day")
    if value is None:
        value = milestone.get("at_epoch", 0.0)
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _record_clock(record: Dict[str, Any]) -> float:
    """Best-known simulation day for a record when no explicit ``now`` is passed."""
    candidates: List[float] = []
    last = record.get("last_interaction")
    if isinstance(last, (int, float)):
        candidates.append(float(last))
    for entry in record.get("history") or []:
        if isinstance(entry, dict):
            try:
                candidates.append(float(entry.get("day", 0.0) or 0.0))
            except (TypeError, ValueError):
                continue
    for milestone in record.get("milestones") or []:
        candidates.append(_milestone_day(milestone))
    return max(candidates) if candidates else 0.0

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
    "collaborate": (0.020, 0.030, 0.015),      # new: joint project
    "mentor": (0.050, 0.040, 0.060),           # new: guidance relationship
    "mentee": (-0.020, -0.010, -0.030),        # new: being mentored
}


# ── Relationship Tiers and Kinds ────────────────────────────────────────

RELATIONSHIP_TIERS: Tuple[Tuple[str, float, float], ...] = (
    ("close_friend", 0.70, 0.70),
    ("friend", 0.50, 0.45),
    ("acquaintance", 0.0, 0.0),
    ("neutral", 0.30, 0.20),      # new: baseline neutral
    ("rival", 0.0, 0.0),           # new: active conflict
    ("enemy", -0.20, -0.20),        # new: deep hostility
)


# ── Milestone Kinds (extended) ────────────────────────────────────────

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
    "first_mentor",      # new
    "mentorship_complete", # new
    "conflict_resolved", # new
    "falling_out",       # new
    "trust_break",       # new
    "trust_restored",    # new
)


# ── Relationship Evolution ────────────────────────────────────────────

def _compute_evolution_score(record: Dict[str, Any], now: float) -> float:
    """Compute how much the relationship has evolved based on sustained interaction.

    Returns a score in [0, 1] where 1 means strong sustained pattern,
    0 means isolated events.
    """
    history = record.get("history") or []
    if not history:
        return 0.0

    # Count recent interactions (last RELATIONSHIP_DECAY_DAYS days)
    recent = [
        h for h in history
        if now - float(h.get("day", 0)) <= RELATIONSHIP_DECAY_DAYS
    ]

    if not recent:
        # No recent interactions - relationship is in decay mode
        last_interaction = max(
            (float(h.get("day", 0)) for h in history),
            default=0
        )
        days_idle = now - last_interaction
        # Decay progresses with time
        if days_idle > RELATIONSHIP_DECAY_DAYS * 2:
            return 0.1  # heavily decayed
        if days_idle > RELATIONSHIP_DECAY_DAYS:
            return 0.3  # moderately decayed
        return 0.5  # lightly decayed

    # Compute interaction density and pattern
    event_counts: Dict[str, int] = {}
    for h in recent:
        event = h.get("event", "")
        event_counts[event] = event_counts.get(event, 0) + 1

    # High density of positive or negative events = strong evolution
    total_recent = len(recent)
    if total_recent < 3:
        return 0.2  # too few events for strong pattern

    # Check if there's a dominant event type
    dominant = max(event_counts.values()) if event_counts else 0
    dominance_ratio = dominant / total_recent

    if dominance_ratio > 0.6:
        # Strong pattern - one event type dominates
        if event_counts.get("insult", 0) > 0 or event_counts.get("betrayal", 0) > 0:
            return 0.8  # strong negative pattern
        if event_counts.get("help", 0) > 0 or event_counts.get("gift", 0) > 0:
            return 0.8  # strong positive pattern

    # Mixed pattern - moderate evolution
    return min(0.5, dominance_ratio * 0.8 + 0.2)


def _compute_conflict_severity(record: Dict[str, Any]) -> float:
    """Compute conflict severity from trust and affection levels.

    Returns a score in [0, 1] where 1 is deep hostility.
    """
    trust = float(record.get("trust", 0.3))
    affection = float(record.get("affection", 0.2))
    # Lower trust + lower affection = higher conflict
    severity = 1.0 - (trust + affection) / 2.0
    return max(0.0, min(1.0, round(severity, 4)))


def _compute_relationship_strength(record: Dict[str, Any]) -> float:
    """Compute overall relationship strength from trust + affection."""
    trust = float(record.get("trust", 0.3))
    affection = float(record.get("affection", 0.2))
    return round((trust + affection) / 2.0, 4)


# ── Relationship Kind Determination ───────────────────────────────────

def relationship_kind(record: Dict[str, Any], now: Optional[float] = None) -> str:
    trust = float(record.get("trust", 0.0))
    respect = float(record.get("respect", 0.0))
    affection = float(record.get("affection", 0.0))
    interactions = int(record.get("interactions", 0))
    clock = float(now) if now is not None else _record_clock(record)
    evolution = _compute_evolution_score(record, now=clock)
    severity = _compute_conflict_severity(record)
    strength = _compute_relationship_strength(record)

    # Determine kind using evolved logic
    if trust < 0.20 and affection < 0.15:
        return "enemy"
    if trust < 0.30 and affection < 0.25:
        return "rival"
    if trust < 0.40 and affection < 0.30:
        return "neutral"

    # Check tier thresholds
    for name, min_trust, min_affection in RELATIONSHIP_TIERS:
        if trust >= min_trust and affection >= min_affection:
            # Override based on evolution and conflict severity
            if severity > CONFLICT_ESCALATION_THRESHOLD:
                # Even with high trust/affection, if conflict severity is high, it's a rival/enemy
                if severity > 0.8:
                    return "enemy"
                return "rival"
            # Check for conflict history
            milestones = record.get("milestones") or []
            has_conflict_milestone = any(
                m.get("kind") in ("first_conflict", "conflict_resolved", "falling_out")
                for m in milestones
            )
            if has_conflict_milestone and evolution > 0.5:
                # Conflict has been sustained - maintain elevated kind
                if trust < 0.5:
                    return "rival"
                return "neutral"
            # Normal tier assignment
            if name == "acquaintance" and interactions == 0:
                return "stranger"
            return name

    return "stranger"


def personality_compatibility(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    """Similarity in the traits that matter for getting along, in [-1, 1]."""
    keys = ("friendliness", "honesty", "empathy", "humour", "patience", "adaptability", "trustfulness")
    diffs = [abs(float(a.get(key, 0.5)) - float(b.get(key, 0.5))) for key in keys]
    similarity = 1.0 - (sum(diffs) / len(diffs))
    return round(clamp(2.0 * similarity - 1.0, -1.0, 1.0), 4)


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
    record["kind"] = relationship_kind(record, now=now)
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


# ── Enhanced Milestone Tracking ───────────────────────────────────────

def _record_milestone(
    record: Dict[str, Any],
    *,
    kind: str,
    now: float,
    event: str,
    severity: float | None = None,
) -> None:
    """Add a durable milestone with severity context.

    Milestones track significant kind transitions that persist beyond
    the bounded event history and influence future behaviour.
    """
    if kind in ("stranger", "acquaintance"):
        return
    milestones: List[Dict[str, Any]] = record.get("milestones", [])
    # De-duplicate the same kind within the simulation-day window.
    for milestone in milestones:
        if milestone.get("kind") == kind and now - _milestone_day(milestone) < MILESTONE_DUPLICATE_DAYS:
            return
    # Add new milestone with severity. ``at_day`` is the canonical sim clock;
    # ``at_epoch`` is kept as an alias for older readers/persisted JSON.
    milestone_entry: Dict[str, Any] = {
        "kind": kind,
        "at_day": round(float(now), 4),
        "at_epoch": round(float(now), 4),
    }
    if severity is not None:
        milestone_entry["severity"] = round(severity, 4)
    milestones.append(milestone_entry)
    # Cap at MAX_RELATIONSHIP_MILESTONES
    milestones = milestones[-MAX_RELATIONSHIP_MILESTONES:]
    record["milestones"] = milestones


def relationship_has_milestone(
    record: Dict[str, Any],
    milestone_kind: str,
    window_days: float = MILESTONE_WINDOW_DAYS,
    now: Optional[float] = None,
) -> bool:
    """Check if a relationship has a milestone of this kind within ``window_days`` sim days."""
    milestones: List[Dict[str, Any]] = record.get("milestones", [])
    clock = float(now) if now is not None else _record_clock(record)
    for milestone in milestones:
        if milestone.get("kind") == milestone_kind:
            if clock - _milestone_day(milestone) <= float(window_days):
                return True
    return False


def relationship_milestones(state: Any, other_id: str) -> List[Dict[str, Any]]:
    """Return the durable milestone list for one relationship (oldest first)."""
    record = (getattr(state, "relationships", None) or {}).get(str(other_id))
    if not isinstance(record, dict):
        return []
    return [dict(milestone) for milestone in (record.get("milestones") or []) if isinstance(milestone, dict)]


def prune_invalid_relationships(state: Any) -> List[str]:
    """Drop structurally invalid / explicitly removed relationship entries.

    Deceased relationships are retained as history; only non-mapping entries
    and records explicitly marked ``removed`` are pruned. Returns removed ids.
    """
    relationships = dict(getattr(state, "relationships", None) or {})
    removed: List[str] = []
    for other_id, record in list(relationships.items()):
        if not isinstance(record, dict) or str(record.get("status") or "") == "removed":
            removed.append(str(other_id))
            relationships.pop(other_id, None)
    if removed:
        state.relationships = relationships
    return removed


# ── Conflict Tracking ─────────────────────────────────────────────────

def _start_conflict(
    state: Any,
    other_id: str,
    *,
    event: str,
    magnitude: float = 1.0,
    now: float = 0.0,
    note: str = "",
) -> Dict[str, Any]:
    """Start or escalate a conflict in a relationship."""
    record = dict(ensure_relationship(state, other_id))
    previous_kind = str(record.get("kind", "stranger"))

    # Apply the conflict event delta
    deltas = SOCIAL_EVENT_DELTAS.get(event, (0.0, 0.0, 0.0))
    p = state.personality or {}
    positive = sum(deltas) > 0
    scale = 0.7 + 0.6 * float(p.get("aggression", 0.5)) if not positive else 0.7 + 0.6 * float(p.get("trustfulness", 0.5))
    scale *= max(0.0, float(magnitude))

    record["trust"] = round(clamp(float(record.get("trust", 0.3)) + deltas[0] * scale), 4)
    record["respect"] = round(clamp(float(record.get("respect", 0.3)) + deltas[1] * scale), 4)
    record["affection"] = round(clamp(float(record.get("affection", 0.2)) + deltas[2] * scale), 4)
    record["interactions"] = int(record.get("interactions", 0)) + 1
    record["last_interaction"] = round(float(now), 4)

    # Track conflict-specific history
    history = list(record.get("history") or [])
    history.append({
        "day": round(float(now), 4),
        "event": f"conflict_start:{event}",
        "magnitude": float(magnitude),
        "note": note or event,
    })
    record["history"] = history[-MAX_RELATIONSHIP_HISTORY:]

    # Record conflict milestone
    conflict_kind = "first_conflict" if not relationship_has_milestone(record, "first_conflict", now=now) else \
        "conflict_resolved" if relationship_has_milestone(record, "conflict_resolved", now=now) else "falling_out"
    _record_milestone(record, kind=conflict_kind, now=now, event=event, severity=_compute_conflict_severity(record))

    record["kind"] = relationship_kind(record, now=now)

    # Check if conflict escalated to enemy
    if str(record.get("kind", "stranger")) in ("enemy", "rival") and previous_kind not in ("enemy", "rival"):
        _record_milestone(record, kind="trust_break", now=now, event=event, severity=_compute_conflict_severity(record))

    relationships = dict(state.relationships or {})
    relationships[other_id] = record
    state.relationships = relationships

    return {
        "other_id": other_id,
        "event": event,
        "kind": record["kind"],
        "kind_changed": record["kind"] != previous_kind,
        "trust": record["trust"],
        "respect": record["respect"],
        "affection": record["affection"],
        "conflict_severity": _compute_conflict_severity(record),
    }


def _resolve_conflict(
    state: Any,
    other_id: str,
    *,
    event: str = "reconcile",
    magnitude: float = 1.0,
    now: float = 0.0,
    note: str = "",
) -> Dict[str, Any]:
    """Attempt to resolve a conflict in a relationship."""
    record = dict(ensure_relationship(state, other_id))
    previous_kind = str(record.get("kind", "stranger"))

    # Apply reconciliation delta (stronger than normal positive events)
    base_deltas = SOCIAL_EVENT_DELTAS.get(event, (0.02, 0.01, 0.03))  # stronger defaults
    p = state.personality or {}
    positive = sum(base_deltas) > 0
    scale = 0.7 + 0.6 * float(p.get("trustfulness", 0.5))
    scale *= max(0.0, float(magnitude))

    record["trust"] = round(clamp(float(record.get("trust", 0.3)) + base_deltas[0] * scale), 4)
    record["respect"] = round(clamp(float(record.get("respect", 0.3)) + base_deltas[1] * scale), 4)
    record["affection"] = round(clamp(float(record.get("affection", 0.2)) + base_deltas[2] * scale), 4)
    record["interactions"] = int(record.get("interactions", 0)) + 1
    record["last_interaction"] = round(float(now), 4)

    # Track resolution history
    history = list(record.get("history") or [])
    history.append({
        "day": round(float(now), 4),
        "event": f"conflict_resolve:{event}",
        "magnitude": float(magnitude),
        "note": note or "reconciliation",
    })
    record["history"] = history[-MAX_RELATIONSHIP_HISTORY:]

    # Record resolution milestone
    _record_milestone(record, kind="conflict_resolved", now=now, event=event, severity=_compute_conflict_severity(record))

    record["kind"] = relationship_kind(record, now=now)

    # Check if conflict fully resolved
    was_conflict = previous_kind in ("rival", "enemy")
    is_neutral_or_better = str(record.get("kind", "stranger")) not in ("enemy", "rival")

    relationships = dict(state.relationships or {})
    relationships[other_id] = record
    state.relationships = relationships

    return {
        "other_id": other_id,
        "event": event,
        "kind": record["kind"],
        "kind_changed": record["kind"] != previous_kind,
        "was_conflict": was_conflict,
        "resolved": is_neutral_or_better,
        "trust": record["trust"],
        "respect": record["respect"],
        "affection": record["affection"],
    }


# ── Social Network Analysis ──────────────────────────────────────────

def social_network(
    state: Any,
    *,
    include_milestones: bool = True,
    include_severity: bool = True,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Compact view of this NPC's relationships with social network analysis.

    Includes relationship counts, kind distribution, conflict analysis,
    and milestone summary for UI and AI decision making.
    """
    counts: Dict[str, int] = {}
    people: List[Dict[str, Any]] = []
    conflict_total = 0
    resolution_total = 0

    for other_id, record in (state.relationships or {}).items():
        if not isinstance(record, dict):
            continue

        kind = str(record.get("kind", "stranger"))
        strength = _compute_relationship_strength(record)
        severity = _compute_conflict_severity(record) if include_severity else 0.0
        record_clock = float(now) if now is not None else _record_clock(record)
        evolution = _compute_evolution_score(record, now=record_clock)

        counts[kind] = counts.get(kind, 0) + 1

        person_entry: Dict[str, Any] = {
            "id": other_id,
            "kind": kind,
            "category": record.get("category", "social"),
            "strength": round(strength, 3),
            "conflict_severity": round(severity, 3),
            "evolution_score": round(evolution, 3),
            "interactions": int(record.get("interactions", 0)),
            "trust": round(float(record.get("trust", 0.0)), 3),
            "affection": round(float(record.get("affection", 0.0)), 3),
            "respect": round(float(record.get("respect", 0.0)), 3),
        }

        if include_milestones:
            milestones = record.get("milestones") or []
            person_entry["milestones"] = [
                {"kind": m.get("kind"), "severity": m.get("severity")}
                for m in milestones[-3:] if isinstance(m, dict)
            ]

        people.append(person_entry)

        # Aggregate conflict/resolution stats
        if kind in ("rival", "enemy"):
            conflict_total += 1
        if kind in ("friend", "close_friend") and relationship_has_milestone(
            record, "conflict_resolved", now=record_clock,
        ):
            resolution_total += 1

    # Compute network-level insights
    total_people = len(people)
    conflict_ratio = conflict_total / total_people if total_people > 0 else 0
    resolution_ratio = resolution_total / total_people if total_people > 0 else 0

    # Determine NPC's social posture
    if conflict_ratio > 0.5:
        social_posture = "contentious"
    elif conflict_ratio > 0.3:
        social_posture = "cautious"
    elif resolution_ratio > 0.5:
        social_posture = "reconciliatory"
    else:
        social_posture = "balanced"

    people.sort(key=lambda item: (-(item["strength"] + item["evolution_score"]), item["id"]))

    return {
        "counts": counts,
        "people": people[:20],
        "total_relationships": total_people,
        "conflict_ratio": round(conflict_ratio, 3),
        "resolution_ratio": round(resolution_ratio, 3),
        "social_posture": social_posture,
        "summary": {
            "positive": counts.get("close_friend", 0) + counts.get("friend", 0),
            "negative": counts.get("rival", 0) + counts.get("enemy", 0),
            "neutral": counts.get("neutral", 0),
        },
    }


# ── Relationship-Decay with Evolution Awareness ─────────────────────

def decay_relationships(state: Any, now: float, *, days_since: float = 1.0) -> List[Dict[str, Any]]:
    """Slowly drift neglected relationships back toward neutral with evolution awareness.

    Now includes:
    - Evolution-aware decay: recently evolved relationships decay slower
    - Conflict escalation: neglected conflicts worsen faster
    - Milestone preservation: significant milestones resist decay
    """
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

        evolution = _compute_evolution_score(record, now=now)
        last = record.get("last_interaction")

        # Base decay only applies after no interaction for a while
        if last is not None and now - float(last) < 3.0:
            # Recent interaction - skip decay, just validate
            for key in ("trust", "affection"):
                if key in record:
                    record[key] = round(clamp(float(record.get(key, 0.0))), 4)
            record["history"] = list(record.get("history") or [])[-MAX_RELATIONSHIP_HISTORY:]
            relationships[other_id] = record
            continue

        updated = dict(record)

        # Evolution-aware decay rate
        # - Recent strong evolution (0.7+) decays 50% slower
        # - No evolution (0.2-) decays at normal rate
        # - Conflict severity modifies decay
        severity = _compute_conflict_severity(updated)

        base_step = 0.002 * min(days_since, 7.0) + 0.001 * max(0, days_since - 7.0)

        if evolution > 0.7:
            # Strong sustained pattern - decay 50% slower
            step = base_step * 0.5
        elif evolution < 0.3:
            # No sustained pattern - normal or accelerated decay
            if severity > CONFLICT_ESCALATION_THRESHOLD:
                # Neglected conflict worsens faster
                step = base_step * 1.5
            else:
                step = base_step
        else:
            # Moderate evolution - normal decay
            step = base_step

        # Additional step based on how long since last interaction
        if last is not None:
            days_idle = max(1.0, now - float(last))
            step += 0.0001 * days_idle

        # Apply decay to trust and affection
        for key in ("trust", "affection"):
            value = float(updated.get(key, 0.3))
            target = 0.3
            if value > target:
                updated[key] = round(max(target, value - step), 4)

        # Preserve significant milestones (they resist decay)
        milestones = updated.get("milestones") or []
        significant_milestones = [
            m for m in milestones
            if m.get("kind") in ("married", "partnership", "business_partner", "first_mentor")
        ]
        # Keep at least one significant milestone if present
        if significant_milestones and len(milestones) > len(significant_milestones):
            # Filter to keep only significant ones plus recent entries
            kept = significant_milestones + [
                m for m in milestones
                if m.get("kind") not in ("married", "partnership", "business_partner", "first_mentor")
            ][-((MAX_RELATIONSHIP_MILESTONES - len(significant_milestones)) - 1):]
            updated["milestones"] = kept[-MAX_RELATIONSHIP_MILESTONES:]

        previous = str(updated.get("kind", "stranger"))
        updated["kind"] = relationship_kind(updated, now=now)

        if updated["kind"] != previous:
            _record_milestone(updated, kind=updated["kind"], now=now, event="drifted with time",
                           severity=severity)

        relationships[other_id] = updated

        if updated["kind"] != previous:
            changes.append({
                "other_id": other_id,
                "from": previous,
                "to": updated["kind"],
                "day": round(now, 3),
                "evolution": round(evolution, 3),
                "severity": round(severity, 3),
            })

    state.relationships = relationships
    return changes


# ── Relationship-Aware Decision Making ────────────────────────────────

def relationship_decision_guidance(
    state: Any,
    other_id: str,
    *,
    desired_kind: str = "friend",
    min_trust: float = 0.3,
    min_affection: float = 0.2,
    avoid_kinds: Optional[Set[str]] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Provide relationship-aware guidance for NPC decision making.

    Returns recommendations for actions based on the current relationship state,
    including what events to prioritize, what to avoid, and relationship goals.
    """
    record = (state.relationships or {}).get(str(other_id))
    if not isinstance(record, dict):
        # No relationship yet - start neutral
        record = _new_relationship(entity_type="npc")

    if record is None:
        return {"error": "no_relationship_record", "guidance": "start_with_chat"}

    kind = str(record.get("kind", "stranger"))
    trust = float(record.get("trust", 0.3))
    affection = float(record.get("affection", 0.2))
    respect = float(record.get("respect", 0.3))
    guidance_clock = float(now) if now is not None else _record_clock(record)
    evolution = _compute_evolution_score(record, now=guidance_clock)
    severity = _compute_conflict_severity(record)

    avoid_kinds = avoid_kinds or set()
    recommendations: List[str] = []
    goals: List[Dict[str, Any]] = []

    # Determine current state category
    if kind in ("enemy", "rival") and severity > 0.6:
        # In active conflict - de-escalate first
        recommendations.extend([
            "offer_apology",
            "perform_helpful_action",
            "share_positive_story",
        ])
        goals.append({
            "kind": "deescalate",
            "target_trust": min(0.5, min_trust + 0.1),
            "target_affection": min(0.3, min_affection + 0.1),
            "timeline_days": 14,
        })
    elif kind == "neutral" and evolution < 0.3:
        # Cool relationship with little history - build foundation
        recommendations.extend([
            "initiate_chat",
            "find_common_ground",
            "simple_cooperation",
        ])
        goals.append({
            "kind": "build_foundation",
            "target_trust": min_trust,
            "target_affection": min_affection,
            "timeline_days": 30,
        })
    elif kind in ("acquaintance", "friend") and evolution > 0.5:
        # Warm relationship with sustained history - deepen or maintain
        recommendations.extend([
            "collaborative_project",
            "mentor_exchange",
            "gift_giving",
        ])
        goals.append({
            "kind": "deepen",
            "target_trust": min(0.8, trust + 0.1),
            "target_affection": min(0.8, affection + 0.1),
            "timeline_days": 30,
        })
    elif kind == "close_friend" and severity > 0.3:
        # Close friendship with emerging conflict - monitor and resolve
        recommendations.extend([
            "direct_communication",
            "reconciliation_conversation",
            "appreciation_exchange",
        ])
        goals.append({
            "kind": "preserve_friendship",
            "target_trust": trust,
            "target_affection": affection,
            "timeline_days": 7,
        })
    else:
        # Stable relationship - maintain
        recommendations.extend([
            "maintain_contact",
            "periodic_check_in",
        ])
        goals.append({
            "kind": "maintain",
            "target_trust": trust,
            "target_affection": affection,
            "timeline_days": 14,
        })

    # Filter out avoided kinds
    if avoid_kinds:
        recommendations = [r for r in recommendations if r not in avoid_kinds]

    return {
        "other_id": other_id,
        "current_kind": kind,
        "current_trust": round(trust, 3),
        "current_affection": round(affection, 3),
        "current_severity": round(severity, 3),
        "evolution_score": round(evolution, 3),
        "recommendations": recommendations,
        "relationship_goals": goals,
        "suggested_next_event": recommendations[0] if recommendations else "maintain_contact",
    }


def mark_relationship_status(
    state: Any,
    other_id: str,
    *,
    status: str,
    now: float,
    note: str = "",
) -> Dict[str, Any]:
    """Mark a relationship with a status (e.g. 'active', 'dead', 'removed')."""
    relationships = dict(state.relationships or {})
    record = ensure_relationship(state, str(other_id))
    record["status"] = str(status)
    history = list(record.get("history") or [])
    history.append({"at": round(float(now), 3), "event": "status", "note": note or status, "status": str(status)})
    record["history"] = history[-MAX_RELATIONSHIP_HISTORY:]
    relationships[str(other_id)] = record
    state.relationships = relationships
    return {"other_id": str(other_id), "status": str(status)}


# ── Export all public functions ──────────────────────────────────────

__all__ = [
    "SOCIAL_EVENT_DELTAS",
    "RELATIONSHIP_TIERS",
    "MILESTONE_KINDS",
    "MAX_RELATIONSHIP_HISTORY",
    "MAX_RELATIONSHIP_MILESTONES",
    "relationship_kind",
    "ensure_relationship",
    "apply_social_event",
    "prune_invalid_relationships",
    "mark_relationship_status",
    "decay_relationships",
    "social_network",
    "relationship_milestones",
    "personality_compatibility",
    "_compute_evolution_score",
    "_compute_conflict_severity",
    "_compute_relationship_strength",
    "_start_conflict",
    "_resolve_conflict",
    "relationship_decision_guidance",
]