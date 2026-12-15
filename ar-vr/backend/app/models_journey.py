"""World journey/session persistence models (split from database.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey,
    Index, Integer, String, Text, UniqueConstraint, func, text,
)

from .db_base import Base, BaseModelMixin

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
