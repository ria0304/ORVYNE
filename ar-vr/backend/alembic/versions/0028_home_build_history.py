"""Persistent home build history and reusable templates."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0028_home_build_history"
down_revision = "0027_home_access_grants"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("home_build_history"):
        op.create_table(
            "home_build_history",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("owner_user_id", sa.String(64), nullable=False),
            sa.Column("editor_user_id", sa.String(64), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("summary", sa.String(240), nullable=False, server_default=""),
            sa.Column("snapshot", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("owner_user_id", "revision", name="ux_home_build_history_owner_rev"),
        )
        op.create_index("ix_home_build_history_owner_user_id", "home_build_history", ["owner_user_id"])
        op.create_index("ix_home_build_history_editor_user_id", "home_build_history", ["editor_user_id"])

    if not _has_table("home_templates"):
        op.create_table(
            "home_templates",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("template_id", sa.String(64), nullable=False),
            sa.Column("creator_user_id", sa.String(64), nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("description", sa.String(240), nullable=False, server_default=""),
            sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("floors", sa.JSON(), nullable=False),
            sa.Column("rooms", sa.JSON(), nullable=False),
            sa.Column("vertical_links", sa.JSON(), nullable=False),
            sa.Column("wall_colors", sa.JSON(), nullable=False),
            sa.Column("floor_style", sa.String(32), nullable=False, server_default="wood"),
            sa.Column("lighting", sa.String(32), nullable=False, server_default="warm"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_home_templates_template_id", "home_templates", ["template_id"], unique=True)
        op.create_index("ix_home_templates_creator_user_id", "home_templates", ["creator_user_id"])


def downgrade() -> None:
    if _has_table("home_templates"):
        op.drop_table("home_templates")
    if _has_table("home_build_history"):
        op.drop_table("home_build_history")
