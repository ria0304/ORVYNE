"""World persistence enhancements: incremental snapshots, versioning, and conflict resolution."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0014_world_persistence"
down_revision = "0013_fashion_system"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return column in {c["name"] for c in insp.get_columns(table)}


def _has_index(table: str, name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return name in {ix["name"] for ix in insp.get_indexes(table)}


def upgrade() -> None:
    # Idempotent: these tables/columns are also ORM models, so the baseline
    # migration's create_all may already have created them.
    if not _has_table("world_snapshots"):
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

    if not _has_table("world_state_history"):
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

    if not _has_table("world_state_versions"):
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

    with op.batch_alter_table("world_states", schema=None) as batch_op:
        if not _has_column("world_states", "world_state_version"):
            batch_op.add_column(sa.Column("world_state_version", sa.Integer(), nullable=False, server_default="0"))
        if not _has_column("world_states", "world_state_snapshot"):
            batch_op.add_column(sa.Column("world_state_snapshot", sa.String(128), nullable=False, server_default="incremental"))
        if not _has_column("world_states", "world_state_last_snapshot_at"):
            batch_op.add_column(sa.Column("world_state_last_snapshot_at", sa.TIMESTAMP(), nullable=True))

    if not _has_index("world_states", "ix_world_states_user_version"):
        op.create_index("ix_world_states_user_version", "world_states", ["user_id", "world_state_version"], unique=False)


def downgrade() -> None:
    if _has_index("world_states", "ix_world_states_user_version"):
        op.drop_index("ix_world_states_user_version", table_name="world_states")

    with op.batch_alter_table("world_states", schema=None) as batch_op:
        for column in ("world_state_version", "world_state_snapshot", "world_state_last_snapshot_at"):
            if _has_column("world_states", column):
                batch_op.drop_column(column)

    for table in ("world_state_versions", "world_state_history", "world_snapshots"):
        if _has_table(table):
            op.drop_table(table)