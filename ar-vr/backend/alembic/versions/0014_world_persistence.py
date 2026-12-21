"""World persistence enhancements: incremental snapshots, versioning, and conflict resolution."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0014_world_persistence"
down_revision = "0013_fashion_system"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ─── world_snapshots — periodic incremental snapshots of world state ──────
    op.create_table(
        "world_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("user_id", sa.String(255), nullable=False, index=True),
        sa.Column("snapshot_type", sa.String(32), nullable=False),
        sa.Column("state_key", sa.String(128), nullable=False),
        sa.Column("state_data", sa.JSON(), nullable=False),
        sa.Column("generated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Index("ix_world_snapshots_user_key", "user_id", "state_key"),
        sa.Index("ix_world_snapshots_generated", "generated_at"),
    )

    # ─── world_state_history — historical record of world state changes ────────
    op.create_table(
        "world_state_history",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("user_id", sa.String(255), nullable=False, index=True),
        sa.Column("change_type", sa.String(32), nullable=False),
        sa.Column("previous_state", sa.JSON()),
        sa.Column("new_state", sa.JSON(), nullable=False),
        sa.Column("changed_by", sa.String(255)),
        sa.Column("changed_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
        sa.Column("reason", sa.String(255)),
        sa.Index("ix_world_state_history_user", "user_id", "changed_at"),
        sa.Index("ix_world_state_history_type", "change_type"),
    )

    # ─── world_state_versions — state versioning for conflict resolution ───────
    op.create_table(
        "world_state_versions",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("user_id", sa.String(255), nullable=False, index=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state_key", sa.String(128), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("source_event", sa.String(128)),
        sa.Column("occurred_at", sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.TIMESTAMP()),
        sa.Column("resolution", sa.String(64)),  # 'newer_wins' | 'older_wins' | 'merged' | 'manual'
        sa.Index("ix_world_state_versions_user", "user_id", "version"),
        sa.Index("ix_world_state_versions_key", "user_id", "state_key"),
    )

    # ─── Add version column to existing world_states for optimistic concurrency ───
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("world_state_version", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("world_state_snapshot", sa.String(128), nullable=False, server_default="incremental")
        )
        batch_op.add_column(
            sa.Column("world_state_last_snapshot_at", sa.TIMESTAMP(), nullable=True)
        )

    # ─── Indexes for performance ──────────────────────────────────────────────
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.create_index("ix_world_states_user_version", ["user_id", "world_state_version"])

    with op.batch_alter_table("world_snapshots", schema=None) as batch_op:
        pass  # indexes already created above

    with op.batch_alter_table("world_state_history", schema=None) as batch_op:
        pass  # indexes already created above

    with op.batch_alter_table("world_state_versions", schema=None) as batch_op:
        pass  # indexes already created above


def downgrade() -> None:
    # ─── Remove indexes and columns ─────────────────────────────────────────────
    with op.batch_alter_table("world_states", schema=None) as batch_op:
        batch_op.drop_index("ix_world_states_user_version")
        batch_op.drop_column("world_state_version")
        batch_op.drop_column("world_state_snapshot")
        batch_op.drop_column("world_state_last_snapshot_at")

    # ─── Drop tables (reverse order) ──────────────────────────────────────────
    op.drop_table("world_state_versions")
    op.drop_table("world_state_history")
    op.drop_table("world_snapshots")