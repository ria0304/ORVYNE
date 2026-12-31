"""Persistent monotonic pass counter for fair NPC spatial scheduling."""
from __future__ import annotations

from sqlalchemy import DateTime, Integer, func

from ..db_base import Base, Column


class NpcSpatialPassState(Base):
    __tablename__ = "npc_spatial_pass_state"

    id = Column(Integer, primary_key=True)
    pass_tick = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


__all__ = ["NpcSpatialPassState"]
