"""ar-vr Integration Layer — Shared database setup.

SQLite for development; PostgreSQL configurable via DATABASE_URL env var.
Each project (BATISSE, WYA, TryOn, VELARIS) retains its own independent
database. This module creates coordination tables for the
integration layer only — user profiles, room assignments, saved outfits, and saved designs.

All personal data (room geometries, wardrobe images, GLB models) remains
in each project's own database. This module only stores coordination metadata.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Generator
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    inspect,
    text,
)
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from .config import DATABASE_URL, DEBUG

# ── SQLAlchemy setup ─────────────────────────────────────────────────────────

_engine_kwargs: dict = {"echo": DEBUG, "future": True, "pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    # Several gateway instances may share one SQLite file in development (distributed
    # presence). A longer busy timeout avoids spurious "database is locked" errors.
    _engine_kwargs["connect_args"] = {"timeout": 30, "check_same_thread": False}
else:
    _engine_kwargs.update({"pool_size": 10, "max_overflow": 20, "pool_recycle": 1800})

engine = create_engine(
    DATABASE_URL,
    **_engine_kwargs,
)

if DATABASE_URL.startswith("sqlite"):
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, connection_record):  # noqa: ANN001
        """WAL lets readers proceed while one writer commits.

        The coordination database is shared by the gateway, the presence
        bridge and (in development) several gateway processes. In the default
        rollback journal mode a single writer blocks every reader up to the
        busy timeout; WAL removes that read/write contention. Unsupported
        targets (e.g. in-memory databases) just report their own mode.
        """
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=30000")
        finally:
            cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
logger = logging.getLogger(__name__)

Base = declarative_base()

# ── Integration metadata model ────────────────────────────────────────────────

class BaseModelMixin:
    """Mixin providing common columns for all models."""

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class IntegrationMetadata(BaseModelMixin, Base):
    """Coordination metadata for the integration layer.

    Stores non-sensitive mapping data between user IDs across projects,
    room assignments, and asset references. No floor plan geometry or
    private wardrobe data is stored here — that remains in each project's
    own database.
    """

    __tablename__ = "integration_metadata"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), unique=True, index=True, nullable=False)  # Central user identifier
    batisse_project_id = Column(Integer, nullable=True, index=True)  # Linked BATISSE project
    room_assignments = Column(JSON, nullable=True, default=dict)  # room_id → function mapping
    material_overrides = Column(JSON, nullable=True, default=dict)  # furniture/room material overrides
    __table_args__ = (
        Index("ix_metadata_user_id", "user_id"),
    )


# ── User persistence models ───────────────────────────────────────────────────

class Users(Base):
    """Central user profile — coordination only.

    Each project retains its own user database. This table stores only the
    central user identifier and project linkages.
    """

    __tablename__ = "users"

    id = Column(String(255), primary_key=True, index=True)
    username = Column(String(255), nullable=False, default='user_123')
    email = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_users_username", "username"),
    )


class RoomSaves(Base):
    """Saved room assignments per user.

    Stores which rooms a user has assigned/navigated to across BATISSE floor plans.
    No room geometry is stored here — only metadata references.
    """

    __tablename__ = "room_saves"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    room_id = Column(String(255), nullable=False)
    room_name = Column(String(255), nullable=True)
    floor_plan_id = Column(String(255), nullable=True)
    glb_model_path = Column(String(500), nullable=True)
    scale = Column(Float, default=1.0)
    assigned_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
    )


class OutfitSaves(Base):
    """Saved outfits per user.

    Stores outfit configurations generated by TryOn or recommended by WYA.
    No garment images are stored here — only metadata and preferences.
    """

    __tablename__ = "outfit_saves"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    outfit_name = Column(String(255), nullable=False)
    garment_type = Column(String(100), nullable=True)
    items_json = Column(Text, nullable=True)  # JSON list of item references
    rating = Column(Integer, nullable=True)  # User rating 1-5
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = ()


class DesignSaves(Base):
    """Saved jewellery designs per user.

    Stores VELARIS design generation parameters and results.
    No 3D mesh data is stored here — only metadata and user preferences.
    """

    __tablename__ = "design_saves"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    design_id = Column(String(255), nullable=False)
    jewelry_type = Column(String(50), nullable=True)  # ring, necklace, bracelet, earrings
    gemstone = Column(String(50), nullable=True)
    metal = Column(String(50), nullable=True)
    carat = Column(Float, nullable=True)
    shape = Column(String(50), nullable=True)
    generated_at = Column(DateTime(timezone=True), server_default=func.now())
    times_generated = Column(Integer, default=1)

    __table_args__ = ()


# ── Luna state persistence ──────────────────────────────────────────────────

class LunaState(BaseModelMixin, Base):
    """Luna robot companion state persistence.

    Stores Luna following preferences, expressions, voice settings, battery,
    zone, and speech status per user account.
    """

    __tablename__ = "luna_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    is_following = Column(Boolean, default=True)
    following_offset = Column(JSON, nullable=True, default=dict)  # {x, y, z}
    current_expression = Column(String(50), default="idle")  # idle, happy, thinking, walking, sleepy
    voice_volume = Column(Float, default=0.8)
    voice_muted = Column(Boolean, default=False)
    battery = Column(Integer, default=100)
    zone = Column(String(50), default="")
    interaction_status = Column(String(50), default="idle")  # idle, providing_help
    speech_active = Column(Boolean, default=False)
    speech_text = Column(String(500), default="")
    dismissible = Column(Boolean, default=True)
    last_seen = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = ()


class LunaCompanion(BaseModelMixin, Base):
    """One persistent Luna robot identity per ORVYNE user.

    This is Luna's *identity* (name and cosmetic configuration), separate from
    ``LunaState`` (transient behaviour such as following, expression, battery).
    The unique index on ``user_id`` guarantees a user can never be provisioned
    a second companion, even under concurrent first requests.
    """

    __tablename__ = "luna_companions"

    user_id = Column(String(64), nullable=False)
    name = Column(String(40), nullable=False, default="Luna")
    shell_color = Column(String(7), nullable=False, default="#4a3d67")
    eye_color = Column(String(7), nullable=False, default="#00ffcc")
    accent_color = Column(String(7), nullable=False, default="#5d5185")
    theme = Column(String(24), nullable=False, default="companion")
    accessory = Column(String(24), nullable=False, default="none")
    share_in_presence = Column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        Index("ux_luna_companion_user", "user_id", unique=True),
    )


class Pets(BaseModelMixin, Base):
    """An adopted companion animal owned by exactly one ORVYNE user.

    Needs are stored as JSON and decayed from ``last_cared_at`` by the pet
    service on read, so a pet keeps living while its owner is away without a
    background worker. Care cooldowns are per action in ``cooldowns``.
    """

    __tablename__ = "pets"

    user_id = Column(String(64), nullable=False, index=True)
    pet_id = Column(String(64), nullable=False)
    species = Column(String(16), nullable=False)  # dog | cat | bird
    name = Column(String(40), nullable=False)
    coat_color = Column(String(7), nullable=False, default="#c9a96e")
    accessory = Column(String(24), nullable=False, default="none")
    needs = Column(JSON, nullable=False, default=dict)
    cooldowns = Column(JSON, nullable=False, default=dict)
    last_cared_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ux_pets_user_pet", "user_id", "pet_id", unique=True),
    )


class PetEvents(Base):
    """Append-only history of pet adoption and care actions."""

    __tablename__ = "pet_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    pet_id = Column(String(64), nullable=False)
    action = Column(String(24), nullable=False)
    detail = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_pet_events_user_pet", "user_id", "pet_id"),
    )


class LunaReminders(BaseModelMixin, Base):
    """A personal reminder owned by one ORVYNE user and delivered by Luna.

    Reminders are part of Luna's relationship with her owner, not a global
    chat log: every query is scoped by ``user_id``.
    """

    __tablename__ = "luna_reminders"

    user_id = Column(String(64), nullable=False, index=True)
    reminder_id = Column(String(64), nullable=False)
    text = Column(String(200), nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_luna_reminders_user_reminder", "user_id", "reminder_id", unique=True),
        Index("ix_luna_reminders_user_due", "user_id", "due_at"),
    )


class MemoryFavourites(BaseModelMixin, Base):
    """A user's saved favourite ORVYNE memory.

    The snapshot is a small, validated copy of the timeline entry so a
    favourite remains meaningful even if the source row is later deleted.
    Every query is scoped by ``user_id``.
    """

    __tablename__ = "memory_favourites"

    user_id = Column(String(64), nullable=False, index=True)
    memory_id = Column(String(140), nullable=False)
    snapshot = Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        Index("ux_memory_favourite_user_memory", "user_id", "memory_id", unique=True),
    )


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


class PresenceSessions(Base):
    """Cross-process presence state for one connected user.

    The in-process hub owns sockets; this row is the shared truth every gateway
    instance can read: who is connected, to which instance, where they are and
    what companion state they share. ``user_id`` is unique so a second
    connection replaces the first instead of duplicating the user.
    """

    __tablename__ = "presence_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    scope = Column(String(96), nullable=False, index=True)
    instance_id = Column(String(64), nullable=False, index=True)
    display_name = Column(String(48), nullable=False, default="")
    state = Column(JSON, nullable=False, default=dict)
    connected_epoch = Column(Float, nullable=False, default=0.0)
    heartbeat_epoch = Column(Float, nullable=False, default=0.0)
    closed_epoch = Column(Float, nullable=True)


class PresenceEvents(Base):
    """Append-only presence outbox for cross-process delivery.

    Every gateway instance keeps a cursor and delivers events produced by the
    other instances to its own sockets. Old rows are pruned by the bridge.
    """

    __tablename__ = "presence_events"

    id = Column(Integer, primary_key=True, index=True)
    scope = Column(String(96), nullable=False, index=True)
    origin = Column(String(64), nullable=False)
    kind = Column(String(32), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    created_epoch = Column(Float, nullable=False, default=0.0)

    __table_args__ = (
        Index("ix_presence_events_created", "created_epoch"),
        Index("ix_presence_events_scope_id", "scope", "id"),
    )


class FurnitureSaves(BaseModelMixin, Base):
    """Saved furniture placements per user.

    Stores furniture placements, types, and positions.
    """

    __tablename__ = "furniture_saves"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    furniture_id = Column(String(255), nullable=False)
    furniture_type = Column(String(100), nullable=False)
    room_id = Column(String(255), nullable=False)
    position_x = Column(Float, default=0)
    position_y = Column(Float, default=0)
    position_z = Column(Float, default=0)
    rotation_y = Column(Float, default=0)
    world_state = Column(JSON, nullable=True)  # Additional world configuration

    __table_args__ = ()


class InventoryStates(Base):
    """One sandbox inventory per ORVYNE user."""

    __tablename__ = "inventory_states"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, unique=True, index=True)
    slots = Column(JSON, nullable=False, default=list)
    storage = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class MallWallets(Base):
    """Server-authoritative Orvyne-credit wallet for one user.

    Credits are in-world currency, not money. The cart stays client-side; only
    completed purchases are persisted here so stock and balances survive
    reloads and sync across devices. ``owned`` is the authoritative mall
    ownership record; the immutable purchase lines below keep its audit trail.
    """

    __tablename__ = "mall_wallets"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, unique=True, index=True)
    credits = Column(Integer, nullable=False, default=10000)
    currency = Column(String(16), nullable=False, default="ORV")
    stock = Column(JSON, nullable=False, default=dict)
    owned = Column(JSON, nullable=False, default=dict)
    version = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("credits >= 0", name="ck_mall_wallets_credits_non_negative"),
        CheckConstraint("version >= 0", name="ck_mall_wallets_version_non_negative"),
    )


class MallOrders(Base):
    """Immutable header for one completed mall checkout.

    ``idempotency_key`` is unique per user when supplied, so a retried request
    cannot debit the same wallet twice. Historical orders are deliberately
    append-only; corrections should be represented by new ledger entries.
    """

    __tablename__ = "mall_orders"

    id = Column(String(36), primary_key=True)
    user_id = Column(String(255), nullable=False, index=True)
    wallet_id = Column(Integer, nullable=False, index=True)
    store_id = Column(String(120), nullable=False)
    total = Column(Integer, nullable=False)
    currency = Column(String(16), nullable=False, default="ORV")
    status = Column(String(16), nullable=False, default="completed")
    idempotency_key = Column(String(128), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="ux_mall_orders_user_idempotency"),
        Index("ix_mall_orders_user_created", "user_id", "created_at"),
        CheckConstraint("total >= 0", name="ck_mall_orders_total_non_negative"),
    )


class MallOrderLines(Base):
    """Product, name and price snapshot for each item in a mall order."""

    __tablename__ = "mall_order_lines"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(String(36), ForeignKey("mall_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    product_id = Column(String(120), nullable=False)
    product_name = Column(String(255), nullable=False)
    unit_price = Column(Integer, nullable=False)
    qty = Column(Integer, nullable=False)
    line_total = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_mall_order_lines_user_created", "user_id", "created_at"),
        CheckConstraint("unit_price >= 0", name="ck_mall_order_lines_price_non_negative"),
        CheckConstraint("qty > 0", name="ck_mall_order_lines_qty_positive"),
        CheckConstraint("line_total >= 0", name="ck_mall_order_lines_total_non_negative"),
    )


class MallTransactions(Base):
    """Append-only credit ledger for one mall wallet.

    A positive amount credits the wallet, a negative amount debits it. The
    initial allocation and any pre-ledger opening balance are explicit rows so
    every later balance can be audited.
    """

    __tablename__ = "mall_transactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    wallet_id = Column(Integer, nullable=False, index=True)
    type = Column(String(32), nullable=False)
    amount = Column(Integer, nullable=False)
    balance_after = Column(Integer, nullable=False)
    currency = Column(String(16), nullable=False, default="ORV")
    order_id = Column(String(36), nullable=True, index=True)
    idempotency_key = Column(String(128), nullable=True)
    description = Column(String(255), nullable=False, default="")
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="ux_mall_transactions_user_idempotency"),
        Index("ix_mall_transactions_user_created", "user_id", "created_at"),
        CheckConstraint("balance_after >= 0", name="ck_mall_transactions_balance_non_negative"),
    )


class WorldStates(Base):
    """Exploration, environment and room-interaction state for one ORVYNE user."""

    __tablename__ = "world_states"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, unique=True, index=True)
    visited_rooms = Column(JSON, nullable=False, default=list)
    weather = Column(String(16), nullable=False, default="clear")
    time_of_day = Column(Float, nullable=False, default=0.35)
    season = Column(String(16), nullable=False, default="spring")
    wind = Column(Float, nullable=False, default=0.25)
    door_states = Column(JSON, nullable=False, default=dict)
    window_states = Column(JSON, nullable=False, default=dict)
    vehicle_state = Column(JSON, nullable=False, default=dict)
    # Per-user NPC postings (npc_id -> venue/destination id). Kept beside the
    # rest of the world state so inhabitants stay where the player left them.
    npc_destinations = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

class VehicleSessions(Base):
    """Legacy global vehicle session table (superseded by UserVehicleSessions)."""

    __tablename__ = "vehicle_sessions"

    id = Column(Integer, primary_key=True, index=True)
    vehicle_id = Column(String(64), nullable=False, unique=True, index=True)
    owner_user_id = Column(String(255), nullable=False, index=True)
    driver_user_id = Column(String(255), nullable=True, index=True)
    parked = Column(Boolean, nullable=False, default=True)
    position = Column(JSON, nullable=False, default=dict)
    yaw = Column(Float, nullable=False, default=0.0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UserVehicleSessions(Base):
    """Per-user vehicle session: each user owns their own instance of a vehicle."""

    __tablename__ = "user_vehicle_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    vehicle_id = Column(String(64), nullable=False, index=True)
    parked = Column(Boolean, nullable=False, default=True)
    position = Column(JSON, nullable=False, default=dict)
    yaw = Column(Float, nullable=False, default=0.0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "vehicle_id", name="ux_user_vehicle_session"),
    )


class DesignCollections(Base):
    """A named, restorable snapshot of one user's personal space."""

    __tablename__ = "design_collections"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    collection_id = Column(String(120), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    kind = Column(String(32), nullable=False, default="room-layout")
    payload = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_design_collection_user_id", "user_id", "collection_id", unique=True),)


class Captures(Base):
    """A private PNG capture of one user's world."""

    __tablename__ = "captures"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    capture_id = Column(String(120), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    room_id = Column(String(120), nullable=True)
    filename = Column(String(120), nullable=False)
    byte_size = Column(Integer, nullable=False, default=0)
    viewpoint = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_capture_user_id", "user_id", "capture_id", unique=True),)


# ── Player state (navigation persistence) ─────────────────────────────────────

class PlayerState(Base):
    """Where the user is in their home: one row per user."""

    __tablename__ = "player_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, unique=True, index=True)
    pos_x = Column(Float, nullable=False, default=0.0)
    pos_y = Column(Float, nullable=False, default=1.6)
    pos_z = Column(Float, nullable=False, default=0.0)
    rot_x = Column(Float, nullable=False, default=0.0)
    rot_y = Column(Float, nullable=False, default=0.0)
    rot_z = Column(Float, nullable=False, default=0.0)
    rot_w = Column(Float, nullable=False, default=1.0)
    current_room = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


# ── Single sign-on: ORVYNE accounts and downstream links ──────────────────────

class Account(Base):
    """The one ORVYNE login. `id` is the JWT `sub` used everywhere in the gateway.

    Only a salted password hash is stored. Downstream projects keep their own
    user databases; see DownstreamLink for how an account maps onto them.
    """

    __tablename__ = "accounts"

    id = Column(String(64), primary_key=True)  # uuid4 hex
    email = Column(String(255), nullable=False, unique=True, index=True)
    full_name = Column(String(255), nullable=False, default="")
    username = Column(String(64), nullable=False, unique=True, index=True, default="")
    password_hash = Column(String(512), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    token_version = Column(Integer, nullable=False, default=0, server_default=text("0"))


class DownstreamLink(Base):
    """Maps an ORVYNE account to its account inside one downstream project.

    wya    -> `token` holds the user's WYA JWT (obtained at ORVYNE sign-in).
    tryon  -> `external_user_id` holds the TryOn guest user id (sent as X-User-Id).
    """

    __tablename__ = "downstream_links"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    service = Column(String(32), nullable=False)
    external_user_id = Column(String(255), nullable=True)
    token = Column(Text, nullable=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_downstream_user_service", "user_id", "service", unique=True),)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    display_name = Column(String(80), nullable=False, default="")
    bio = Column(Text, nullable=False, default="")
    status = Column(String(160), nullable=False, default="")
    profile_photo_url = Column(Text, nullable=True)
    is_online_visible = Column(Boolean, nullable=False, default=True)
    allow_friend_requests = Column(Boolean, nullable=False, default=True)
    allow_invites = Column(Boolean, nullable=False, default=True)
    show_in_discovery = Column(Boolean, nullable=False, default=True)
    home_visit_policy = Column(String(32), nullable=False, default="friends")  # private|friends|invite|public
    interests = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class WardrobePermission(Base):
    __tablename__ = "wardrobe_permissions"

    id = Column(Integer, primary_key=True, index=True)
    owner_user_id = Column(String(64), nullable=False, index=True)
    guest_user_id = Column(String(64), nullable=False, index=True)
    can_read = Column(Boolean, nullable=False, default=True)
    can_modify = Column(Boolean, nullable=False, default=False)
    granted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_wardrobe_permission_pair", "owner_user_id", "guest_user_id", unique=True),
        Index("ix_wardrobe_permission_guest", "guest_user_id"),
    )


class FriendRequest(Base):
    __tablename__ = "friend_requests"

    id = Column(Integer, primary_key=True, index=True)
    sender_id = Column(String(64), nullable=False, index=True)
    receiver_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="pending")  # pending|accepted|declined|cancelled
    message = Column(String(240), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_friend_request_pair", "sender_id", "receiver_id", unique=True),
        Index("ix_friend_request_receiver_status", "receiver_id", "status"),
        Index("ix_friend_request_sender_status", "sender_id", "status"),
    )


class Friendship(Base):
    __tablename__ = "friendships"

    id = Column(Integer, primary_key=True, index=True)
    user_a_id = Column(String(64), nullable=False, index=True)
    user_b_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_friendship_pair", "user_a_id", "user_b_id", unique=True),
    )


def set_friends(db: Any, a: str, b: str) -> None:
    ua, ub = (a, b) if a < b else (b, a)
    db.merge(Friendship(user_a_id=ua, user_b_id=ub))


class UserBlock(Base):
    __tablename__ = "user_blocks"

    id = Column(Integer, primary_key=True, index=True)
    blocker_id = Column(String(64), nullable=False, index=True)
    blocked_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_user_block_pair", "blocker_id", "blocked_id", unique=True),
    )


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(64), nullable=False)
    title = Column(String(160), nullable=False)
    body = Column(Text, nullable=False, default="")
    payload = Column(JSON, nullable=False, default=dict)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_notification_user_read", "user_id", "read_at"),
    )

