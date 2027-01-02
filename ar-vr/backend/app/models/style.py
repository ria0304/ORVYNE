"""Style + commissions persistence models (split from database.py)."""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)

from ..db_base import Base, Column


class StyleProfiles(Base):
    """Per-user style identity: colour season, Green Score and thrift history."""

    __tablename__ = "style_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    colour_season = Column(String(24), nullable=True)
    season_scores = Column(JSON, nullable=False, default=dict)
    season_answers = Column(JSON, nullable=False, default=dict)
    green_score = Column(Integer, nullable=False, default=0)
    thrift_buys = Column(Integer, nullable=False, default=0)
    upcycled = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ThriftPurchases(Base):
    """One second-hand piece bought at the weekly Thrift Market (idempotent)."""

    __tablename__ = "thrift_purchases"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    listing_id = Column(String(120), nullable=False)
    item = Column(JSON, nullable=False, default=dict)
    price = Column(Integer, nullable=False, default=0)
    green_gain = Column(Integer, nullable=False, default=0)
    week_index = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "listing_id", name="ux_thrift_purchase_user_listing"),)


class ForecastClaims(Base):
    """One morning Outfit Weather Forecast rating per world day (idempotent)."""

    __tablename__ = "forecast_claims"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    day_index = Column(Integer, nullable=False)
    weather = Column(String(24), nullable=False, default="clear")
    rating = Column(JSON, nullable=False, default=dict)
    coins = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "day_index", name="ux_forecast_claim_user_day"),)


class DanceSessions(Base):
    """Forgiving rhythm club-night sessions and their graded scores."""

    __tablename__ = "dance_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    session_id = Column(String(120), nullable=False, index=True)
    day_index = Column(Integer, nullable=False, default=0)
    chart = Column(JSON, nullable=False, default=dict)
    score = Column(JSON, nullable=True)
    status = Column(String(24), nullable=False, default="open")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    scored_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (UniqueConstraint("user_id", "session_id", name="ux_dance_session_user_id"),)


class CostumeChallengeProgress(Base):
    """Best costume-design submission per NPC brief (resubmits never re-pay)."""

    __tablename__ = "costume_challenge_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    brief_id = Column(String(120), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    best_total = Column(Integer, nullable=False, default=0)
    best_stars = Column(Integer, nullable=False, default=0)
    last_score = Column(JSON, nullable=False, default=dict)
    signatures = Column(JSON, nullable=False, default=list)
    rewarded = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "brief_id", name="ux_costume_progress_user_brief"),)


class MagazineCovers(Base):
    """A generated Fashion Magazine cover per season (one per user + season)."""

    __tablename__ = "magazine_covers"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    cover_id = Column(String(120), nullable=False, index=True)
    season_label = Column(String(64), nullable=False)
    headline = Column(String(200), nullable=False, default="")
    cover = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "cover_id", name="ux_magazine_cover_user_id"),)


class WardrobeItemMeta(Base):
    """Per-user wardrobe organisation for one item (gateway-side only).

    WYA remains the garment source of truth; this row adds the player's own
    organisation and customisation overlay without changing WYA's schema:

    - ``favorite`` / ``archived`` organise the wardrobe view.
    - ``tags``, ``occasions`` and ``seasons`` power filtering.
    - ``customization`` stores the player's design overlay (colour, material,
      pattern, print, fit notes …) keyed by field, bounded when written.
    """

    __tablename__ = "wardrobe_item_meta"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    item_id = Column(String(255), nullable=False, index=True)
    favorite = Column(Boolean, nullable=False, default=False)
    archived = Column(Boolean, nullable=False, default=False)
    tags = Column(JSON, nullable=False, default=list)
    occasions = Column(JSON, nullable=False, default=list)
    seasons = Column(JSON, nullable=False, default=list)
    notes = Column(String(500), nullable=False, default="")
    customization = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "item_id", name="ux_wardrobe_meta_user_item"),
    )


class HomeBuildState(Base):
    """One row per user: floor plan, placed furniture, paint + lighting (Pack 6)."""

    __tablename__ = "home_build_states"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    plan = Column(JSON, nullable=False, default=dict)
    rooms = Column(JSON, nullable=False, default=list)
    furniture = Column(JSON, nullable=False, default=list)
    wall_colors = Column(JSON, nullable=False, default=dict)
    floor_style = Column(String(32), nullable=False, default="wood")
    lighting = Column(String(32), nullable=False, default="warm")
    room_functions = Column(JSON, nullable=False, default=dict)
    room_lighting = Column(JSON, nullable=False, default=dict)
    revision = Column(Integer, nullable=False, default=1)
    palette = Column(JSON, nullable=False, default=list)
    crdt_meta = Column(JSON, nullable=True, default=dict)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", name="ux_home_build_user"),
    )


