"""Add monotonic NPC spatial pass counter.

Revision ID: 0046_npc_spatial_scheduling
Revises: 0045_navigation_graph_and_obstacles
Create Date: 2026-12-31
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0046_npc_spatial_scheduling"
down_revision = "0045_navigation_graph_and_obstacles"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("npc_spatial_pass_state"):
        op.create_table(
            "npc_spatial_pass_state",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("pass_tick", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )


def downgrade() -> None:
    if _has_table("npc_spatial_pass_state"):
        op.drop_table("npc_spatial_pass_state")
