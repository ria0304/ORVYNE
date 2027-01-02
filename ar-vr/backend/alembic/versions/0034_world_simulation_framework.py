"""Shared world simulation framework durable run records."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0034_world_simulation_framework"
down_revision = "0033_living_world_idempotency"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("world_simulation_runs"):
        op.create_table(
            "world_simulation_runs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("run_id", sa.String(64), nullable=False),
            sa.Column("tick_key", sa.String(128), nullable=False),
            sa.Column("day_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(16), nullable=False, server_default="completed"),
            sa.Column("steps", sa.JSON(), nullable=False),
            sa.Column("result", sa.JSON(), nullable=False),
            sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("run_id"),
            sa.UniqueConstraint("tick_key"),
        )
        op.create_index("ix_world_simulation_runs_run_id", "world_simulation_runs", ["run_id"])
        op.create_index("ix_world_simulation_runs_tick_key", "world_simulation_runs", ["tick_key"])
        op.create_index("ix_world_simulation_runs_day_index", "world_simulation_runs", ["day_index"])


def downgrade() -> None:
    if _has_table("world_simulation_runs"):
        op.drop_table("world_simulation_runs")
