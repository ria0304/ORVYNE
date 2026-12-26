"""User creations/marketplace/albums persistence models (split from database.py)."""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    DateTime,
    Index,
    Integer,
    String,
    func,
)

from ..db_base import Base, BaseModelMixin, Column


class Creations(BaseModelMixin, Base):
    """A user-generated ORVYNE creation (environment, building, object, collection).

    ``data`` is a validated scene document (see ``creation_studio``); it is not
    arbitrary uploaded 3D geometry. Ownership lives in ``creator_id`` and access
    is granted through ``CreationCollaborators`` or public visibility.
    """

    __tablename__ = "creations"

    creation_id = Column(String(64), nullable=False, unique=True, index=True)
    creator_id = Column(String(64), nullable=False, index=True)
    venue_id = Column(String(80), nullable=True, index=True)
    kind = Column(String(24), nullable=False, default="environment")
    title = Column(String(120), nullable=False)
    description = Column(String(1000), nullable=False, default="")
    data = Column(JSON, nullable=False, default=dict)
    visibility = Column(String(16), nullable=False, default="private")  # private | unlisted | public
    moderation_status = Column(String(16), nullable=False, default="unreviewed")  # unreviewed | approved | rejected
    current_version = Column(Integer, nullable=False, default=1)
    attribution = Column(String(160), nullable=False, default="")
    license = Column(String(80), nullable=False, default="ORVYNE-community")
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_creation_creator_updated", "creator_id", "updated_at"),
        Index("ix_creation_public", "visibility", "moderation_status"),
    )


class CreationLikes(Base):
    """Per-user idempotent like on a creation."""

    __tablename__ = "creation_likes"

    id = Column(Integer, primary_key=True, index=True)
    creation_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_creation_like", "creation_id", "user_id", unique=True),
    )


class CreationVersions(Base):
    """Immutable snapshot of a creation after every saved edit."""

    __tablename__ = "creation_versions"

    id = Column(Integer, primary_key=True, index=True)
    creation_id = Column(String(64), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    data = Column(JSON, nullable=False, default=dict)
    note = Column(String(240), nullable=False, default="")
    created_by = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_creation_version", "creation_id", "version", unique=True),
    )


class CreationCollaborators(Base):
    """Per-user access to a creation: owner, editor or viewer."""

    __tablename__ = "creation_collaborators"

    id = Column(Integer, primary_key=True, index=True)
    creation_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False, default="viewer")  # viewer | editor
    invited_by = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_creation_collaborator", "creation_id", "user_id", unique=True),
    )


class MarketplaceListings(BaseModelMixin, Base):
    """A creation listed for sale in the ORVYNE marketplace (virtual credits)."""

    __tablename__ = "marketplace_listings"

    listing_id = Column(String(64), nullable=False, unique=True, index=True)
    creation_id = Column(String(64), nullable=False, index=True)
    seller_id = Column(String(64), nullable=False, index=True)
    category = Column(String(32), nullable=False, default="home-designs")
    title = Column(String(120), nullable=False)
    description = Column(String(1000), nullable=False, default="")
    price_credits = Column(Integer, nullable=False, default=10)
    status = Column(String(20), nullable=False, default="pending_review")  # pending_review | active | delisted | rejected
    preview = Column(JSON, nullable=False, default=dict)
    version = Column(Integer, nullable=False, default=1)
    purchase_count = Column(Integer, nullable=False, default=0)

    __table_args__ = (
        Index("ix_listing_status_category", "status", "category"),
        Index("ix_listing_seller", "seller_id"),
    )


class MarketplaceReviews(Base):
    """One rating/review per buyer per listing."""

    __tablename__ = "marketplace_reviews"

    id = Column(Integer, primary_key=True, index=True)
    listing_id = Column(String(64), nullable=False, index=True)
    reviewer_id = Column(String(64), nullable=False, index=True)
    rating = Column(Integer, nullable=False)
    body = Column(String(1000), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_marketplace_review", "listing_id", "reviewer_id", unique=True),
    )


class MarketplaceWishlists(Base):
    __tablename__ = "marketplace_wishlists"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    listing_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_marketplace_wishlist", "user_id", "listing_id", unique=True),
    )


