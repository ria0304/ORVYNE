"""Environmental evolution: seasonal changes, vegetation, deterioration, and pollution."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0018_environmental_evolution"
down_revision = "0017_world_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ─── environmental_state — per-destination environmental state ─────────────
    op.create_table(
        "environmental_state",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("destination_id", sa.String(120), nullable=False, index=True),
        sa.Column("user_id", sa.String(255), nullable=False, index=True),
        sa.Column("season", sa.String(16), nullable=False, default="spring"),
        sa.Column("weather", sa.String(16), nullable=False, default="clear"),
        sa.Column("vegetation_density", sa.Float(), nullable=False, default=0.5),
        sa.Column("litter_level", sa.Float(), nullable=False, default=0.0),  # 0.0=clean, 1.0=very messy
        sa.Column("pollution_index", sa.Float(), nullable=False, default=0.0),  # 0.0..1.0
        sa.Column("noise_level", sa.Float(), nullable=False, default=0.0),  # 0.0..1.0
        sa.Column("water_availability", sa.Float(), nullable=False, default=1.0),  # 0.0..1.0
        sa.Column("electricity_available", sa.Boolean(), nullable=False, default=True),
        sa.Column("snow_depth", sa.Float(), nullable=False, default=0.0),  # meters, 0.0=none
        sa.Column("last_updated", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
    )

    # ─── environmental_change_log — log of environmental changes over time ────
    op.create_table(
        "environmental_change_log",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("destination_id", sa.String(120), nullable=False, index=True),
        sa.Column("user_id", sa.String(255), nullable=False, index=True),
        sa.Column("change_type", sa.String(32), nullable=False),  # 'season_shift' | 'weather_change' | 'vegetation_growth' | 'litter_accumulation' | 'snow_accumulation' | 'snow_melt' | 'pollution_spike' | 'cleanup'
        sa.Column("change_description", sa.Text(), nullable=True),
        sa.Column("change_severity", sa.String(16)),  # 'mild' | 'moderate' | 'severe'
        sa.Column("previous_state", sa.JSON(), nullable=True),
        sa.Column("new_state", sa.JSON(), nullable=False),
        sa.Column("changed_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
        sa.Column("world_state_snapshot", sa.JSON()),  # world state at time of change
    )

    # ─── seasonal_vegetation — per-season vegetation growth patterns ─────────
    op.create_table(
        "seasonal_vegetation",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("season", sa.String(16), nullable=False, index=True),
        sa.Column("vegetation_growth_rate", sa.Float(), nullable=False, default=0.02),  # per game day
        sa.Column("leaf_drop_chance", sa.Float(), nullable=False, default=0.1),  # per day in autumn
        sa.Column("snow_accumulation_rate", sa.Float(), nullable=False, default=0.01),  # per day in winter
        sa.Column("snow_melt_rate", sa.Float(), nullable=False, default=0.005),  # per day above freezing
        sa.Column("litter_generation_rate", sa.Float(), nullable=False, default=0.003),  # per active player per day
        sa.Column("cleanup_efficiency", sa.Float(), nullable=False, default=0.1),  # per maintenance action
        sa.UniqueConstraint("season", name="ux_seasonal_vegetation_season"),
    )

    # ─── Populate seasonal_vegetation with default data ─────────────────────
    op.execute(
        """
        INSERT INTO seasonal_vegetation (season, vegetation_growth_rate, leaf_drop_chance, snow_accumulation_rate, snow_melt_rate, litter_generation_rate, cleanup_efficiency)
        VALUES
        ('spring', 0.05, 0.05, 0.0, 0.0, 0.005, 0.15),
        ('summer', 0.03, 0.0, 0.0, 0.0, 0.008, 0.10),
        ('autumn', 0.01, 0.25, 0.0, 0.0, 0.012, 0.05),
        ('winter', 0.0, 0.0, 0.05, 0.01, 0.006, 0.08)
        ON CONFLICT (season) DO NOTHING
        """
    )

    # ─── Add environmental state columns to world_states ─────────────────────
    # Idempotent: these columns are also ORM model columns.
    insp = sa.inspect(op.get_bind())
    existing = {c["name"] for c in insp.get_columns("world_states")} if insp.has_table("world_states") else set()
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        if "environmental_quality" not in existing:
            batch_op.add_column(sa.Column("environmental_quality", sa.String(32), nullable=False, server_default="good"))
        if "last_environmental_update" not in existing:
            batch_op.add_column(sa.Column("last_environmental_update", sa.TIMESTAMP(), nullable=True))

    # ─── Create indexes after table columns exist ───────────────────────────
    op.create_index("ix_environmental_state_dest_user", "environmental_state", ["destination_id", "user_id"], unique=False)
    op.create_index("ix_environmental_state_season", "environmental_state", ["season"], unique=False)
    op.create_index("ix_env_change_log_dest", "environmental_change_log", ["destination_id"], unique=False)


def downgrade() -> None:
    # ─── Remove columns from world_states ───────────────────────────────────
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.drop_column("last_environmental_update")
        batch_op.drop_column("environmental_quality")

    # ─── Drop tables (reverse order) ───────────────────────────────────────
    op.drop_table("environmental_change_log")
    op.drop_table("seasonal_vegetation")
    op.drop_table("environmental_state")