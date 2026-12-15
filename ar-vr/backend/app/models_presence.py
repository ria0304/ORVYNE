"""Presence session/event persistence models (split from database.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey,
    Index, Integer, String, Text, UniqueConstraint, func, text,
)

from .db_base import Base, BaseModelMixin

class PresenceSessions(Base):
    """Cross-process presence state for one connected user.

    The in-process hub owns sockets; this row is the shared truth every gateway
    instance can read: who is connected, to which instance, where they are and
    what companion state they share. ``user_id`` is unique so a second
    connection replaces the first instead of duplicating the user.
    """

    __tablename__ = "presence_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    scope = Column(String(96), nullable=False, index=True)
    instance_id = Column(String(64), nullable=False, index=True)
    display_name = Column(String(48), nullable=False, default="")
    state = Column(JSON, nullable=False, default=dict)
    connected_epoch = Column(Float, nullable=False, default=0.0)
    heartbeat_epoch = Column(Float, nullable=False, default=0.0)
    closed_epoch = Column(Float, nullable=True)


class PresenceEvents(Base):
    """Append-only presence outbox for cross-process delivery.

    Every gateway instance keeps a cursor and delivers events produced by the
    other instances to its own sockets. Old rows are pruned by the bridge.
    """

    __tablename__ = "presence_events"

    id = Column(Integer, primary_key=True, index=True)
    scope = Column(String(96), nullable=False, index=True)
    origin = Column(String(64), nullable=False)
    kind = Column(String(32), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    created_epoch = Column(Float, nullable=False, default=0.0)

    __table_args__ = (
        Index("ix_presence_events_created", "created_epoch"),
        Index("ix_presence_events_scope_id", "scope", "id"),
    )
