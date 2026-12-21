"""Multiplayer world-instance and player-session persistence models.

These rows are the server-authoritative record of who is in which shared
world instance. Sockets and animation stay in the presence layer; this layer
owns durable membership, instance lifecycle, connection quality and the
monotonic sequence numbers used for reconciliation after a reconnect.
"""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)

from ..db_base import Base


class WorldInstances(Base):
    """One live instance of a destination (a "server" players share).

    Instances are allocated on demand, capped by ``capacity`` and closed when
    empty. ``population`` is maintained transactionally with membership rows so
    capacity checks cannot oversubscribe an instance. ``gateway_id`` plus
    ``lease_expires_epoch`` express which gateway currently owns the instance;
    an expired lease can be claimed by another gateway (failover).
    """

    __tablename__ = "world_instances"

    id = Column(String(64), primary_key=True)
    destination_id = Column(String(80), nullable=False, index=True)
    kind = Column(String(24), nullable=False, default="public")
    owner_id = Column(String(64), nullable=True, index=True)
    status = Column(String(16), nullable=False, default="active")
    capacity = Column(Integer, nullable=False, default=32)
    population = Column(Integer, nullable=False, default=0)
    gateway_id = Column(String(64), nullable=True, index=True)
    lease_expires_epoch = Column(Float, nullable=True)
    state_version = Column(Integer, nullable=False, default=0)
    state = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    closed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_world_instances_dest_status", "destination_id", "status"),
        Index("ix_world_instances_lease", "lease_expires_epoch"),
    )


class WorldInstanceMembers(Base):
    """A player's durable membership in one instance.

    ``status`` is ``active`` while the player is present, ``stale`` while a
    reconnect is still possible (the slot stays reserved during the grace
    window) and ``left`` afterwards. ``state`` carries the last authoritative
    coarse state other players may see, never private inventory or chat.
    """

    __tablename__ = "world_instance_members"

    id = Column(Integer, primary_key=True, index=True)
    instance_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False, default="visitor")
    status = Column(String(16), nullable=False, default="active")
    sequence = Column(Integer, nullable=False, default=0)
    state_version = Column(Integer, nullable=False, default=0)
    state = Column(JSON, nullable=False, default=dict)
    quality = Column(JSON, nullable=False, default=dict)
    joined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    left_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("instance_id", "user_id", name="uq_world_instance_member"),
        Index("ix_world_members_user_status", "user_id", "status"),
        Index("ix_world_members_instance_status", "instance_id", "status"),
    )


class PlayerWorldSessions(Base):
    """The current multiplayer session of one player (one row per user).

    ``epoch`` increments on every genuinely new entry and stays fixed across a
    reconnect, so a client can tell "resumed where I was" from "new session".
    The sequence fields are the reconciliation contract: the client's inputs are
    acknowledged monotonically and the server's state revisions never go back.
    """

    __tablename__ = "player_world_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    instance_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False, index=True)
    epoch = Column(Integer, nullable=False, default=1)
    phase = Column(String(16), nullable=False, default="active")
    last_input_sequence = Column(Integer, nullable=False, default=0)
    last_acked_sequence = Column(Integer, nullable=False, default=0)
    last_state_sequence = Column(Integer, nullable=False, default=0)
    state_version = Column(Integer, nullable=False, default=0)
    position = Column(JSON, nullable=False, default=dict)
    state = Column(JSON, nullable=False, default=dict)
    quality = Column(JSON, nullable=False, default=dict)
    resumed_count = Column(Integer, nullable=False, default=0)
    entered_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_heartbeat_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_epoch = Column(Float, nullable=False, default=0.0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_player_world_sessions_phase_expiry", "phase", "expires_epoch"),
    )


class WorldSessionEventKeys(Base):
    """Processed idempotency keys for multiplayer session commands.

    A retried enter/leave with the same key replays the recorded result instead
    of creating a second session or leaving twice.
    """

    __tablename__ = "world_session_event_keys"

    id = Column(Integer, primary_key=True, index=True)
    idempotency_key = Column(String(160), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(32), nullable=False)
    result = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WorldInstanceEvents(Base):
    """Append-only lifecycle log for instances (created, drained, closed...)."""

    __tablename__ = "world_instance_events"

    id = Column(Integer, primary_key=True, index=True)
    instance_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(32), nullable=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
