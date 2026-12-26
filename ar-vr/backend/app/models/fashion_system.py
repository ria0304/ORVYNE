"""Fashion System 2.0 persistence.

These tables back the player-facing fashion layer implemented by
``fashion_wardrobe``, ``fashion_industry`` and ``fashion_society``:

- personal wardrobe state: outfit presets, wear history, saved customisation
  designs with versions, body proportions, beauty looks;
- industry state: the fashion catalogue, career tracks and contracts,
  design studios and production orders, runway show sessions, photography
  sessions, competitions, player boutiques, resale listings, trends;
- the shared world: the fashion social graph, NPC fashion identities,
  fashion events and multiplayer fashion sessions.

Rows are JSON-heavy by design: a look, a design overlay or a show stage is a
bounded document validated by the service layer before it is stored. Business
ids (``outfit_id``, ``design_id``, …) are stable strings; the numeric primary
key is only the storage handle.
"""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)

from ..db_base import Base, BaseModelMixin, Column

# ── Personal wardrobe ────────────────────────────────────────────────────


class FashionOutfitPreset(BaseModelMixin, Base):
    """One saved outfit preset owned by a player."""

    __tablename__ = "fashion_outfit_presets"

    outfit_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    items = Column(JSON, nullable=False, default=list)
    layers = Column(JSON, nullable=False, default=dict)
    tags = Column(JSON, nullable=False, default=list)
    occasion = Column(String(24), nullable=False, default="everyday")
    season = Column(String(16), nullable=False, default="all")
    favorite = Column(Boolean, nullable=False, default=False)
    archived = Column(Boolean, nullable=False, default=False)
    shared = Column(Boolean, nullable=False, default=False)
    source_outfit_id = Column(String(64), nullable=True)
    preview = Column(JSON, nullable=False, default=dict)
    wear_count = Column(Integer, nullable=False, default=0)
    last_worn_at = Column(DateTime(timezone=True), nullable=True)
    version = Column(Integer, nullable=False, default=1)

    __table_args__ = (
        Index("ix_fashion_preset_user_archived", "user_id", "archived"),
        Index("ix_fashion_preset_user_occasion", "user_id", "occasion"),
    )


class FashionOutfitWear(Base):
    """One recorded wear of a saved outfit (recently worn + history)."""

    __tablename__ = "fashion_outfit_wears"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    outfit_id = Column(String(64), nullable=False, index=True)
    outfit_name = Column(String(80), nullable=False, default="")
    occasion = Column(String(24), nullable=False, default="")
    items = Column(JSON, nullable=False, default=list)
    worn_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_fashion_wear_user_time", "user_id", "worn_at"),)


class FashionDesign(BaseModelMixin, Base):
    """A player's customised garment design (one living document + versions)."""

    __tablename__ = "fashion_designs"

    design_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    item_id = Column(String(255), nullable=False, index=True)
    name = Column(String(80), nullable=False, default="")
    fields = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="active")
    version = Column(Integer, nullable=False, default=1)
    parent_design_id = Column(String(64), nullable=True)
    shared = Column(Boolean, nullable=False, default=False)
    cost = Column(Integer, nullable=False, default=0)

    __table_args__ = (Index("ix_fashion_design_user_item", "user_id", "item_id"),)


class FashionDesignVersion(Base):
    """An immutable snapshot of a design, kept for history and rollback."""

    __tablename__ = "fashion_design_versions"

    id = Column(Integer, primary_key=True, index=True)
    design_id = Column(String(64), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    name = Column(String(80), nullable=False, default="")
    fields = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("design_id", "version", name="ux_fashion_design_version"),)


class FashionBodyProfile(BaseModelMixin, Base):
    """A player's persistent body proportions and measurements."""

    __tablename__ = "fashion_body_profiles"

    user_id = Column(String(64), nullable=False, unique=True, index=True)
    proportions = Column(JSON, nullable=False, default=dict)
    measurements_cm = Column(JSON, nullable=False, default=dict)
    shape = Column(String(24), nullable=False, default="balanced")
    avatar_type = Column(String(24), nullable=False, default="human")
    preset = Column(String(40), nullable=False, default="")
    version = Column(Integer, nullable=False, default=1)


