"""Server-authoritative multiplayer world sessions and instance lifecycle.

This module is the durable layer beneath the realtime presence hub. Presence
owns sockets and fan-out; this module owns the questions that must survive a
disconnect, a reload or a different gateway process:

- which world instance a player is in, and who shares it;
- how instances are allocated, filled, drained and shut down;
- how a session is resumed after a network drop without losing identity;
- how movement and state updates are ordered, deduplicated and reconciled;
- how measured latency, packet loss and jitter translate into an adaptive
  network profile (update frequency, interpolation delay, degradation).

All writes are transactional and idempotent where a client can retry
(``idempotency_key`` on enter/leave, monotonic sequences on state). The module
deliberately stores only coarse, shareable state: never chat, inventory or
anything private.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import database

logger = logging.getLogger(__name__)

# ── Limits ───────────────────────────────────────────────────────────────────

DEFAULT_CAPACITY = 32
MIN_CAPACITY = 1
MAX_CAPACITY = 128
MAX_INSTANCES_PER_DESTINATION = 64

SESSION_TTL_SECONDS = 120
RECONNECT_GRACE_SECONDS = 300
EMPTY_INSTANCE_GRACE_SECONDS = 60
INSTANCE_LEASE_SECONDS = max(2, int(os.getenv("ORVYNE_INSTANCE_LEASE_SECONDS", "30")))

INSTANCE_KINDS = ("public", "private", "friends", "group", "player")

MAX_ID = 80
MAX_USER_ID = 64
MAX_KEY = 160
MAX_STATE_BYTES = 16_384
MAX_POSITION = 500.0
MAX_LATENCY_MS = 60_000.0
MAX_JITTER_MS = 10_000.0

MAX_PLAYER_SPEED = 12.0  # metres per second, matches the presence speed guard
SPEED_SLACK_M = 2.0
SPEED_WINDOW_SECONDS = 10.0
HISTORY_LIMIT = 20

# ── Errors ───────────────────────────────────────────────────────────────────


class MultiplayerError(ValueError):
    """Base class for rejected multiplayer operations."""


class SessionNotFound(MultiplayerError):
    """No resumable multiplayer session exists for the user."""


class SessionExpired(MultiplayerError):
    """The session exists but the reconnect grace window has passed."""


class DestinationAtCapacity(MultiplayerError):
    """Every instance is full and the destination instance limit is reached."""


# ── Small helpers ────────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _epoch(value: Optional[datetime]) -> float:
    normalised = _as_utc(value)
    return normalised.timestamp() if normalised is not None else 0.0


def _iso(value: Optional[datetime]) -> Optional[str]:
    normalised = _as_utc(value)
    return normalised.isoformat() if normalised is not None else None


def _finite(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _clean_id(value: Any, limit: int = MAX_ID) -> str:
    return _clean_text(value, limit)


def _new_session_id() -> str:
    return f"pws_{uuid.uuid4().hex}"


def _new_instance_id() -> str:
    return f"wi_{uuid.uuid4().hex[:24]}"


# ── Network quality ─────────────────────────────────────────────────────────


def sanitize_quality(raw: Any) -> Dict[str, float]:
    """Clamp a client-reported network measurement into a trusted range."""
    if not isinstance(raw, dict):
        return {}
    return {
        "latency_ms": _clamp(_finite(raw.get("latency_ms")), 0.0, MAX_LATENCY_MS),
        "packet_loss": _clamp(_finite(raw.get("packet_loss")), 0.0, 1.0),
        "jitter_ms": _clamp(_finite(raw.get("jitter_ms")), 0.0, MAX_JITTER_MS),
    }


def assess_quality(latency_ms: float = 0.0, packet_loss: float = 0.0, jitter_ms: float = 0.0) -> Dict[str, Any]:
    """Turn raw measurements into a connection grade and an adaptive profile.

    The profile is what the runtime consumes: how often to send updates, how
    much interpolation delay remote players need, and whether degraded mode
    (fewer cosmetic updates, stricter budgets) should be active.
    """
    latency = _clamp(_finite(latency_ms), 0.0, MAX_LATENCY_MS)
    loss = _clamp(_finite(packet_loss), 0.0, 1.0)
    jitter = _clamp(_finite(jitter_ms), 0.0, MAX_JITTER_MS)

    score = 100.0
    score -= min(50.0, latency / 8.0)
    score -= min(35.0, loss * 100.0)
    score -= min(15.0, jitter / 8.0)
    score = int(round(_clamp(score, 0.0, 100.0)))

    if score >= 85:
        grade = "excellent"
    elif score >= 70:
        grade = "good"
    elif score >= 45:
        grade = "fair"
    else:
        grade = "poor"

    update_hz = {"excellent": 20, "good": 15, "fair": 10, "poor": 5}[grade]
    degraded = grade in ("fair", "poor")
    return {
        "latency_ms": round(latency, 1),
        "packet_loss": round(loss, 4),
        "jitter_ms": round(jitter, 1),
        "score": score,
        "grade": grade,
        "update_hz": update_hz,
        "interpolation_delay_ms": int(_clamp(80 + jitter * 2 + loss * 400, 80, 600)),
        "degraded": degraded,
        # Reliability is never traded away: only cosmetic update frequency is.
        "reliable_events": True,
        "measured": True,
    }


DEFAULT_QUALITY: Dict[str, Any] = {
    "grade": "unknown",
    "score": None,
    "update_hz": 20,
    "interpolation_delay_ms": 100,
    "degraded": False,
    "reliable_events": True,
    "measured": False,
}


# ── State sanitising ────────────────────────────────────────────────────────


def _json_safe(value: Any, depth: int = 0) -> Any:
    """Recursively keep only bounded JSON scalars/containers."""
    if depth > 6:
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            return None
        # Bound numbers to what a JS client can represent exactly.
        return int(_clamp(number, -1_000_000_000.0, 1_000_000_000.0)) if isinstance(value, int) else _clamp(number, -1e9, 1e9)
    if isinstance(value, str):
        return value[:512]
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= 64:
                break
            if not isinstance(key, str):
                continue
            out[key[:64]] = _json_safe(item, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_json_safe(item, depth + 1) for item in list(value)[:100]]
    return None


def sanitize_state(raw: Any) -> Dict[str, Any]:
    """Validate and bound a client state update."""
    if not isinstance(raw, dict):
        raise MultiplayerError("state must be a JSON object")
    clean = _json_safe(raw)
    if not isinstance(clean, dict):
        raise MultiplayerError("state must be a JSON object")
    encoded = json.dumps(clean, separators=(",", ":"), sort_keys=True).encode("utf-8")
    if len(encoded) > MAX_STATE_BYTES:
        raise MultiplayerError("state payload is too large")
    return clean


def sanitize_position(raw: Any) -> Dict[str, float]:
    """Clamp a reported transform to the world bounds."""
    if not isinstance(raw, dict):
        return {}
    position: Dict[str, Any] = {
        "x": _clamp(_finite(raw.get("x")), -MAX_POSITION, MAX_POSITION),
        "y": _clamp(_finite(raw.get("y")), -MAX_POSITION, MAX_POSITION),
        "z": _clamp(_finite(raw.get("z")), -MAX_POSITION, MAX_POSITION),
    }
    if raw.get("yaw") is not None:
        position["yaw"] = _clamp(_finite(raw.get("yaw")), -math.pi, math.pi)
    room = _clean_text(raw.get("room"), 64)
    if room:
        position["room"] = room
    return position


def _validate_position(previous: Dict[str, Any], proposed: Dict[str, Any], elapsed: float) -> tuple[Dict[str, Any], bool]:
    """Clamp implausible movement. Room changes are portals, not cheats."""
    if not previous or not proposed:
        return proposed, False
    if proposed.get("room") and previous.get("room") and proposed["room"] != previous["room"]:
        return proposed, False
    if elapsed <= 0 or elapsed > SPEED_WINDOW_SECONDS:
        return proposed, False
    dx = float(proposed.get("x", 0.0)) - float(previous.get("x", 0.0))
    dz = float(proposed.get("z", 0.0)) - float(previous.get("z", 0.0))
    distance = math.hypot(dx, dz)
    allowed = MAX_PLAYER_SPEED * elapsed + SPEED_SLACK_M
    if distance <= allowed or distance == 0:
        return proposed, False
    scale = allowed / distance
    corrected = dict(proposed)
    corrected["x"] = float(previous.get("x", 0.0)) + dx * scale
    corrected["z"] = float(previous.get("z", 0.0)) + dz * scale
    # Add gentle interpolation based on recent history for smoother remote movement
    history = previous.get("history", [])
    if len(history) >= 2:
        # Use last two history points for simple interpolation
        t = min(1.0, elapsed / max(0.1, SPEED_WINDOW_SECONDS / 4.0)
                if previous.get("last_seen_at") else 0.0)
        hist_dx = float(history[-1].get("position", {}).get("x", corrected["x"])) - \
                  float(history[-2].get("position", {}).get("x", corrected["x"]))
        hist_dz = float(history[-1].get("position", {}).get("z", corrected["z"])) - \
                  float(history[-2].get("position", {}).get("z", corrected["z"]))
        # Apply historical momentum factor
        momentum_factor = 0.1 * (1.0 - t)
        corrected["x"] = corrected["x"] + hist_dx * momentum_factor
        corrected["z"] = corrected["z"] + hist_dz * momentum_factor
    return corrected, True


def _predict_position(history: Any, position: Dict[str, Any], now_epoch: float) -> Optional[Dict[str, float]]:
    """Extrapolate from the velocity between the two most recent movement samples."""
    samples = [e for e in history or [] if isinstance(e, dict) and "position" in e and "at_epoch" in e][-2:]
    if len(samples) < 2:
        return None
    previous, latest = samples
    interval = float(latest["at_epoch"]) - float(previous["at_epoch"])
    elapsed = float(now_epoch) - float(latest["at_epoch"])
    if interval <= 0 or elapsed <= 0:
        return None
    predicted = {}
    for axis in ("x", "z"):
        velocity = (float(latest["position"].get(axis, 0)) - float(previous["position"].get(axis, 0))) / interval
        # Look ahead at most one sample interval, damped, so a stale client does not drift away.
        predicted[axis] = float(_clamp(float(position.get(axis, 0)) + velocity * min(elapsed, interval) * 0.5, -500.0, 500.0))
    return predicted


def _push_history(history: Any, position: Dict[str, Any], at_epoch: float) -> List[Dict[str, Any]]:
    entries = history if isinstance(history, list) else []
    entries = [entry for entry in entries if isinstance(entry, dict)][-HISTORY_LIMIT:]
    entries.append({"at_epoch": round(at_epoch, 3), "position": dict(position)})
    return entries[-HISTORY_LIMIT:]


def rewind_position(member_state: Any, at_epoch: float) -> Optional[Dict[str, Any]]:
    """Lag-compensation primitive: the position a member had at a past time."""
    if not isinstance(member_state, dict):
        return None
    history = member_state.get("history")
    if not isinstance(history, list):
        return None
    best: Optional[Dict[str, Any]] = None
    for entry in history:
        if not isinstance(entry, dict):
            continue
        if _finite(entry.get("at_epoch"), -1.0) <= at_epoch:
            best = entry
    if best is not None and isinstance(best.get("position"), dict):
        return dict(best["position"])
    return None


# ── Event priority ──────────────────────────────────────────────────────────

# Lower number = more important. Used by transports to order the outbound queue
# when bandwidth is constrained: a disconnect or a trade must never wait behind
# a cosmetic emote.
EVENT_PRIORITIES: Dict[str, int] = {
    "session.enter": 0,
    "session.leave": 0,
    "session.recover": 0,
    "moderation": 0,
    "trade": 0,
    "party": 0,
    "interaction": 1,
    "object": 1,
    "chat": 1,
    "state": 1,
    "movement": 2,
    "emote": 2,
    "animation": 2,
    "presence": 3,
    "ambient": 3,
}


def event_priority(kind: str) -> int:
    """Priority class (0 critical ... 3 ambient) for a network event kind."""
    return EVENT_PRIORITIES.get(_clean_text(kind, 48), 1)


# ── Instance lifecycle ─────────────────────────────────────────────────────


def _record_instance_event(db: Session, instance_id: str, kind: str, detail: Optional[Dict[str, Any]] = None) -> None:
    db.add(database.WorldInstanceEvents(instance_id=instance_id, kind=kind, detail=detail or {}))


def _reserve_slot(db: Session, instance_id: str, now: datetime) -> bool:
    """Atomically take one capacity slot; False when the instance is full/closed."""
    updated = (
        db.query(database.WorldInstances)
        .filter(
            database.WorldInstances.id == instance_id,
            database.WorldInstances.status == "active",
            database.WorldInstances.population < database.WorldInstances.capacity,
        )
        .update(
            {
                database.WorldInstances.population: database.WorldInstances.population + 1,
                database.WorldInstances.updated_at: now,
            },
            synchronize_session=False,
        )
    )
    return updated == 1


def _release_slot(db: Session, instance_id: str, now: datetime) -> None:
    db.query(database.WorldInstances).filter(
        database.WorldInstances.id == instance_id,
        database.WorldInstances.population > 0,
    ).update(
        {
            database.WorldInstances.population: database.WorldInstances.population - 1,
            database.WorldInstances.updated_at: now,
        },
        synchronize_session=False,
    )


def _select_instance(
    db: Session,
    destination_id: str,
    *,
    kind: str,
    owner_id: Optional[str],
    capacity: int,
    gateway_id: Optional[str],
    now: datetime,
) -> database.WorldInstances:
    query = db.query(database.WorldInstances).filter(
        database.WorldInstances.destination_id == destination_id,
        database.WorldInstances.status == "active",
        database.WorldInstances.kind == kind,
        database.WorldInstances.population < database.WorldInstances.capacity,
    )
    if owner_id is None:
        query = query.filter(database.WorldInstances.owner_id.is_(None))
    else:
        query = query.filter(database.WorldInstances.owner_id == owner_id)
    instance = query.order_by(
        database.WorldInstances.population.asc(),
        database.WorldInstances.created_at.asc(),
    ).first()
    if instance is not None:
        return instance

    active = (
        db.query(database.WorldInstances)
        .filter_by(destination_id=destination_id, status="active")
        .count()
    )
    if active >= MAX_INSTANCES_PER_DESTINATION:
        raise DestinationAtCapacity("destination instance limit reached")

    instance = database.WorldInstances(
        id=_new_instance_id(),
        destination_id=destination_id,
        kind=kind,
        owner_id=owner_id,
        status="active",
        capacity=capacity,
        population=0,
        gateway_id=gateway_id,
        lease_expires_epoch=(now.timestamp() + INSTANCE_LEASE_SECONDS) if gateway_id else None,
    )
    db.add(instance)
    db.flush()
    _record_instance_event(db, instance.id, "created", {"destination_id": destination_id, "kind": kind, "capacity": capacity})
    return instance


def _allocation_lock(db: Session, destination_id: str, kind: str, owner_id: Optional[str]) -> None:
    """Serialise instance allocation across gateway processes.

    Without this, two gateways entering an empty destination concurrently both
    see "no instance" and each create one (proven by the multi-process test).
    PostgreSQL advisory locks are transaction-scoped and released on commit;
    other dialects rely on their own write serialisation.
    """
    if db.get_bind().dialect.name != "postgresql":
        return
    digest = hashlib.sha256(f"{destination_id}|{kind}|{owner_id or ''}".encode("utf-8")).digest()
    key = int.from_bytes(digest[:8], "big", signed=True)
    from sqlalchemy import text

    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})


def _party_preferred_instance(
    db: Session,
    user_id: str,
    destination_id: str,
    *,
    kind: str,
    owner_id: Optional[str],
    now_epoch: float,
) -> Optional[str]:
    """The instance a party member is already in, so groups arrive together."""
    if kind != "public" or owner_id is not None:
        return None
    membership = db.query(database.WorldPartyMembers).filter_by(user_id=user_id).first()
    if membership is None:
        return None
    party = db.query(database.WorldParties).filter_by(party_id=membership.party_id).first()
    if party is None or str(party.status or "active") != "active":
        return None
    member_ids = [
        str(row.user_id)
        for row in db.query(database.WorldPartyMembers).filter_by(party_id=membership.party_id).all()
        if str(row.user_id) != user_id
    ]
    if not member_ids:
        return None
    sessions = (
        db.query(database.PlayerWorldSessions)
        .filter(
            database.PlayerWorldSessions.user_id.in_(member_ids),
            database.PlayerWorldSessions.destination_id == destination_id,
            database.PlayerWorldSessions.phase.in_(("active", "reconnecting")),
        )
        .order_by(database.PlayerWorldSessions.id.asc())
        .all()
    )
    for session in sessions:
        if float(session.expires_epoch or 0.0) + RECONNECT_GRACE_SECONDS < now_epoch:
            continue
        instance = db.get(database.WorldInstances, session.instance_id)
        if (
            instance is not None
            and instance.status == "active"
            and instance.kind == "public"
            and instance.owner_id is None
            and int(instance.population or 0) < int(instance.capacity or 0)
        ):
            return str(instance.id)
    return None


def _join_instance(
    db: Session,
    destination_id: str,
    *,
    kind: str,
    owner_id: Optional[str],
    capacity: int,
    gateway_id: Optional[str],
    now: datetime,
    preferred_instance_id: Optional[str] = None,
) -> database.WorldInstances:
    if preferred_instance_id:
        preferred = db.get(database.WorldInstances, preferred_instance_id)
        if (
            preferred is not None
            and preferred.status == "active"
            and preferred.kind == kind
            and preferred.owner_id == owner_id
            and _reserve_slot(db, preferred.id, now)
        ):
            db.refresh(preferred)
            _record_instance_event(db, preferred.id, "party_joined", {"instance_id": preferred.id})
            return preferred
    _allocation_lock(db, destination_id, kind, owner_id)
    for _ in range(5):
        instance = _select_instance(
            db,
            destination_id,
            kind=kind,
            owner_id=owner_id,
            capacity=capacity,
            gateway_id=gateway_id,
            now=now,
        )
        if _reserve_slot(db, instance.id, now):
            db.refresh(instance)
            return instance
    raise DestinationAtCapacity("every instance of this destination is full")


def claim_instance_lease(
    db: Session,
    instance_id: str,
    gateway_id: str,
    *,
    ttl_seconds: int = INSTANCE_LEASE_SECONDS,
    now_epoch: Optional[float] = None,
    force: bool = False,
    commit: bool = False,
) -> bool:
    """Claim (or renew) ownership of an instance for a gateway.

    An expired lease can be taken over by any gateway, which is what makes
    instance ownership recoverable after a gateway crash.
    """
    gateway = _clean_id(gateway_id, 64)
    if not gateway:
        return False
    current = time.time() if now_epoch is None else now_epoch
    query = db.query(database.WorldInstances).filter(database.WorldInstances.id == instance_id)
    if not force:
        query = query.filter(
            (database.WorldInstances.lease_expires_epoch.is_(None))
            | (database.WorldInstances.lease_expires_epoch < current)
            | (database.WorldInstances.gateway_id == gateway)
            | (database.WorldInstances.gateway_id.is_(None))
        )
    updated = query.update(
        {
            database.WorldInstances.gateway_id: gateway,
            database.WorldInstances.lease_expires_epoch: current + ttl_seconds,
            database.WorldInstances.updated_at: _now(),
        },
        synchronize_session=False,
    )
    if commit:
        db.commit()
    return updated == 1


def _claim_instance_for_gateway(
    db: Session,
    instance_id: str,
    gateway_id: Optional[str],
    now_epoch: float,
) -> bool:
    """Renew or recover ownership of one active instance for a gateway."""
    gateway = _clean_id(gateway_id, 64)
    if not gateway or not instance_id:
        return False
    instance = db.get(database.WorldInstances, instance_id)
    if instance is None or instance.status != "active":
        return False
    previous_gateway = instance.gateway_id
    claimed = claim_instance_lease(
        db,
        instance_id,
        gateway,
        now_epoch=now_epoch,
        commit=False,
    )
    if claimed and previous_gateway != gateway and previous_gateway:
        _record_instance_event(
            db,
            instance_id,
            "lease_recovered",
            {
                "gateway_id": gateway,
                "previous_gateway_id": previous_gateway,
            },
        )
    return claimed


def recover_orphaned_instances(
    db: Session,
    gateway_id: str,
    *,
    now_epoch: Optional[float] = None,
    commit: bool = False,
) -> Dict[str, Any]:
    """Take ownership of active instances whose gateway lease has expired.

    Safe to call on gateway startup or on the first enter after a crash: each
    instance is claimed with a compare-and-swap style update, so two healthy
    gateways racing for the same orphan cannot both win.
    """
    gateway = _clean_id(gateway_id, 64)
    if not gateway:
        return {"gateway_id": None, "recovered": [], "recovered_count": 0}
    current = time.time() if now_epoch is None else now_epoch
    orphans = (
        db.query(database.WorldInstances)
        .filter(
            database.WorldInstances.status == "active",
            database.WorldInstances.gateway_id.is_not(None),
            database.WorldInstances.gateway_id != gateway,
            database.WorldInstances.lease_expires_epoch.is_not(None),
            database.WorldInstances.lease_expires_epoch < current,
        )
        .order_by(database.WorldInstances.created_at.asc())
        .all()
    )
    recovered: List[str] = []
    for instance in orphans:
        if _claim_instance_for_gateway(db, instance.id, gateway, current):
            recovered.append(instance.id)
    if commit:
        db.commit()
    return {
        "gateway_id": gateway,
        "recovered": recovered,
        "recovered_count": len(recovered),
    }


def reap_instances(
    db: Session,
    *,
    now: Optional[datetime] = None,
    grace_seconds: int = EMPTY_INSTANCE_GRACE_SECONDS,
    commit: bool = True,
) -> int:
    """Close empty instances and expire unrecoverable sessions.

    Instances are only closed after a grace period so a player who reconnects
    a moment after everyone left still finds the same instance.
    """
    current = now or _now()
    current_epoch = current.timestamp()
    cutoff = current_epoch - grace_seconds

    closed = 0
    candidates = (
        db.query(database.WorldInstances)
        .filter(
            database.WorldInstances.status == "active",
            database.WorldInstances.population <= 0,
        )
        .all()
    )
    for instance in candidates:
        if _epoch(instance.updated_at) > cutoff:
            continue
        instance.status = "closed"
        instance.closed_at = current
        instance.lease_expires_epoch = None
        _record_instance_event(db, instance.id, "closed", {"reason": "empty"})
        closed += 1

    expiry_cutoff = current_epoch - RECONNECT_GRACE_SECONDS
    expired = (
        db.query(database.PlayerWorldSessions)
        .filter(
            database.PlayerWorldSessions.phase.in_(("active", "reconnecting")),
            database.PlayerWorldSessions.expires_epoch < expiry_cutoff,
        )
        .all()
    )
    for session in expired:
        _release_membership(db, session, current, reason="expired")

    if commit:
        db.commit()
    return closed


def _mark_reconnecting(db: Session, now_epoch: float) -> None:
    """Flag sessions past their TTL but still inside the reconnect grace."""
    cutoff = now_epoch - RECONNECT_GRACE_SECONDS
    rows = (
        db.query(database.PlayerWorldSessions)
        .filter(
            database.PlayerWorldSessions.phase == "active",
            database.PlayerWorldSessions.expires_epoch < now_epoch,
            database.PlayerWorldSessions.expires_epoch >= cutoff,
        )
        .all()
    )
    for session in rows:
        session.phase = "reconnecting"
        member = (
            db.query(database.WorldInstanceMembers)
            .filter_by(instance_id=session.instance_id, user_id=session.user_id)
            .first()
        )
        if member is not None and member.status == "active":
            member.status = "stale"


def _release_membership(db: Session, session: database.PlayerWorldSessions, now: datetime, *, reason: str) -> bool:
    """Free a player's slot exactly once and mark the session as left."""
    member = (
        db.query(database.WorldInstanceMembers)
        .filter_by(instance_id=session.instance_id, user_id=session.user_id)
        .first()
    )
    released = False
    if member is not None and member.status != "left":
        member.status = "left"
        member.left_at = now
        _release_slot(db, member.instance_id, now)
        _record_instance_event(db, member.instance_id, "member_left", {"user_id": session.user_id, "reason": reason})
        released = True
    session.phase = "left"
    return released


