"""Agent 2 (A3): persistent NPC-depth state, one row per (user, npc).

Separate from the legacy ``npc_states``/``npc_friendships`` tables, which
keep working untouched: this table carries the richer depth state (mood,
needs, goals progress, relationships to other NPCs, remembered outfits and
events) so it survives venue unload, logout and server restart.
"""
from __future__ import annotations

from sqlalchemy import JSON, Column, DateTime, Float, Index, Integer, String, func
from sqlalchemy.ext.mutable import MutableDict, MutableList

from ..db_base import Base

# ── World simulation state ──────────────────────────────────────────────

class WorldSimulationState(Base):
    __tablename__ = "world_simulation_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=True, index=True)
    sim_day = Column(Integer, nullable=False, default=1)
    sim_hour = Column(Integer, nullable=False, default=9)
    season = Column(String(16), nullable=False, default="spring")
    weather = Column(String(16), nullable=False, default="clear")
    weather_timer = Column(Integer, nullable=True)
    shop_restock_timer = Column(Integer, nullable=True, default=3)
    last_update = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_world_simulation_state", "id"),)


# ── World simulation state ──────────────────────────────────────────────

__all__ = ["NpcDepthState", "WorldSimulationState"]


class NpcDepthState(Base):
    __tablename__ = "npc_depth_states"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    npc_id = Column(String(80), nullable=False, index=True)
    mood = Column(Float, nullable=False, default=0.5)
    energy = Column(Float, nullable=False, default=0.5)
    relationship = Column(String(16), nullable=False, default="neutral")  # rival|neutral|friend
    affinity = Column(Float, nullable=False, default=0.0)  # -1..1 toward the player
    interactions = Column(Integer, nullable=False, default=0)
    gifts = Column(Integer, nullable=False, default=0)
    goal_progress = Column(Float, nullable=False, default=0.0)
    shop_open = Column(Integer, nullable=False, default=0)  # shopkeepers only (1/0)
    stock = Column(Integer, nullable=False, default=0)
    bags_carried = Column(Integer, nullable=False, default=0)  # shoppers only
    seen_outfits = Column(MutableList.as_mutable(JSON), nullable=False, default=list)
    memories = Column(MutableList.as_mutable(JSON), nullable=False, default=list)
    npc_relationships = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    last_seen_day = Column(Integer, nullable=False, default=0)
    # Individual life model fields
    needs = Column(MutableDict.as_mutable(JSON), nullable=True)  # hunger, thirst, hygiene, etc. (may be None initially)
    preferences = Column(MutableDict.as_mutable(JSON), nullable=True)  # likes, dislikes, interests
    skills = Column(MutableDict.as_mutable(JSON), nullable=True)  # leveled skills
    social_connections = Column(MutableDict.as_mutable(JSON), nullable=True)  # npc_id -> relationship
    personal_history = Column(MutableList.as_mutable(JSON), nullable=True)  # significant events
    long_term_ambitions = Column(MutableList.as_mutable(JSON), nullable=True)  # multi-stage goals
    current_activity = Column(String(64), nullable=True, default="idle")
    # Event system fields
    active_events = Column(MutableList.as_mutable(JSON), nullable=True, default=list)  # currently active events
    event_history = Column(MutableList.as_mutable(JSON), nullable=True, default=list)  # historical events
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_npc_depth_user_npc", "user_id", "npc_id", unique=True),)
