"""Durable cross-gateway delivery for shared world simulation domain events.

Events are appended to ``world_domain_events`` inside the transaction that
produces them, so a rolled-back simulation day never emits committed events.
Each gateway keeps its own delivery cursor in ``world_domain_event_cursors``
and replays events authored by other gateways through the local event bus.
"""
from __future__ import annotations

import logging
import os
import socket
import uuid
from typing import Any, Dict, Optional

from .events import DomainEvent, WorldEventBus, get_event_bus

logger = logging.getLogger(__name__)

_GATEWAY_ID: Optional[str] = None


def local_gateway_id() -> str:
    """Stable identity for this gateway process, unique across co-located workers."""
    global _GATEWAY_ID
    if _GATEWAY_ID is not None:
        return _GATEWAY_ID
    configured = (
        os.environ.get("ORVYNE_GATEWAY_ID")
        or os.environ.get("ORVYNE_INSTANCE_ID")
        or ""
    ).strip()
    if configured:
        return configured
    if _GATEWAY_ID is None:
        _GATEWAY_ID = f"{socket.gethostname() or 'gateway'}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
    return _GATEWAY_ID


def enqueue_domain_event(
    db: Any,
    event_type: str,
    payload: Dict[str, Any] | None = None,
    *,
    day: int = 0,
    event_id: str | None = None,
    source: str | None = None,
) -> DomainEvent:
    """Append one deduplicated domain event inside the caller's transaction."""
    from ... import database

    event = DomainEvent(
        type=str(event_type),
        payload=dict(payload or {}),
        day=int(day),
        source=str(source or local_gateway_id()),
    )
    key = str(event_id or f"evt:{uuid.uuid4().hex}")
    existing = db.query(database.WorldDomainEvent).filter_by(event_id=key).first()
    if existing is not None:
        return DomainEvent(
            type=existing.event_type,
            payload=dict(existing.payload or {}),
            day=int(existing.day_index),
            occurred_at=existing.occurred_at.isoformat() if existing.occurred_at else event.occurred_at,
            source=existing.source,
        )
    from sqlalchemy.exc import IntegrityError

    row = database.WorldDomainEvent(
        event_id=key,
        event_type=event.type,
        day_index=event.day,
        source=event.source,
        payload=event.payload,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.query(database.WorldDomainEvent).filter_by(event_id=key).first()
        if existing is not None:
            return DomainEvent(
                type=existing.event_type,
                payload=dict(existing.payload or {}),
                day=int(existing.day_index),
                occurred_at=existing.occurred_at.isoformat() if existing.occurred_at else event.occurred_at,
                source=existing.source,
            )
        raise
    return event


def pump_domain_events(
    db: Any,
    *,
    gateway_id: str | None = None,
    bus: WorldEventBus | None = None,
    limit: int = 200,
) -> Dict[str, Any]:
    """Deliver events written by other gateways to this gateway's event bus."""
    from ... import database

    owner = str(gateway_id or local_gateway_id())
    target_bus = bus or get_event_bus()
    cursor = db.get(database.WorldDomainEventCursor, owner)
    if cursor is None:
        cursor = database.WorldDomainEventCursor(gateway_id=owner, last_event_id=0)
        db.add(cursor)
        try:
            db.flush()
        except Exception:
            db.rollback()
            cursor = db.get(database.WorldDomainEventCursor, owner)
            if cursor is None:
                raise
    last_id = int(cursor.last_event_id or 0)
    rows = (
        db.query(database.WorldDomainEvent)
        .filter(
            database.WorldDomainEvent.id > last_id,
            database.WorldDomainEvent.source != owner,
        )
        .order_by(database.WorldDomainEvent.id)
        .limit(max(1, min(1000, int(limit))))
        .all()
    )
    delivered = 0
    for row in rows:
        event = DomainEvent(
            type=row.event_type,
            payload=dict(row.payload or {}),
            day=int(row.day_index),
            occurred_at=row.occurred_at.isoformat() if row.occurred_at else None,
            source=row.source,
        )
        target_bus.publish(event.type, event.payload, day=event.day, source=event.source)
        delivered += 1
        last_id = int(row.id)
        cursor.last_event_id = last_id
        db.flush()
    db.commit()
    return {"gateway_id": owner, "delivered": delivered, "last_event_id": last_id}


__all__ = [
    "enqueue_domain_event",
    "local_gateway_id",
    "pump_domain_events",
]
