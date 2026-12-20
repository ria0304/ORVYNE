"""World journey/session persistence models (split from database.py)."""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    func,
)

from ..db_base import Base

# ── World runtime: destination sessions and journey progress ──────────────────

class WorldDestinationSessions(Base):
    """One user's last runtime session per destination.

    The client world runtime is authoritative for what is on screen; this row is
    the server's record of which destination the user entered, when, and how
    many times, so returning users resume where they were and presence/social
    features can know where someone is. Ephemeral movement is never stored here.
    """

    __tablename__ = "world_destination_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False)
    phase = Column(String(16), nullable=False, default="active")
    entered_count = Column(Integer, nullable=False, default=1)
    last_phase = Column(String(16), nullable=False, default="active")
    entered_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_session_user_dest", "user_id", "destination_id", unique=True),
    )


class WorldDestinationEntryKeys(Base):
    """Processed entry idempotency keys for destination entries.

    A row is written atomically with the entry increment it represents. A
    retry of the same key therefore replays the recorded entry, while a new
    key for an already-visited destination still counts as a fresh visit.
    """

    __tablename__ = "world_destination_entry_keys"

    id = Column(Integer, primary_key=True, index=True)
    idempotency_key = Column(String(160), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_entry_key", "idempotency_key", unique=True),
    )


class WorldJourneyProgress(Base):
    """Server-authoritative journey/quest progress for one user and stage.

    Replaces the browser-only journey as the source of truth (the client keeps a
    cache). ``stage`` is a journey stage id (home, style, shop, discover, drive,
    belong) or a future quest id. Completion is recorded once with the world
    event that completed it, so progress is cross-device and auditable.
    """

    __tablename__ = "world_journey_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    stage = Column(String(48), nullable=False)
    completed = Column(Boolean, nullable=False, default=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    source_event = Column(String(120), nullable=False, default="")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_journey_user_stage", "user_id", "stage", unique=True),
    )


class WorldActivityCompletions(Base):
    """One row per destination activity a user has actually completed.

    The venue explorer runs the activity locally (movement, timing, markers) and
    reports the result here. The unique (user_id, activity_id) index makes the
    report idempotent, so re-entering a venue or retrying a request never
    double-awards progression.
    """

    __tablename__ = "world_activity_completions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False, index=True)
    activity_id = Column(String(120), nullable=False)
    shared_with = Column(Integer, nullable=False, default=0)
    completed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_activity_user_activity", "user_id", "activity_id", unique=True),
    )


class WorldDestinationCommissions(Base):
    """One server-adjudicated daily commission per user and destination.

    The world catalogue advertises destination activities, but a commission is
    a short, replayable piece of gameplay inside the venue: three reasoning
    rounds drawn deterministically from the mechanism's curated bank, with
    limited focus. The server owns the answers, the attempt state and the
    once-per-game-day reward, so reloads, devices and retries agree.

    ``state`` stores the generated rounds (including the correct option) and
    the player's history; API serializers strip the answers before responding.
    """

    __tablename__ = "world_destination_commissions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False, index=True)
    day_index = Column(Integer, nullable=False, index=True)
    commission_id = Column(String(120), nullable=False)
    mechanic = Column(String(32), nullable=False)
    status = Column(String(16), nullable=False, default="active")
    focus = Column(Integer, nullable=False, default=4)
    round_index = Column(Integer, nullable=False, default=0)
    rounds_total = Column(Integer, nullable=False, default=3)
    state = Column(JSON, nullable=False, default=dict)
    xp_awarded = Column(Integer, nullable=False, default=0)
    reward_credits = Column(Integer, nullable=False, default=0)
    reward_paid = Column(Boolean, nullable=False, default=False)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_commission_user_commission", "user_id", "commission_id", unique=True),
        Index("ix_world_commission_user_dest_day", "user_id", "destination_id", "day_index"),
    )
