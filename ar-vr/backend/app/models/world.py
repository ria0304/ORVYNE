"""Home/world/economy persistence models (split from database.py)."""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)

from ..db_base import Base, BaseModelMixin, Column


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
    credits = Column(Integer, nullable=False, default=300)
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
    # Per-user venue NPC agent snapshots (destination:npc -> position/memory),
    # so venue inhabitants survive reloads and devices, not just the session.
    venue_npc_state = Column(JSON, nullable=False, default=dict)
    # Server-anchored game-clock start (240s/day); null until anchored.
    game_clock_anchor_at = Column(DateTime(timezone=True), nullable=True)
    # World event hints surfaced to NPCs/Luna (strings, last 10 kept).
    event_hints = Column(JSON, nullable=False, default=list)
    # Living-world simulation: last refresh and the current scheduled event.
    sim_last_at = Column(DateTime(timezone=True), nullable=True)
    active_event = Column(JSON, nullable=False, default=dict)
    # World persistence (optimistic concurrency + snapshot metadata).
    world_state_version = Column(Integer, nullable=False, default=0, server_default="0")
    world_state_snapshot = Column(String(128), nullable=False, default="incremental", server_default="incremental")
    world_state_last_snapshot_at = Column(DateTime(timezone=True), nullable=True)
    # World events / player impact / memory / environment / economy bookkeeping.
    last_event_claimed_at = Column(DateTime(timezone=True), nullable=True)
    total_events_participated = Column(Integer, nullable=False, default=0, server_default="0")
    event_attendance_quality = Column(String(16), nullable=True)
    total_player_contributions = Column(Integer, nullable=False, default=0, server_default="0")
    last_contribution_at = Column(DateTime(timezone=True), nullable=True)
    world_timeline_offset = Column(Integer, nullable=False, default=0, server_default="0")
    historical_snapshot_hash = Column(String(64), nullable=True)
    environmental_quality = Column(String(32), nullable=False, default="good", server_default="good")
    last_environmental_update = Column(DateTime(timezone=True), nullable=True)
    world_economy_version = Column(Integer, nullable=False, default=0, server_default="0")
    last_economy_update = Column(DateTime(timezone=True), nullable=True)
    admin_notes = Column(Text, nullable=True)
    last_admin_action = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    # Town district tracking
    current_district = Column(String(64), nullable=True, default=None)
    current_landmark = Column(String(64), nullable=True, default=None)
    building_states = Column(JSON, nullable=False, default=dict)
    # Environmental interactions tracking
    interacted_objects = Column(JSON, nullable=False, default=dict)
    # Unlock progress
    unlocked_locations = Column(JSON, nullable=False, default=dict)

class VehicleSessions(Base):
    """Authoritative session for a shared world vehicle (not per-user).

    ``personal-cruiser`` remains per-user in ``UserVehicleSessions``. Any other
    vehicle id is a shared world object here: one driver, up to
    ``SHARED_VEHICLE_CAPACITY`` occupants, and a server-decided seat for each
    entrant so two clients can never both believe they are driving.
    """

    __tablename__ = "vehicle_sessions"

    id = Column(Integer, primary_key=True, index=True)
    vehicle_id = Column(String(64), nullable=False, unique=True, index=True)
    owner_user_id = Column(String(255), nullable=False, index=True)
    driver_user_id = Column(String(255), nullable=True, index=True)
    parked = Column(Boolean, nullable=False, default=True)
    position = Column(JSON, nullable=False, default=dict)
    yaw = Column(Float, nullable=False, default=0.0)
    # Ordered occupant user ids; the driver is also listed here.
    occupants = Column(JSON, nullable=False, default=list)
    status = Column(String(16), nullable=False, default="parked")  # parked|driving|full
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


class VehicleGarageItem(Base):
    """Player-owned vehicle and its customisation in their garage (Phase H)."""

    __tablename__ = "vehicle_garage"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    vehicle_id = Column(String(64), nullable=False, index=True)
    nickname = Column(String(64), nullable=False, default="Personal Cruiser")
    model_type = Column(String(32), nullable=False, default="cruiser")
    primary_color = Column(String(16), nullable=False, default="#38bdf8")
    trim_color = Column(String(16), nullable=False, default="#0f172a")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "vehicle_id", name="ux_vehicle_garage_user_vid"),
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