class HomeBuildHistory(Base):
    """Persistent construction history entry for a home build (Phase F)."""

    __tablename__ = "home_build_history"

    id = Column(Integer, primary_key=True, index=True)
    owner_user_id = Column(String(64), nullable=False, index=True)
    editor_user_id = Column(String(64), nullable=False, index=True)
    revision = Column(Integer, nullable=False)
    summary = Column(String(240), nullable=False, default="")
    snapshot = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("owner_user_id", "revision", name="ux_home_build_history_owner_rev"),
    )


class HomeTemplate(Base):
    """Reusable home layout template / blueprint (Phase F)."""

    __tablename__ = "home_templates"

    id = Column(Integer, primary_key=True, index=True)
    template_id = Column(String(64), nullable=False, unique=True, index=True)
    creator_user_id = Column(String(64), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    description = Column(String(240), nullable=False, default="")
    is_public = Column(Boolean, nullable=False, default=True)
    floors = Column(JSON, nullable=False, default=list)
    rooms = Column(JSON, nullable=False, default=list)
    vertical_links = Column(JSON, nullable=False, default=list)
    wall_colors = Column(JSON, nullable=False, default=dict)
    floor_style = Column(String(32), nullable=False, default="wood")
    lighting = Column(String(32), nullable=False, default="warm")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GameInvitation(Base):
    """RSVP + attendance state for one seasonal invitation (Pack 7)."""

    __tablename__ = "game_invitations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    invitation_id = Column(String(120), nullable=False)
    status = Column(String(24), nullable=False, default="invited")
    score = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "invitation_id", name="ux_game_invitation_user_inv"),
    )


class GameBattleEntry(Base):
    """One player's submitted look for a weekly style battle (Pack 7)."""

    __tablename__ = "game_battle_entries"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    week_index = Column(Integer, nullable=False)
    look = Column(JSON, nullable=False, default=dict)
    score = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "week_index", name="ux_game_battle_user_week"),
    )


class GameBattleVote(Base):
    """One vote per user per weekly battle (Pack 7, friendly, no wagering)."""

    __tablename__ = "game_battle_votes"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    week_index = Column(Integer, nullable=False)
    choice = Column(String(16), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "week_index", name="ux_game_battle_vote_user_week"),
    )


class ClosetSwap(Base):
    """A cosmetic-copy closet swap loan (Pack 9, F9.2).

    The borrower receives a *copy* of the look JSON; the lender's original
    wardrobe/mission records are never touched, and loans auto-expire at
    the end of their day. Returning is idempotent.
    """

    __tablename__ = "closet_swaps"

    id = Column(Integer, primary_key=True, index=True)
    swap_id = Column(String(64), nullable=False, index=True)
    owner_id = Column(String(64), nullable=False, index=True)
    borrower_id = Column(String(64), nullable=False, index=True)
    label = Column(String(160), nullable=False, default="")
    look = Column(JSON, nullable=False, default=dict)
    day_index = Column(Integer, nullable=False, default=0)
    status = Column(String(24), nullable=False, default="active")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("swap_id", name="ux_closet_swap_id"),
    )


class RoomHarmonyState(Base):
    """Server-computed Room Harmony score and tier per user and room."""

    __tablename__ = "room_harmony_states"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    room_id = Column(String(120), nullable=False)
    room_function = Column(String(64), nullable=False, default="other")
    score = Column(Integer, nullable=False, default=0)
    tier = Column(Integer, nullable=False, default=0)
    breakdown = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_room_harmony_user_room", "user_id", "room_id", unique=True),)


class Commission(Base):
    """Optional contextual Luna and NPC commissions per ORVYNE user."""

    __tablename__ = "commissions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    commission_id = Column(String(120), nullable=False)
    giver_kind = Column(String(16), nullable=False)
    giver_id = Column(String(80), nullable=False)
    template_id = Column(String(80), nullable=False)
    title = Column(String(120), nullable=False)
    prompt = Column(String(400), nullable=False)
    requirements = Column(JSON, nullable=False, default=dict)
    rewards = Column(JSON, nullable=False, default=dict)
    status = Column(String(24), nullable=False, default="offered")
    mode = Column(String(24), nullable=False, default="offline_safe")
    steps = Column(JSON, nullable=False, default=list)
    current_step = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    claim_request_id = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_commission_user_id", "user_id", "commission_id", unique=True),
        Index("ux_commission_user_claim_req", "user_id", "claim_request_id", unique=True),
    )
