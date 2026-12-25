"""Persistent NPC families, generations and family history."""
from __future__ import annotations

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text, UniqueConstraint, func

from ..db_base import Base, Column


class NpcFamily(Base):
    """An autonomous household lineage rooted in the shared world."""

    __tablename__ = "npc_families"

    id = Column(Integer, primary_key=True, index=True)
    family_id = Column(String(96), nullable=False, unique=True, index=True)
    name = Column(String(120), nullable=False)
    surname = Column(String(80), nullable=False)
    home_place = Column(String(40), nullable=False, default="plaza")
    destination_id = Column(String(120), nullable=False, default="orvyne-lane", index=True)
    district_id = Column(String(96), nullable=False, default="district:orvyne-lane", index=True)
    home_building_id = Column(String(128), nullable=True, index=True)
    founded_day = Column(Integer, nullable=False, default=0)
    generation_count = Column(Integer, nullable=False, default=1)
    member_count = Column(Integer, nullable=False, default=0)
    status = Column(String(24), nullable=False, default="active", index=True)
    family_metadata = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (Index("ix_npc_family_generation", "generation_count"),)


class NpcFamilyMember(Base):
    """One NPC's current position in a family generation."""

    __tablename__ = "npc_family_members"

    id = Column(Integer, primary_key=True, index=True)
    family_id = Column(String(96), nullable=False, index=True)
    npc_id = Column(String(80), nullable=False, unique=True, index=True)
    generation = Column(Integer, nullable=False, default=1)
    role = Column(String(24), nullable=False, default="member")
    origin_family_id = Column(String(96), nullable=True, index=True)
    joined_day = Column(Integer, nullable=False, default=0)
    birth_day = Column(Float, nullable=True)
    is_heir = Column(Boolean, nullable=False, default=False)
    status = Column(String(24), nullable=False, default="active", index=True)
    member_metadata = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("npc_id", name="ux_npc_family_member_npc"),
        Index("ix_npc_family_member_family_gen", "family_id", "generation"),
        Index("ix_npc_family_member_role", "role"),
    )


class NpcFamilyEvent(Base):
    """Durable event ledger for family and generational history."""

    __tablename__ = "npc_family_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(160), nullable=False, unique=True, index=True)
    family_id = Column(String(96), nullable=False, index=True)
    npc_id = Column(String(80), nullable=True, index=True)
    day_index = Column(Integer, nullable=False, default=0, index=True)
    generation = Column(Integer, nullable=True)
    event_type = Column(String(32), nullable=False, index=True)
    title = Column(String(180), nullable=False)
    description = Column(Text, nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_npc_family_event_family_day", "family_id", "day_index"),
    )


class NpcFamilyDay(Base):
    """Idempotency marker and summary for one processed family-simulation day."""

    __tablename__ = "npc_family_days"

    day_index = Column(Integer, primary_key=True)
    processed_at = Column(DateTime, nullable=False, server_default=func.now())
    summary = Column(JSON, nullable=False, default=dict)


class NpcMigrationDay(Base):
    """Idempotency marker and summary for one processed NPC migration day."""

    __tablename__ = "npc_migration_days"

    day_index = Column(Integer, primary_key=True)
    processed_at = Column(DateTime, nullable=False, server_default=func.now())
    summary = Column(JSON, nullable=False, default=dict)


class NpcPopulationDay(Base):
    """Idempotency marker for one processed NPC population/world day."""

    __tablename__ = "npc_population_days"

    day_index = Column(Integer, primary_key=True)
    processed_at = Column(DateTime, nullable=False, server_default=func.now())
    summary = Column(JSON, nullable=False, default=dict)


__all__ = [
    "NpcFamily",
    "NpcFamilyDay",
    "NpcFamilyEvent",
    "NpcFamilyMember",
    "NpcMigrationDay",
    "NpcPopulationDay",
]