class UserMute(Base):
    __tablename__ = "user_mutes"

    id = Column(Integer, primary_key=True, index=True)
    muter_id = Column(String(64), nullable=False, index=True)
    muted_id = Column(String(64), nullable=False, index=True)
    scope = Column(String(32), nullable=False, default="all")  # all|chat
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_user_mute_pair", "muter_id", "muted_id", "scope", unique=True),)


class UserReport(Base):
    __tablename__ = "user_reports"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(String(64), nullable=False, unique=True, index=True)
    reporter_id = Column(String(64), nullable=False, index=True)
    target_user_id = Column(String(64), nullable=False, index=True)
    category = Column(String(64), nullable=False, default="other")
    reason = Column(Text, nullable=False, default="")
    context = Column(JSON, nullable=False, default=dict)
    status = Column(String(32), nullable=False, default="open")  # open|reviewing|resolved|dismissed
    resolution_note = Column(Text, nullable=False, default="")
    resolved_by = Column(String(64), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_user_report_status_created", "status", "created_at"),
        Index("ix_user_report_target_status", "target_user_id", "status"),
    )


class GiftTransfer(Base):
    __tablename__ = "gift_transfers"

    id = Column(Integer, primary_key=True, index=True)
    gift_id = Column(String(64), nullable=False, unique=True, index=True)
    sender_id = Column(String(64), nullable=False, index=True)
    receiver_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(32), nullable=False)  # credits|item
    amount = Column(Integer, nullable=False, default=0)
    product_id = Column(String(120), nullable=True)
    note = Column(String(240), nullable=False, default="")
    status = Column(String(32), nullable=False, default="completed")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TradeOffer(Base):
    __tablename__ = "trade_offers"

    id = Column(Integer, primary_key=True, index=True)
    trade_id = Column(String(64), nullable=False, unique=True, index=True)
    sender_id = Column(String(64), nullable=False, index=True)
    receiver_id = Column(String(64), nullable=False, index=True)
    offer_credits = Column(Integer, nullable=False, default=0)
    offer_items = Column(JSON, nullable=False, default=list)
    request_credits = Column(Integer, nullable=False, default=0)
    request_items = Column(JSON, nullable=False, default=list)
    note = Column(String(240), nullable=False, default="")
    status = Column(String(32), nullable=False, default="pending")  # pending|accepted|declined|cancelled
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_trade_receiver_status", "receiver_id", "status"),
        Index("ix_trade_sender_status", "sender_id", "status"),
    )


