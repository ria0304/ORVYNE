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
from typing import Any

from sqlalchemy import (
    Column as _SQLAlchemyColumn,
)
from sqlalchemy import (
    DateTime,
    Integer,
    create_engine,
    func,
)
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL, DEBUG

# Legacy declarative models assign ``Column(...)`` without ``Mapped[...]``
# annotations. Typing the factory as Any keeps mypy from treating column
# descriptors as the instance attribute type until models are migrated.
Column: Any = _SQLAlchemyColumn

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
    def _sqlite_pragmas(dbapi_connection, connection_record):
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


