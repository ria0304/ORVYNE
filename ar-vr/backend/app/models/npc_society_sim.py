"""Persistent autonomous society simulation state."""
from __future__ import annotations

from sqlalchemy import JSON, DateTime, Integer, String, func

from ..db_base import Base, Column


class NpcSocietyDay(Base):
    """Idempotency marker and summary for one autonomous society simulation day."""

    __tablename__ = "npc_society_days"

    day_index = Column(Integer, primary_key=True)
    processed_at = Column(DateTime, nullable=False, server_default=func.now())
    summary = Column(JSON, nullable=False, default=dict)


class NpcAutonomousEvent(Base):
    """A world consequence emitted by autonomous NPC/society simulation."""

    __tablename__ = "npc_autonomous_events"

    id = Column(Integer, primary_key=True)
    event_id = Column(String(160), nullable=False, unique=True, index=True)
    day_index = Column(Integer, nullable=False, default=0, index=True)
    event_type = Column(String(40), nullable=False, index=True)
    title = Column(String(180), nullable=False)
    description = Column(String(600), nullable=True)
    npc_ids = Column(JSON, nullable=False, default=list)
    destination_id = Column(String(120), nullable=True, index=True)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


__all__ = ["NpcAutonomousEvent", "NpcSocietyDay"]
