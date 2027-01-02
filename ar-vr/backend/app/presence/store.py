"""Shared presence state and cross-process event delivery.

The in-process hub owns sockets. This module owns everything that must be
shared when several gateway processes serve the same world:

- active presence sessions (who is connected, to which instance, where they
  are and what companion state they share);
- an append-only event outbox so each process can deliver events produced by
  the others to its own sockets;
- heartbeats and stale-session cleanup.

Adapters
--------
``DatabasePresenceStore`` is the default and fully verified transport: it uses
the existing coordination database (SQLite locally, PostgreSQL in deployment)
and needs no extra infrastructure.

``RedisPresenceStore`` is the lower-latency option for deployments that run a
broker. It is implemented behind the same interface but is **unverified in this
workspace** because neither the ``redis`` package nor a Redis server is
available locally. It must not be reported as working until the skipped
integration test in ``tests/test_presence_distributed.py`` runs against a real
broker.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import func, text, update
from sqlalchemy.exc import IntegrityError

from .. import database

logger = logging.getLogger(__name__)

SESSION_TTL_SECONDS = 45.0
# A closed session stays restorable for this long, so a network blip does not
# reset a player's position and room.
RECONNECT_GRACE_SECONDS = 120.0
EVENT_RETENTION_SECONDS = 3600.0
MAX_EVENT_PAYLOAD_BYTES = 16384

# Instance-aware scope constants.
# Public scopes share presence across all gateway instances.
PRESENCE_PUBLIC_SCOPES = frozenset({"mall", "city", "public"})
# Scoped forms isolate private homes, destination venues and creator studios:
#   home:<host_user_id>, venue:<destination_id>, studio:<creation_id>
PRESENCE_SCOPED_PREFIXES = frozenset({"home", "venue", "studio"})

# Instance failure detection
INSTANCE_HEARTBEAT_INTERVAL = 10.0  # seconds
INSTANCE_UNHEALTHY_AFTER = 60.0  # seconds since last heartbeat considered unhealthy
INSTANCE_RECOVERY_TIMEOUT = 180.0  # seconds to wait for recovery before forcing rebalance


def _valid_presence_scope(scope: Any) -> bool:
    if not isinstance(scope, str) or not scope or len(scope) > 96:
        return False
    if scope in PRESENCE_PUBLIC_SCOPES:
        return True
    prefix, sep, ident = scope.partition(":")
    if not sep or prefix not in PRESENCE_SCOPED_PREFIXES:
        return False
    return bool(ident) and len(ident) <= 64 and all(ch.isalnum() or ch in "-_" for ch in ident)


def _require_presence_scope(scope: Any) -> str:
    if not _valid_presence_scope(scope):
        raise ValueError(f"Invalid presence scope '{scope}'")
    return str(scope)


class PresenceStoreUnavailable(RuntimeError):
    """Raised when a configured shared store cannot be used."""


class PresenceStore:
    """Interface every shared presence transport must implement."""

    name = "none"

    def available(self) -> bool:
        return False

    def upsert_session(self, *, user_id: str, scope: str, instance_id: str, display_name: str, state: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    def update_session(self, *, user_id: str, instance_id: str, state: Dict[str, Any], scope: Optional[str] = None) -> bool:
        raise NotImplementedError

    def close_session(self, *, user_id: str, instance_id: str) -> bool:
        raise NotImplementedError

    def list_sessions(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def recent_session(self, user_id: str, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """The user's last session within the reconnect grace, open or closed."""
        return None

    def heartbeat(self, instance_id: str, user_ids: List[str], now: Optional[float] = None) -> int:
        raise NotImplementedError

    def prune(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def publish(self, scope: str, origin: str, kind: str, payload: Dict[str, Any]) -> int:
        raise NotImplementedError

    def read_events(self, after_id: int, limit: int = 200) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def max_event_id(self) -> int:
        raise NotImplementedError

    def prune_events(self, now: Optional[float] = None) -> int:
        return 0

    # ── Shared activities (default: no-op for transports without support) ──

    def upsert_activity(self, record: Dict[str, Any], expected_version: Optional[int] = None) -> Optional[int]:
        """Persist an activity; returns the new version, or None on CAS conflict."""
        return None

    def get_activity(self, activity_id: str) -> Optional[Dict[str, Any]]:
        return None

    def list_activities(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        return []

    def delete_activity(self, activity_id: str) -> bool:
        return False

    def prune_activities(self, cutoff_epoch: float) -> int:
        return 0


class DatabasePresenceStore(PresenceStore):
    """Coordination-database backed presence store and outbox."""

    name = "database"

    def available(self) -> bool:
        try:
            with database.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except Exception:
            logger.warning("unexpected error in %s", "DatabasePresenceStore.available", exc_info=True)
            return False

    def _session(self):
        return database.get_db_session()

    def upsert_session(self, *, user_id: str, scope: str, instance_id: str, display_name: str, state: Dict[str, Any]) -> Dict[str, Any]:
        scope = _require_presence_scope(scope)
        now = time.time()
        db = self._session()
        try:
            row = db.query(database.PresenceSessions).filter_by(user_id=user_id).first()
            previous_instance: Optional[str] = None
            if row is None:
                row = database.PresenceSessions(
                    session_id=f"sess_{uuid.uuid4().hex[:16]}",
                    user_id=user_id,
                    scope=scope,
                    instance_id=instance_id,
                    display_name=display_name,
                    state=state,
                    connected_epoch=now,
                    heartbeat_epoch=now,
                )
                db.add(row)
            else:
                if row.closed_epoch is None and row.instance_id != instance_id:
                    previous_instance = row.instance_id
                row.scope = scope
                row.instance_id = instance_id
                row.display_name = display_name
                row.state = state
                row.heartbeat_epoch = now
                row.closed_epoch = None
            try:
                db.commit()
            except IntegrityError:
                # Another gateway inserted this user's row between our read and
                # our insert. Converge on the winner's row instead of dropping
                # the session (user_id is unique).
                db.rollback()
                row = db.query(database.PresenceSessions).filter_by(user_id=user_id).first()
                if row is None:
                    raise
                previous_instance = (
                    row.instance_id if row.closed_epoch is None and row.instance_id != instance_id else None
                )
                row.scope = scope
                row.instance_id = instance_id
                row.display_name = display_name
                row.state = state
                row.heartbeat_epoch = now
                row.closed_epoch = None
                db.commit()
            return {"session_id": row.session_id, "previous_instance": previous_instance}
        finally:
            db.close()

    def update_session(self, *, user_id: str, instance_id: str, state: Dict[str, Any], scope: Optional[str] = None) -> bool:
        db = self._session()
        try:
            row = db.query(database.PresenceSessions).filter_by(user_id=user_id, instance_id=instance_id).first()
            if row is None or row.closed_epoch is not None:
                return False
            row.state = state
            if scope:
                row.scope = scope
            row.heartbeat_epoch = time.time()
            db.commit()
            return True
        finally:
            db.close()

    def close_session(self, *, user_id: str, instance_id: str) -> bool:
        db = self._session()
        try:
            row = db.query(database.PresenceSessions).filter_by(user_id=user_id, instance_id=instance_id).first()
            if row is None or row.closed_epoch is not None:
                return False
            row.closed_epoch = time.time()
            db.commit()
            return True
        finally:
            db.close()

    def list_sessions(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        scope = _require_presence_scope(scope)
        cutoff = (now if now is not None else time.time()) - SESSION_TTL_SECONDS
        db = self._session()
        try:
            rows = (
                db.query(database.PresenceSessions)
                .filter(
                    database.PresenceSessions.scope == scope,
                    database.PresenceSessions.closed_epoch.is_(None),
                    database.PresenceSessions.heartbeat_epoch >= cutoff,
                )
                .order_by(database.PresenceSessions.id.asc())
                .all()
            )
            return [
                {
                    "session_id": row.session_id,
                    "user_id": row.user_id,
                    "instance_id": row.instance_id,
                    "scope": row.scope,
                    "display_name": row.display_name,
                    "state": dict(row.state or {}),
                    "heartbeat_epoch": row.heartbeat_epoch,
                }
                for row in rows
            ]
        finally:
            db.close()

    def recent_session(self, user_id: str, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        cutoff = (now if now is not None else time.time()) - RECONNECT_GRACE_SECONDS
        db = self._session()
        try:
            row = (
                db.query(database.PresenceSessions)
                .filter_by(user_id=user_id)
                .order_by(database.PresenceSessions.id.desc())
                .first()
            )
            if row is None or float(row.heartbeat_epoch or 0) < cutoff:
                return None
            return {
                "session_id": row.session_id,
                "user_id": row.user_id,
                "scope": row.scope,
                "state": dict(row.state or {}),
                "heartbeat_epoch": row.heartbeat_epoch,
                "closed": row.closed_epoch is not None,
            }
        finally:
            db.close()

    def heartbeat(self, instance_id: str, user_ids: List[str], now: Optional[float] = None) -> int:
        if not user_ids:
            return 0
        db = self._session()
        try:
            result = db.execute(
                update(database.PresenceSessions)
                .where(
                    database.PresenceSessions.user_id.in_(list(user_ids)),
                    database.PresenceSessions.instance_id == instance_id,
                    database.PresenceSessions.closed_epoch.is_(None),
                )
                .values(heartbeat_epoch=now if now is not None else time.time())
            )
            db.commit()
            return int(result.rowcount or 0)
        finally:
            db.close()

    def list_active_sessions(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        """List all active presence sessions within a scope, for cross-device discovery.
        
        Returns sessions from all gateway instances that are currently active
        within the given scope. This enables a new device joining a world to
        discover other players already present.
        """
        scope = _require_presence_scope(scope)
        cutoff = (now if now is not None else time.time()) - SESSION_TTL_SECONDS
        db = self._session()
        try:
            rows = (
                db.query(database.PresenceSessions)
                .filter(
                    database.PresenceSessions.scope == scope,
                    database.PresenceSessions.closed_epoch.is_(None),
                    database.PresenceSessions.heartbeat_epoch >= cutoff,
                )
                .order_by(database.PresenceSessions.heartbeat_epoch.desc())
                .all()
            )
            return [
                {
                    "session_id": row.session_id,
                    "user_id": row.user_id,
                    "instance_id": row.instance_id,
                    "scope": row.scope,
                    "display_name": row.display_name,
                    "state": dict(row.state or {}),
                    "heartbeat_epoch": row.heartbeat_epoch,
                }
                for row in rows
            ]
        finally:
            db.close()

    def prune(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        current = now if now is not None else time.time()
        cutoff = current - SESSION_TTL_SECONDS
        db = self._session()
        try:
            stale = (
                db.query(database.PresenceSessions)
                .filter(
                    database.PresenceSessions.closed_epoch.is_(None),
                    database.PresenceSessions.heartbeat_epoch < cutoff,
                )
                .all()
            )
            closed: List[Dict[str, Any]] = []
            for row in stale:
                updated = db.query(database.PresenceSessions).filter(
                    database.PresenceSessions.id == row.id,
                    database.PresenceSessions.closed_epoch.is_(None),
                    database.PresenceSessions.heartbeat_epoch < cutoff,
                ).update({"closed_epoch": current}, synchronize_session=False)
                if updated:
                    closed.append({"user_id": row.user_id, "scope": row.scope, "instance_id": row.instance_id})
            db.commit()
            return closed
        finally:
            db.close()

    def detect_unhealthy_instances(self, now: Optional[float] = None) -> Dict[str, List[str]]:
        """Detect gateway instances that have not sent heartbeats within the expected interval.

        Returns a dict mapping instance_id -> list of user_ids that are connected to
        that instance and may need failover.  A instance is considered unhealthy if
        it has not sent a heartbeat in the last ``INSTANCE_UNHEALTHY_AFTER`` seconds.

        This enables automatic failover: other instances can take over sessions from
        unhealthy instances, and players can be reconnected to a healthy instance.
        """
        current = now if now is not None else time.time()
        unhealthy_threshold = current - INSTANCE_UNHEALTHY_AFTER
        db = self._session()
        try:
            # Find all open sessions with their instance heartbeats
            rows = (
                db.query(database.PresenceSessions)
                .filter(database.PresenceSessions.closed_epoch.is_(None))
                .all()
            )
            unhealthy: Dict[str, List[str]] = {}
            for row in rows:
                last_heartbeat = row.heartbeat_epoch or 0
                if last_heartbeat < unhealthy_threshold:
                    instance_id = row.instance_id
                    if instance_id not in unhealthy:
                        unhealthy[instance_id] = []
                    unhealthy[instance_id].append(row.user_id)
            return unhealthy
        finally:
            db.close()

    def force_rebalance_sessions(
        self,
        source_instance_id: str,
        target_instance_id: Optional[str] = None,
        now: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Move open sessions from an unhealthy instance to a healthy target.

        Called by a healthy instance to take over sessions from an instance that
        stopped sending heartbeats. The sessions are re-homed onto the target
        instance and their heartbeat is refreshed, so other instances stop
        treating the users as attached to the dead instance. When no target is
        given the sessions are only marked with a fresh heartbeat.

        Returns the rows that moved.
        """
        current = now if now is not None else time.time()
        target = target_instance_id or source_instance_id
        db = self._session()
        try:
            rows = (
                db.query(database.PresenceSessions)
                .filter(
                    database.PresenceSessions.instance_id == source_instance_id,
                    database.PresenceSessions.closed_epoch.is_(None),
                )
                .all()
            )
            rebalanced: List[Dict[str, Any]] = []
            for row in rows:
                # Compare-and-set on the source instance: two healthy gateways
                # racing to rebalance the same dead instance must not both move
                # the row (the second move would overwrite a live takeover).
                moved = (
                    db.query(database.PresenceSessions)
                    .filter(
                        database.PresenceSessions.session_id == row.session_id,
                        database.PresenceSessions.instance_id == source_instance_id,
                        database.PresenceSessions.closed_epoch.is_(None),
                    )
                    .update(
                        {"instance_id": target, "heartbeat_epoch": current},
                        synchronize_session=False,
                    )
                )
                if not moved:
                    continue
                rebalanced.append({
                    "session_id": row.session_id,
                    "user_id": row.user_id,
                    "previous_instance": source_instance_id,
                    "new_instance": target,
                    "scope": row.scope,
                    "display_name": row.display_name,
                })
            db.commit()
            return rebalanced
        finally:
            db.close()

    def prune_events(self, now: Optional[float] = None) -> int:
        cutoff = (now if now is not None else time.time()) - EVENT_RETENTION_SECONDS
        db = self._session()
        try:
            deleted = db.query(database.PresenceEvents).filter(database.PresenceEvents.created_epoch < cutoff).delete()
            db.commit()
            return int(deleted or 0)
        finally:
            db.close()

    def publish(self, scope: str, origin: str, kind: str, payload: Dict[str, Any]) -> int:
        scope = _require_presence_scope(scope)
        encoded = json.dumps(payload)
        if len(encoded.encode("utf-8")) > MAX_EVENT_PAYLOAD_BYTES:
            raise ValueError("presence event payload is too large")
        db = self._session()
        try:
            row = database.PresenceEvents(scope=scope, origin=origin, kind=kind, payload=payload, created_epoch=time.time())
            db.add(row)
            db.commit()
            return int(row.id)
        finally:
            db.close()

    def read_events(self, after_id: int, limit: int = 200) -> List[Dict[str, Any]]:
        db = self._session()
        try:
            rows = (
                db.query(database.PresenceEvents)
                .filter(database.PresenceEvents.id > int(after_id))
                .order_by(database.PresenceEvents.id.asc())
                .limit(max(1, min(int(limit), 500)))
                .all()
            )
            return [
                {
                    "id": row.id,
                    "scope": row.scope,
                    "origin": row.origin,
                    "kind": row.kind,
                    "payload": dict(row.payload or {}),
                    "created_epoch": row.created_epoch,
                }
                for row in rows
            ]
        finally:
            db.close()

    def max_event_id(self) -> int:
        db = self._session()
        try:
            return int(db.query(func.max(database.PresenceEvents.id)).scalar() or 0)
        finally:
            db.close()

    # ── Event delivery journal (ack / retry / dead letter) ──

    def _delivery_row(self, db: Any, instance_id: str, event_id: int, now: float) -> Any:
        row = (
            db.query(database.PresenceEventDeliveries)
            .filter_by(instance_id=instance_id, event_id=int(event_id))
            .first()
        )
        if row is None:
            row = database.PresenceEventDeliveries(
                instance_id=instance_id,
                event_id=int(event_id),
                status="pending",
                attempts=0,
                first_attempt_epoch=now,
            )
            db.add(row)
        return row

    def ack_event(self, instance_id: str, event_id: int, now: Optional[float] = None) -> None:
        """Record an explicit delivery acknowledgement for one event."""
        stamp = time.time() if now is None else now
        db = self._session()
        try:
            row = self._delivery_row(db, instance_id, event_id, stamp)
            row.status = "delivered"
            row.acked_epoch = stamp
            row.last_attempt_epoch = stamp
            db.commit()
        finally:
            db.close()

    def fail_event(
        self, instance_id: str, event_id: int, error: str = "", max_attempts: int = 5, now: Optional[float] = None
    ) -> int:
        """Record a failed delivery attempt; returns the attempt count.

        Once ``max_attempts`` is reached the row is dead-lettered so the bridge
        can move the cursor past it while keeping the failure inspectable.
        """
        stamp = time.time() if now is None else now
        db = self._session()
        try:
            row = self._delivery_row(db, instance_id, event_id, stamp)
            row.attempts = int(row.attempts or 0) + 1
            row.last_error = str(error or "")[:256]
            row.last_attempt_epoch = stamp
            if row.attempts >= max(1, int(max_attempts)):
                row.status = "dead_letter"
            db.commit()
            return int(row.attempts)
        finally:
            db.close()

    def resume_event_id(self, instance_id: str) -> int:
        """Last event this instance acknowledged or dead-lettered (0 if none)."""
        db = self._session()
        try:
            return int(
                db.query(func.max(database.PresenceEventDeliveries.event_id))
                .filter(
                    database.PresenceEventDeliveries.instance_id == instance_id,
                    database.PresenceEventDeliveries.status.in_(("delivered", "dead_letter")),
                )
                .scalar()
                or 0
            )
        finally:
            db.close()

    def dead_letter_events(self, instance_id: str) -> List[Dict[str, Any]]:
        db = self._session()
        try:
            rows = (
                db.query(database.PresenceEventDeliveries)
                .filter_by(instance_id=instance_id, status="dead_letter")
                .order_by(database.PresenceEventDeliveries.event_id.asc())
                .all()
            )
            return [
                {
                    "event_id": int(row.event_id),
                    "attempts": int(row.attempts or 0),
                    "last_error": str(row.last_error or ""),
                    "last_attempt_epoch": float(row.last_attempt_epoch or 0),
                }
                for row in rows
            ]
        finally:
            db.close()

    def prune_event_deliveries(self, now: Optional[float] = None) -> int:
        """Expire journal rows alongside the events they describe."""
        cutoff = (now if now is not None else time.time()) - EVENT_RETENTION_SECONDS
        db = self._session()
        try:
            deleted = (
                db.query(database.PresenceEventDeliveries)
                .filter(database.PresenceEventDeliveries.last_attempt_epoch < cutoff)
                .delete()
            )
            db.commit()
            return int(deleted or 0)
        finally:
            db.close()

    # ── Shared activities ──

    @staticmethod
    def _activity_record(row: Any) -> Dict[str, Any]:
        return {
            "activity_id": row.activity_id,
            "kind": row.kind,
            "scope": row.scope,
            "host_user_id": row.host_user_id,
            "state": row.state,
            "participants": dict(row.participants or {}),
            "created_epoch": float(row.created_epoch or 0),
            "started_epoch": float(row.started_epoch) if row.started_epoch is not None else None,
            "completed_epoch": float(row.completed_epoch) if row.completed_epoch is not None else None,
            "updated_epoch": float(row.updated_epoch or 0),
            "version": int(getattr(row, "version", 1) or 1),
        }

    def upsert_activity(self, record: Dict[str, Any], expected_version: Optional[int] = None) -> Optional[int]:
        """CAS upsert: returns the new version, or None when expected_version
        does not match the stored row (a concurrent writer won)."""
        db = self._session()
        try:
            row = db.query(database.PresenceActivities).filter_by(activity_id=record["activity_id"]).first()
            now = time.time()
            if row is None:
                if expected_version:
                    return None
                row = database.PresenceActivities(
                    activity_id=record["activity_id"], kind=record.get("kind", ""),
                    scope=record.get("scope", ""), host_user_id=record.get("host_user_id", ""),
                    state=record.get("state", "lobby"), participants=dict(record.get("participants") or {}),
                    created_epoch=float(record.get("created_epoch") or now),
                    started_epoch=record.get("started_epoch"), completed_epoch=record.get("completed_epoch"),
                    updated_epoch=now, version=1,
                )
                db.add(row)
                db.commit()
                return 1
            current_version = int(getattr(row, "version", 1) or 1)
            if expected_version is not None and expected_version != current_version:
                return None
            row.kind = record.get("kind", row.kind)
            row.scope = record.get("scope", row.scope)
            row.host_user_id = record.get("host_user_id", row.host_user_id)
            row.state = record.get("state", row.state)
            row.participants = dict(record.get("participants") or {})
            row.started_epoch = record.get("started_epoch")
            row.completed_epoch = record.get("completed_epoch")
            row.updated_epoch = now
            row.version = current_version + 1
            db.commit()
            return row.version
        finally:
            db.close()

    def get_activity(self, activity_id: str) -> Optional[Dict[str, Any]]:
        db = self._session()
        try:
            row = db.query(database.PresenceActivities).filter_by(activity_id=activity_id).first()
            return self._activity_record(row) if row is not None else None
        finally:
            db.close()

    def list_activities(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        db = self._session()
        try:
            rows = (
                db.query(database.PresenceActivities)
                .filter(database.PresenceActivities.scope == scope)
                .order_by(database.PresenceActivities.created_epoch.asc())
                .all()
            )
            return [self._activity_record(row) for row in rows]
        finally:
            db.close()

    def delete_activity(self, activity_id: str) -> bool:
        db = self._session()
        try:
            deleted = (
                db.query(database.PresenceActivities)
                .filter_by(activity_id=activity_id)
                .delete()
            )
            db.commit()
            return bool(deleted)
        finally:
            db.close()

    def prune_activities(self, cutoff_epoch: float) -> int:
        db = self._session()
        try:
            deleted = (
                db.query(database.PresenceActivities)
                .filter(database.PresenceActivities.created_epoch < cutoff_epoch)
                .delete()
            )
            db.commit()
            return int(deleted or 0)
        finally:
            db.close()


class RedisPresenceStore(PresenceStore):
    """Redis-backed presence store and streams-style outbox.

    UNVERIFIED in this workspace: requires the ``redis`` package and a running
    Redis server (``REDIS_URL``). The integration test is skipped until both
    exist; never report this adapter as working before that test passes.
    """

    name = "redis"
    EVENT_KEY = "orvyne:presence:events"
    EVENT_COUNTER = "orvyne:presence:event_id"
    USERS_KEY = "orvyne:presence:users"
    SESSION_PREFIX = "orvyne:presence:session:"
    SCOPE_PREFIX = "orvyne:presence:scope:"

    def __init__(self, url: Optional[str] = None) -> None:
        self.url = url or os.environ.get("REDIS_URL", "")
        self._client = None

    def available(self) -> bool:
        if not self.url:
            return False
        try:
            import redis  # noqa: F401
        except Exception:
            logger.warning("unexpected error in %s", "RedisPresenceStore.available", exc_info=True)
            return False
        return True

    def verified(self) -> bool:
        """True only when the configured broker answers a ping right now."""
        if not self.available():
            return False
        try:
            return bool(self._require().ping())
        except Exception:
            logger.warning("unexpected error in %s", "RedisPresenceStore.verified", exc_info=True)
            return False

    def _require(self):
        if not self.available():
            raise PresenceStoreUnavailable("Redis presence requires the redis package and REDIS_URL")
        if self._client is None:
            import redis
            # Bound connection/socket timeouts so an unreachable broker fails
            # fast instead of stalling gateway startup or a request thread.
            try:
                connect_timeout = float(os.environ.get("REDIS_CONNECT_TIMEOUT_SECONDS", "1.0"))
            except ValueError:
                connect_timeout = 1.0
            self._client = redis.Redis.from_url(
                self.url,
                decode_responses=True,
                socket_connect_timeout=connect_timeout,
                socket_timeout=connect_timeout,
                socket_keepalive=True,
                retry_on_timeout=True,
                health_check_interval=30,
            )
        return self._client

    def _session_key(self, user_id: str) -> str:
        return f"{self.SESSION_PREFIX}{user_id}"

    def _scope_key(self, scope: str) -> str:
        return f"{self.SCOPE_PREFIX}{scope}"

    def upsert_session(self, *, user_id: str, scope: str, instance_id: str, display_name: str, state: Dict[str, Any]) -> Dict[str, Any]:
        scope = _require_presence_scope(scope)
        client = self._require()
        now = time.time()
        key = self._session_key(user_id)
        previous = client.hget(key, "instance_id")
        previous_instance = previous if previous and previous != instance_id else None
        session_id = client.hget(key, "session_id") or f"sess_{uuid.uuid4().hex[:16]}"
        client.hset(key, mapping={
            "session_id": session_id, "user_id": user_id, "scope": scope, "instance_id": instance_id,
            "display_name": display_name, "state": json.dumps(state),
            "connected_epoch": now, "heartbeat_epoch": now, "closed_epoch": "",
        })
        client.expire(key, int(SESSION_TTL_SECONDS + RECONNECT_GRACE_SECONDS + 3600))
        client.sadd(self.USERS_KEY, user_id)
        client.sadd(self._scope_key(scope), user_id)
        return {"session_id": session_id, "previous_instance": previous_instance}

    def update_session(self, *, user_id: str, instance_id: str, state: Dict[str, Any], scope: Optional[str] = None) -> bool:
        if scope is not None:
            scope = _require_presence_scope(scope)
        client = self._require()
        key = self._session_key(user_id)
        if client.hget(key, "instance_id") != instance_id or client.hget(key, "closed_epoch"):
            return False
        mapping = {"state": json.dumps(state), "heartbeat_epoch": time.time()}
        if scope:
            mapping["scope"] = scope
            client.sadd(self._scope_key(scope), user_id)
        client.hset(key, mapping=mapping)
        client.expire(key, int(SESSION_TTL_SECONDS + RECONNECT_GRACE_SECONDS + 3600))
        return True

    def close_session(self, *, user_id: str, instance_id: str) -> bool:
        client = self._require()
        key = self._session_key(user_id)
        if client.hget(key, "instance_id") != instance_id or client.hget(key, "closed_epoch"):
            return False
        client.hset(key, "closed_epoch", time.time())
        return True

    def list_sessions(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        scope = _require_presence_scope(scope)
        client = self._require()
        cutoff = (now if now is not None else time.time()) - SESSION_TTL_SECONDS
        rows: List[Dict[str, Any]] = []
        for user_id in client.smembers(self._scope_key(scope)):
            data = client.hgetall(self._session_key(user_id))
            if not data or data.get("closed_epoch"):
                continue
            if float(data.get("heartbeat_epoch") or 0) < cutoff:
                continue
            try:
                state = json.loads(data.get("state") or "{}")
            except ValueError:
                state = {}
            rows.append({
                "session_id": data.get("session_id"), "user_id": user_id,
                "instance_id": data.get("instance_id"), "scope": data.get("scope"),
                "display_name": data.get("display_name", ""), "state": state,
                "heartbeat_epoch": float(data.get("heartbeat_epoch") or 0),
            })
        return rows

    def recent_session(self, user_id: str, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        client = self._require()
        cutoff = (now if now is not None else time.time()) - RECONNECT_GRACE_SECONDS
        data = client.hgetall(self._session_key(user_id))
        if not data or float(data.get("heartbeat_epoch") or 0) < cutoff:
            return None
        try:
            state = json.loads(data.get("state") or "{}")
        except ValueError:
            state = {}
        return {
            "session_id": data.get("session_id"),
            "user_id": user_id,
            "scope": data.get("scope"),
            "state": state,
            "heartbeat_epoch": float(data.get("heartbeat_epoch") or 0),
            "closed": bool(data.get("closed_epoch")),
        }

    def heartbeat(self, instance_id: str, user_ids: List[str], now: Optional[float] = None) -> int:
        client = self._require()
        current = now if now is not None else time.time()
        updated = 0
        for user_id in user_ids:
            key = self._session_key(user_id)
            if client.hget(key, "instance_id") == instance_id and not client.hget(key, "closed_epoch"):
                client.hset(key, "heartbeat_epoch", current)
                updated += 1
        return updated

    def prune(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        client = self._require()
        current = now if now is not None else time.time()
        cutoff = current - SESSION_TTL_SECONDS
        closed: List[Dict[str, Any]] = []
        for user_id in client.smembers(self.USERS_KEY):
            key = self._session_key(user_id)
            data = client.hgetall(key)
            if not data:
                client.srem(self.USERS_KEY, user_id)
                continue
            if data.get("closed_epoch"):
                continue
            if float(data.get("heartbeat_epoch") or 0) >= cutoff:
                continue
            if client.hset(key, "closed_epoch", current) == 0:
                closed.append({"user_id": user_id, "scope": data.get("scope"), "instance_id": data.get("instance_id")})
                if data.get("scope"):
                    client.srem(self._scope_key(str(data.get("scope"))), user_id)
        return closed

    def publish(self, scope: str, origin: str, kind: str, payload: Dict[str, Any]) -> int:
        scope = _require_presence_scope(scope)
        client = self._require()
        encoded = json.dumps({"scope": scope, "origin": origin, "kind": kind, "payload": payload, "created_epoch": time.time()})
        if len(encoded.encode("utf-8")) > MAX_EVENT_PAYLOAD_BYTES:
            raise ValueError("presence event payload is too large")
        event_id = int(client.incr(self.EVENT_COUNTER))
        client.zadd(self.EVENT_KEY, {encoded: event_id})
        return event_id

    def read_events(self, after_id: int, limit: int = 200) -> List[Dict[str, Any]]:
        client = self._require()
        raw = client.zrangebyscore(
            self.EVENT_KEY,
            f"({int(after_id)}",
            "+inf",
            start=0,
            num=max(1, min(int(limit), 500)),
            withscores=True,
        )
        events: List[Dict[str, Any]] = []
        for entry, score in raw:
            try:
                data = json.loads(entry)
            except ValueError:
                continue
            events.append({"id": int(score or 0), **data})
        events.sort(key=lambda item: item["id"])
        return events

    def max_event_id(self) -> int:
        client = self._require()
        return int(client.get(self.EVENT_COUNTER) or 0)

    def prune_events(self, now: Optional[float] = None) -> int:
        client = self._require()
        cutoff = (now if now is not None else time.time()) - EVENT_RETENTION_SECONDS
        removed = 0
        for entry in client.zrange(self.EVENT_KEY, 0, -1):
            try:
                created = float(json.loads(entry).get("created_epoch") or 0)
            except ValueError:
                created = 0
            if created < cutoff:
                removed += int(client.zrem(self.EVENT_KEY, entry) or 0)
        return removed

    # ── Shared activities (unverified adapter, mirrors the DB transport) ──

    ACTIVITY_PREFIX = "orvyne:presence:activity:"
    ACTIVITY_SCOPE_PREFIX = "orvyne:presence:activity-scope:"

    def _activity_key(self, activity_id: str) -> str:
        return f"{self.ACTIVITY_PREFIX}{activity_id}"

    def upsert_activity(self, record: Dict[str, Any], expected_version: Optional[int] = None) -> Optional[int]:
        client = self._require()
        from redis.exceptions import WatchError

        key = self._activity_key(record["activity_id"])
        for _attempt in range(3):
            with client.pipeline() as pipe:
                try:
                    pipe.watch(key)
                    raw = pipe.get(key)
                    current_version = 0
                    if raw:
                        try:
                            current_version = int(json.loads(raw).get("version") or 0)
                        except ValueError:
                            current_version = 0
                    if expected_version is not None and expected_version != current_version:
                        pipe.unwatch()
                        return None
                    new_record = dict(record)
                    new_record["version"] = current_version + 1
                    new_record["updated_epoch"] = time.time()
                    pipe.multi()
                    pipe.set(key, json.dumps(new_record), ex=3600)
                    pipe.sadd(f"{self.ACTIVITY_SCOPE_PREFIX}{record.get('scope', '')}", record["activity_id"])
                    pipe.execute()
                    return new_record["version"]
                except WatchError:
                    continue
        return None

    def get_activity(self, activity_id: str) -> Optional[Dict[str, Any]]:
        client = self._require()
        raw = client.get(self._activity_key(activity_id))
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    def list_activities(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        client = self._require()
        rows: List[Dict[str, Any]] = []
        for activity_id in client.smembers(f"{self.ACTIVITY_SCOPE_PREFIX}{scope}"):
            record = self.get_activity(activity_id)
            if record is not None:
                rows.append(record)
        rows.sort(key=lambda r: float(r.get("created_epoch") or 0))
        return rows

    def delete_activity(self, activity_id: str) -> bool:
        client = self._require()
        record = self.get_activity(activity_id)
        removed = bool(client.delete(self._activity_key(activity_id)))
        if record is not None:
            client.srem(f"{self.ACTIVITY_SCOPE_PREFIX}{record.get('scope', '')}", activity_id)
        return removed

    def prune_activities(self, cutoff_epoch: float) -> int:
        client = self._require()
        removed = 0
        for key in client.scan_iter(match=f"{self.ACTIVITY_PREFIX}*"):
            raw = client.get(key)
            if not raw:
                continue
            try:
                created = float(json.loads(raw).get("created_epoch") or 0)
            except ValueError:
                created = 0
            if created < cutoff_epoch:
                removed += int(client.delete(key) or 0)
        return removed


def _is_broker_failure(exc: BaseException) -> bool:
    """True when the error says the primary transport is unreachable, not that
    the request itself was invalid."""
    if isinstance(exc, (PresenceStoreUnavailable, AttributeError, ConnectionError, TimeoutError, OSError)):
        return True
    try:
        from redis.exceptions import RedisError
    except Exception:
        logger.debug("redis package not importable", exc_info=True)
        return False
    return isinstance(exc, RedisError)


class FallbackPresenceStore(PresenceStore):
    """Use the primary store while it answers; degrade to the fallback on failure.

    A broker that is reachable at selection time can still die later. This
    wrapper catches transport failures, routes calls to the fallback, and probes
    the primary again after ``retry_interval`` seconds so a recovered broker is
    used again. Methods the primary does not implement (instance health and
    takeover on the Redis adapter) also go to the fallback.

    Sessions and activities may follow whichever transport is available, but
    the event outbox never does: it is pinned to the fallback, which in the
    gateway is always the durable database transport. Two independent event
    histories would have two independent id sequences, so an acknowledgement
    for one transport's event N could be mistaken for the other transport's
    event N, and events published while the broker was down would be invisible
    after recovery. One outbox keeps every event durable, ordered and uniquely
    identified, and it lives beside the delivery journal that acknowledges it.
    """

    def __init__(self, primary: PresenceStore, fallback: PresenceStore, retry_interval: float = 5.0) -> None:
        self._primary = primary
        self._fallback = fallback
        self._retry_interval = retry_interval
        self._degraded_until = 0.0
        self._last_reconciled_to: str | None = None
        # Single authoritative event stream (see the class docstring).
        self._event_store = fallback

    @property
    def name(self) -> str:  # type: ignore[override]
        return self._primary.name if self._primary_usable() else self._fallback.name

    def _probe(self) -> bool:
        checker = getattr(self._primary, "verified", None) or getattr(self._primary, "available", None)
        if checker is None:
            return True
        try:
            return bool(checker())
        except Exception:
            logger.debug("Presence primary transport probe failed", exc_info=True)
            return False

    def _primary_usable(self) -> bool:
        if self._degraded_until <= 0:
            return True
        now = time.monotonic()
        if now < self._degraded_until:
            return False
        if self._probe():
            logger.info("Presence primary transport %s recovered", self._primary.name)
            self._degraded_until = 0.0
            self._reconcile(primary_to_fallback=False)
            return True
        self._degraded_until = now + self._retry_interval
        return False

    def _mark_degraded(self) -> None:
        if self._degraded_until <= 0:
            logger.warning("Presence primary transport %s failed; using %s", self._primary.name, self._fallback.name)
            self._reconcile(primary_to_fallback=True)
        self._degraded_until = time.monotonic() + self._retry_interval

    def _iter_scopes(self) -> list[str]:
        scopes = {"mall", "city"}
        # include home scopes already present in DB sessions
        try:
            db = database.get_db_session()
            try:
                rows: list[Any] = db.query(database.PresenceSessions.scope).distinct().all()
                for (scope,) in rows:
                    if isinstance(scope, str) and scope:
                        scopes.add(scope)
            finally:
                db.close()
        except Exception:
            logger.debug("presence scope discovery failed", exc_info=True)
        return sorted(scopes)

    def _reconcile(self, *, primary_to_fallback: bool) -> None:
        # Best-effort union reconciliation across the two stores.
        # Sessions: upsert active sessions from source into target.
        # Events: import events whose id is greater than target max id.
        # Stale sessions: prune both stores.
        source = self._primary if primary_to_fallback else self._fallback
        target = self._fallback if primary_to_fallback else self._primary
        direction = "primary->fallback" if primary_to_fallback else "fallback->primary"
        self._last_reconciled_to = direction
        try:
            # Sessions (union)
            scopes = self._iter_scopes()
            for scope in scopes:
                try:
                    for row in source.list_sessions(scope):
                        target.upsert_session(
                            user_id=str(row.get("user_id") or ""),
                            scope=str(row.get("scope") or scope),
                            instance_id=str(row.get("instance_id") or ""),
                            display_name=str(row.get("display_name") or "Player"),
                            state=dict(row.get("state") or {}),
                        )
                except Exception:
                    logger.warning("presence session reconciliation failed (%s scope=%s)", direction, scope, exc_info=True)
            # Events need no reconciliation: the outbox is pinned to the
            # database transport (``_event_store``), so there is only ever one
            # event history and one id sequence to acknowledge against.
            # Stale cleanup
            for store in (self._primary, self._fallback):
                try:
                    store.prune()
                except Exception:
                    logger.debug("presence prune failed during reconciliation", exc_info=True)
        except Exception:
            logger.warning("presence reconciliation failed (%s)", direction, exc_info=True)

    def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        if self._primary_usable():
            primary_method = getattr(self._primary, method, None)
            if primary_method is not None:
                try:
                    return primary_method(*args, **kwargs)
                except Exception as exc:
                    if not _is_broker_failure(exc):
                        raise
                    self._mark_degraded()
        return getattr(self._fallback, method)(*args, **kwargs)

    def available(self) -> bool:
        return self._call("available")

    def verified(self) -> bool:
        return self._call("available")

    def upsert_session(self, **kwargs: Any) -> Dict[str, Any]:
        return self._call("upsert_session", **kwargs)

    def update_session(self, **kwargs: Any) -> bool:
        return self._call("update_session", **kwargs)

    def close_session(self, **kwargs: Any) -> bool:
        return self._call("close_session", **kwargs)

    def list_sessions(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        return self._call("list_sessions", scope, now)

    def recent_session(self, user_id: str, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        return self._call("recent_session", user_id, now)

    def heartbeat(self, instance_id: str, user_ids: List[str], now: Optional[float] = None) -> int:
        return self._call("heartbeat", instance_id, user_ids, now)

    def prune(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        return self._call("prune", now)

    def publish(self, scope: str, origin: str, kind: str, payload: Dict[str, Any]) -> int:
        return self._event_store.publish(scope, origin, kind, payload)

    def read_events(self, after_id: int, limit: int = 200) -> List[Dict[str, Any]]:
        return self._event_store.read_events(after_id, limit)

    def max_event_id(self) -> int:
        return self._event_store.max_event_id()

    def prune_events(self, now: Optional[float] = None) -> int:
        return self._event_store.prune_events(now)

    # The delivery journal is a durability feature of the database transport;
    # always route it there even when Redis serves the outbox itself.
    @property
    def _journal(self) -> Any:
        return self._fallback

    def ack_event(self, instance_id: str, event_id: int, now: Optional[float] = None) -> None:
        self._journal.ack_event(instance_id, event_id, now)

    def fail_event(
        self, instance_id: str, event_id: int, error: str = "", max_attempts: int = 5, now: Optional[float] = None
    ) -> int:
        return int(self._journal.fail_event(instance_id, event_id, error, max_attempts, now) or 0)

    def resume_event_id(self, instance_id: str) -> int:
        return int(self._journal.resume_event_id(instance_id) or 0)

    def dead_letter_events(self, instance_id: str) -> List[Dict[str, Any]]:
        return list(self._journal.dead_letter_events(instance_id))

    def prune_event_deliveries(self, now: Optional[float] = None) -> int:
        return int(self._journal.prune_event_deliveries(now) or 0)

    def upsert_activity(self, record: Dict[str, Any], expected_version: Optional[int] = None) -> Optional[int]:
        return self._call("upsert_activity", record, expected_version)

    def get_activity(self, activity_id: str) -> Optional[Dict[str, Any]]:
        return self._call("get_activity", activity_id)

    def list_activities(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        return self._call("list_activities", scope, now)

    def delete_activity(self, activity_id: str) -> bool:
        return self._call("delete_activity", activity_id)

    def prune_activities(self, cutoff_epoch: float) -> int:
        return self._call("prune_activities", cutoff_epoch)

    def detect_unhealthy_instances(self, now: Optional[float] = None) -> Dict[str, List[str]]:
        return self._call("detect_unhealthy_instances", now)

    def force_rebalance_sessions(
        self, source_instance_id: str, target_instance_id: Optional[str] = None, now: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        return self._call("force_rebalance_sessions", source_instance_id, target_instance_id, now)

    def list_active_sessions(self, scope: str, now: Optional[float] = None) -> List[Dict[str, Any]]:
        return self._call("list_active_sessions", scope, now)


def create_presence_store() -> PresenceStore:
    """Choose the best configured transport without introducing a second system.

    Redis is selected only when its broker actually answers a ping. A configured
    URL with the package installed but no reachable server must fall back to
    the verified database transport rather than breaking shared presence. A
    working broker is wrapped so a later outage degrades to the database and
    recovers when the broker returns.
    """
    database_store = DatabasePresenceStore()
    redis_store = RedisPresenceStore()
    if redis_store.available() and redis_store.verified():
        return FallbackPresenceStore(redis_store, database_store)
    if redis_store.available():
        logger.warning("Redis presence broker is unreachable; falling back to database transport")
    return database_store


def presence_store_status() -> Dict[str, Any]:
    """Readiness of the shared transports. Never exposes broker credentials."""
    database_store = DatabasePresenceStore()
    redis_store = RedisPresenceStore()
    redis_ready = redis_store.available() and redis_store.verified()
    return {
        "selected": "redis" if redis_ready else database_store.name,
        "event_outbox": "database",
        "database": {"available": database_store.available(), "verified": True, "required": True, "role": "authoritative event outbox, delivery journal and default transport"},
        "redis": {
            "available": redis_store.available(),
            "verified": redis_store.verified(),
            "required": False,
            "configured": bool(redis_store.url),
            "role": "optional lower-latency session transport",
            "note": "Optional; events and their acknowledgements stay on the database outbox so a broker outage cannot lose or renumber them. Redis is reported verified only while its broker answers pings.",
        },
        "session_ttl_seconds": SESSION_TTL_SECONDS,
        "event_retention_seconds": EVENT_RETENTION_SECONDS,
    }
