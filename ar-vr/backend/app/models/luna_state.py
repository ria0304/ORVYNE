"""Luna messages/memory/proactive persistence models (split from database.py)."""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    func,
)

from ..db_base import Base, Column


class LunaMessage(Base):
    """Persisted Luna conversation turns per ORVYNE user."""

    __tablename__ = "luna_messages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    text = Column(Text, nullable=False)
    intent = Column(String(40), nullable=True)
    source = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LunaMemory(Base):
    """Personal memory for Luna, scoped to one ORVYNE user.

    Categories: short_term, long_term, episodic. Each memory is user-owned,
    versioned, and subject to inspection, correction and deletion by the owner.
    """

    __tablename__ = "luna_memory"

    id = Column(Integer, primary_key=True, index=True)
    memory_id = Column(String(80), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    category = Column(String(32), nullable=False)  # short_term | long_term | episodic
    content = Column(Text, nullable=False)
    source = Column(String(64), nullable=True)
    confidence = Column(String(16), nullable=False, default="medium")  # low | medium | high
    importance = Column(Integer, nullable=False, default=5)  # 1-10
    expires_at = Column(DateTime(timezone=True), nullable=True)
    approved = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_luna_memory_user_memory", "user_id", "memory_id", unique=True),
        Index("ux_luna_memory_user_category", "user_id", "category"),
    )


class LunaProactiveSuggestion(Base):
    """Event-driven proactive suggestion state per user.

    Tracks cooldowns, dismissals and delivery so suggestions are not repeated
    intrusively.
    """

    __tablename__ = "luna_proactive_suggestions"

    id = Column(Integer, primary_key=True, index=True)
    suggestion_id = Column(String(80), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    category = Column(String(40), nullable=False)  # unfinished_design, completed_craft, venue_entry, saved_outfit, unfinished_objective
    title = Column(String(160), nullable=False)
    body = Column(Text, nullable=False)
    delivered_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    delivered_epoch = Column(Float, nullable=False)
    dismissed_at = Column(DateTime(timezone=True), nullable=True)
    cooldown_until = Column(DateTime(timezone=True), nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        Index("ux_luna_proactive_user_suggestion", "user_id", "suggestion_id", unique=True),
        Index("ux_luna_proactive_user_category", "user_id", "category"),
    )


class LunaProactiveState(Base):
    """Authoritative cooldown/dismissal state, one row per (user, category).

    Delivery claims this row with a single conditional UPDATE (or a unique
    INSERT for the first delivery), so concurrent requests on any worker can
    never both deliver the same category inside its cooldown window.
    ``luna_proactive_suggestions`` remains the delivery history.
    """

    __tablename__ = "luna_proactive_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False)
    category = Column(String(40), nullable=False)
    last_delivered_epoch = Column(Float, nullable=False, default=0.0)
    dismissed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_luna_proactive_state_user_category", "user_id", "category", unique=True),
    )


class LunaConfirmation(Base):
    """Persistent, one-time confirmation tokens for Luna tool actions.

    Replaces the in-memory pending-confirmation store so confirmations survive
    backend restarts and multiple workers. Token hashes are stored (never
    plaintext), and each token is bound to a user, tool, payload and expiry.
    """

    __tablename__ = "luna_confirmations"

    id = Column(Integer, primary_key=True, index=True)
    confirmation_id = Column(String(80), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    tool = Column(String(80), nullable=False)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    payload = Column(JSON, nullable=False)  # staged tool args
    prompt = Column(String(400), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)
    consumed_by = Column(String(64), nullable=True)

    __table_args__ = (
        Index("ix_luna_confirmation_user_tool", "user_id", "tool"),
        Index("ix_luna_confirmation_expires_at", "expires_at"),
    )


class LunaProactiveConfig(Base):
    """Per-user proactive suggestion configuration.

    Persisted so enabled/quiet_mode/per-category preferences survive restarts
    and are consistent across workers.
    """

    __tablename__ = "luna_proactive_config"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    quiet_mode = Column(Boolean, nullable=False, default=False)
    per_category = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_luna_proactive_config_user", "user_id", unique=True),
    )

class LunaTask(Base):
    """Durable, user-scoped multi-step Luna task plan.

    Stores planned tool steps and execution state so a task can be resumed
    after confirmation, failure, or restart without replaying side effects.
    """

    __tablename__ = "luna_tasks"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(String(80), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    goal = Column(String(240), nullable=False)
    status = Column(String(32), nullable=False, default="pending")  # pending|running|awaiting_confirmation|failed|completed|cancelled
    current_step = Column(Integer, nullable=False, default=0)
    steps = Column(JSON, nullable=False, default=list)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_luna_task_user_task", "user_id", "task_id", unique=True),
    )
