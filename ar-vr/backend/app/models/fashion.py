"""Fashion house persistence: player brands, teams, follows and collections.

A brand is owned by one player and can be staffed by designers, models,
stylists and managers. Collections belong to a brand and hold bounded look
documents (no uploaded 3D assets or embedded data URLs). Ownership and
visibility are enforced by ``fashion_house``; these tables only persist state.
"""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)

from ..db_base import Base, BaseModelMixin


class FashionBrand(BaseModelMixin, Base):
    """One player-owned fashion label."""

    __tablename__ = "fashion_brands"

    brand_id = Column(String(64), nullable=False, unique=True, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    slug = Column(String(80), nullable=False, unique=True, index=True)
    tagline = Column(String(160), nullable=False, default="")
    description = Column(String(1000), nullable=False, default="")
    aesthetic = Column(String(80), nullable=False, default="")
    price_tier = Column(String(24), nullable=False, default="contemporary")
    palette = Column(JSON, nullable=False, default=list)
    logo = Column(JSON, nullable=False, default=dict)
    visibility = Column(String(16), nullable=False, default="public")
    reputation = Column(Integer, nullable=False, default=0)
    followers = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="active")

    __table_args__ = (
        Index("ix_fashion_brand_owner_status", "owner_id", "status"),
        Index("ix_fashion_brand_public", "visibility", "status"),
    )


class FashionBrandMember(Base):
    """One player's role inside a brand (owner, designer, model, stylist, manager)."""

    __tablename__ = "fashion_brand_members"

    id = Column(Integer, primary_key=True, index=True)
    brand_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False, default="designer")
    invited_by = Column(String(64), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("brand_id", "user_id", name="ux_fashion_member_brand_user"),
    )


class FashionBrandFollow(Base):
    """A player following a brand (one row per pair)."""

    __tablename__ = "fashion_brand_follows"

    id = Column(Integer, primary_key=True, index=True)
    brand_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("brand_id", "user_id", name="ux_fashion_follow_brand_user"),
    )


class FashionRunwayShow(BaseModelMixin, Base):
    """A hosted runway show: open for entries, then judged and closed."""

    __tablename__ = "fashion_runway_shows"

    show_id = Column(String(64), nullable=False, unique=True, index=True)
    host_user_id = Column(String(64), nullable=False, index=True)
    brand_id = Column(String(64), nullable=True, index=True)
    title = Column(String(120), nullable=False)
    theme = Column(String(120), nullable=False, default="")
    venue_id = Column(String(80), nullable=False, default="")
    status = Column(String(16), nullable=False, default="open")
    max_entries = Column(Integer, nullable=False, default=12)
    judging = Column(JSON, nullable=False, default=dict)
    closed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_fashion_runway_host_status", "host_user_id", "status"),
    )


class FashionRunwayEntry(Base):
    """One player's submitted look for a show (resubmission updates it)."""

    __tablename__ = "fashion_runway_entries"

    id = Column(Integer, primary_key=True, index=True)
    show_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    look = Column(JSON, nullable=False, default=dict)
    score = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("show_id", "user_id", name="ux_fashion_runway_entry_show_user"),
    )


class FashionRunwayVote(Base):
    """One audience vote per show per voter."""

    __tablename__ = "fashion_runway_votes"

    id = Column(Integer, primary_key=True, index=True)
    show_id = Column(String(64), nullable=False, index=True)
    voter_id = Column(String(64), nullable=False, index=True)
    entry_user_id = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("show_id", "voter_id", name="ux_fashion_runway_vote_show_voter"),
    )


class FashionCollection(BaseModelMixin, Base):
    """A seasonal collection: draft looks until the owner publishes it."""

    __tablename__ = "fashion_collections"

    collection_id = Column(String(64), nullable=False, unique=True, index=True)
    brand_id = Column(String(64), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    season = Column(String(16), nullable=False, default="spring")
    year = Column(Integer, nullable=False, default=2026)
    theme = Column(String(120), nullable=False, default="")
    description = Column(String(1000), nullable=False, default="")
    status = Column(String(16), nullable=False, default="draft")
    looks = Column(JSON, nullable=False, default=list)
    tags = Column(JSON, nullable=False, default=list)
    cover = Column(JSON, nullable=False, default=dict)
    published_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_fashion_collection_brand_status", "brand_id", "status"),
    )
