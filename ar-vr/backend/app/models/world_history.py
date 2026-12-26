"""World history, snapshots and state versions (living-world persistence).

These tables were introduced by the world-persistence migration and are the
durable memory of the world: incremental snapshots, an append-only change
history, and per-key versions used for optimistic concurrency and conflict
resolution.
"""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    TIMESTAMP,
    Boolean,
    Index,
    Integer,
    String,
    Text,
    func,
)

from ..db_base import Base, Column


class WorldSnapshots(Base):
    """A point-in-time snapshot of one slice of world state."""

    __tablename__ = "world_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    snapshot_type = Column(String(32), nullable=False)  # incremental|periodic|manual
    state_key = Column(String(128), nullable=False)  # weather|economy|neighbourhood|...
    state_data = Column(JSON, nullable=False)
    generated_at = Column(TIMESTAMP(), nullable=False, server_default=func.now())
    checksum = Column(String(64), nullable=False)

    __table_args__ = (
        Index("ix_world_snapshots_user_key", "user_id", "state_key"),
        Index("ix_world_snapshots_generated", "generated_at"),
    )


class WorldStateHistory(Base):
    """Append-only record of one world-state change."""

    __tablename__ = "world_state_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    change_type = Column(String(32), nullable=False)
    previous_state = Column(JSON, nullable=True)
    new_state = Column(JSON, nullable=False)
    changed_by = Column(String(255), nullable=True)
    changed_at = Column(TIMESTAMP(), nullable=False, server_default=func.now())
    reason = Column(String(255), nullable=True)
    dedupe_key = Column(String(255), nullable=True, unique=True, index=True)

    __table_args__ = (
        Index("ix_world_state_history_user", "user_id", "changed_at"),
        Index("ix_world_state_history_type", "change_type"),
    )


class WorldEventManagement(Base):
    """Scheduled/managed world events (admin or player organised)."""

    __tablename__ = "world_event_management"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(128), nullable=False, unique=True, index=True)
    organizer_user_id = Column(String(255), nullable=False, index=True)
    event_type = Column(String(32), nullable=False)
    title = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    scheduled_day = Column(Integer, nullable=False)
    scheduled_hour = Column(Integer, nullable=False, server_default="14")
    target_destination = Column(String(120), nullable=True)
    max_participants = Column(Integer, nullable=True)
    current_participants = Column(Integer, nullable=False, server_default="0")
    is_active = Column(Boolean, nullable=False, server_default="0")
    created_at = Column(TIMESTAMP(), nullable=False, server_default=func.now())
    cancelled_at = Column(TIMESTAMP(), nullable=True)


class WorldStateVersions(Base):
    """Version marker for one (user, state_key) used to detect conflicts."""

    __tablename__ = "world_state_versions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    state_key = Column(String(128), nullable=False)
    state_hash = Column(String(64), nullable=False)
    source_event = Column(String(128), nullable=True)
    occurred_at = Column(TIMESTAMP(), nullable=False, server_default=func.now())
    resolved_at = Column(TIMESTAMP(), nullable=True)
    resolution = Column(String(64), nullable=True)

    __table_args__ = (
        Index("ix_world_state_versions_user", "user_id", "version"),
        Index("ix_world_state_versions_key", "user_id", "state_key"),
    )
