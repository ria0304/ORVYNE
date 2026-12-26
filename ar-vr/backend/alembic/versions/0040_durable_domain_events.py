"""Durable cross-gateway domain event journal and cursor."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0040_durable_domain_events"
down_revision = "0039_society_layer_player_progression"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_index(name: str) -> bool:
    return name in {row["name"] for row in sa.inspect(op.get_bind()).get_indexes("world_domain_events")} if _has_table("world_domain_events") else False


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)} if _has_table(table) else False


def upgrade() -> None:
    if _has_table("world_simulation_runs") and not _has_column("world_simulation_runs", "lease_owner"):
        op.add_column("world_simulation_runs", sa.Column("lease_owner", sa.String(length=120), nullable=True))
        op.create_index("ix_world_simulation_runs_lease_owner", "world_simulation_runs", ["lease_owner"])
    if not _has_table("world_simulation_step_ledger"):
        op.create_table(
            "world_simulation_step_ledger",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tick_key", sa.String(length=128), nullable=False),
            sa.Column("run_id", sa.String(length=64), nullable=False),
            sa.Column("step_id", sa.String(length=120), nullable=False),
            sa.Column("day_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="running"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("result", sa.JSON(), nullable=False),
            sa.Column("error", sa.String(length=500), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("tick_key", "step_id", name="uq_world_sim_step_ledger_tick_step"),
        )
    for index_name, columns in [
        ("ix_world_simulation_step_ledger_tick_key", ["tick_key"]),
        ("ix_world_simulation_step_ledger_run_id", ["run_id"]),
        ("ix_world_simulation_step_ledger_step_id", ["step_id"]),
        ("ix_world_simulation_step_ledger_day_index", ["day_index"]),
    ]:
        if not sa.inspect(op.get_bind()).has_table("world_simulation_step_ledger") or index_name not in {
            row["name"] for row in sa.inspect(op.get_bind()).get_indexes("world_simulation_step_ledger")
        }:
            op.create_index(index_name, "world_simulation_step_ledger", columns)
    if not _has_table("world_domain_events"):
        op.create_table(
            "world_domain_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("event_id", sa.String(length=160), nullable=False),
            sa.Column("event_type", sa.String(length=120), nullable=False),
            sa.Column("day_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("source", sa.String(length=120), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("occurred_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("event_id", name="uq_world_domain_events_event_id"),
        )
    for index_name, columns in [
        ("ix_world_domain_events_event_id", ["event_id"]),
        ("ix_world_domain_events_event_type", ["event_type"]),
        ("ix_world_domain_events_day_index", ["day_index"]),
        ("ix_world_domain_events_source", ["source"]),
        ("ix_world_domain_events_type_day", ["event_type", "day_index"]),
    ]:
        if not _has_index(index_name):
            op.create_index(index_name, "world_domain_events", columns)
    if not _has_table("world_domain_event_cursors"):
        op.create_table(
            "world_domain_event_cursors",
            sa.Column("gateway_id", sa.String(length=120), primary_key=True),
            sa.Column("last_event_id", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )


def downgrade() -> None:
    if _has_table("world_domain_event_cursors"):
        op.drop_table("world_domain_event_cursors")
    if _has_table("world_domain_events"):
        op.drop_table("world_domain_events")
    if _has_table("world_simulation_step_ledger"):
        op.drop_table("world_simulation_step_ledger")
    if _has_column("world_simulation_runs", "lease_owner"):
        op.drop_index("ix_world_simulation_runs_lease_owner", table_name="world_simulation_runs")
        op.drop_column("world_simulation_runs", "lease_owner")
