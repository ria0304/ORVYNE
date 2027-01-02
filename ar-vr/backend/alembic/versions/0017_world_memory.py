"""World memory and historical records system.

Global timelines, destination histories, building/property/business histories,
player contribution records, environmental snapshots, milestones, and
searchable historical archives for the persistent living world.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017_world_memory"
down_revision = "0016_player_impact"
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
    # ─── world_timeline — global chronological timeline of world events ──────
    if not _has_table("world_timeline"):
        op.create_table(
            "world_timeline",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("event_type", sa.String(32), nullable=False),  # 'system' | 'player' | 'seasonal' | 'milestone' | 'disaster' | 'construction'
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("season", sa.String(16), nullable=True),
            sa.Column("day_index", sa.Integer(), nullable=False),  # global game day
            sa.Column("destination_id", sa.String(120), nullable=True),  # NULLable for global events
            sa.Column("actor_user_id", sa.String(255), nullable=True),  # player or 'system'
            sa.Column("metadata", sa.JSON(), nullable=True),  # event-specific data
            sa.Column("created_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Index("ix_world_timeline_day", "day_index"),
            sa.Index("ix_world_timeline_destination", "destination_id"),
            sa.Index("ix_world_timeline_type", "event_type"),
        )

    # ─── destination_history — historical record per destination ─────────────
    if not _has_table("destination_history"):
        op.create_table(
            "destination_history",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("destination_id", sa.String(120), nullable=False, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("change_type", sa.String(32), nullable=False),  # 'weather' | 'economy' | 'business' | 'construction' | 'event' | 'environment'
            sa.Column("previous_state", sa.JSON(), nullable=True),
            sa.Column("new_state", sa.JSON(), nullable=False),
            sa.Column("changed_by", sa.String(255)),  # user_id or 'system'
            sa.Column("changed_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Index("ix_destination_history_dest", "destination_id", "changed_at"),
        )

    # ─── building_history — historical record of building/structure changes ───
    if not _has_table("building_history"):
        op.create_table(
            "building_history",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("building_id", sa.String(128), nullable=False, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("change_type", sa.String(32), nullable=False),  # 'construct' | 'renovate' | 'demolish' | 'expand' | 'repair'
            sa.Column("previous_state", sa.JSON(), nullable=True),
            sa.Column("new_state", sa.JSON(), nullable=False),
            sa.Column("constructed_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Index("ix_building_history_building", "building_id"),
            sa.Index("ix_building_history_user", "user_id"),
        )

    # ─── business_history — historical record of business changes ────────────
    if not _has_table("business_history"):
        op.create_table(
            "business_history",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("business_id", sa.String(128), nullable=False, index=True),
            sa.Column("user_id_or_owner", sa.String(255), nullable=False, index=True),
            sa.Column("change_type", sa.String(32), nullable=False),  # 'open' | 'close' | 'renovate' | 'upgrade' | 'transfer' | 'bankrupt'
            sa.Column("previous_state", sa.JSON(), nullable=True),
            sa.Column("new_state", sa.JSON(), nullable=False),
            sa.Column("changed_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Index("ix_business_history_business", "business_id"),
            sa.Index("ix_business_history_owner", "user_id_or_owner"),
        )

    # ─── community_project_history — history of community-funded projects ────
    if not _has_table("community_project_history"):
        op.create_table(
            "community_project_history",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("project_id", sa.String(128), nullable=False, index=True),
            sa.Column("project_name", sa.String(120), nullable=False),
            sa.Column("objective", sa.Text(), nullable=True),
            sa.Column("target_amount", sa.Integer(), nullable=False),
            sa.Column("current_amount", sa.Integer(), nullable=False, default=0),
            sa.Column("donor_count", sa.Integer(), nullable=False, default=0),
            sa.Column("status", sa.String(16), nullable=False, default="active"),  # 'active' | 'completed' | 'cancelled'
            sa.Column("started_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("completed_at", sa.TIMESTAMP(), nullable=True),
            sa.Column("final_description", sa.Text(), nullable=True),
            sa.Column("contributors_metadata", sa.JSON(), nullable=True),
            sa.Index("ix_community_project_status", "status"),
            sa.Index("ix_community_project_started", "started_at"),
        )

    # ─── environmental_snapshots — periodic environmental state snapshots ────
    if not _has_table("environmental_snapshots"):
        op.create_table(
            "environmental_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("snapshot_id", sa.String(64), nullable=False, unique=True, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("season", sa.String(16), nullable=False),
            sa.Column("weather", sa.String(16), nullable=False),
            sa.Column("time_of_day", sa.Float(), nullable=False),
            sa.Column(" vegetation_density", sa.Float(), nullable=True),  # 0.0..1.0
            sa.Column("litter_level", sa.Float(), nullable=True),  # 0.0..1.0 (clean to messy)
            sa.Column("pollution_index", sa.Float(), nullable=True),  # 0.0..1.0
            sa.Column("noise_level", sa.Float(), nullable=True),  # 0.0..1.0
            sa.Column("water_availability", sa.Float(), nullable=True),  # 0.0..1.0
            sa.Column("electricity_available", sa.Boolean(), nullable=True),
            sa.Column("snapshot_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("world_state_snapshot", sa.JSON()),  # full world state at this point
            sa.Index("ix_environmental_snapshot_user", "user_id"),
            sa.Index("ix_environmental_snapshot_at", "snapshot_at"),
        )

    # ─── world_milestones — significant world milestones ─────────────────────
    if not _has_table("world_milestones"):
        op.create_table(
            "world_milestones",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("milestone_id", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("category", sa.String(32), nullable=False),  # 'player' | 'system' | 'seasonal' | 'economic' | 'construction'
            sa.Column("trigger_condition", sa.JSON(), nullable=True),  # what triggered this milestone
            sa.Column("achieved_at", sa.TIMESTAMP(), nullable=True),
            sa.Column("achieved_by", sa.String(255)),  # user_id or 'system'
            sa.Column("celebration_text", sa.Text(), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Index("ix_world_milestones_category", "category"),
        )

    # ─── world_statistics — periodic world-wide statistical summaries ────────
    if not _has_table("world_statistics"):
        op.create_table(
            "world_statistics",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("stat_date", sa.TIMESTAMP(), nullable=False, unique=True, index=True),
            sa.Column("total_active_users", sa.Integer(), nullable=False, default=0),
            sa.Column("total_online_users", sa.Integer(), nullable=False, default=0),
            sa.Column("active_destinations", sa.Integer(), nullable=False, default=0),
            sa.Column("total_events_running", sa.Integer(), nullable=False, default=0),
            sa.Column("total_player_contributions", sa.Integer(), nullable=False, default=0),
            sa.Column("new_buildings_this_period", sa.Integer(), nullable=False, default=0),
            sa.Column("communities_active", sa.Integer(), nullable=False, default=0),
            sa.Column("world_events_participation_count", sa.Integer(), nullable=False, default=0),
            sa.Column("average_season", sa.String(16), nullable=True),
            sa.Column("generated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Index("ix_world_statistics_date", "stat_date"),
        )

    # ─── player_personal_history — player-accessible personal world history  ─
    if not _has_table("player_personal_history"):
        op.create_table(
            "player_personal_history",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True, unique=True),
            sa.Column("personal_milestones", sa.JSON(), nullable=False, default=list),
            sa.Column("visited_destinations", sa.JSON(), nullable=False, default=list),
            sa.Column("created_objects", sa.JSON(), nullable=False, default=list),
            sa.Column("participated_events", sa.JSON(), nullable=False, default=list),
            sa.Column("contributed_projects", sa.JSON(), nullable=False, default=list),
            sa.Column("world_firsts", sa.JSON(), nullable=False, default=list),  # e.g. first to discover, first to achieve
            sa.Column("last_login_at", sa.TIMESTAMP(), nullable=True),
            sa.Column("last_world_state_snapshot", sa.JSON()),  # world state at last logout
            sa.Column("updated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
            sa.Index("ix_player_personal_history_user", "user_id"),
        )

    # ─── Add historical tracking columns to world_states ─────────────────────
    # Idempotent: these columns are also ORM model columns.
    insp = sa.inspect(op.get_bind())
    existing = {c["name"] for c in insp.get_columns("world_states")} if insp.has_table("world_states") else set()
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        if "world_timeline_offset" not in existing:
            batch_op.add_column(sa.Column("world_timeline_offset", sa.Integer(), nullable=False, server_default="0"))
        if "historical_snapshot_hash" not in existing:
            batch_op.add_column(sa.Column("historical_snapshot_hash", sa.String(64), nullable=True))

    # ─── Indexes ────────────────────────────────────────────────────────────
    with op.batch_alter_table("world_timeline", schema=None) as batch_op:
        if not _has_index("world_timeline", "ix_world_timeline_actor"):
            batch_op.create_index("ix_world_timeline_actor", ["actor_user_id"])

    with op.batch_alter_table("destination_history", schema=None) as batch_op:
        pass  # indexes already created

    with op.batch_alter_table("building_history", schema=None) as batch_op:
        pass  # indexes already created

    with op.batch_alter_table("business_history", schema=None) as batch_op:
        pass  # indexes already created

    with op.batch_alter_table("community_project_history", schema=None) as batch_op:
        pass  # indexes already created

    with op.batch_alter_table("environmental_snapshots", schema=None) as batch_op:
        pass  # indexes already created

    with op.batch_alter_table("world_milestones", schema=None) as batch_op:
        pass  # unique index already created

    with op.batch_alter_table("world_statistics", schema=None) as batch_op:
        pass  # unique index already created

    with op.batch_alter_table("player_personal_history", schema=None) as batch_op:
        pass  # unique user_id index already created


def downgrade() -> None:
    # ─── Remove columns from world_states ───────────────────────────────────
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.drop_column("historical_snapshot_hash")
        batch_op.drop_column("world_timeline_offset")

    # ─── Drop tables (reverse order of creation) ───────────────────────────
    op.drop_table("player_personal_history")
    op.drop_table("world_statistics")
    op.drop_table("world_milestones")
    op.drop_table("environmental_snapshots")
    op.drop_table("community_project_history")
    op.drop_table("business_history")
    op.drop_table("building_history")
    op.drop_table("destination_history")
    op.drop_table("world_timeline")