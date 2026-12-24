"""World events expansion: daily/weekly/seasonal events with player registration."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_world_events"
down_revision = "0014_world_persistence"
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
    # ─── world_events — scheduled and player-registered world events ─────────
    if not _has_table("world_events"):
        op.create_table(
            "world_events",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("event_type", sa.String(32), nullable=False),  # 'daily' | 'weekly' | 'monthly' | 'seasonal' | 'popup' | 'surprise'
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("season", sa.String(16), nullable=True),
            sa.Column("day_index_within_season", sa.Integer(), nullable=True),
            sa.Column("start_hour", sa.Integer(), nullable=False, default=8),
            sa.Column("duration_hours", sa.Integer(), nullable=False, default=8),
            sa.Column("target_destination", sa.String(120), nullable=True),
            sa.Column("max_participants", sa.Integer(), nullable=True),
            sa.Column("participant_count", sa.Integer(), nullable=False, default=0),
            sa.Column("is_running", sa.Boolean(), nullable=False, default=False),
            sa.Column("event_data", sa.JSON(), nullable=True),  # kind-specific payload
            sa.Column("created_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("expires_at", sa.TIMESTAMP(), nullable=True),
            sa.Column("announcement_text", sa.String(255), nullable=True),
            sa.Index("ix_world_events_type_running", "event_type", "is_running"),
            sa.Index("ix_world_events_destination", "target_destination"),
            sa.Index("ix_world_events_expires", "expires_at"),
    )

    # ─── world_event_registrations — player registration for events ──────────
    if not _has_table("world_event_registrations"):
        op.create_table(
            "world_event_registrations",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(128), nullable=False, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("registered_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("attended", sa.Boolean(), nullable=False, default=False),
            sa.Column("reward_claimed", sa.Boolean(), nullable=False, default=False),
            sa.Column("attendance_quality", sa.String(16)),  # 'poor' | 'average' | 'good' | 'excellent'
            sa.Index("ix_event_reg_event_user", "event_id", "user_id"),
            sa.Index("ix_event_reg_user_events", "user_id"),
    )

    # ─── world_event_rewards — claimed rewards per event per user ────────────
    if not _has_table("world_event_rewards"):
        op.create_table(
            "world_event_rewards",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(128), nullable=False, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("reward_type", sa.String(32), nullable=False),  # 'xp' | 'coins' | 'item' | 'unlock'
            sa.Column("reward_amount", sa.Integer(), nullable=False, default=0),
            sa.Column("claimed_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("dedupe_key", sa.String(128), nullable=True, unique=True, index=True),
            sa.Index("ix_event_reward_event_user", "event_id", "user_id"),
    )

    # ─── world_event_history — historical record of past events ──────────────
    if not _has_table("world_event_history"):
        op.create_table(
            "world_event_history",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(128), nullable=False, index=True),
            sa.Column("user_id", sa.String(255), nullable=False, index=True),
            sa.Column("action", sa.String(32), nullable=False),  # 'registered' | 'attended' | 'reward_claimed'
            sa.Column("timestamp", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
            sa.Column("world_state_snapshot", sa.JSON()),  # state of world at time of action
            sa.Index("ix_event_history_event", "event_id"),
            sa.Index("ix_event_history_user", "user_id", "timestamp"),
    )

    # ─── Add event tracking columns to existing world_states ─────────────────
    # Idempotent: these columns are also ORM model columns.
    insp = sa.inspect(op.get_bind())
    existing = {c["name"] for c in insp.get_columns("world_states")} if insp.has_table("world_states") else set()
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        if "last_event_claimed_at" not in existing:
            batch_op.add_column(sa.Column("last_event_claimed_at", sa.TIMESTAMP(), nullable=True))
        if "total_events_participated" not in existing:
            batch_op.add_column(sa.Column("total_events_participated", sa.Integer(), nullable=False, server_default="0"))
        if "event_attendance_quality" not in existing:
            batch_op.add_column(sa.Column("event_attendance_quality", sa.String(16)))

    # ─── Indexes ────────────────────────────────────────────────────────────
    if not _has_index("world_events", "ix_world_events_id_idx"):
        with op.batch_alter_table("world_events", schema=None) as batch_op:
            batch_op.create_index("ix_world_events_id_idx", ["event_id"], unique=True)

    if not _has_index("world_event_registrations", "ix_world_event_reg_event"):
        with op.batch_alter_table("world_event_registrations", schema=None) as batch_op:
            batch_op.create_index("ix_world_event_reg_event", ["event_id"])

    if not _has_index("world_event_rewards", "ix_event_reward_dedup"):
        with op.batch_alter_table("world_event_rewards", schema=None) as batch_op:
            batch_op.create_index("ix_event_reward_dedup", ["dedupe_key"], unique=True)


def downgrade() -> None:
    # ─── Remove columns from world_states ───────────────────────────────────
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.drop_column("last_event_claimed_at")
        batch_op.drop_column("total_events_participated")
        batch_op.drop_column("event_attendance_quality")

    # ─── Drop tables (reverse order) ───────────────────────────────────────
    op.drop_table("world_event_history")
    op.drop_table("world_event_rewards")
    op.drop_table("world_event_registrations")
    op.drop_table("world_events")