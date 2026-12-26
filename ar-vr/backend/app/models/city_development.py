"""Dynamic city development: districts, buildings and development projects."""
from __future__ import annotations

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text, UniqueConstraint, func

from ..db_base import Base, Column


class CityDistrict(Base):
    """One evolving city district, anchored to a destination."""

    __tablename__ = "city_districts"

    id = Column(Integer, primary_key=True, index=True)
    district_id = Column(String(96), nullable=False, unique=True, index=True)
    destination_id = Column(String(120), nullable=False, unique=True, index=True)
    name = Column(String(120), nullable=False)
    district_type = Column(String(32), nullable=False, default="mixed")
    zone_type = Column(String(32), nullable=True, default=None)  # e.g., "downtown", "industrial", "cultural", "residential_suburb"
    population = Column(Integer, nullable=False, default=0)
    development_level = Column(Integer, nullable=False, default=1)
    land_value = Column(Integer, nullable=False, default=1000)
    attractiveness = Column(Float, nullable=False, default=0.5)
    infrastructure_score = Column(Float, nullable=False, default=0.5)
    residential_capacity = Column(Integer, nullable=False, default=0)
    commercial_capacity = Column(Integer, nullable=False, default=0)
    growth_rate = Column(Float, nullable=False, default=0.0)
    last_updated_day = Column(Integer, nullable=False, default=0)
    district_metadata = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_city_district_type", "district_type"),
        UniqueConstraint("destination_id", name="ux_city_district_destination"),
    )


class CityBuilding(Base):
    """Current operational state of a dynamic city building."""

    __tablename__ = "city_buildings"

    id = Column(Integer, primary_key=True, index=True)
    building_id = Column(String(128), nullable=False, unique=True, index=True)
    district_id = Column(String(96), nullable=False, index=True)
    destination_id = Column(String(120), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    building_type = Column(String(32), nullable=False, default="civic")
    level = Column(Integer, nullable=False, default=1)
    status = Column(String(24), nullable=False, default="operational")
    capacity = Column(Integer, nullable=False, default=0)
    residents = Column(Integer, nullable=False, default=0)
    jobs = Column(Integer, nullable=False, default=0)
    condition = Column(Float, nullable=False, default=1.0)
    construction_started_day = Column(Integer, nullable=True)
    completed_day = Column(Integer, nullable=True)
    owner_user_id = Column(String(255), nullable=True, index=True)
    building_metadata = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_city_building_district", "district_id"),
        Index("ix_city_building_type", "building_type"),
        Index("ix_city_building_status", "status"),
    )


class CityDevelopmentProject(Base):
    """A planned, active or completed city construction project."""

    __tablename__ = "city_development_projects"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(String(96), nullable=False, unique=True, index=True)
    district_id = Column(String(96), nullable=False, index=True)
    destination_id = Column(String(120), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    project_type = Column(String(32), nullable=False, default="civic")
    building_type = Column(String(32), nullable=False, default="civic")
    status = Column(String(24), nullable=False, default="active")
    priority = Column(Float, nullable=False, default=0.5)
    required_progress = Column(Integer, nullable=False, default=100)
    current_progress = Column(Integer, nullable=False, default=0)
    required_credits = Column(Integer, nullable=False, default=0)
    funded_credits = Column(Integer, nullable=False, default=0)
    contributor_count = Column(Integer, nullable=False, default=0)
    initiated_by = Column(String(255), nullable=True, index=True)
    auto_generated = Column(Boolean, nullable=False, default=False)
    created_day = Column(Integer, nullable=False, default=0)
    started_day = Column(Integer, nullable=True)
    completed_day = Column(Integer, nullable=True)
    building_id = Column(String(128), nullable=True, index=True)
    project_metadata = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_city_project_district_status", "district_id", "status"),
        Index("ix_city_project_status", "status"),
    )


class CityDevelopmentDay(Base):
    """Idempotency marker and summary for one processed city-development day."""

    __tablename__ = "city_development_days"

    day_index = Column(Integer, primary_key=True)
    processed_at = Column(DateTime, nullable=False, server_default=func.now())
    summary = Column(JSON, nullable=False, default=dict)


__all__ = [
    "CityBuilding",
    "CityDevelopmentDay",
    "CityDevelopmentProject",
    "CityDistrict",
]
