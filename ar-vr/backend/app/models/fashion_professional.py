"""Fashion System 2.0 professional persistence.

The player-facing wardrobe/industry/society tables live in
``models.fashion_system``. These rows record the professional layer that sits
on top of them:

- design licences (who may use a design, for what, at what royalty);
- awards and showcases;
- modelling agencies and their applications;
- dedicated styling requests separate from generic contracts;
- fashion livestreams with products and sponsorship disclosure;
- career reward grants;
- NPC-owned fashion businesses; and
- auction lots attached to fashion events.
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


class FashionDesignLicence(BaseModelMixin, Base):
    """A licence from a design's owner to another player."""

    __tablename__ = "fashion_design_licences"

    licence_id = Column(String(64), nullable=False, unique=True, index=True)
    design_id = Column(String(64), nullable=False, index=True)
    licensor_id = Column(String(64), nullable=False, index=True)
    licensee_id = Column(String(64), nullable=False, index=True)
    scope = Column(String(24), nullable=False, default="personal")
    royalty_percent = Column(Integer, nullable=False, default=0)
    terms = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="active")

    __table_args__ = (
        UniqueConstraint("design_id", "licensee_id", "scope", name="ux_fashion_licence_design_licensee_scope"),
    )


class FashionAward(BaseModelMixin, Base):
    """An award or showcase honour for one player."""

    __tablename__ = "fashion_awards"

    award_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    title = Column(String(120), nullable=False, default="")
    category = Column(String(40), nullable=False, default="design")
    year = Column(Integer, nullable=False, default=0)
    rank = Column(Integer, nullable=False, default=1)
    event_id = Column(String(64), nullable=True, index=True)
    competition_id = Column(String(64), nullable=True, index=True)
    granted_by = Column(String(64), nullable=False, default="")
    details = Column(JSON, nullable=False, default=dict)


class FashionAgency(BaseModelMixin, Base):
    """A modelling agency owned by a player."""

    __tablename__ = "fashion_agencies"

    agency_id = Column(String(64), nullable=False, unique=True, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    reputation = Column(Integer, nullable=False, default=0)
    commission = Column(Integer, nullable=False, default=15)
    roster = Column(JSON, nullable=False, default=list)
    status = Column(String(16), nullable=False, default="open")


class FashionAgencyApplication(Base):
    """One model's application to one agency."""

    __tablename__ = "fashion_agency_applications"

    id = Column(Integer, primary_key=True, index=True)
    agency_id = Column(String(64), nullable=False, index=True)
    model_id = Column(String(64), nullable=False, index=True)
    status = Column(String(16), nullable=False, default="pending")
    portfolio = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("agency_id", "model_id", name="ux_fashion_agency_application"),
    )


class FashionStylingRequest(BaseModelMixin, Base):
    """A client styling brief with preferences, budget, feedback and approval."""

    __tablename__ = "fashion_styling_requests"

    request_id = Column(String(64), nullable=False, unique=True, index=True)
    client_id = Column(String(64), nullable=False, index=True)
    stylist_id = Column(String(64), nullable=True, index=True)
    kind = Column(String(24), nullable=False, default="personal")
    title = Column(String(120), nullable=False, default="")
    brief = Column(JSON, nullable=False, default=dict)
    budget = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="open")
    feedback = Column(JSON, nullable=False, default=list)
    deliverable = Column(JSON, nullable=False, default=dict)
    rating = Column(Integer, nullable=False, default=0)


class FashionLivestream(BaseModelMixin, Base):
    """A fashion livestream/product showcase with sponsorship disclosure."""

    __tablename__ = "fashion_livestreams"

    stream_id = Column(String(64), nullable=False, unique=True, index=True)
    host_id = Column(String(64), nullable=False, index=True)
    title = Column(String(120), nullable=False, default="")
    products = Column(JSON, nullable=False, default=list)
    viewers = Column(Integer, nullable=False, default=0)
    audience = Column(JSON, nullable=False, default=list)
    sponsorship = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="live")
    started_day = Column(Integer, nullable=False, default=0)


class FashionCareerReward(Base):
    """A one-time career reward grant (idempotent per user and reward)."""

    __tablename__ = "fashion_career_rewards"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    reward_id = Column(String(80), nullable=False)
    role = Column(String(24), nullable=False, default="designer")
    rank = Column(String(24), nullable=False, default="aspirant")
    kind = Column(String(24), nullable=False, default="item")
    ref_id = Column(String(120), nullable=False, default="")
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "reward_id", name="ux_fashion_career_reward"),
    )


class NpcFashionBusiness(BaseModelMixin, Base):
    """A boutique, runway show or collection run by an NPC."""

    __tablename__ = "npc_fashion_businesses"

    business_id = Column(String(64), nullable=False, unique=True, index=True)
    npc_id = Column(String(80), nullable=False, index=True)
    kind = Column(String(24), nullable=False, default="boutique")
    ref_id = Column(String(80), nullable=False, default="")
    name = Column(String(120), nullable=False, default="")
    data = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="active")
    revenue = Column(Integer, nullable=False, default=0)

    __table_args__ = (
        UniqueConstraint("npc_id", "kind", "ref_id", name="ux_npc_fashion_business"),
    )


class FashionAuctionLot(BaseModelMixin, Base):
    """One auction lot attached to a fashion event."""

    __tablename__ = "fashion_auction_lots"

    lot_id = Column(String(64), nullable=False, unique=True, index=True)
    event_id = Column(String(64), nullable=False, index=True)
    listing_id = Column(String(64), nullable=False, index=True)
    seller_id = Column(String(64), nullable=False, index=True)
    reserve_price = Column(Integer, nullable=False, default=0)
    highest_bid = Column(Integer, nullable=False, default=0)
    highest_bidder = Column(String(64), nullable=True)
    status = Column(String(16), nullable=False, default="open")
    closed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_fashion_auction_event_status", "event_id", "status"),
    )


__all__ = [
    "FashionAgency",
    "FashionAgencyApplication",
    "FashionAuctionLot",
    "FashionAward",
    "FashionCareerReward",
    "FashionDesignLicence",
    "FashionLivestream",
    "FashionStylingRequest",
    "NpcFashionBusiness",
]
