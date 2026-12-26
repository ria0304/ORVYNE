"""Society layer: organizations, governance, and community reputation."""
from __future__ import annotations

from sqlalchemy import JSON, DateTime, Float, Integer, String, Text, func
from sqlalchemy.ext.mutable import MutableDict, MutableList

from ..db_base import Base, Column


class SocietyOrganization(Base):
    __tablename__ = "society_organizations"

    id = Column(Integer, primary_key=True)
    organization_id = Column(String(120), nullable=False, unique=True, index=True)
    name = Column(String(160), nullable=False)
    kind = Column(String(40), nullable=False, default="community", index=False)
    district_id = Column(String(96), nullable=True, index=True)
    destination_id = Column(String(120), nullable=True, index=True)
    leader_npc_id = Column(String(80), nullable=True, index=True)
    influence = Column(Float, nullable=False, default=0.2)
    treasury = Column(Float, nullable=False, default=0.0)
    member_count = Column(Integer, nullable=False, default=0)
    status = Column(String(24), nullable=False, default="active", index=True)
    org_metadata = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)
    created_day = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class SocietyOrganizationMember(Base):
    __tablename__ = "society_organization_members"

    id = Column(Integer, primary_key=True)
    organization_id = Column(String(120), nullable=False, index=True)
    npc_id = Column(String(80), nullable=False, index=True)
    role = Column(String(32), nullable=False, default="member")
    standing = Column(Float, nullable=False, default=0.5)
    joined_day = Column(Integer, nullable=False, default=0)
    member_metadata = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)


class GovernanceProposal(Base):
    __tablename__ = "society_governance_proposals"

    id = Column(Integer, primary_key=True)
    proposal_id = Column(String(140), nullable=False, unique=True, index=True)
    organization_id = Column(String(120), nullable=True, index=True)
    district_id = Column(String(96), nullable=True, index=True)
    title = Column(String(180), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(24), nullable=False, default="open", index=True)
    votes_for = Column(Integer, nullable=False, default=0)
    votes_against = Column(Integer, nullable=False, default=0)
    created_day = Column(Integer, nullable=False, default=0)
    resolved_day = Column(Integer, nullable=True)
    proposal_metadata = Column(MutableDict.as_mutable(JSON), nullable=False, default=dict)


class CommunityReputation(Base):
    __tablename__ = "society_community_reputation"

    id = Column(Integer, primary_key=True)
    subject_type = Column(String(24), nullable=False, index=True)  # npc|player|org
    subject_id = Column(String(120), nullable=False, index=True)
    community = Column(String(80), nullable=False, index=True)
    score = Column(Float, nullable=False, default=0.5)
    history = Column(MutableList.as_mutable(JSON), nullable=False, default=list)
    updated_day = Column(Integer, nullable=False, default=0)


__all__ = [
    "CommunityReputation",
    "GovernanceProposal",
    "SocietyOrganization",
    "SocietyOrganizationMember",
]