class HomeVisitInvite(Base):
    __tablename__ = "home_visit_invites"

    id = Column(Integer, primary_key=True, index=True)
    invite_id = Column(String(64), nullable=False, unique=True, index=True)
    host_user_id = Column(String(64), nullable=False, index=True)
    invitee_user_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="pending")  # pending|accepted|declined|cancelled|expired|revoked
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_home_visit_invite_invitee_status", "invitee_user_id", "status"),
        Index("ix_home_visit_invite_host_status", "host_user_id", "status"),
    )


class HomeVisitSession(Base):
    __tablename__ = "home_visit_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, unique=True, index=True)
    invite_id = Column(String(64), nullable=True, index=True)
    host_user_id = Column(String(64), nullable=False, index=True)
    visitor_user_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="active")  # active|ended|revoked
    ended_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_home_visit_session_host_status", "host_user_id", "status"),
        Index("ix_home_visit_session_visitor_status", "visitor_user_id", "status"),
    )


class GarmentRepresentations(Base):
    """Local presentation cache for a genuine WYA garment record.

    WYA remains authoritative for the garment itself. This table stores only
    the generated asset reference, source fingerprint and fidelity report.
    Additional sustainability fields track environmental impact, usage patterns,
    and end-of-life guidance for each garment.
    """

    __tablename__ = "garment_representations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    item_id = Column(String(255), nullable=False, index=True)
    source_hash = Column(String(64), nullable=False)
    category = Column(String(120), nullable=True)
    garment_kind = Column(String(32), nullable=False)
    fidelity = Column(String(40), nullable=False)
    color = Column(String(32), nullable=True)
    filename = Column(String(255), nullable=True)
    source_url = Column(Text, nullable=True)
    stale = Column(Boolean, nullable=False, default=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    environmental_impact = Column(JSON, nullable=True, default=dict)
    times_worn = Column(Integer, nullable=False, default=0)
    last_worn_at = Column(DateTime(timezone=True), nullable=True)
    material_impact = Column(JSON, nullable=True, default=dict)
    end_of_life_guidance = Column(JSON, nullable=True, default=dict)

    __table_args__ = (Index("ux_garment_representation", "user_id", "item_id", unique=True),)


class AvatarProfiles(Base):
    """The signed-in user's persistent in-world avatar identity."""

    __tablename__ = "avatar_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    display_name = Column(String(80), nullable=False, default="")
    avatar_type = Column(String(32), nullable=False, default="human")
    primary_color = Column(String(16), nullable=False, default="#6c5ce7")
    secondary_color = Column(String(16), nullable=False, default="#a29bfe")
    full_body_image = Column(Text, nullable=True)
    model_spec = Column(Text, nullable=True)
    generation_status = Column(String(32), nullable=False, default="none")
    model_format = Column(String(32), nullable=False, default="parametric-v1")
    generated_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class HouseAssignments(BaseModelMixin, Base):
    """A persistent residential lot and house identity for one ORVYNE account.

    The lot is deterministic from the account id (so it survives restarts even
    if the row is recreated) and the row is the authoritative record once it
    exists. Other users' private interiors never use this table.
    """

    __tablename__ = "house_assignments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    lot_index = Column(Integer, nullable=False)
    street = Column(String(80), nullable=False, default="Orvyne Lane")
    address = Column(String(80), nullable=False, default="1 Orvyne Lane")
    house_seed = Column(Integer, nullable=False, default=1)
    source = Column(String(32), nullable=False, default="starter")
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AvatarEquippedItems(Base):
    """Persistent clothing and jewellery currently worn by an avatar."""

    __tablename__ = "avatar_equipped_items"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    slot = Column(String(32), nullable=False)
    source = Column(String(32), nullable=False, default="custom")
    item_id = Column(String(255), nullable=False)
    name = Column(String(255), nullable=False, default="")
    category = Column(String(100), nullable=False, default="")
    color = Column(String(100), nullable=True)
    preview_url = Column(Text, nullable=True)
    asset_url = Column(Text, nullable=True)
    detail = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_avatar_equipped_user_slot", "user_id", "slot", unique=True),)


class GarmentWears(Base):
    """Server-side wear history for garments equipped on the avatar.

    WYA owns canonical wardrobe data; equipping a garment on the ORVYNE
    avatar is an ORVYNE-side event. This table is its durable record
    (count + last worn per garment, per user) so the history survives
    devices and browsers instead of living only in one browser's storage.
    """

    __tablename__ = "garment_wears"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    item_id = Column(String(255), nullable=False)
    count = Column(Integer, nullable=False, default=0)
    last_worn_at = Column(String(64), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_garment_wears_user_item", "user_id", "item_id", unique=True),)


class NpcStates(Base):
    """Per-user interaction history for the world's scheduled inhabitants."""

    __tablename__ = "npc_states"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    npc_id = Column(String(80), nullable=False, index=True)
    enabled = Column(Boolean, nullable=False, default=True)
    interaction_count = Column(Integer, nullable=False, default=0)
    last_interaction = Column(DateTime(timezone=True), nullable=True)
    last_dialogue = Column(String(500), nullable=True)
    dialogue_history = Column(JSON, nullable=False, default=list)
    familiarity = Column(Integer, nullable=False, default=0)
    affinity = Column(Integer, nullable=False, default=0)
    topics = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_npc_state_user_npc", "user_id", "npc_id", unique=True),)


class ActivityEvents(Base):
    """A private history of the user's creative and exploratory actions."""

    __tablename__ = "activity_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    event_id = Column(String(80), nullable=False, index=True)
    kind = Column(String(64), nullable=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_activity_event_user_id", "user_id", "event_id", unique=True),)


class ResourceNodeState(Base):
    __tablename__ = "resource_node_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    node_id = Column(String(120), nullable=False)
    resource_id = Column(String(64), nullable=False)
    room_id = Column(String(120), nullable=False, default="free")
    pos_x = Column(Float, nullable=False)
    pos_y = Column(Float, nullable=False, default=0.0)
    pos_z = Column(Float, nullable=False)
    ready_at = Column(DateTime(timezone=True), nullable=True)
    generation = Column(Integer, nullable=False, default=0)
    last_request_id = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_resource_node_user_node", "user_id", "node_id", unique=True),)


class ResourceCollectionLog(Base):
    __tablename__ = "resource_collection_log"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    request_id = Column(String(120), nullable=False)
    node_id = Column(String(120), nullable=False)
    resource_id = Column(String(64), nullable=False)
    quantity = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_resource_collection_user_request", "user_id", "request_id", unique=True),)


class CraftingStationState(Base):
    __tablename__ = "crafting_station_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    station_id = Column(String(120), nullable=False)
    station = Column(String(64), nullable=False)
    room_id = Column(String(120), nullable=False, default="free")
    pos_x = Column(Float, nullable=False)
    pos_y = Column(Float, nullable=False, default=0.0)
    pos_z = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_crafting_station_user_id", "user_id", "station_id", unique=True),)


class CraftingProgress(Base):
    __tablename__ = "crafting_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    resources_collected = Column(Integer, nullable=False, default=0)
    items_crafted = Column(Integer, nullable=False, default=0)
    xp = Column(Integer, nullable=False, default=0)
    level = Column(Integer, nullable=False, default=1)
    recipes_discovered = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CraftingJob(Base):
    __tablename__ = "crafting_job"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    job_id = Column(String(120), nullable=False)
    request_id = Column(String(120), nullable=False)
    recipe_id = Column(String(64), nullable=False)
    station_id = Column(String(120), nullable=False)
    status = Column(String(24), nullable=False, default="running")
    output_item_id = Column(String(120), nullable=False)
    output_quantity = Column(Integer, nullable=False, default=1)
    inputs = Column(JSON, nullable=False, default=dict)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ready_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    completion_request_id = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_crafting_job_user_job", "user_id", "job_id", unique=True),
        Index("ux_crafting_job_user_request", "user_id", "request_id", unique=True),
        Index("ux_crafting_job_user_completion_request", "user_id", "completion_request_id", unique=True),
    )


class MasteryProgress(Base):
    """Unified five-pillar Lifestyle Mastery state for one ORVYNE user."""

    __tablename__ = "mastery_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    global_xp = Column(Integer, nullable=False, default=0)
    global_level = Column(Integer, nullable=False, default=1)
    active_title = Column(String(64), nullable=False, default="Newcomer")
    unlocked_titles = Column(JSON, nullable=False, default=list)
    unlocked_blueprints = Column(JSON, nullable=False, default=list)
    unlocked_cosmetics = Column(JSON, nullable=False, default=list)
    pillar_xp = Column(JSON, nullable=False, default=dict)
    pillar_levels = Column(JSON, nullable=False, default=dict)
    milestones_claimed = Column(JSON, nullable=False, default=list)

    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ProgressionEvent(Base):
    """Idempotent XP ledger preventing duplicate progression awards."""

    __tablename__ = "progression_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    dedupe_key = Column(String(160), nullable=False)
    pillar = Column(String(32), nullable=False)
    xp_awarded = Column(Integer, nullable=False, default=0)
    source_kind = Column(String(64), nullable=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_progression_event_user_dedupe", "user_id", "dedupe_key", unique=True),)


class GameMissionProgress(Base):
    """Persistent state of one authored game mission for one ORVYNE player."""

    __tablename__ = "game_mission_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    mission_id = Column(String(120), nullable=False)
    status = Column(String(24), nullable=False, default="available")
    step = Column(Integer, nullable=False, default=0)
    stars = Column(Integer, nullable=True)
    score = Column(JSON, nullable=False, default=dict)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "mission_id", name="ux_game_mission_user_mission"),
        Index("ix_game_mission_user_status", "user_id", "status"),
    )


class GameRewardGrant(Base):
    """Audit of the one-time coin/XP/unlock reward for a completed mission."""

    __tablename__ = "game_reward_grants"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    mission_id = Column(String(120), nullable=False)
    reward_kind = Column(String(24), nullable=False, default="")
    grant_key = Column(String(160), nullable=False)
    coins = Column(Integer, nullable=False, default=0)
    xp = Column(Integer, nullable=False, default=0)
    unlock_key = Column(String(160), nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "grant_key", name="ux_game_reward_user_grant"),
        UniqueConstraint("user_id", "mission_id", "reward_kind", name="ux_game_reward_user_mission_kind"),
    )


