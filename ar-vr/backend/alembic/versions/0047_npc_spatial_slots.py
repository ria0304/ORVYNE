"""Add indexed NPC spatial schedule slots.

Revision ID: 0047_npc_spatial_slots
Revises: 0046_npc_spatial_scheduling
Create Date: 2027-01-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0047_npc_spatial_slots"
down_revision = "0046_npc_spatial_scheduling"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("npc_spatial_slots"):
        return
    op.create_table(
        "npc_spatial_slots",
        sa.Column("npc_id", sa.String(80), primary_key=True),
        sa.Column("region", sa.String(32), nullable=False, server_default=""),
        sa.Column("tier", sa.String(8), nullable=False, server_default="lod"),
        sa.Column("next_due_tick", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deferred_age", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_npc_spatial_slots_region", "npc_spatial_slots", ["region"])
    op.create_index("ix_npc_spatial_slots_next_due_tick", "npc_spatial_slots", ["next_due_tick"])


def downgrade() -> None:
    if _has_table("npc_spatial_slots"):
        op.drop_table("npc_spatial_slots")
