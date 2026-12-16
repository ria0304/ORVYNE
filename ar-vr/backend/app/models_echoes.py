"""ECHOES — "The Lane Remembers" persistence models.

An Echo is an anonymised, time-stamped ghost replay of a moment a consenting
player spent at a world anchor. The server resolves the outfit from the
unified ownership record at capture time; no username, name, email or photo
is ever stored on the echo row. ``owner_id`` exists solely so the owner can
forget their echoes, enforce rate limits and receive an "inspired someone"
reward — it is never serialised to another player.
"""
from __future__ import annotations

from sqlalchemy import (
    JSON, Boolean, Column, DateTime, Float, Index, Integer, String, UniqueConstraint,
    func,
)

from .db_base import Base, BaseModelMixin


class EchoSettings(BaseModelMixin, Base):
    """Per-player echo consent. Opt-out (default enabled) and private-home opt-in."""

    __tablename__ = "echo_settings"

    user_id = Column(String(64), nullable=False, index=True)
    enabled = Column(Boolean, nullable=False, default=True)
    home_enabled = Column(Boolean, nullable=False, default=False)
    reduced_motion = Column(Boolean, nullable=False, default=False)

    __table_args__ = (Index("ux_echo_settings_user", "user_id", unique=True),)


class Echoes(BaseModelMixin, Base):
    """One bounded, anonymised echo at one anchor."""

    __tablename__ = "echoes"

    echo_id = Column(String(64), nullable=False)
    owner_id = Column(String(64), nullable=False, index=True)
    anchor_id = Column(String(120), nullable=False, index=True)
    district = Column(String(32), nullable=False, default="lane", index=True)
    activity_id = Column(String(40), nullable=False, default="linger")
    pose_keyframes = Column(JSON, nullable=False, default=list)
    outfit = Column(JSON, nullable=False, default=list)
    jewellery = Column(JSON, nullable=False, default=list)
    palette = Column(JSON, nullable=False, default=list)
    signature = Column(String(64), nullable=False, default="")
    epoch = Column(Float, nullable=False, default=0.0, index=True)
    reported = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        Index("ux_echo_id", "echo_id", unique=True),
        Index("ix_echo_anchor_epoch", "anchor_id", "epoch"),
    )


class EchoInspections(BaseModelMixin, Base):
    """One player inspecting one echo; ``saved`` records Save to Inspiration."""

    __tablename__ = "echo_inspections"

    echo_id = Column(String(64), nullable=False, index=True)
    inspector_id = Column(String(64), nullable=False, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    saved = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        UniqueConstraint("echo_id", "inspector_id", name="ux_echo_inspection_pair"),
    )


class EchoInspirationRewards(BaseModelMixin, Base):
    """One cosmetic inspiration reward per (echo, owner) — never farmable."""

    __tablename__ = "echo_inspiration_rewards"

    echo_id = Column(String(64), nullable=False, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    granted_item_id = Column(String(120), nullable=False, default="")

    __table_args__ = (
        UniqueConstraint("echo_id", "owner_id", name="ux_echo_reward_pair"),
    )
