"""World economy integration: local demand/supply, resources, and economic simulation."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0019_world_economy"
down_revision = "0018_environmental_evolution"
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
    # ─── local_resources — resource production and availability per destination ─
    if not _has_table("local_resources"):
        op.create_table(
            "local_resources",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("destination_id", sa.String(120), nullable=False, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("resource_type", sa.String(32), nullable=False),  # 'water' | 'electricity' | 'timber' | 'ore' | 'food' | 'fabric' | 'metal' | 'stone'
            sa.Column("quantity", sa.Integer(), nullable=False, default=0),  # units available
            sa.Column("capacity", sa.Integer(), nullable=False, default=100),  # maximum storage
            sa.Column("production_rate", sa.Float(), nullable=False, default=0.0),  # units per game day
            sa.Column("consumption_rate", sa.Float(), nullable=False, default=0.0),  # units per game day
            sa.Column("last_harvested", sa.TIMESTAMP(), nullable=True),
            sa.Column("is_depleted", sa.Boolean(), nullable=False, default=False),
            sa.Index("ix_local_resources_dest", "destination_id"),
            sa.Index("ix_local_resources_type", "resource_type"),
        )

    # ─── business_finances — per-business economic state ─────────────────────
    if not _has_table("business_finances"):
        op.create_table(
            "business_finances",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("business_id", sa.String(128), nullable=False, index=True),
            sa.Column("owner_user_id", sa.String(255), nullable=False, index=True),
            sa.Column("capital", sa.Integer(), nullable=False, default=1000),  # in ORV credits
            sa.Column("weekly_income", sa.Integer(), nullable=False, default=0),
            sa.Column("weekly_expenses", sa.Integer(), nullable=False, default=0),
            sa.Column("rent_owed", sa.Integer(), nullable=False, default=0),
            sa.Column("last_transaction", sa.TIMESTAMP(), nullable=True),
            sa.Column("financial_health", sa.String(16), nullable=False, default="stable"),  # 'stable' | 'struggling' | 'thriving' | 'bankrupt'
            sa.Column("last_updated", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Index("ix_business_finances_owner", "owner_user_id"),
            sa.Index("ix_business_finances_business", "business_id"),
        )

    # ─── property_values — property market values and demand ───────────────────
    if not _has_table("property_values"):
        op.create_table(
            "property_values",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("property_id", sa.String(128), nullable=False, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("location_type", sa.String(32), nullable=False),  # 'home' | 'commercial' | 'residential' | 'land'
            sa.Column("current_value", sa.Integer(), nullable=False, default=5000),  # in ORV credits
            sa.Column("market_demand", sa.Float(), nullable=False, default=0.5),  # 0.0..1.0
            sa.Column("last_sold", sa.TIMESTAMP(), nullable=True),
            sa.Column("sale_history", sa.JSON(), nullable=True),  # list of (price, date)
            sa.Column("last_updated", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Index("ix_property_values_user", "user_id"),
            sa.Index("ix_property_values_type", "location_type"),
        )

    # ─── economic_events — world economic events ─────────────────────────────
    # Idempotent: ``EconomicEvent`` is also an ORM model, so the baseline
    # migration's create_all may already have created this table.
    if not sa.inspect(op.get_bind()).has_table("economic_events"):
        op.create_table(
            "economic_events",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("event_type", sa.String(32), nullable=False),  # 'shortage' | 'boom' | 'crash' | 'tax_change' | 'subsidy' | 'regulation'
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("affected_destination", sa.String(120), nullable=True),
            sa.Column("affected_resources", sa.JSON(), nullable=True),  # resource_types and impact
            sa.Column("severity", sa.String(16), nullable=False, default="moderate"),  # 'mild' | 'moderate' | 'severe'
            sa.Column("day_index", sa.Integer(), nullable=False),  # global game day when event starts
            sa.Column("duration_days", sa.Integer(), nullable=False, default=7),
            sa.Column("is_active", sa.Boolean(), nullable=False, default=False),
            sa.Column("event_data", sa.JSON(), nullable=True),  # event-specific parameters
            sa.Column("created_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Index("ix_economic_events_active", "is_active"),
            sa.Index("ix_economic_events_day", "day_index"),
        )

    # ─── world_economy_statistics — periodic economic summaries ───────────────
    if not _has_table("world_economy_statistics"):
        op.create_table(
            "world_economy_statistics",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("stat_date", sa.TIMESTAMP(), nullable=False, unique=True, index=True),
            sa.Column("total_market_value", sa.Integer(), nullable=False, default=0),
            sa.Column("average_property_value", sa.Integer(), nullable=False, default=5000),
            sa.Column("total_active_businesses", sa.Integer(), nullable=False, default=0),
            sa.Column("total_employment", sa.Integer(), nullable=False, default=0),
            sa.Column("average_income", sa.Integer(), nullable=False, default=0),
            sa.Column("resource_shortages", sa.Integer(), nullable=False, default=0),
            sa.Column("new_construction", sa.Integer(), nullable=False, default=0),
            sa.Column("generated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Index("ix_world_economy_date", "stat_date"),
        )

    # ─── Add economy tracking columns to world_states ────────────────────────
    # Idempotent: these columns are also ORM model columns.
    insp = sa.inspect(op.get_bind())
    existing = {c["name"] for c in insp.get_columns("world_states")} if insp.has_table("world_states") else set()
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        if "world_economy_version" not in existing:
            batch_op.add_column(sa.Column("world_economy_version", sa.Integer(), nullable=False, server_default="0"))
        if "last_economy_update" not in existing:
            batch_op.add_column(sa.Column("last_economy_update", sa.TIMESTAMP(), nullable=True))

    if "ix_world_economy_version" not in {ix["name"] for ix in sa.inspect(op.get_bind()).get_indexes("world_states")}:
        op.create_index("ix_world_economy_version", "world_states", ["world_economy_version"], unique=False)


def downgrade() -> None:
    # ─── Remove columns from world_states ───────────────────────────────────
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.drop_column("last_economy_update")
        batch_op.drop_column("world_economy_version")

    # ─── Drop tables (reverse order) ───────────────────────────────────────
    op.drop_table("world_economy_statistics")
    op.drop_table("economic_events")
    op.drop_table("property_values")
    op.drop_table("business_finances")
    op.drop_table("local_resources")