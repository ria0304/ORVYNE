"""Living-world transit tables: lines, stations and rides.

The baseline migration creates all ORM models via create_all, so this
revision only creates the tables when they are missing (idempotent).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0032_living_world_transit"
down_revision = "0031_home_build_crdt_meta"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    return insp.has_table(name)


def upgrade() -> None:
    if not _has_table("transit_lines"):
        op.create_table(
            "transit_lines",
            sa.Column("line_id", sa.String(64), nullable=False),
            sa.Column("line_name", sa.String(120), nullable=False),
            sa.Column("kind", sa.String(16), nullable=False, server_default="bus"),
            sa.Column("color", sa.String(16), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
            sa.PrimaryKeyConstraint("line_id"),
        )
    if not _has_table("transit_stations"):
        op.create_table(
            "transit_stations",
            sa.Column("station_id", sa.String(64), nullable=False),
            sa.Column("line_id", sa.String(64), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("zone", sa.String(64), nullable=True),
            sa.PrimaryKeyConstraint("station_id"),
            sa.ForeignKeyConstraint(["line_id"], ["transit_lines.line_id"]),
        )
        op.create_index("ix_transit_stations_line", "transit_stations", ["line_id"])
    if not _has_table("transit_rides"):
        op.create_table(
            "transit_rides",
            sa.Column("ride_id", sa.String(64), nullable=False),
            sa.Column("user_id", sa.String(255), nullable=False),
            sa.Column("line_id", sa.String(64), nullable=False),
            sa.Column("from_station", sa.String(64), nullable=False),
            sa.Column("to_station", sa.String(64), nullable=False),
            sa.Column("fare", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("ride_id"),
        )


def downgrade() -> None:
    if _has_table("transit_rides"):
        op.drop_table("transit_rides")
    if _has_table("transit_stations"):
        op.drop_table("transit_stations")
    if _has_table("transit_lines"):
        op.drop_table("transit_lines")