class MarketplacePurchases(Base):
    """Ownership record for a marketplace purchase paid in virtual credits."""

    __tablename__ = "marketplace_purchases"

    id = Column(Integer, primary_key=True, index=True)
    purchase_id = Column(String(64), nullable=False, unique=True, index=True)
    listing_id = Column(String(64), nullable=False, index=True)
    buyer_id = Column(String(64), nullable=False, index=True)
    seller_id = Column(String(64), nullable=False, index=True)
    creation_id = Column(String(64), nullable=False)
    price_credits = Column(Integer, nullable=False)
    transaction_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_marketplace_purchase", "listing_id", "buyer_id", unique=True),
    )


class MarketplaceRefunds(Base):
    """A buyer's refund request against a marketplace purchase (virtual credits).

    One purchase can have at most one pending request; approved/rejected
    requests are kept as the dispute history. Approving a refund moves the
    credits back from the seller to the buyer and removes the buyer's
    ownership of the creation.
    """

    __tablename__ = "marketplace_refunds"

    id = Column(Integer, primary_key=True, index=True)
    refund_id = Column(String(64), nullable=False, unique=True, index=True)
    purchase_id = Column(String(64), nullable=False, index=True)
    listing_id = Column(String(64), nullable=False, index=True)
    creation_id = Column(String(64), nullable=False)
    buyer_id = Column(String(64), nullable=False, index=True)
    seller_id = Column(String(64), nullable=False, index=True)
    amount = Column(Integer, nullable=False)
    reason = Column(String(500), nullable=False, default="")
    status = Column(String(20), nullable=False, default="pending")  # pending | approved | rejected
    resolution_reason = Column(String(500), nullable=False, default="")
    resolved_by = Column(String(64), nullable=True)
    refund_transaction_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_marketplace_refund_purchase", "purchase_id", "status"),
        Index("ux_marketplace_refund_purchase_status", "purchase_id", "status", unique=True),
    )


class CreatorProfiles(BaseModelMixin, Base):
    __tablename__ = "creator_profiles"

    user_id = Column(String(64), nullable=False, unique=True, index=True)
    display_name = Column(String(80), nullable=False, default="")
    bio = Column(String(500), nullable=False, default="")
    attribution_name = Column(String(80), nullable=False, default="")
    website = Column(String(200), nullable=True)
    location = Column(String(100), nullable=True)
    portfolio_type = Column(String(32), nullable=True, default="general")  # general | fashion | jewellery | architecture | writing | other
    creative_fields = Column(JSON, nullable=True, default=list)  # e.g. ["3d-modeling", "texturing", "writing"]
    total_creations = Column(Integer, nullable=False, default=0)
    total_sales = Column(Integer, nullable=False, default=0)
    total_likes = Column(Integer, nullable=False, default=0)
    joined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_active = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    social_links = Column(JSON, nullable=True, default=dict)  # e.g. {"instagram": "username", "twitter": "handle"}


class StoryProgress(BaseModelMixin, Base):
    """Per-user progress through one optional ORVYNE story experience.

    The Book of Fate tracks the player's journey across all ORVYNE services:
    wardrobe (WYA), fitting (TryOn), home design (BATISSE), jewellery (VELARIS),
    and Luna AI companionship. Each completed story chapter writes a entry
    to the player's personal Book of Fate, visible on their profile and
    contributing to the Stories & Book of Fate feature signal.
    """

    __tablename__ = "story_progress"

    user_id = Column(String(64), nullable=False, index=True)
    story_id = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default="active")  # active | completed
    objective_index = Column(Integer, nullable=False, default=0)
    progress = Column(JSON, nullable=False, default=dict)
    fate_chapters = Column(JSON, nullable=False, default=dict)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    last_played_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_story_progress_user_story", "user_id", "story_id", unique=True),
    )


class PhotoAlbums(BaseModelMixin, Base):
    __tablename__ = "photo_albums"

    album_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=False, default="")
    visibility = Column(String(16), nullable=False, default="private")  # private | friends | public
    cover_capture_id = Column(String(64), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)


class PhotoAlbumItems(Base):
    __tablename__ = "photo_album_items"

    id = Column(Integer, primary_key=True, index=True)
    album_id = Column(String(64), nullable=False, index=True)
    capture_id = Column(String(64), nullable=False)
    caption = Column(String(240), nullable=False, default="")
    location_tag = Column(String(120), nullable=False, default="")
    added_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_album_item", "album_id", "capture_id", unique=True),
    )