class FashionBeautyProfile(BaseModelMixin, Base):
    """Hair, makeup, nails, piercings, tattoos and saved beauty looks."""

    __tablename__ = "fashion_beauty_profiles"

    user_id = Column(String(64), nullable=False, unique=True, index=True)
    hair = Column(JSON, nullable=False, default=dict)
    makeup = Column(JSON, nullable=False, default=dict)
    nails = Column(JSON, nullable=False, default=dict)
    piercings = Column(JSON, nullable=False, default=list)
    tattoos = Column(JSON, nullable=False, default=list)
    accessories = Column(JSON, nullable=False, default=dict)
    presets = Column(JSON, nullable=False, default=list)
    history = Column(JSON, nullable=False, default=list)


# ── Catalogue, brands and trends ─────────────────────────────────────────


class FashionCatalogueItem(BaseModelMixin, Base):
    """One authored or player-produced fashion piece in the world catalogue."""

    __tablename__ = "fashion_catalogue_items"

    item_id = Column(String(80), nullable=False, unique=True, index=True)
    name = Column(String(120), nullable=False)
    category = Column(String(32), nullable=False, index=True)
    subcategory = Column(String(40), nullable=False, default="")
    gender = Column(String(16), nullable=False, default="unisex")
    brand_id = Column(String(64), nullable=True, index=True)
    designer_id = Column(String(64), nullable=True, index=True)
    collection = Column(String(80), nullable=False, default="")
    rarity = Column(String(16), nullable=False, default="common", index=True)
    price = Column(Integer, nullable=False, default=0)
    colors = Column(JSON, nullable=False, default=list)
    materials = Column(JSON, nullable=False, default=list)
    tags = Column(JSON, nullable=False, default=list)
    season = Column(String(16), nullable=False, default="all")
    occasion = Column(String(24), nullable=False, default="everyday")
    limited = Column(Boolean, nullable=False, default=False)
    edition_size = Column(Integer, nullable=False, default=0)
    stock = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="published")
    metadata_json = Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        Index("ix_fashion_catalogue_category_status", "category", "status"),
        Index("ix_fashion_catalogue_rarity_status", "rarity", "status"),
    )


class FashionBrandProfile(Base):
    """Extra brand state next to ``fashion_brands`` (history, campaigns, loyalty)."""

    __tablename__ = "fashion_brand_profiles"

    id = Column(Integer, primary_key=True, index=True)
    brand_id = Column(String(64), nullable=False, unique=True, index=True)
    history = Column(JSON, nullable=False, default=list)
    campaigns = Column(JSON, nullable=False, default=list)
    exclusivity = Column(String(16), nullable=False, default="open")
    loyalty = Column(JSON, nullable=False, default=dict)
    reputation = Column(JSON, nullable=False, default=dict)
    acquired_from = Column(String(64), nullable=True)
    acquired_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, default="active")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class FashionTrend(BaseModelMixin, Base):
    """A living trend with a lifecycle, regional reach and history."""

    __tablename__ = "fashion_trends"

    trend_id = Column(String(64), nullable=False, unique=True, index=True)
    name = Column(String(80), nullable=False)
    season = Column(String(16), nullable=False, default="spring")
    status = Column(String(16), nullable=False, default="emerging")
    influence = Column(Float, nullable=False, default=0.2)
    regions = Column(JSON, nullable=False, default=dict)
    tags = Column(JSON, nullable=False, default=list)
    history = Column(JSON, nullable=False, default=list)
    created_by = Column(String(64), nullable=True)
    week_index = Column(Integer, nullable=False, default=0)


# ── Careers, studio and production ───────────────────────────────────────


class FashionCareer(BaseModelMixin, Base):
    """One player's progress in one fashion career role."""

    __tablename__ = "fashion_careers"

    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(24), nullable=False, index=True)
    xp = Column(Integer, nullable=False, default=0)
    rank = Column(String(24), nullable=False, default="aspirant")
    reputation = Column(Integer, nullable=False, default=0)
    specialisation = Column(String(40), nullable=False, default="")
    portfolio = Column(JSON, nullable=False, default=list)
    income = Column(Integer, nullable=False, default=0)
    royalties = Column(Integer, nullable=False, default=0)
    achievements = Column(JSON, nullable=False, default=list)
    milestones = Column(JSON, nullable=False, default=list)

    __table_args__ = (UniqueConstraint("user_id", "role", name="ux_fashion_career_user_role"),)


