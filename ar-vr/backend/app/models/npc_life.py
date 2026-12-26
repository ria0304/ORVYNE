"""NPC 2.0: world-scoped persistent life state for every inhabitant.

Unlike ``npc_depth_states`` (one row per player and NPC), a row here belongs
to the NPC itself: one identity shared by every gateway and session. Memory,
relationships, emotions, routine and the current activity live in this row, so
an NPC keeps its life when a player leaves an area, logs out, another gateway
takes over simulation, or the server restarts.

``version`` is bumped on every persisted change and is used for optimistic
concurrency: two gateways simulating the same NPC cannot silently overwrite
each other's important state.
"""
from __future__ import annotations

from sqlalchemy import JSON, DateTime, Float, Index, Integer, String, func
from sqlalchemy.ext.mutable import MutableDict, MutableList

from ..db_base import Base, Column


class NpcLifeState(Base):
    __tablename__ = "npc_life_states"

    id = Column(Integer, primary_key=True, index=True)
    # Globally unique, stable NPC id. Never derived from a player session.
    npc_id = Column(String(80), nullable=False, index=True)
    name = Column(String(80), nullable=False, default="Neighbour")
    archetype = Column(String(32), nullable=False, default="resident")
    home_place = Column(String(40), nullable=False, default="plaza")
    seed = Column(Integer, nullable=False, default=0)

    # Reproducible generated profile (see npc_life.generate_*).
    personality = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    identity = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)

    needs = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    emotions = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    mood = Column(Float, nullable=False, default=0.0)
    relationships = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    memories = Column(MutableList.as_mutable(JSON), nullable=False, default=list)
    routine = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    objectives = Column(MutableList.as_mutable(JSON), nullable=False, default=list)
    history = Column(MutableList.as_mutable(JSON), nullable=False, default=list)

    # Social circumstances (owned by npc_society, lazily initialised).
    career = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)
    finances = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)
    # Balance is validated on every write: cannot go below 0 without explicit overdraft flag
    finances = Column(MutableDict.as_mutable(JSON), nullable=True, default=lambda: {"balance": 0.0})
    housing = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)
    family = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)
    education = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)
    # Reputation and ongoing personal stories (owned by npc_story).
    reputation = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)
    story = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)
    # Physical movement/journey state (owned by npc_world).
    movement = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)

    current_activity = Column(String(64), nullable=False, default="idle")
    current_place = Column(String(40), nullable=False, default="plaza")
    activity_started_at = Column(Float, nullable=False, default=0.0)  # game time in days (float)
    activity_until = Column(Float, nullable=False, default=0.0)
    last_decision = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    decision_cooldowns = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)

    # Game time (day + fraction) covered by simulation.
    simulated_until = Column(Float, nullable=False, default=0.0)
    # Optimistic concurrency guard shared across gateways.
    version = Column(Integer, nullable=False, default=0)
    # Simulation ownership lease (wall-clock epoch seconds) shared by gateways.
    sim_owner = Column(String(80), nullable=True, index=True)
    sim_lease_until = Column(Float, nullable=True)
    # Idempotency keys, metrics and scheduler bookkeeping (owned by npc_runtime).
    runtime = Column(MutableDict.as_mutable(JSON), nullable=True, default=dict)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_npc_life_npc_id", "npc_id", unique=True),)


__all__ = ["NpcLifeState"]