class MallWardrobePurchase(Base):
    """Links one idempotent mall clothing checkout to the WYA wardrobe item it created."""

    __tablename__ = "mall_wardrobe_purchases"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    idempotency_key = Column(String(128), nullable=False)
    product_id = Column(String(120), nullable=False)
    wya_item_id = Column(String(120), nullable=False)
    order_id = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="ux_mall_wardrobe_user_key"),
    )


class GameUnlock(Base):
    """An item, title, street or invitation permanently unlocked by a player."""

    __tablename__ = "game_unlocks"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    unlock_key = Column(String(160), nullable=False)
    unlock_kind = Column(String(32), nullable=False, default="item")
    label = Column(String(160), nullable=False, default="")
    source = Column(String(160), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "unlock_key", name="ux_game_unlock_user_key"),
    )


class NpcFriendship(Base):
    """Per-user friendship with one Lane neighbour (Pack 3, F3.2).

    Points accumulate from conversations (+1 base, outfit bonuses on top);
    level 0-5 derives from LEVEL_THRESHOLDS in npc_friendship.py. seen_looks
    keeps the last few outfit signatures this neighbour has seen, so repeats
    are recognised ("you wore that here on day N").
    """

    __tablename__ = "npc_friendships"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    npc_id = Column(String(64), nullable=False)
    points = Column(Integer, nullable=False, default=0)
    talks = Column(Integer, nullable=False, default=0)
    topics = Column(JSON, nullable=False, default=list)
    seen_looks = Column(JSON, nullable=False, default=list)
    # Meaningful shared moments (visits, purchases, home changes, festivals,
    # conversations). Bounded in npc_friendship.py so rows stay small.
    memories = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "npc_id", name="ux_npc_friendship_user_npc"),
    )