class FashionContract(BaseModelMixin, Base):
    """A commission, booking or sponsorship brief with revisions and a deadline."""

    __tablename__ = "fashion_contracts"

    contract_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(24), nullable=False, default="designer")
    counterpart_kind = Column(String(16), nullable=False, default="brand")
    counterpart_id = Column(String(80), nullable=False, default="")
    kind = Column(String(24), nullable=False, default="commission")
    title = Column(String(120), nullable=False, default="")
    brief = Column(JSON, nullable=False, default=dict)
    budget = Column(Integer, nullable=False, default=0)
    deadline_day = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="offered")
    revisions = Column(Integer, nullable=False, default=0)
    feedback = Column(JSON, nullable=False, default=list)
    deliverable = Column(JSON, nullable=False, default=dict)
    rating = Column(Integer, nullable=False, default=0)


class FashionStudio(BaseModelMixin, Base):
    """A player's design studio: level, equipment, materials and staff."""

    __tablename__ = "fashion_studios"

    user_id = Column(String(64), nullable=False, unique=True, index=True)
    level = Column(Integer, nullable=False, default=1)
    capacity = Column(Integer, nullable=False, default=2)
    equipment = Column(JSON, nullable=False, default=list)
    materials = Column(JSON, nullable=False, default=dict)
    employees = Column(JSON, nullable=False, default=list)
    quality_bonus = Column(Integer, nullable=False, default=0)


class FashionProductionOrder(BaseModelMixin, Base):
    """A manufacturing run that consumes materials and yields quality-graded pieces."""

    __tablename__ = "fashion_production_orders"

    order_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    design_id = Column(String(64), nullable=False, default="")
    collection_id = Column(String(64), nullable=True)
    item_name = Column(String(120), nullable=False, default="")
    category = Column(String(32), nullable=False, default="top")
    quantity = Column(Integer, nullable=False, default=1)
    quality = Column(Integer, nullable=False, default=50)
    cost = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="running")
    progress = Column(Integer, nullable=False, default=0)
    due_day = Column(Integer, nullable=False, default=0)
    failures = Column(Integer, nullable=False, default=0)
    started_day = Column(Integer, nullable=False, default=0)
    materials = Column(JSON, nullable=False, default=dict)


# ── Runway, photography and competitions ────────────────────────────────


class FashionShowSession(BaseModelMixin, Base):
    """The live part of a runway show: stage, seating, judges, audience, replay."""

    __tablename__ = "fashion_show_sessions"

    show_id = Column(String(64), nullable=False, unique=True, index=True)
    host_id = Column(String(64), nullable=False, index=True)
    venue_id = Column(String(80), nullable=False, default="")
    stage = Column(JSON, nullable=False, default=dict)
    schedule_day = Column(Integer, nullable=False, default=0)
    soundtrack = Column(String(120), nullable=False, default="")
    lighting = Column(String(40), nullable=False, default="spotlight")
    seating = Column(JSON, nullable=False, default=dict)
    judges = Column(JSON, nullable=False, default=list)
    audience = Column(JSON, nullable=False, default=list)
    reactions = Column(JSON, nullable=False, default=dict)
    awards = Column(JSON, nullable=False, default=list)
    replay = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="preparing")


class FashionPhotoSession(BaseModelMixin, Base):
    """A fashion shoot with consent, lighting, poses and an editorial output."""

    __tablename__ = "fashion_photo_sessions"

    session_id = Column(String(64), nullable=False, unique=True, index=True)
    photographer_id = Column(String(64), nullable=False, index=True)
    model_id = Column(String(64), nullable=False, default="", index=True)
    studio_id = Column(String(80), nullable=False, default="")
    setup = Column(JSON, nullable=False, default=dict)
    consent = Column(Boolean, nullable=False, default=False)
    status = Column(String(16), nullable=False, default="setup")
    editorial = Column(JSON, nullable=False, default=dict)
    images = Column(JSON, nullable=False, default=list)
    contract_id = Column(String(64), nullable=True)


