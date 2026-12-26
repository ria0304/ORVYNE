"""Autonomous NPC families, generations and family event history."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0036_npc_families_generations"
down_revision = "0035_dynamic_city_development"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("npc_families"):
        op.create_table(
            "npc_families",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("family_id", sa.String(96), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("surname", sa.String(80), nullable=False),
            sa.Column("home_place", sa.String(40), nullable=False, server_default="plaza"),
            sa.Column("destination_id", sa.String(120), nullable=False, server_default="orvyne-lane"),
            sa.Column("district_id", sa.String(96), nullable=False, server_default="district:orvyne-lane"),
            sa.Column("home_building_id", sa.String(128), nullable=True),
            sa.Column("founded_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("generation_count", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("member_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(24), nullable=False, server_default="active"),
            sa.Column("family_metadata", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("family_id"),
        )
        op.create_index("ix_npc_families_family_id", "npc_families", ["family_id"])
        op.create_index("ix_npc_families_destination_id", "npc_families", ["destination_id"])
        op.create_index("ix_npc_families_district_id", "npc_families", ["district_id"])
        op.create_index("ix_npc_families_home_building_id", "npc_families", ["home_building_id"])
        op.create_index("ix_npc_families_status", "npc_families", ["status"])
        op.create_index("ix_npc_family_generation", "npc_families", ["generation_count"])

    if not _has_table("npc_family_members"):
        op.create_table(
            "npc_family_members",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("family_id", sa.String(96), nullable=False),
            sa.Column("npc_id", sa.String(80), nullable=False),
            sa.Column("generation", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("role", sa.String(24), nullable=False, server_default="member"),
            sa.Column("origin_family_id", sa.String(96), nullable=True),
            sa.Column("joined_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("birth_day", sa.Float(), nullable=True),
            sa.Column("is_heir", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("status", sa.String(24), nullable=False, server_default="active"),
            sa.Column("member_metadata", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("npc_id", name="ux_npc_family_member_npc"),
        )
        op.create_index("ix_npc_family_members_family_id", "npc_family_members", ["family_id"])
        op.create_index("ix_npc_family_members_npc_id", "npc_family_members", ["npc_id"])
        op.create_index("ix_npc_family_members_origin_family_id", "npc_family_members", ["origin_family_id"])
        op.create_index("ix_npc_family_members_status", "npc_family_members", ["status"])
        op.create_index("ix_npc_family_member_family_gen", "npc_family_members", ["family_id", "generation"])
        op.create_index("ix_npc_family_member_role", "npc_family_members", ["role"])

    if not _has_table("npc_family_events"):
        op.create_table(
            "npc_family_events",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("event_id", sa.String(160), nullable=False),
            sa.Column("family_id", sa.String(96), nullable=False),
            sa.Column("npc_id", sa.String(80), nullable=True),
            sa.Column("day_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("generation", sa.Integer(), nullable=True),
            sa.Column("event_type", sa.String(32), nullable=False),
            sa.Column("title", sa.String(180), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("event_id"),
        )
        op.create_index("ix_npc_family_events_event_id", "npc_family_events", ["event_id"])
        op.create_index("ix_npc_family_events_family_id", "npc_family_events", ["family_id"])
        op.create_index("ix_npc_family_events_npc_id", "npc_family_events", ["npc_id"])
        op.create_index("ix_npc_family_events_day_index", "npc_family_events", ["day_index"])
        op.create_index("ix_npc_family_events_event_type", "npc_family_events", ["event_type"])
        op.create_index("ix_npc_family_event_family_day", "npc_family_events", ["family_id", "day_index"])

    if not _has_table("npc_family_days"):
        op.create_table(
            "npc_family_days",
            sa.Column("day_index", sa.Integer(), nullable=False),
            sa.Column("processed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("summary", sa.JSON(), nullable=False),
            sa.PrimaryKeyConstraint("day_index"),
        )


def downgrade() -> None:
    for table in ("npc_family_days", "npc_family_events", "npc_family_members", "npc_families"):
        if _has_table(table):
            op.drop_table(table)