# ── Idempotency ────────────────────────────────────────────────────────────


def _clean_key(value: Any) -> Optional[str]:
    key = _clean_text(value, MAX_KEY)
    return key or None


def _replay(db: Session, user_id: str, kind: str, key: Optional[str]) -> Optional[Dict[str, Any]]:
    if key is None:
        return None
    row = db.query(database.WorldSessionEventKeys).filter_by(idempotency_key=key).first()
    if row is None:
        return None
    if row.user_id != user_id or row.kind != kind:
        raise MultiplayerError("idempotency key belongs to another request")
    return dict(row.result or {})


def _remember(db: Session, user_id: str, kind: str, key: Optional[str], result: Dict[str, Any]) -> None:
    if key is None:
        return
    db.add(database.WorldSessionEventKeys(idempotency_key=key, user_id=user_id, kind=kind, result=result))


# ── Session reads ──────────────────────────────────────────────────────────


def _member_for(db: Session, session: database.PlayerWorldSessions) -> Optional[database.WorldInstanceMembers]:
    return (
        db.query(database.WorldInstanceMembers)
        .filter_by(instance_id=session.instance_id, user_id=session.user_id)
        .first()
    )


def _peer_payload(db: Session, instance_id: str, *, exclude: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
    query = db.query(database.WorldInstanceMembers).filter(
        database.WorldInstanceMembers.instance_id == instance_id,
        database.WorldInstanceMembers.status.in_(("active", "stale")),
    )
    if exclude:
        query = query.filter(database.WorldInstanceMembers.user_id != exclude)
    peers: List[Dict[str, Any]] = []
    for member in query.order_by(database.WorldInstanceMembers.joined_at.asc()).limit(limit).all():
        state = member.state if isinstance(member.state, dict) else {}
        quality = member.quality if isinstance(member.quality, dict) else {}
        peers.append(
            {
                "user_id": member.user_id,
                "role": member.role,
                "status": member.status,
                "position": dict(state.get("position") or {}),
                "quality_grade": quality.get("grade", "unknown"),
                "sequence": int(member.sequence or 0),
                "state_version": int(member.state_version or 0),
                "joined_at": _iso(member.joined_at),
            }
        )
    return peers


def session_payload(db: Session, session: database.PlayerWorldSessions, *, include_peers: bool = True) -> Dict[str, Any]:
    instance = db.get(database.WorldInstances, session.instance_id)
    quality = dict(session.quality) if isinstance(session.quality, dict) and session.quality else dict(DEFAULT_QUALITY)
    payload: Dict[str, Any] = {
        "session_id": session.session_id,
        "user_id": session.user_id,
        "epoch": int(session.epoch or 0),
        "phase": session.phase,
        "destination_id": session.destination_id,
        "instance": (
            {
                "id": instance.id,
                "kind": instance.kind,
                "status": instance.status,
                "capacity": int(instance.capacity or 0),
                "population": int(instance.population or 0),
                "state_version": int(instance.state_version or 0),
            }
            if instance is not None
            else None
        ),
        "position": dict(session.position or {}),
        "sequence": {
            "last_input": int(session.last_input_sequence or 0),
            "acked": int(session.last_acked_sequence or 0),
            "state": int(session.last_state_sequence or 0),
        },
        "state_version": int(session.state_version or 0),
        "quality": quality,
        "resumed_count": int(session.resumed_count or 0),
        "expires_epoch": float(session.expires_epoch or 0.0),
        "server_time": time.time(),
    }
    if include_peers:
        payload["peers"] = _peer_payload(db, session.instance_id, exclude=session.user_id)
    return payload


def _require_session(db: Session, user_id: str) -> database.PlayerWorldSessions:
    user = _clean_id(user_id, MAX_USER_ID)
    session = db.query(database.PlayerWorldSessions).filter_by(user_id=user).first()
    if session is None or session.phase == "left":
        raise SessionNotFound("no multiplayer session")
    if float(session.expires_epoch or 0.0) + RECONNECT_GRACE_SECONDS < time.time():
        raise SessionExpired("multiplayer session expired")
    return session


# ── Enter / resume / transition ────────────────────────────────────────────


def enter(
    db: Session,
    user_id: str,
    destination_id: str,
    *,
    kind: str = "public",
    capacity: Optional[int] = None,
    owner_id: Optional[str] = None,
    gateway_id: Optional[str] = None,
    position: Optional[Dict[str, Any]] = None,
    idempotency_key: Optional[str] = None,
    commit: bool = True,
) -> Dict[str, Any]:
    """Join (or resume) a shared instance of a destination.

    - A live session for the same destination is resumed (same epoch and
      instance, ``resumed_count`` incremented).
    - A session for another destination is transitioned: the old slot is
      released, then a new instance is allocated.
    - Capacity is reserved atomically; a full instance causes another one to
      be created, up to the per-destination limit.
    """
    user = _clean_id(user_id, MAX_USER_ID)
    destination = _clean_id(destination_id, MAX_ID)
    if not user or not destination:
        raise MultiplayerError("user_id and destination_id are required")
    requested_kind = kind if kind in INSTANCE_KINDS else "public"
    requested_capacity = int(_clamp(_finite(capacity, DEFAULT_CAPACITY), MIN_CAPACITY, MAX_CAPACITY))
    owner = _clean_id(owner_id, MAX_USER_ID) or None
    if requested_kind != "public" and owner is None:
        # A non-public instance always has an owner; never create an orphan
        # private space that every caller would share.
        owner = user
    gateway = _clean_id(gateway_id, 64) or None
    key = _clean_key(idempotency_key)

    replayed = _replay(db, user, "enter", key)
    if replayed is not None:
        return replayed

    now = _now()
    now_epoch = now.timestamp()
    _mark_reconnecting(db, now_epoch)
    reap_instances(db, now=now, commit=False)
    if gateway:
        recover_orphaned_instances(db, gateway, now_epoch=now_epoch, commit=False)

    session = db.query(database.PlayerWorldSessions).filter_by(user_id=user).first()
    resumed = False
    instance: Optional[database.WorldInstances] = None
    member: Optional[database.WorldInstanceMembers] = None

    if (
        session is not None
        and session.phase in ("active", "reconnecting")
        and session.destination_id == destination
        and float(session.expires_epoch or 0.0) + RECONNECT_GRACE_SECONDS >= now_epoch
    ):
        instance = db.get(database.WorldInstances, session.instance_id)
        member = _member_for(db, session)
        if instance is not None and instance.status == "active" and member is not None and member.status != "left":
            resumed = True

    if resumed and session is not None and instance is not None and member is not None:
        member.status = "active"
        member.last_seen_at = now
        session.phase = "active"
        session.resumed_count = int(session.resumed_count or 0) + 1
        session.last_heartbeat_at = now
        session.expires_epoch = now_epoch + SESSION_TTL_SECONDS
        if gateway:
            _claim_instance_for_gateway(db, instance.id, gateway, now_epoch)
        if position is not None:
            _apply_position(session, member, sanitize_position(position), now_epoch)
        _record_instance_event(db, instance.id, "member_resumed", {"user_id": user})
    else:
        if session is not None and session.phase != "left":
            _release_membership(db, session, now, reason="transition")
        instance = _join_instance(
            db,
            destination,
            kind=requested_kind,
            owner_id=owner,
            capacity=requested_capacity,
            gateway_id=gateway,
            now=now,
            preferred_instance_id=_party_preferred_instance(
                db, user, destination,
                kind=requested_kind, owner_id=owner, now_epoch=now_epoch,
            ),
        )
        member = (
            db.query(database.WorldInstanceMembers)
            .filter_by(instance_id=instance.id, user_id=user)
            .first()
        )
        if member is None:
            member = database.WorldInstanceMembers(
                instance_id=instance.id,
                user_id=user,
                status="active",
                joined_at=now,
                last_seen_at=now,
            )
            db.add(member)
        else:
            member.status = "active"
            member.left_at = None
            member.joined_at = now
            member.last_seen_at = now
            member.sequence = 0
            member.state_version = 0
            # A new epoch starts from a clean shared view; old position and
            # history belong to the previous session.
            member.state = {}
            member.quality = {}

        if session is None:
            session = database.PlayerWorldSessions(
                session_id=_new_session_id(),
                user_id=user,
                instance_id=instance.id,
                destination_id=destination,
                epoch=1,
                phase="active",
                entered_at=now,
                last_heartbeat_at=now,
                expires_epoch=now_epoch + SESSION_TTL_SECONDS,
            )
            db.add(session)
        else:
            session.session_id = _new_session_id()
            session.instance_id = instance.id
            session.destination_id = destination
            session.epoch = int(session.epoch or 0) + 1
            session.phase = "active"
            session.last_input_sequence = 0
            session.last_acked_sequence = 0
            session.last_state_sequence = 0
            session.state_version = 0
            session.position = {}
            session.state = {}
            session.quality = {}
            session.entered_at = now
            session.last_heartbeat_at = now
            session.expires_epoch = now_epoch + SESSION_TTL_SECONDS

        if gateway:
            _claim_instance_for_gateway(db, instance.id, gateway, now_epoch)
        if position is not None:
            position_clean = sanitize_position(position)
            session.position = position_clean
            member.state = {
                **(member.state or {}),
                "position": position_clean,
                "updated_epoch": now_epoch,
                "history": _push_history((member.state or {}).get("history"), position_clean, now_epoch),
            }
        _record_instance_event(db, instance.id, "member_joined", {"user_id": user})

    db.flush()
    result = session_payload(db, session)
    _remember(db, user, "enter", key, result)
    if commit:
        try:
            db.commit()
        except IntegrityError:
            # A concurrent retry of the same command won the unique key: its
            # recorded result is the correct answer for this one too.
            db.rollback()
            replayed = _replay(db, user, "enter", key)
            if replayed is not None:
                return replayed
            raise
    return result


# ── Heartbeat / authoritative state ───────────────────────────────────────


def _apply_position(
    session: database.PlayerWorldSessions,
    member: database.WorldInstanceMembers,
    proposed: Dict[str, Any],
    now_epoch: float,
) -> bool:
    previous = session.position if isinstance(session.position, dict) else {}
    elapsed = max(0.0, now_epoch - _epoch(session.last_heartbeat_at))
    validated, corrected = _validate_position(previous, proposed, elapsed)
    session.position = validated
    state = dict(member.state or {})
    history = _push_history(state.get("history"), validated, now_epoch)
    state.update({"position": validated, "updated_epoch": now_epoch, "history": history})
    member.state = state
    return corrected


def heartbeat(
    db: Session,
    user_id: str,
    *,
    input_sequence: Optional[int] = None,
    position: Optional[Dict[str, Any]] = None,
    quality: Optional[Dict[str, Any]] = None,
    gateway_id: Optional[str] = None,
    commit: bool = True,
) -> Dict[str, Any]:
    """Keep a session alive, acknowledge inputs and refresh the network profile.

    The returned reconciliation block tells the client what the server has
    accepted, where the server says the player is, and whether the last
    position was corrected (the client should replay unacknowledged inputs).
    """
    session = _require_session(db, user_id)
    now = _now()
    now_epoch = now.timestamp()
    member = _member_for(db, session)
    if member is None or member.status == "left":
        raise SessionNotFound("membership no longer exists")

    accepted = True
    duplicate = False
    corrected = False

    if input_sequence is not None:
        sequence = max(0, int(input_sequence))
        if sequence <= int(session.last_input_sequence or 0):
            accepted = False
            duplicate = True
        else:
            session.last_input_sequence = sequence
            session.last_acked_sequence = sequence

    if position is not None:
        corrected = _apply_position(session, member, sanitize_position(position), now_epoch)

    measured = sanitize_quality(quality)
    if measured:
        profile = assess_quality(**measured)
        session.quality = profile
        member.quality = {
            "grade": profile["grade"],
            "score": profile["score"],
            "latency_ms": profile["latency_ms"],
            "packet_loss": profile["packet_loss"],
            "jitter_ms": profile["jitter_ms"],
            "update_hz": profile["update_hz"],
        }

    session.phase = "active"
    member.status = "active"
    member.last_seen_at = now
    session.last_heartbeat_at = now
    session.expires_epoch = now_epoch + SESSION_TTL_SECONDS
    if gateway_id:
        _claim_instance_for_gateway(db, session.instance_id, gateway_id, now_epoch)
    db.flush()

    # Enhanced reconciliation with full state snapshot
    reconciliation = {
        "authoritative_position": dict(session.position or {}),
        "acked_sequence": int(session.last_acked_sequence or 0),
        "state_sequence": int(session.last_state_sequence or 0),
        "state_version": int(session.state_version or 0),
        "correction": corrected,
        "resync": corrected or session.state_version != (int(session.last_state_sequence or 0) > 0),
        "server_time": now_epoch,
    }

    # Predicted position helps clients interpolate between inputs.
    history = member.state.get("history", []) if isinstance(member.state, dict) else []
    if session.last_input_sequence:
        reconciliation["predicted_position"] = (
            _predict_position(history, session.position or {}, now_epoch)
        )
    else:
        reconciliation["predicted_position"] = dict(session.position or {})

    # Include complete state snapshot for reconnection
    reconciliation["full_state_snapshot"] = {
        "position": dict(session.position or {}),
        "state_version": int(session.state_version or 0),
        "epoch": int(session.epoch or 0),
        "expires_at": float(session.expires_epoch or 0.0),
    }

    result = {
        "accepted": accepted,
        "duplicate": duplicate,
        "epoch": int(session.epoch or 0),
        "acked_sequence": int(session.last_acked_sequence or 0),
        "state_version": int(session.state_version or 0),
        "server_time": now_epoch,
        "expires_epoch": float(session.expires_epoch or 0.0),
        "quality": dict(session.quality) if session.quality else dict(DEFAULT_QUALITY),
        "reconciliation": reconciliation,
    }
    if commit:
        db.commit()
    return result


def apply_state(
    db: Session,
    user_id: str,
    *,
    state: Dict[str, Any],
    sequence: Optional[int] = None,
    state_version: Optional[int] = None,
    gateway_id: Optional[str] = None,
    commit: bool = True,
) -> Dict[str, Any]:
    """Apply an authoritative state revision, rejecting stale/duplicate input.

    Sequences are monotonic per session, so a retried or reordered packet is
    a no-op. A client that bases an update on an old server version is told to
    resync instead of silently overwriting newer state. Includes enhanced
    reconciliation for clients with significantly outdated state.
    """
    session = _require_session(db, user_id)
    member = _member_for(db, session)
    if member is None or member.status == "left":
        raise SessionNotFound("membership no longer exists")
    clean = sanitize_state(state)
    now_epoch = time.time()

    if state_version is not None and int(state_version) != int(session.state_version or 0):
        return {
            "accepted": False,
            "reason": "version_mismatch",
            "server_state_version": int(session.state_version or 0),
            "resync": True,
            "server_time": now_epoch,
        }

    # Enhanced reconciliation: if the client's state version is more than 20
    # steps behind, suggest a full resync rather than incremental apply.
    if sequence is not None:
        next_sequence = int(sequence)
        current = int(session.last_state_sequence or 0)
        if next_sequence < current - 20:
            # Client is too far out of date; recommend full resync
            return {
                "accepted": False,
                "reason": "state_too_stale",
                "server_sequence": current,
                "server_state_version": int(session.state_version or 0),
                "resync": "full",
                "server_time": now_epoch,
                "stale_by_steps": current - next_sequence,
            }
        if next_sequence <= current:
            return {
                "accepted": False,
                "reason": "stale",
                "server_sequence": current,
                "server_state_version": int(session.state_version or 0),
                "resync": False,
                "server_time": now_epoch,
            }
    else:
        next_sequence = current + 1

    expected_version = int(session.state_version or 0)
    session_state_version = expected_version + 1
    updated = (
        db.query(database.PlayerWorldSessions)
        .filter_by(id=session.id)
        .filter(database.PlayerWorldSessions.state_version == expected_version)
        .update(
            {
                "state_version": session_state_version,
                "last_state_sequence": next_sequence,
                "state": clean,
                "last_heartbeat_at": _now(),
                "expires_epoch": now_epoch + SESSION_TTL_SECONDS,
            },
            synchronize_session="fetch",
        )
        )
    if not updated:
        # Another writer advanced the version: reject the stale revision.
        return {
            "accepted": False,
            "reason": "version_mismatch",
            "server_state_version": int(session.state_version or 0),
            "resync": True,
            "server_time": now_epoch,
        }
    session.state_version = session_state_version
    session.last_state_sequence = next_sequence
    session.state = clean
    session.last_heartbeat_at = _now()
    session.expires_epoch = now_epoch + SESSION_TTL_SECONDS
    member.last_seen_at = session.last_heartbeat_at
    member.sequence = next_sequence
    member.state_version = session_state_version
    member_state = dict(member.state or {})
    member_state["authoritative"] = clean
    member_state["updated_epoch"] = now_epoch
    member.state = member_state

    instance = db.get(database.WorldInstances, session.instance_id)
    now = _now()
    now_epoch = now.timestamp()
    if gateway_id:
        _claim_instance_for_gateway(db, session.instance_id, gateway_id, now_epoch)
    if instance is not None:
        instance.state_version = int(instance.state_version or 0) + 1

    db.flush()
    result = {
        "accepted": True,
        "sequence": next_sequence,
        "state_version": int(session.state_version or 0),
        "instance_state_version": int(instance.state_version or 0) if instance is not None else 0,
        "server_time": now_epoch,
    }
    if commit:
        db.commit()
    return result


# ── Leave / snapshot / discovery ─────────────────────────────────────────


def leave(
    db: Session,
    user_id: str,
    *,
    reason: str = "left",
    idempotency_key: Optional[str] = None,
    commit: bool = True,
) -> Dict[str, Any]:
    """Leave the current instance and release the slot exactly once."""
    user = _clean_id(user_id, MAX_USER_ID)
    key = _clean_key(idempotency_key)
    replayed = _replay(db, user, "leave", key)
    if replayed is not None:
        return replayed

    now = _now()
    session = db.query(database.PlayerWorldSessions).filter_by(user_id=user).first()
    if session is None or session.phase == "left":
        result: Dict[str, Any] = {"left": False, "reason": "no_active_session", "server_time": now.timestamp()}
    else:
        released = _release_membership(db, session, now, reason=_clean_text(reason, 32) or "left")
        result = {
            "left": released,
            "session_id": session.session_id,
            "instance_id": session.instance_id,
            "destination_id": session.destination_id,
            "epoch": int(session.epoch or 0),
            "server_time": now.timestamp(),
        }
    _remember(db, user, "leave", key, result)
    if commit:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            replayed = _replay(db, user, "leave", key)
            if replayed is not None:
                return replayed
            raise
    return result


def snapshot(db: Session, user_id: str) -> Dict[str, Any]:
    """Full resynchronisation payload for a reconnecting client."""
    session = _require_session(db, user_id)
    instance = db.get(database.WorldInstances, session.instance_id)
    payload = session_payload(db, session, include_peers=True)
    payload["reconnect"] = {
        "resumable": session.phase != "left",
        "epoch": int(session.epoch or 0),
        "expires_epoch": float(session.expires_epoch or 0.0),
        "grace_seconds": RECONNECT_GRACE_SECONDS,
    }
    payload["instance_state"] = dict(instance.state or {}) if instance is not None else {}
    payload["instance_state_version"] = int(instance.state_version or 0) if instance is not None else 0
    payload["authoritative_state"] = dict(session.state or {})
    return payload


def _visible_instance_filter(viewer_user_id: str):
    """Instances a viewer may discover: public ones, their own, or where they are members."""
    member_ids = select(database.WorldInstanceMembers.instance_id).where(
        database.WorldInstanceMembers.user_id == viewer_user_id,
        database.WorldInstanceMembers.status == "active",
    )
    return or_(
        database.WorldInstances.kind == "public",
        database.WorldInstances.owner_id == viewer_user_id,
        database.WorldInstances.id.in_(member_ids),
    )


def destination_instances(
    db: Session,
    destination_id: str,
    *,
    include_closed: bool = False,
    viewer_user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Population/capacity report for a destination (instance discovery).

    With a viewer, private/friends/group instances are only listed for their
    owner or members: their existence, owner and gateway are not public.
    """
    destination = _clean_id(destination_id, MAX_ID)
    if not destination:
        raise MultiplayerError("destination_id is required")
    query = db.query(database.WorldInstances).filter(database.WorldInstances.destination_id == destination)
    if not include_closed:
        query = query.filter(database.WorldInstances.status == "active")
    if viewer_user_id:
        query = query.filter(_visible_instance_filter(viewer_user_id))
    rows = query.order_by(database.WorldInstances.created_at.asc()).limit(MAX_INSTANCES_PER_DESTINATION).all()
    instances = [
        {
            "id": row.id,
            "kind": row.kind,
            "status": row.status,
            "owner_id": row.owner_id,
            "capacity": int(row.capacity or 0),
            "population": int(row.population or 0),
            "available": max(0, int(row.capacity or 0) - int(row.population or 0)),
            "gateway_id": row.gateway_id,
            "lease_expires_epoch": (
                float(row.lease_expires_epoch)
                if row.lease_expires_epoch is not None
                else None
            ),
            "lease_expired": bool(
                row.lease_expires_epoch is not None
                and float(row.lease_expires_epoch) < time.time()
            ),
            "state_version": int(row.state_version or 0),
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]
    return {
        "destination_id": destination,
        "instances": instances,
        "total_capacity": sum(item["capacity"] for item in instances),
        "total_population": sum(item["population"] for item in instances),
        "server_time": time.time(),
    }


def destination_players(
    db: Session,
    destination_id: str,
    *,
    exclude_user_id: Optional[str] = None,
    viewer_user_id: Optional[str] = None,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    """Every player visible in a destination, across instances and gateways.

    With a viewer, members of private/friends/group instances the viewer does
    not own or belong to are omitted: presence in a private session is private.
    """
    destination = _clean_id(destination_id, MAX_ID)
    if not destination:
        raise MultiplayerError("destination_id is required")
    query = (
        db.query(database.WorldInstanceMembers, database.WorldInstances)
        .join(database.WorldInstances, database.WorldInstances.id == database.WorldInstanceMembers.instance_id)
        .filter(
            database.WorldInstances.destination_id == destination,
            database.WorldInstances.status == "active",
            database.WorldInstanceMembers.status == "active",
        )
    )
    if exclude_user_id:
        query = query.filter(database.WorldInstanceMembers.user_id != exclude_user_id)
    if viewer_user_id:
        query = query.filter(_visible_instance_filter(viewer_user_id))
    players: List[Dict[str, Any]] = []
    for member, instance in query.order_by(database.WorldInstanceMembers.joined_at.asc()).limit(max(1, min(500, limit))).all():
        state = member.state if isinstance(member.state, dict) else {}
        quality = member.quality if isinstance(member.quality, dict) else {}
        players.append(
            {
                "user_id": member.user_id,
                "instance_id": instance.id,
                "role": member.role,
                "position": dict(state.get("position") or {}),
                "quality_grade": quality.get("grade", "unknown"),
                "sequence": int(member.sequence or 0),
                "joined_at": _iso(member.joined_at),
            }
        )
    return players


def instance_access_code_hash(code: str) -> str:
    """Hash a destination/instance access code; raw codes are never stored."""
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


__all__ = [
    "DEFAULT_CAPACITY",
    "DEFAULT_QUALITY",
    "EVENT_PRIORITIES",
    "DestinationAtCapacity",
    "MultiplayerError",
    "SessionExpired",
    "SessionNotFound",
    "apply_state",
    "assess_quality",
    "claim_instance_lease",
    "destination_instances",
    "destination_players",
    "enter",
    "event_priority",
    "heartbeat",
    "instance_access_code_hash",
    "leave",
    "reap_instances",
    "recover_orphaned_instances",
    "rewind_position",
    "sanitize_position",
    "sanitize_quality",
    "sanitize_state",
    "session_payload",
    "snapshot",
]