class FashionCompetition(BaseModelMixin, Base):
    """A scheduled fashion competition with criteria and rewards."""

    __tablename__ = "fashion_competitions"

    competition_id = Column(String(64), nullable=False, unique=True, index=True)
    host_id = Column(String(64), nullable=False, index=True, default="")
    kind = Column(String(24), nullable=False, default="styling")
    title = Column(String(120), nullable=False, default="")
    theme = Column(String(120), nullable=False, default="")
    criteria = Column(JSON, nullable=False, default=dict)
    starts_day = Column(Integer, nullable=False, default=0)
    ends_day = Column(Integer, nullable=False, default=7)
    status = Column(String(16), nullable=False, default="open")
    entry_fee = Column(Integer, nullable=False, default=0)
    rewards = Column(JSON, nullable=False, default=dict)
    judges = Column(JSON, nullable=False, default=list)
    results = Column(JSON, nullable=False, default=dict)


class FashionCompetitionEntry(Base):
    """One player's look in a competition, with judge scores and public votes."""

    __tablename__ = "fashion_competition_entries"

    id = Column(Integer, primary_key=True, index=True)
    competition_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    look = Column(JSON, nullable=False, default=dict)
    scores = Column(JSON, nullable=False, default=dict)
    total = Column(Float, nullable=False, default=0.0)
    votes = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("competition_id", "user_id", name="ux_fashion_comp_entry"),
    )


class FashionCompetitionVote(Base):
    """One vote per voter per competition (anti-manipulation baseline)."""

    __tablename__ = "fashion_competition_votes"

    id = Column(Integer, primary_key=True, index=True)
    competition_id = Column(String(64), nullable=False, index=True)
    voter_id = Column(String(64), nullable=False, index=True)
    entry_user_id = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("competition_id", "voter_id", name="ux_fashion_comp_vote"),
    )


# ── Social fashion network ───────────────────────────────────────────────


class FashionProfile(BaseModelMixin, Base):
    """A player's public fashion identity and portfolio settings."""

    __tablename__ = "fashion_profiles"

    user_id = Column(String(64), nullable=False, unique=True, index=True)
    handle = Column(String(40), nullable=False, unique=True, index=True)
    bio = Column(String(280), nullable=False, default="")
    style_identity = Column(JSON, nullable=False, default=dict)
    followers = Column(Integer, nullable=False, default=0)
    following = Column(Integer, nullable=False, default=0)
    privacy = Column(String(16), nullable=False, default="public")
    portfolio_public = Column(Boolean, nullable=False, default=True)


class FashionFollow(Base):
    """A directed follow edge between two fashion profiles."""

    __tablename__ = "fashion_follows"

    id = Column(Integer, primary_key=True, index=True)
    follower_id = Column(String(64), nullable=False, index=True)
    followee_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("follower_id", "followee_id", name="ux_fashion_follow_edge"),
    )


class FashionPost(BaseModelMixin, Base):
    """A shared outfit, design or editorial post."""

    __tablename__ = "fashion_posts"

    post_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="outfit")
    caption = Column(String(500), nullable=False, default="")
    look = Column(JSON, nullable=False, default=dict)
    hashtags = Column(JSON, nullable=False, default=list)
    visibility = Column(String(16), nullable=False, default="public")
    likes = Column(Integer, nullable=False, default=0)
    comment_count = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="visible")


class FashionPostReaction(Base):
    """A like or bookmark on a post (one row per user, post and kind)."""

    __tablename__ = "fashion_post_reactions"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="like")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("post_id", "user_id", "kind", name="ux_fashion_post_reaction"),
    )