class GameAchievementUnlock(Base):
    """One row per earned Codex achievement (Pack 3, F3.5). Idempotent."""

    __tablename__ = "game_achievement_unlocks"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    achievement_id = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "achievement_id", name="ux_game_achievement_user_id"),
    )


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
    palette = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", name="ux_home_build_user"),
    )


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


class LunaMessage(Base):
    """Persisted Luna conversation turns per ORVYNE user."""

    __tablename__ = "luna_messages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    text = Column(Text, nullable=False)
    intent = Column(String(40), nullable=True)
    source = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LunaMemory(Base):
    """Personal memory for Luna, scoped to one ORVYNE user.

    Categories: short_term, long_term, episodic. Each memory is user-owned,
    versioned, and subject to inspection, correction and deletion by the owner.
    """

    __tablename__ = "luna_memory"

    id = Column(Integer, primary_key=True, index=True)
    memory_id = Column(String(80), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    category = Column(String(32), nullable=False)  # short_term | long_term | episodic
    content = Column(Text, nullable=False)
    source = Column(String(64), nullable=True)
    confidence = Column(String(16), nullable=False, default="medium")  # low | medium | high
    importance = Column(Integer, nullable=False, default=5)  # 1-10
    expires_at = Column(DateTime(timezone=True), nullable=True)
    approved = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_luna_memory_user_memory", "user_id", "memory_id", unique=True),
        Index("ux_luna_memory_user_category", "user_id", "category"),
    )


