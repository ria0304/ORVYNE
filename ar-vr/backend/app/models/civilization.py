"""Persistent snapshots for autonomous civilization simulation."""
from __future__ import annotations

from sqlalchemy import JSON, DateTime, Integer, String, func

from ..db_base import Base, Column


class CivilizationDay(Base):
    """Idempotency marker and daily civilization snapshot."""

    __tablename__ = "civilization_days"

    day_index = Column(Integer, primary_key=True)
    processed_at = Column(DateTime, nullable=False, server_default=func.now())
    summary = Column(JSON, nullable=False, default=dict)


class CivilizationMetric(Base):
    """Named civilization metric captured for a day."""

    __tablename__ = "civilization_metrics"

    id = Column(Integer, primary_key=True)
    day_index = Column(Integer, nullable=False, index=True, default=0)
    metric_key = Column(String(80), nullable=False, index=True)
    value = Column(Integer, nullable=False, default=0)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


__all__ = ["CivilizationDay", "CivilizationMetric"]
