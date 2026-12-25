"""Player progression and legacy state."""
from __future__ import annotations

from sqlalchemy import JSON, DateTime, Float, Integer, String, func
from sqlalchemy.ext.mutable import MutableDict, MutableList

from ..db_base import Base, Column


class PlayerProgression(Base):
    __tablename__ = "player_progression"

    id = Column(Integer, primary_key=True)
    user_id = Column(String(255), nullable=False, unique=True, index=True)
    level = Column(Integer, nullable=False, default=1)
    reputation = Column(Float, nullable=False, default=0.5)
    social_influence = Column(Float, nullable=False, default=0.1)
    career = Column(String(80), nullable=False, default="resident")
    skills = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    achievements = Column(MutableList.as_mutable(JSON), nullable=False, default=list)
    legacy = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class PlayerProgressionEvent(Base):
    __tablename__ = "player_progression_events"

    id = Column(Integer, primary_key=True)
    event_id = Column(String(160), nullable=False, unique=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    day_index = Column(Integer, nullable=False, default=0, index=True)
    kind = Column(String(40), nullable=False, index=True)
    title = Column(String(180), nullable=False)
    details = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


__all__ = ["PlayerProgression", "PlayerProgressionEvent"]
