"""Interactive world-object + destination-visit models (split from database.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey,
    Index, Integer, String, Text, UniqueConstraint, func, text,
)

from .db_base import Base, BaseModelMixin

# ── Phase 6: expansive world, user-generated content, experiences ────────────

class InteractiveObjectStates(BaseModelMixin, Base):
    """Persistent state of one interactive world object for one user.

    Objects are data-driven (see ``world_objects.OBJECT_KINDS``): the row stores
    only the per-user state bag, never geometry. ``object_key`` is stable across
    scenes so a door keeps its open/locked state when the user returns.
    """

    __tablename__ = "interactive_object_states"

    user_id = Column(String(64), nullable=False, index=True)
    object_key = Column(String(120), nullable=False)
    location_id = Column(String(80), nullable=False, default="home")
    kind = Column(String(32), nullable=False)
    state = Column(JSON, nullable=False, default=dict)
    interaction_count = Column(Integer, nullable=False, default=0)
    last_interacted_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_interactive_object_user_key", "user_id", "object_key", unique=True),
        Index("ix_interactive_object_user_location", "user_id", "location_id"),
    )


class WorldDestinationVisits(BaseModelMixin, Base):
    """Discovery record for one ORVYNE destination per user."""

    __tablename__ = "world_destination_visits"

    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False)
    category = Column(String(24), nullable=False, default="recreational")
    visit_count = Column(Integer, nullable=False, default=1)
    first_visited_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_visited_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_destination_visit_user_dest", "user_id", "destination_id", unique=True),
    )
