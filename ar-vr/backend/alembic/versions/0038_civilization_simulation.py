"""Autonomous civilization simulation snapshots."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0038_civilization_simulation"
down_revision = "0037_npc_society_simulation"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("civilization_days"):
        op.create_table(
            "civilization_days",
            sa.Column("day_index", sa.Integer(), nullable=False),
            sa.Column("processed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("summary", sa.JSON(), nullable=False),
            sa.PrimaryKeyConstraint("day_index"),
        )
    if not _has_table("civilization_metrics"):
        op.create_table(
            "civilization_metrics",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("day_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("metric_key", sa.String(length=80), nullable=False),
            sa.Column("value", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_civilization_metrics_day_index", "civilization_metrics", ["day_index"])
        op.create_index("ix_civilization_metrics_metric_key", "civilization_metrics", ["metric_key"])


def downgrade() -> None:
    if _has_table("civilization_metrics"):
        op.drop_index("ix_civilization_metrics_metric_key", table_name="civilization_metrics")
        op.drop_index("ix_civilization_metrics_day_index", table_name="civilization_metrics")
        op.drop_table("civilization_metrics")
    if _has_table("civilization_days"):
        op.drop_table("civilization_days")
