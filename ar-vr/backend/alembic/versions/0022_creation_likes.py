"""Per-user creation likes for idempotent creator reputation."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0022_creation_likes"
down_revision = "0021_merge_world_branches"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("creation_likes"):
        op.create_table(
            "creation_likes",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("creation_id", sa.String(64), nullable=False, index=True),
            sa.Column("user_id", sa.String(64), nullable=False, index=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("creation_id", "user_id", name="ux_creation_like"),
        )


def downgrade() -> None:
    if _has_table("creation_likes"):
        op.drop_table("creation_likes")