class FashionPostComment(Base):
    """One comment on a fashion post."""

    __tablename__ = "fashion_post_comments"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    text = Column(String(500), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ── Boutiques and marketplace ────────────────────────────────────────────


class FashionBoutique(BaseModelMixin, Base):
    """A player-owned store: interior, stock, prices, staff and reputation."""

    __tablename__ = "fashion_boutiques"

    boutique_id = Column(String(64), nullable=False, unique=True, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    kind = Column(String(24), nullable=False, default="clothing")
    destination_id = Column(String(80), nullable=False, default="")
    interior = Column(JSON, nullable=False, default=dict)
    stock = Column(JSON, nullable=False, default=list)
    price_multiplier = Column(Float, nullable=False, default=1.0)
    hours = Column(JSON, nullable=False, default=dict)
    reputation = Column(Integer, nullable=False, default=0)
    loyalty = Column(JSON, nullable=False, default=dict)
    employees = Column(JSON, nullable=False, default=list)
    partners = Column(JSON, nullable=False, default=list)
    reviews = Column(JSON, nullable=False, default=list)
    revenue = Column(Integer, nullable=False, default=0)
    rent_due = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="open")
    branch_of = Column(String(64), nullable=True)


class FashionBoutiqueSale(Base):
    """One sale rung up at a player boutique."""

    __tablename__ = "fashion_boutique_sales"

    id = Column(Integer, primary_key=True, index=True)
    boutique_id = Column(String(64), nullable=False, index=True)
    buyer_id = Column(String(64), nullable=False, default="")
    item_id = Column(String(80), nullable=False)
    name = Column(String(120), nullable=False, default="")
    price = Column(Integer, nullable=False, default=0)
    qty = Column(Integer, nullable=False, default=1)
    payouts = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class FashionSupplyOrder(BaseModelMixin, Base):
    """A wholesale restock order delivered to a player boutique."""

    __tablename__ = "fashion_supply_orders"

    order_id = Column(String(64), nullable=False, unique=True, index=True)
    boutique_id = Column(String(64), nullable=False, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    supplier_id = Column(String(64), nullable=False, default="")
    item_id = Column(String(80), nullable=False)
    name = Column(String(120), nullable=False, default="")
    sku = Column(String(64), nullable=False, default="")
    qty = Column(Integer, nullable=False, default=1)
    unit_cost = Column(Integer, nullable=False, default=0)
    total_cost = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="delivered")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class FashionMarketListing(BaseModelMixin, Base):
    """A resale or custom-design listing with provenance and permissions."""

    __tablename__ = "fashion_market_listings"

    listing_id = Column(String(64), nullable=False, unique=True, index=True)
    seller_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="item")
    ref_id = Column(String(80), nullable=False, index=True)
    title = Column(String(120), nullable=False, default="")
    description = Column(String(500), nullable=False, default="")
    price = Column(Integer, nullable=False, default=0)
    condition = Column(String(16), nullable=False, default="new")
    rarity = Column(String(16), nullable=False, default="common")
    status = Column(String(16), nullable=False, default="active")
    expires_day = Column(Integer, nullable=False, default=7)
    views = Column(Integer, nullable=False, default=0)
    sold_to = Column(String(64), nullable=True)
    sold_at = Column(DateTime(timezone=True), nullable=True)
    permissions = Column(JSON, nullable=False, default=dict)
    provenance = Column(JSON, nullable=False, default=list)


class FashionMarketOffer(Base):
    """A bid or private offer on a listing (one live row per user and kind)."""

    __tablename__ = "fashion_market_offers"

    id = Column(Integer, primary_key=True, index=True)
    listing_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    amount = Column(Integer, nullable=False, default=0)
    kind = Column(String(16), nullable=False, default="bid")
    status = Column(String(16), nullable=False, default="open")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("listing_id", "user_id", "kind", name="ux_fashion_market_offer"),
    )


class FashionPriceHistory(Base):
    """Observed prices for an item or design (market analytics, no minting)."""

    __tablename__ = "fashion_price_history"

    id = Column(Integer, primary_key=True, index=True)
    ref_id = Column(String(80), nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="item")
    price = Column(Integer, nullable=False, default=0)
    source = Column(String(24), nullable=False, default="listing")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class FashionReport(BaseModelMixin, Base):
    """A counterfeit, IP or moderation report about a fashion object."""

    __tablename__ = "fashion_reports"

    report_id = Column(String(64), nullable=False, unique=True, index=True)
    reporter_id = Column(String(64), nullable=False, index=True)
    target_kind = Column(String(16), nullable=False, default="listing")
    target_id = Column(String(80), nullable=False, index=True)
    reason = Column(String(40), nullable=False, default="counterfeit")
    details = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="open")


class FashionWishlist(Base):
    """A watched item/design with an optional price alert."""

    __tablename__ = "fashion_wishlists"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    ref_id = Column(String(80), nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="item")
    alert_price = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "ref_id", "kind", name="ux_fashion_wishlist"),
    )


# ── NPC fashion culture, events and multiplayer ─────────────────────────


