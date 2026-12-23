"""Communities + careers persistence models (split from database.py)."""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    func,
)

from ..db_base import Base, BaseModelMixin, Column


class Communities(BaseModelMixin, Base):
    """A persistent user-created community in ORVYNE.

    Visibility governs discovery: ``public`` is listed and joinable,
    ``invite`` is requestable and needs approval, ``private`` is only reachable
    through an invitation. Ownership and roles live in ``CommunityMembers``.
    """

    __tablename__ = "communities"

    community_id = Column(String(64), nullable=False, unique=True, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    description = Column(String(500), nullable=False, default="")
    category = Column(String(32), nullable=False, default="lifestyle")
    visibility = Column(String(16), nullable=False, default="public")  # public | invite | private
    color = Column(String(7), nullable=False, default="#7fbfa8")
    rules = Column(String(1000), nullable=False, default="")


class CommunityMembers(Base):
    """Membership, role and moderation status of one user in one community."""

    __tablename__ = "community_members"

    id = Column(Integer, primary_key=True, index=True)
    community_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False, default="member")  # owner | moderator | member
    status = Column(String(16), nullable=False, default="active")  # active | pending | invited | banned
    joined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_community_member", "community_id", "user_id", unique=True),
        Index("ix_community_member_user_status", "user_id", "status"),
    )


class CommunityPosts(Base):
    """A discussion message inside a community's shared space."""

    __tablename__ = "community_posts"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(String(64), nullable=False, unique=True, index=True)
    community_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_community_post_community_created", "community_id", "created_at"),
    )


class CommunityProjects(BaseModelMixin, Base):
    """Collaborative project owned by a community (Phase D)."""

    __tablename__ = "community_projects"

    project_id = Column(String(64), nullable=False, unique=True, index=True)
    community_id = Column(String(64), nullable=False, index=True)
    creator_id = Column(String(64), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=False, default="")
    goal_points = Column(Integer, nullable=False, default=100)
    current_points = Column(Integer, nullable=False, default=0)
    reward_xp = Column(Integer, nullable=False, default=40)
    status = Column(String(16), nullable=False, default="active")  # active | completed
    contributors = Column(JSON, nullable=False, default=dict)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class CommunityProposals(BaseModelMixin, Base):
    """Member-submitted governance proposal in a community (Phase D)."""

    __tablename__ = "community_proposals"

    proposal_id = Column(String(64), nullable=False, unique=True, index=True)
    community_id = Column(String(64), nullable=False, index=True)
    author_id = Column(String(64), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=False, default="")
    kind = Column(String(24), nullable=False, default="rule")  # rule | project | hq | event
    status = Column(String(16), nullable=False, default="open")  # open | passed | rejected
    yes_votes = Column(Integer, nullable=False, default=0)
    no_votes = Column(Integer, nullable=False, default=0)
    closed_at = Column(DateTime(timezone=True), nullable=True)


class CommunityProposalVotes(Base):
    """One member's vote on a community governance proposal."""

    __tablename__ = "community_proposal_votes"

    id = Column(Integer, primary_key=True, index=True)
    proposal_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    vote = Column(String(8), nullable=False)  # yes | no
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_community_proposal_vote", "proposal_id", "user_id", unique=True),
    )


class CareerProfiles(BaseModelMixin, Base):
    """One user's progress in one career track.

    Skill XP is derived from the sum of career XP per skill, so there is a
    single source of truth for progression.
    """

    __tablename__ = "career_profiles"

    user_id = Column(String(64), nullable=False, index=True)
    career_key = Column(String(32), nullable=False)
    xp = Column(Integer, nullable=False, default=0)
    level = Column(Integer, nullable=False, default=1)
    reputation = Column(Integer, nullable=False, default=0)
    credits_earned = Column(Integer, nullable=False, default=0)
    projects_completed = Column(Integer, nullable=False, default=0)

    __table_args__ = (
        Index("ux_career_profile_user_career", "user_id", "career_key", unique=True),
    )


class CareerProjects(BaseModelMixin, Base):
    """An activity-validated career project.

    ``baseline`` snapshots the real counters when the project starts, so the
    target counts activity performed *after* starting, not pre-existing state.
    """

    __tablename__ = "career_projects"

    user_id = Column(String(64), nullable=False, index=True)
    project_id = Column(String(64), nullable=False)
    career_key = Column(String(32), nullable=False)
    template_key = Column(String(48), nullable=False)
    title = Column(String(120), nullable=False)
    status = Column(String(16), nullable=False, default="active")  # active | claimed | abandoned
    requirements = Column(JSON, nullable=False, default=list)
    baseline = Column(JSON, nullable=False, default=dict)
    progress = Column(JSON, nullable=False, default=dict)
    reward_xp = Column(Integer, nullable=False, default=0)
    reward_credits = Column(Integer, nullable=False, default=0)
    reward_reputation = Column(Integer, nullable=False, default=0)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_career_project_user_project", "user_id", "project_id", unique=True),
    )


class CareerEvents(Base):
    """Append-only audit trail of career state changes."""

    __tablename__ = "career_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    career_key = Column(String(32), nullable=False)
    kind = Column(String(32), nullable=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