class LunaProactiveSuggestion(Base):
    """Event-driven proactive suggestion state per user.

    Tracks cooldowns, dismissals and delivery so suggestions are not repeated
    intrusively.
    """

    __tablename__ = "luna_proactive_suggestions"

    id = Column(Integer, primary_key=True, index=True)
    suggestion_id = Column(String(80), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    category = Column(String(40), nullable=False)  # unfinished_design, completed_craft, venue_entry, saved_outfit, unfinished_objective
    title = Column(String(160), nullable=False)
    body = Column(Text, nullable=False)
    delivered_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    delivered_epoch = Column(Float, nullable=False)
    dismissed_at = Column(DateTime(timezone=True), nullable=True)
    cooldown_until = Column(DateTime(timezone=True), nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        Index("ux_luna_proactive_user_suggestion", "user_id", "suggestion_id", unique=True),
        Index("ux_luna_proactive_user_category", "user_id", "category"),
    )


class LunaProactiveState(Base):
    """Authoritative cooldown/dismissal state, one row per (user, category).

    Delivery claims this row with a single conditional UPDATE (or a unique
    INSERT for the first delivery), so concurrent requests on any worker can
    never both deliver the same category inside its cooldown window.
    ``luna_proactive_suggestions`` remains the delivery history.
    """

    __tablename__ = "luna_proactive_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False)
    category = Column(String(40), nullable=False)
    last_delivered_epoch = Column(Float, nullable=False, default=0.0)
    dismissed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_luna_proactive_state_user_category", "user_id", "category", unique=True),
    )


