"""Retry-safe world history records keyed by outbox idempotency key."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023_world_history_dedupe"
down_revision = "0022_creation_likes"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return any(col["name"] == column for col in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    if _has_table("world_state_history") and not _has_column("world_state_history", "dedupe_key"):
        op.add_column(
            "world_state_history",
            sa.Column("dedupe_key", sa.String(255), nullable=True),
        )
        op.create_index(
            "ix_world_state_history_dedupe_key",
            "world_state_history",
            ["dedupe_key"],
            unique=True,
        )


def downgrade() -> None:
    if _has_column("world_state_history", "dedupe_key"):
        op.drop_index("ix_world_state_history_dedupe_key", table_name="world_state_history")
        op.drop_column("world_state_history", "dedupe_key")
