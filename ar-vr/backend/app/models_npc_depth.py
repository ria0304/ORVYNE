"""Agent 2 (A3): persistent NPC-depth state, one row per (user, npc).

Separate from the legacy ``npc_states``/``npc_friendships`` tables, which
keep working untouched: this table carries the richer depth state (mood,
needs, goals progress, relationships to other NPCs, remembered outfits and
events) so it survives venue unload, logout and server restart.
"""
from __future__ import annotations

from sqlalchemy import JSON, Column, DateTime, Float, Index, Integer, String, UniqueConstraint, func

from .db_base import Base

__all__ = ["NpcDepthState"]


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
    seen_outfits = Column(JSON, nullable=False, default=list)
    memories = Column(JSON, nullable=False, default=list)
    npc_relationships = Column(JSON, nullable=False, default=dict)
    last_seen_day = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_npc_depth_user_npc", "user_id", "npc_id", unique=True),)
