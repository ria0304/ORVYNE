"""Persistent monotonic pass counter for fair NPC spatial scheduling."""
from __future__ import annotations

from sqlalchemy import DateTime, Integer, String, func

from ..db_base import Base, Column


class NpcSpatialPassState(Base):
    __tablename__ = "npc_spatial_pass_state"

    id = Column(Integer, primary_key=True)
    pass_tick = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class NpcSpatialSlot(Base):
    """Indexed schedule row per NPC, so a pass never scans the whole population."""

    __tablename__ = "npc_spatial_slots"

    npc_id = Column(String(80), primary_key=True)
    region = Column(String(32), nullable=False, default="", index=True)
    tier = Column(String(8), nullable=False, default="lod")
    next_due_tick = Column(Integer, nullable=False, default=0, index=True)
    deferred_age = Column(Integer, nullable=False, default=0)


__all__ = ["NpcSpatialPassState", "NpcSpatialSlot"]
