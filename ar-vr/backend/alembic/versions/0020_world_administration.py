"""World administration and live operations dashboard."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_world_administration"
down_revision = "0019_world_economy"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_index(table: str, name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return name in {ix["name"] for ix in insp.get_indexes(table)}


def upgrade() -> None:
    # ─── world_admin_logs — administrative action logs ───────────────────────
    if not _has_table("world_admin_logs"):
        op.create_table(
            "world_admin_logs",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("admin_user_id", sa.String(255), nullable=False, index=True),
            sa.Column("action_type", sa.String(64), nullable=False),
            sa.Column("target_entity", sa.String(128)),
            sa.Column("action_details", sa.JSON()),
            sa.Column("performed_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("ip_address", sa.String(45)),
            sa.Column("outcome", sa.String(16), nullable=False, server_default="success"),
            sa.Column("outcome_details", sa.Text()),
        )

    # ─── world_simulation_controls — simulation control state ────────────────
    if not _has_table("world_simulation_controls"):
        op.create_table(
            "world_simulation_controls",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("gateway_id", sa.String(64), nullable=False, index=True),
            sa.Column("is_paused", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("speed_multiplier", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("pause_reason", sa.String(128)),
            sa.Column("paused_at", sa.TIMESTAMP()),
            sa.Column("resumed_at", sa.TIMESTAMP()),
            sa.Column("simulation_budget_per_tick", sa.Integer(), nullable=False, server_default="1000"),
            sa.Column("population_density_limit", sa.Integer(), nullable=False, server_default="50"),
            sa.Column("updated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        )

    # ─── world_gateway_monitoring — per-gateway world state snapshots ────────
    if not _has_table("world_gateway_monitoring"):
        op.create_table(
            "world_gateway_monitoring",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("gateway_id", sa.String(64), nullable=False, index=True),
            sa.Column("user_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("active_destinations", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("active_events", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cpu_usage_percent", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("memory_usage_mb", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("network_io_bytes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_heartbeat", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("status", sa.String(16), nullable=False, server_default="online"),
        )

    # ─── world_economy_monitoring — economy health per gateway ───────────────
    if not _has_table("world_economy_monitoring"):
        op.create_table(
            "world_economy_monitoring",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("gateway_id", sa.String(64), nullable=False, index=True),
            sa.Column("total_market_value", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("active_businesses", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_employment", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("resource_shortages", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("average_property_value", sa.Integer(), nullable=False, server_default="5000"),
            sa.Column("money_velocity", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("last_updates", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
        )

    # ─── world_population_monitoring — population stats per gateway ──────────
    if not _has_table("world_population_monitoring"):
        op.create_table(
            "world_population_monitoring",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("gateway_id", sa.String(64), nullable=False, index=True),
            sa.Column("active_users", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("offline_users", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_login_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("average_session_duration_minutes", sa.Float(), nullable=False, server_default="30.0"),
            sa.Column("new_users_today", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("returning_users_today", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_update", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
        )

    # ─── world_event_management — event scheduling and management ─────────────
    # Idempotent: also an ORM model, so create_all may already have made it.
    if not sa.inspect(op.get_bind()).has_table("world_event_management"):
        op.create_table(
            "world_event_management",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("organizer_user_id", sa.String(255), nullable=False, index=True),
            sa.Column("event_type", sa.String(32), nullable=False),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("scheduled_day", sa.Integer(), nullable=False),
            sa.Column("scheduled_hour", sa.Integer(), nullable=False, server_default="14"),
            sa.Column("target_destination", sa.String(120), nullable=True),
            sa.Column("max_participants", sa.Integer()),
            sa.Column("current_participants", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("cancelled_at", sa.TIMESTAMP(), nullable=True),
        )

    # ─── world_state_repairs — state repair and recovery tools ───────────────
    if not _has_table("world_state_repairs"):
        op.create_table(
            "world_state_repairs",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("repair_id", sa.String(64), nullable=False, unique=True, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("repair_type", sa.String(32), nullable=False),
            sa.Column("description", sa.Text()),
            sa.Column("state_before", sa.JSON()),
            sa.Column("state_after", sa.JSON()),
            sa.Column("initiated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("completed_at", sa.TIMESTAMP()),
            sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
            sa.Column("performed_by", sa.String(255)),
            sa.Column("error_info", sa.JSON()),
        )

    # ─── world_api_rate_limits — API rate limiting for admin operations ──────
    if not _has_table("world_api_rate_limits"):
        op.create_table(
            "world_api_rate_limits",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("endpoint", sa.String(128), nullable=False, index=True),
            sa.Column("gateway_id", sa.String(64), nullable=False, index=True),
            sa.Column("requests_per_minute", sa.Integer(), nullable=False, server_default="60"),
            sa.Column("requests_used", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reset_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("last_request_at", sa.TIMESTAMP()),
            sa.UniqueConstraint("endpoint", "gateway_id", name="ux_endpoint_gateway"),
        )

    # ─── Add admin/monitoring columns to world_states ────────────────────────
    # Idempotent: these columns are also ORM model columns.
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("world_states")}
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        if "admin_notes" not in existing:
            batch_op.add_column(sa.Column("admin_notes", sa.Text(), nullable=True))
        if "last_admin_action" not in existing:
            batch_op.add_column(sa.Column("last_admin_action", sa.TIMESTAMP(), nullable=True))

    # ─── Indexes ────────────────────────────────────────────────────────────
    if not _has_index("world_admin_logs", "ix_world_admin_logs_action"):
        op.create_index("ix_world_admin_logs_action", "world_admin_logs", ["action_type"], unique=False)
    if not _has_index("world_admin_logs", "ix_world_admin_logs_performed"):
        op.create_index("ix_world_admin_logs_performed", "world_admin_logs", ["performed_at"], unique=False)
    if not _has_index("world_simulation_controls", "ix_world_simulation_controls_gateway"):
        op.create_index("ix_world_simulation_controls_gateway", "world_simulation_controls", ["gateway_id"], unique=False)
    if not _has_index("world_gateway_monitoring", "ix_world_gateway_monitoring_gateway"):
        op.create_index("ix_world_gateway_monitoring_gateway", "world_gateway_monitoring", ["gateway_id"], unique=False)
    if not _has_index("world_economy_monitoring", "ix_world_economy_monitoring_gateway"):
        op.create_index("ix_world_economy_monitoring_gateway", "world_economy_monitoring", ["gateway_id"], unique=False)
    if not _has_index("world_population_monitoring", "ix_world_population_monitoring_gateway"):
        op.create_index("ix_world_population_monitoring_gateway", "world_population_monitoring", ["gateway_id"], unique=False)
    if not _has_index("world_event_management", "ix_world_event_management_active"):
        op.create_index("ix_world_event_management_active", "world_event_management", ["is_active"], unique=False)
    if not _has_index("world_state_repairs", "ix_world_state_repairs_status"):
        op.create_index("ix_world_state_repairs_status", "world_state_repairs", ["status"], unique=False)


def downgrade() -> None:
    # ─── Remove columns from world_states ───────────────────────────────────
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.drop_column("last_admin_action")
        batch_op.drop_column("admin_notes")

    # ─── Drop tables (reverse order) ───────────────────────────────────────
    op.drop_table("world_api_rate_limits")
    op.drop_table("world_state_repairs")
    op.drop_table("world_event_management")
    op.drop_table("world_population_monitoring")
    op.drop_table("world_economy_monitoring")
    op.drop_table("world_gateway_monitoring")
    op.drop_table("world_simulation_controls")
    op.drop_table("world_admin_logs")