class LunaConfirmation(Base):
    """Persistent, one-time confirmation tokens for Luna tool actions.

    Replaces the in-memory pending-confirmation store so confirmations survive
    backend restarts and multiple workers. Token hashes are stored (never
    plaintext), and each token is bound to a user, tool, payload and expiry.
    """

    __tablename__ = "luna_confirmations"

    id = Column(Integer, primary_key=True, index=True)
    confirmation_id = Column(String(80), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    tool = Column(String(80), nullable=False)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    payload = Column(JSON, nullable=False)  # staged tool args
    prompt = Column(String(400), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)
    consumed_by = Column(String(64), nullable=True)

    __table_args__ = (
        Index("ix_luna_confirmation_user_tool", "user_id", "tool"),
        Index("ix_luna_confirmation_expires_at", "expires_at"),
    )


class LunaProactiveConfig(Base):
    """Per-user proactive suggestion configuration.

    Persisted so enabled/quiet_mode/per-category preferences survive restarts
    and are consistent across workers.
    """

    __tablename__ = "luna_proactive_config"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    quiet_mode = Column(Boolean, nullable=False, default=False)
    per_category = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_luna_proactive_config_user", "user_id", unique=True),
    )


# ── Phase 6: expansive world, user-generated content, experiences ────────────

class InteractiveObjectStates(BaseModelMixin, Base):
    """Persistent state of one interactive world object for one user.

    Objects are data-driven (see ``world_objects.OBJECT_KINDS``): the row stores
    only the per-user state bag, never geometry. ``object_key`` is stable across
    scenes so a door keeps its open/locked state when the user returns.
    """

    __tablename__ = "interactive_object_states"

    user_id = Column(String(64), nullable=False, index=True)
    object_key = Column(String(120), nullable=False)
    location_id = Column(String(80), nullable=False, default="home")
    kind = Column(String(32), nullable=False)
    state = Column(JSON, nullable=False, default=dict)
    interaction_count = Column(Integer, nullable=False, default=0)
    last_interacted_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_interactive_object_user_key", "user_id", "object_key", unique=True),
        Index("ix_interactive_object_user_location", "user_id", "location_id"),
    )


class WorldDestinationVisits(BaseModelMixin, Base):
    """Discovery record for one ORVYNE destination per user."""

    __tablename__ = "world_destination_visits"

    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False)
    category = Column(String(24), nullable=False, default="recreational")
    visit_count = Column(Integer, nullable=False, default=1)
    first_visited_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_visited_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_destination_visit_user_dest", "user_id", "destination_id", unique=True),
    )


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


class CreatorProfiles(BaseModelMixin, Base):
    __tablename__ = "creator_profiles"

    user_id = Column(String(64), nullable=False, unique=True, index=True)
    display_name = Column(String(80), nullable=False, default="")
    bio = Column(String(500), nullable=False, default="")
    attribution_name = Column(String(80), nullable=False, default="")


class StoryProgress(BaseModelMixin, Base):
    """Per-user progress through one optional ORVYNE story experience."""

    __tablename__ = "story_progress"

    user_id = Column(String(64), nullable=False, index=True)
    story_id = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default="active")  # active | completed
    objective_index = Column(Integer, nullable=False, default=0)
    progress = Column(JSON, nullable=False, default=dict)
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


# ── World runtime: destination sessions and journey progress ──────────────────

class WorldDestinationSessions(Base):
    """One user's last runtime session per destination.

    The client world runtime is authoritative for what is on screen; this row is
    the server's record of which destination the user entered, when, and how
    many times, so returning users resume where they were and presence/social
    features can know where someone is. Ephemeral movement is never stored here.
    """

    __tablename__ = "world_destination_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False)
    phase = Column(String(16), nullable=False, default="active")
    entered_count = Column(Integer, nullable=False, default=1)
    last_phase = Column(String(16), nullable=False, default="active")
    entered_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_session_user_dest", "user_id", "destination_id", unique=True),
    )


class WorldJourneyProgress(Base):
    """Server-authoritative journey/quest progress for one user and stage.

    Replaces the browser-only journey as the source of truth (the client keeps a
    cache). ``stage`` is a journey stage id (home, style, shop, discover, drive,
    belong) or a future quest id. Completion is recorded once with the world
    event that completed it, so progress is cross-device and auditable.
    """

    __tablename__ = "world_journey_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    stage = Column(String(48), nullable=False)
    completed = Column(Boolean, nullable=False, default=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    source_event = Column(String(120), nullable=False, default="")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_journey_user_stage", "user_id", "stage", unique=True),
    )


class WorldActivityCompletions(Base):
    """One row per destination activity a user has actually completed.

    The venue explorer runs the activity locally (movement, timing, markers) and
    reports the result here. The unique (user_id, activity_id) index makes the
    report idempotent, so re-entering a venue or retrying a request never
    double-awards progression.
    """

    __tablename__ = "world_activity_completions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    destination_id = Column(String(80), nullable=False, index=True)
    activity_id = Column(String(120), nullable=False)
    shared_with = Column(Integer, nullable=False, default=0)
    completed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_world_activity_user_activity", "user_id", "activity_id", unique=True),
    )


# ── Engine helpers ────────────────────────────────────────────────────────────

_schema_ready = False
_schema_lock = threading.Lock()


_ADDITIVE_COLUMNS = {
    "mall_wallets": {
        "currency": "VARCHAR(16) DEFAULT 'ORV' NOT NULL",
        "version": "INTEGER DEFAULT 0 NOT NULL",
    },
    "world_states": {
        "time_of_day": "FLOAT DEFAULT 0.35 NOT NULL",
        "season": "VARCHAR(16) DEFAULT 'spring' NOT NULL",
        "wind": "FLOAT DEFAULT 0.25 NOT NULL",
        "door_states": "TEXT DEFAULT '{}' NOT NULL",
        "window_states": "TEXT DEFAULT '{}' NOT NULL",
        "vehicle_state": "JSON DEFAULT '{}' NOT NULL",
        "npc_destinations": "JSON DEFAULT '{}' NOT NULL",
    },
    "accounts": {
        "username": "VARCHAR(64) DEFAULT '' NOT NULL",
        "is_active": "BOOLEAN DEFAULT TRUE NOT NULL",
        "token_version": "INTEGER DEFAULT 0 NOT NULL",
    },
    "npc_friendships": {
        "memories": "TEXT DEFAULT '[]' NOT NULL",
    },
    "npc_states": {
        "dialogue_history": "TEXT DEFAULT '[]' NOT NULL",
        "familiarity": "INTEGER DEFAULT 0 NOT NULL",
        "affinity": "INTEGER DEFAULT 0 NOT NULL",
        "topics": "TEXT DEFAULT '[]' NOT NULL",
    },
    "avatar_profiles": {
        "full_body_image": "TEXT",
        "model_spec": "TEXT",
        "generation_status": "VARCHAR(32) DEFAULT 'none' NOT NULL",
        "model_format": "VARCHAR(32) DEFAULT 'parametric-v1' NOT NULL",
        "generated_at": "TIMESTAMP",
    },
    "commissions": {
        "steps": "TEXT DEFAULT '[]' NOT NULL",
        "current_step": "INTEGER DEFAULT 0 NOT NULL",
    },
    "luna_proactive_suggestions": {
        "delivered_epoch": "FLOAT DEFAULT 0 NOT NULL",
    },
    "garment_representations": {
        "environmental_impact": "JSON",
        "times_worn": "INTEGER DEFAULT 0 NOT NULL",
        "last_worn_at": "TIMESTAMP",
        "material_impact": "JSON",
        "end_of_life_guidance": "JSON",
    },
    "integration_metadata": {
        "material_overrides": "JSON",
    },
    "luna_companions": {
        "share_in_presence": "BOOLEAN DEFAULT TRUE NOT NULL",
    },
    "creations": {
        "venue_id": "VARCHAR(80)",
    },
    "world_activity_completions": {
        "shared_with": "INTEGER DEFAULT 0 NOT NULL",
    },
}


