"""Idempotent environment day markers and transit trip identifiers."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0033_living_world_idempotency"
down_revision = "0032_living_world_transit"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _columns(table: str) -> set[str]:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return set()
    return {column["name"] for column in insp.get_columns(table)}


def _has_index(table: str, name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return name in {ix["name"] for ix in insp.get_indexes(table)}


def upgrade() -> None:
    if not _has_table("environmental_day_advances"):
        op.create_table(
            "environmental_day_advances",
            sa.Column("day_index", sa.Integer(), nullable=False),
            sa.Column("processed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("day_index"),
        )

    if _has_table("transit_rides"):
        existing = _columns("transit_rides")
        with op.batch_alter_table("transit_rides", schema=None) as batch_op:
            if "trip_id" not in existing:
                batch_op.add_column(sa.Column("trip_id", sa.String(128), nullable=True))
            if "day_index" not in existing:
                batch_op.add_column(sa.Column("day_index", sa.Integer(), nullable=True))
        if not _has_index("transit_rides", "ix_transit_rides_trip_id"):
            op.create_index("ix_transit_rides_trip_id", "transit_rides", ["trip_id"], unique=False)
        if not _has_index("transit_rides", "ix_transit_rides_day_index"):
            op.create_index("ix_transit_rides_day_index", "transit_rides", ["day_index"], unique=False)


def downgrade() -> None:
    if _has_table("transit_rides"):
        existing = _columns("transit_rides")
        with op.batch_alter_table("transit_rides", schema=None) as batch_op:
            if "day_index" in existing:
                batch_op.drop_column("day_index")
            if "trip_id" in existing:
                batch_op.drop_column("trip_id")
    if _has_table("environmental_day_advances"):
        op.drop_table("environmental_day_advances")
