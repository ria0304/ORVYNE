"""ar-vr Integration Layer — Shared database setup (hub).

SQLite for development; PostgreSQL configurable via DATABASE_URL env var.
Each project (BATISSE, WYA, TryOn, VELARIS) retains its own independent
database. This module creates coordination tables for the integration layer
only — user profiles, room assignments, saved outfits, and saved designs.

All personal data (room geometries, wardrobe images, GLB models) remains
in each project's own database. This module only stores coordination metadata.

Implementation is split by domain: engine/Base live in `db_base`, ORM models
live in `models_*.py` modules (re-exported here so `database.<Model>` keeps
working everywhere), and schema migrations/backfills stay below.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Generator
from typing import Any

from sqlalchemy import JSON, Column, DateTime, Integer, String, Table, func, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from .db_base import Base, BaseModelMixin, SessionLocal, engine, logger  # noqa: F401

# ─── Sync job tracking ──────────────────────────────────────────────
# Tracks failed synchronization attempts across services (WYA, BATISSE, TryOn, VELARIS).
# Enables automatic reconciliation rather than relying on manual browsing.
SYNC_JOBS_TABLE = Table(
    "sync_jobs",
    Base.metadata,
    Column("id", Integer, primary_key=True, index=True),
    Column("user_id", String(120), index=True, nullable=False),
    Column("service", String(32), index=True, nullable=False),  # "wya" | "velaris" | "tryon" | "batisse"
    Column("job_type", String(32), nullable=False),  # "wardrobe_sync" | "purchase_mirror" | "equip_state" | "other"
    Column("status", String(16), default="failed", nullable=False),  # "pending" | "failed" | "succeeded"
    Column("details", JSON, nullable=True),
    Column("created_at", DateTime(timezone=True), default=func.now()),
    Column("attempted_at", DateTime(timezone=True), nullable=True),
    Column("completed_at", DateTime(timezone=True), nullable=True),
)


from .models_accounts import *  # noqa: F403
from .models_companion import *  # noqa: F403
from .models_core import *  # noqa: F403
from .models_creation import *  # noqa: F403
from .models_echoes import *  # noqa: F403
from .models_game import *  # noqa: F403
from .models_inventory import *  # noqa: F403
from .models_journey import *  # noqa: F403
from .models_luna_state import *  # noqa: F403
from .models_npc_depth import *  # noqa: F403
from .models_presence import *  # noqa: F403
from .models_social import *  # noqa: F403
from .models_style import *  # noqa: F403
from .models_world import *  # noqa: F403
from .models_world_objects import *  # noqa: F403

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
        "venue_npc_state": "JSON DEFAULT '{}' NOT NULL",
        "game_clock_anchor_at": "TIMESTAMP",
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
    "vehicle_sessions": {
        "occupants": "JSON DEFAULT '[]' NOT NULL",
        "status": "VARCHAR(16) DEFAULT 'parked' NOT NULL",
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
    "trade_offers": {
        "expires_at": "TIMESTAMP",
    },
    "home_build_states": {
        "room_lighting": "JSON DEFAULT '{}'",
        "revision": "INTEGER DEFAULT 1 NOT NULL",
    },
    "home_visit_invites": {
        "role": "VARCHAR(32) DEFAULT 'visitor' NOT NULL",
    },
    "home_visit_sessions": {
        "role": "VARCHAR(32) DEFAULT 'visitor' NOT NULL",
        "expires_at": "TIMESTAMP",
    },
    "presence_activities": {
        "version": "INTEGER DEFAULT 1 NOT NULL",
    },
}


def _column_definition(table: str, name: str, definition: str) -> str:
    if table == "world_states" and name in ("door_states", "window_states", "npc_destinations", "venue_npc_state") and engine.dialect.name == "postgresql":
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
                    type(exc).__name__, exc_info=True,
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


def _production_schema_present() -> bool:
    """True when the Alembic-managed schema already exists in this database."""
    from sqlalchemy import inspect

    try:
        tables = set(inspect(engine).get_table_names())
    except Exception:
        logger.warning("unexpected error in %s", "_production_schema_present", exc_info=True)
        return False
    return {"accounts", "alembic_version"} <= tables


def init_db() -> None:
    """Initialize the database.

    Production uses Alembic migrations only (`alembic upgrade head` runs
    before the app starts); the gateway never creates or alters schema there.
    Development and tests keep create_all plus the additive in-place
    migrations so a fresh SQLite file just works.
    """
    global _schema_ready
    with _schema_lock:
        if _schema_ready:
            return
        from . import config

        production = config.ORVYNE_ENV == "production"
        if production:
            if not _production_schema_present():
                raise RuntimeError(
                    "Database schema is missing: run `alembic upgrade head` before starting the gateway in production."
                )
        else:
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
        _backfill_unified_inventory()
        redact_email_usernames()
        _schema_ready = True


def _backfill_unified_inventory() -> None:
    """Copy legacy mall ownership into the unified inventory (idempotent)."""
    from . import inventory_service

    try:
        inventory_service.backfill_unified_inventory()
    except Exception:
        # A backfill failure must not stop the gateway from starting; it is
        # retried on the next startup and surfaced by the reconciliation
        # report until it succeeds.
        logger.warning("unified inventory backfill skipped", exc_info=True)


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


def close_db_session() -> None:
    """Close the current DB session if one is open.

    Companion to get_db_session(); callers who bypass the fastapi Depends
    pattern can use this to ensure cleanup.
    """
    pass  # SessionLocal is lightweight; no global pool to drain


def get_engine() -> Any:
    """Return the SQLAlchemy engine (for advanced usage)."""
    return engine