class NpcFashionProfile(BaseModelMixin, Base):
    """An NPC's own wardrobe, preferences and place in fashion culture."""

    __tablename__ = "npc_fashion_profiles"

    npc_id = Column(String(80), nullable=False, unique=True, index=True)
    style_identity = Column(String(40), nullable=False, default="classic")
    preferences = Column(JSON, nullable=False, default=dict)
    wardrobe = Column(JSON, nullable=False, default=list)
    budget = Column(Integer, nullable=False, default=0)
    role = Column(String(32), nullable=False, default="customer")
    brand_affinity = Column(JSON, nullable=False, default=dict)
    trend_stance = Column(JSON, nullable=False, default=dict)
    relationships = Column(JSON, nullable=False, default=dict)
    last_outfit = Column(JSON, nullable=False, default=dict)
    history = Column(JSON, nullable=False, default=list)


class FashionEvent(BaseModelMixin, Base):
    """One event on the living fashion calendar (fashion week, launch, awards…)."""

    __tablename__ = "fashion_events"

    event_id = Column(String(64), nullable=False, unique=True, index=True)
    kind = Column(String(24), nullable=False, default="showcase")
    title = Column(String(120), nullable=False, default="")
    description = Column(String(500), nullable=False, default="")
    host_id = Column(String(64), nullable=True)
    host_kind = Column(String(16), nullable=False, default="player")
    venue_id = Column(String(80), nullable=False, default="")
    starts_day = Column(Integer, nullable=False, default=0)
    ends_day = Column(Integer, nullable=False, default=0)
    capacity = Column(Integer, nullable=False, default=50)
    invitations = Column(JSON, nullable=False, default=list)
    status = Column(String(16), nullable=False, default="scheduled")
    rewards = Column(JSON, nullable=False, default=dict)
    results = Column(JSON, nullable=False, default=dict)


class FashionEventAttendance(Base):
    """A player's registration or attendance record for one event."""

    __tablename__ = "fashion_event_attendance"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    status = Column(String(16), nullable=False, default="invited")
    seat = Column(String(24), nullable=False, default="")
    score = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="ux_fashion_event_attendance"),
    )


class FashionSession(BaseModelMixin, Base):
    """A multiplayer fashion session (styling, photoshoot, show floor…).

    ``revision`` gives optimistic concurrency; a participant that reconnects
    receives the latest state instead of overwriting someone else's edit.
    """

    __tablename__ = "fashion_sessions"

    session_id = Column(String(64), nullable=False, unique=True, index=True)
    kind = Column(String(24), nullable=False, default="styling")
    host_id = Column(String(64), nullable=False, index=True)
    participants = Column(JSON, nullable=False, default=list)
    state = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="open")
    revision = Column(Integer, nullable=False, default=1)
    expires_day = Column(Integer, nullable=False, default=0)


class FashionProgress(BaseModelMixin, Base):
    """Aggregate fashion XP, reputation, achievements and milestones per player."""

    __tablename__ = "fashion_progress"

    user_id = Column(String(64), nullable=False, unique=True, index=True)
    xp = Column(JSON, nullable=False, default=dict)
    reputation = Column(JSON, nullable=False, default=dict)
    achievements = Column(JSON, nullable=False, default=list)
    milestones = Column(JSON, nullable=False, default=list)
    history = Column(JSON, nullable=False, default=list)


__all__ = [
    "FashionBeautyProfile",
    "FashionBodyProfile",
    "FashionBoutique",
    "FashionBoutiqueSale",
    "FashionBrandProfile",
    "FashionCareer",
    "FashionCatalogueItem",
    "FashionCompetition",
    "FashionCompetitionEntry",
    "FashionCompetitionVote",
    "FashionContract",
    "FashionDesign",
    "FashionDesignVersion",
    "FashionEvent",
    "FashionEventAttendance",
    "FashionFollow",
    "FashionMarketListing",
    "FashionMarketOffer",
    "FashionOutfitPreset",
    "FashionOutfitWear",
    "FashionPhotoSession",
    "FashionPost",
    "FashionPostComment",
    "FashionPostReaction",
    "FashionPriceHistory",
    "FashionProductionOrder",
    "FashionProfile",
    "FashionProgress",
    "FashionReport",
    "FashionSession",
    "FashionShowSession",
    "FashionStudio",
    "FashionSupplyOrder",
    "FashionTrend",
    "FashionWishlist",
    "NpcFashionProfile",
]
