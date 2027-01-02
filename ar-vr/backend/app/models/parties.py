"""Persistent multiplayer parties and coordinated travel state."""

from __future__ import annotations

from sqlalchemy import Boolean, DateTime, Index, Integer, String, func

from ..db_base import Base, BaseModelMixin, Column


class WorldParties(BaseModelMixin, Base):
    """A small player group that can gather, travel and earn together."""

    __tablename__ = "world_parties"

    party_id = Column(String(64), nullable=False, unique=True, index=True)
    leader_id = Column(String(64), nullable=False, index=True)
    name = Column(String(80), nullable=False, default="")
    status = Column(String(16), nullable=False, default="active")  # active | disbanded
    destination_id = Column(String(80), nullable=True)
    destination_kind = Column(String(24), nullable=False, default="")
    travel_id = Column(String(64), nullable=True, index=True)
    travel_state = Column(String(16), nullable=False, default="idle")  # idle | gathering | ready | arrived
    max_members = Column(Integer, nullable=False, default=8)
    privacy = Column(String(16), nullable=False, default="invite_only")  # invite_only | friends | public


class WorldPartyMembers(BaseModelMixin, Base):
    """One active party membership per user, enforced by the unique user_id."""

    __tablename__ = "world_party_members"

    party_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    role = Column(String(16), nullable=False, default="member")  # leader | member
    travel_ready = Column(Boolean, nullable=False, default=False)
    arrived = Column(Boolean, nullable=False, default=False)
    joined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_party_member_party_user", "party_id", "user_id"),
    )


class WorldPartyInvites(Base):
    """Pending/responded invitations; one row per invitee and party."""

    __tablename__ = "world_party_invites"

    id = Column(Integer, primary_key=True, index=True)
    invite_id = Column(String(64), nullable=False, unique=True, index=True)
    party_id = Column(String(64), nullable=False, index=True)
    inviter_id = Column(String(64), nullable=False, index=True)
    invitee_id = Column(String(64), nullable=False, index=True)
    status = Column(String(16), nullable=False, default="pending")  # pending | accepted | declined | cancelled
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    responded_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_party_invite_party_invitee", "party_id", "invitee_id", unique=True),
        Index("ix_party_invite_invitee_status", "invitee_id", "status"),
    )


class WorldPartyMessages(Base):
    """Simple party text chat/history (persistent)."""

    __tablename__ = "world_party_messages"

    id = Column(Integer, primary_key=True, index=True)
    message_id = Column(String(64), nullable=False, unique=True, index=True)
    party_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="chat")  # chat | system
    body = Column(String(500), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_party_message_party_created", "party_id", "created_at"),
    )
