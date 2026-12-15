"""Luna companion + pets persistence models (split from database.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey,
    Index, Integer, String, Text, UniqueConstraint, func, text,
)

from .db_base import Base, BaseModelMixin

# ── Luna state persistence ──────────────────────────────────────────────────

class LunaState(BaseModelMixin, Base):
    """Luna robot companion state persistence.

    Stores Luna following preferences, expressions, voice settings, battery,
    zone, and speech status per user account.
    """

    __tablename__ = "luna_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    is_following = Column(Boolean, default=True)
    following_offset = Column(JSON, nullable=True, default=dict)  # {x, y, z}
    current_expression = Column(String(50), default="idle")  # idle, happy, thinking, walking, sleepy
    voice_volume = Column(Float, default=0.8)
    voice_muted = Column(Boolean, default=False)
    battery = Column(Integer, default=100)
    zone = Column(String(50), default="")
    interaction_status = Column(String(50), default="idle")  # idle, providing_help
    speech_active = Column(Boolean, default=False)
    speech_text = Column(String(500), default="")
    dismissible = Column(Boolean, default=True)
    last_seen = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = ()


class LunaCompanion(BaseModelMixin, Base):
    """One persistent Luna robot identity per ORVYNE user.

    This is Luna's *identity* (name and cosmetic configuration), separate from
    ``LunaState`` (transient behaviour such as following, expression, battery).
    The unique index on ``user_id`` guarantees a user can never be provisioned
    a second companion, even under concurrent first requests.
    """

    __tablename__ = "luna_companions"

    user_id = Column(String(64), nullable=False)
    name = Column(String(40), nullable=False, default="Luna")
    shell_color = Column(String(7), nullable=False, default="#4a3d67")
    eye_color = Column(String(7), nullable=False, default="#00ffcc")
    accent_color = Column(String(7), nullable=False, default="#5d5185")
    theme = Column(String(24), nullable=False, default="companion")
    accessory = Column(String(24), nullable=False, default="none")
    share_in_presence = Column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        Index("ux_luna_companion_user", "user_id", unique=True),
    )


class Pets(BaseModelMixin, Base):
    """An adopted companion animal owned by exactly one ORVYNE user.

    Needs are stored as JSON and decayed from ``last_cared_at`` by the pet
    service on read, so a pet keeps living while its owner is away without a
    background worker. Care cooldowns are per action in ``cooldowns``.
    """

    __tablename__ = "pets"

    user_id = Column(String(64), nullable=False, index=True)
    pet_id = Column(String(64), nullable=False)
    species = Column(String(16), nullable=False)  # dog | cat | bird
    name = Column(String(40), nullable=False)
    coat_color = Column(String(7), nullable=False, default="#c9a96e")
    accessory = Column(String(24), nullable=False, default="none")
    needs = Column(JSON, nullable=False, default=dict)
    cooldowns = Column(JSON, nullable=False, default=dict)
    last_cared_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ux_pets_user_pet", "user_id", "pet_id", unique=True),
    )


class PetEvents(Base):
    """Append-only history of pet adoption and care actions."""

    __tablename__ = "pet_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    pet_id = Column(String(64), nullable=False)
    action = Column(String(24), nullable=False)
    detail = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_pet_events_user_pet", "user_id", "pet_id"),
    )


class LunaReminders(BaseModelMixin, Base):
    """A personal reminder owned by one ORVYNE user and delivered by Luna.

    Reminders are part of Luna's relationship with her owner, not a global
    chat log: every query is scoped by ``user_id``.
    """

    __tablename__ = "luna_reminders"

    user_id = Column(String(64), nullable=False, index=True)
    reminder_id = Column(String(64), nullable=False)
    text = Column(String(200), nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_luna_reminders_user_reminder", "user_id", "reminder_id", unique=True),
        Index("ix_luna_reminders_user_due", "user_id", "due_at"),
    )


class MemoryFavourites(BaseModelMixin, Base):
    """A user's saved favourite ORVYNE memory.

    The snapshot is a small, validated copy of the timeline entry so a
    favourite remains meaningful even if the source row is later deleted.
    Every query is scoped by ``user_id``.
    """

    __tablename__ = "memory_favourites"

    user_id = Column(String(64), nullable=False, index=True)
    memory_id = Column(String(140), nullable=False)
    snapshot = Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        Index("ux_memory_favourite_user_memory", "user_id", "memory_id", unique=True),
    )