def _column_definition(table: str, name: str, definition: str) -> str:
    if table == "world_states" and name in ("door_states", "window_states", "npc_destinations") and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '{}'::json NOT NULL"
    if table == "npc_friendships" and name == "memories" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    if table == "npc_states" and name == "dialogue_history" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    if table == "npc_states" and name == "topics" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    if table == "commissions" and name == "steps" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    return definition


def _apply_additive_migrations() -> None:
    inspector = inspect(engine)
    for table, columns in _ADDITIVE_COLUMNS.items():
        if not inspector.has_table(table):
            continue
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, definition in columns.items():
            if name in existing:
                continue
            resolved = _column_definition(table, name, definition)
            try:
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {resolved}"))
            except OperationalError:
                # Another gateway instance may have added it concurrently.
                fresh = {column["name"] for column in inspect(engine).get_columns(table)}
                if name not in fresh:
                    raise
            inspector = inspect(engine)
            existing.add(name)


def _ensure_unique_indexes() -> None:
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        for index in table.indexes:
            if not index.unique:
                continue
            try:
                index.create(bind=engine, checkfirst=True)
            except Exception as exc:
                logger.warning(
                    "Could not create unique index %s; existing duplicate rows were preserved: %s",
                    index.name,
                    type(exc).__name__,
                )


def _ensure_luna_confirmation_indexes() -> None:
    """Add the non-unique expiry index to confirmation tables created earlier."""
    inspector = inspect(engine)
    if not inspector.has_table("luna_confirmations"):
        return
    table = Base.metadata.tables["luna_confirmations"]
    for index in table.indexes:
        if index.name == "ix_luna_confirmation_expires_at":
            index.create(bind=engine, checkfirst=True)


def backfill_luna_proactive_state() -> None:
    """Seed ``luna_proactive_state`` from legacy delivery history (idempotent).

    Databases created before the state table existed keep their cooldowns and
    dismissals: the latest delivered epoch and any dismissal per (user,
    category) are copied for pairs that have no state row yet.
    """
    inspector = inspect(engine)
    if not (inspector.has_table("luna_proactive_state") and inspector.has_table("luna_proactive_suggestions")):
        return
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO luna_proactive_state (user_id, category, last_delivered_epoch, dismissed_at) "
            "SELECT s.user_id, s.category, COALESCE(MAX(s.delivered_epoch), 0), MAX(s.dismissed_at) "
            "FROM luna_proactive_suggestions s "
            "WHERE NOT EXISTS (SELECT 1 FROM luna_proactive_state t "
            "WHERE t.user_id = s.user_id AND t.category = s.category) "
            "GROUP BY s.user_id, s.category"
        ))


def backfill_mall_ledgers() -> None:
    """Give wallets created before the ledger an explicit opening balance.

    Historical purchase lines cannot be reconstructed, so the current stored
    balance is recorded as a migration opening entry. This preserves existing
    credits, stock and owned items without inventing fake purchases.
    """
    inspector = inspect(engine)
    if not (inspector.has_table("mall_wallets") and inspector.has_table("mall_transactions")):
        return
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO mall_transactions "
            "(user_id, wallet_id, type, amount, balance_after, currency, description, created_at) "
            "SELECT w.user_id, w.id, 'migration_opening_balance', w.credits, w.credits, "
            "COALESCE(w.currency, 'ORV'), 'Opening balance migrated from existing wallet', CURRENT_TIMESTAMP "
            "FROM mall_wallets w "
            "WHERE NOT EXISTS (SELECT 1 FROM mall_transactions t WHERE t.user_id = w.user_id)"
        ))


def redact_email_usernames() -> None:
    """Replace any public username that is exactly the account email.

    Historically registration copied the email into the public ``username``
    field, which is returned by the public profile API. This one-time, idempotent
    update gives those accounts a neutral handle. The email itself stays in the
    private ``email`` column and login still uses it.
    """
    inspector = inspect(engine)
    if not inspector.has_table("accounts"):
        return
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE accounts SET username = 'user_' || id "
                "WHERE username = email AND username IS NOT NULL AND username != ''"
            ))
    except Exception:  # a uniqueness edge case must never stop startup
        logger.warning("email-username redaction skipped", exc_info=True)


def init_db() -> None:
    """Initialize the database — create tables and add missing columns safely."""
    global _schema_ready
    with _schema_lock:
        if _schema_ready:
            return
        # Several gateway processes may start at once against the same database.
        # create_all is check-then-create, so a concurrent creator can win mid-run;
        # retrying lets the loser observe the finished schema instead of crashing.
        for attempt in range(5):
            try:
                Base.metadata.create_all(bind=engine)
                break
            except OperationalError:
                if attempt == 4:
                    raise
                time.sleep(0.2 * (attempt + 1))
        _apply_additive_migrations()
        _ensure_unique_indexes()
        _ensure_luna_confirmation_indexes()
        backfill_mall_ledgers()
        backfill_luna_proactive_state()
        redact_email_usernames()
        _schema_ready = True


def get_db_session() -> Session:
    """Get a new database session for the integration layer.

    Guarantees the schema exists even when the FastAPI lifespan has not run
    (e.g. TestClient used without a context manager, scripts, workers).
    """
    if not _schema_ready:
        init_db()
    return SessionLocal()


def get_db() -> Generator[Session, None, None]:
    """Dependency injector that yields a DB session and ensures cleanup."""
    db = get_db_session()
    try:
        yield db
    finally:
        db.close()


def get_engine() -> Any:
    """Return the SQLAlchemy engine (for advanced usage)."""
    return engine
