"""Autonomous NPC society simulation state."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0037_npc_society_simulation"
down_revision = "0036_npc_families_generations"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("npc_society_days"):
        op.create_table(
            "npc_society_days",
            sa.Column("day_index", sa.Integer(), nullable=False),
            sa.Column("processed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("summary", sa.JSON(), nullable=False),
            sa.PrimaryKeyConstraint("day_index"),
        )

    if not _has_table("npc_autonomous_events"):
        op.create_table(
            "npc_autonomous_events",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("event_id", sa.String(length=160), nullable=False),
            sa.Column("day_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("event_type", sa.String(length=40), nullable=False),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("description", sa.String(length=600), nullable=True),
            sa.Column("npc_ids", sa.JSON(), nullable=False),
            sa.Column("destination_id", sa.String(length=120), nullable=True),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("event_id"),
        )
        op.create_index("ix_npc_autonomous_events_event_id", "npc_autonomous_events", ["event_id"])
        op.create_index("ix_npc_autonomous_events_day_index", "npc_autonomous_events", ["day_index"])
        op.create_index("ix_npc_autonomous_events_event_type", "npc_autonomous_events", ["event_type"])
        op.create_index("ix_npc_autonomous_events_destination_id", "npc_autonomous_events", ["destination_id"])


def downgrade() -> None:
    if _has_table("npc_autonomous_events"):
        op.drop_index("ix_npc_autonomous_events_destination_id", table_name="npc_autonomous_events")
        op.drop_index("ix_npc_autonomous_events_event_type", table_name="npc_autonomous_events")
        op.drop_index("ix_npc_autonomous_events_day_index", table_name="npc_autonomous_events")
        op.drop_index("ix_npc_autonomous_events_event_id", table_name="npc_autonomous_events")
        op.drop_table("npc_autonomous_events")
    if _has_table("npc_society_days"):
        op.drop_table("npc_society_days")
