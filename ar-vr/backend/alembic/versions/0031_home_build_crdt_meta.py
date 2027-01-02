"""Persist CRDT tombstone/causal metadata for collaborative home builds."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0031_home_build_crdt_meta"
down_revision = "0030_vehicle_garage"
branch_labels = None
depends_on = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return False
    return column in {col["name"] for col in inspector.get_columns(table)}


def upgrade() -> None:
    if not _has_column("home_build_states", "crdt_meta"):
        op.add_column("home_build_states", sa.Column("crdt_meta", sa.JSON(), nullable=True))


def downgrade() -> None:
    if _has_column("home_build_states", "crdt_meta"):
        op.drop_column("home_build_states", "crdt_meta")
