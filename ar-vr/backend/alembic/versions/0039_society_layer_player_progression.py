"""Society layer and player progression tables."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0039_society_layer_player_progression"
down_revision = "0038_civilization_simulation"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("society_organizations"):
        op.create_table(
            "society_organizations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("organization_id", sa.String(length=120), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("kind", sa.String(length=40), nullable=False, server_default="community"),
            sa.Column("district_id", sa.String(length=96), nullable=True),
            sa.Column("destination_id", sa.String(length=120), nullable=True),
            sa.Column("leader_npc_id", sa.String(length=80), nullable=True),
            sa.Column("influence", sa.Float(), nullable=False, server_default="0.2"),
            sa.Column("treasury", sa.Float(), nullable=False, server_default="0"),
            sa.Column("member_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
            sa.Column("org_metadata", sa.JSON(), nullable=False),
            sa.Column("created_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("organization_id"),
        )
        op.create_index("ix_society_organizations_organization_id", "society_organizations", ["organization_id"])
        op.create_index("ix_society_organizations_district_id", "society_organizations", ["district_id"])
        op.create_index("ix_society_organizations_destination_id", "society_organizations", ["destination_id"])
        op.create_index("ix_society_organizations_leader_npc_id", "society_organizations", ["leader_npc_id"])
        op.create_index("ix_society_organizations_status", "society_organizations", ["status"])

    if not _has_table("society_organization_members"):
        op.create_table(
            "society_organization_members",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("organization_id", sa.String(length=120), nullable=False),
            sa.Column("npc_id", sa.String(length=80), nullable=False),
            sa.Column("role", sa.String(length=32), nullable=False, server_default="member"),
            sa.Column("standing", sa.Float(), nullable=False, server_default="0.5"),
            sa.Column("joined_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("member_metadata", sa.JSON(), nullable=False),
        )
        op.create_index("ix_society_organization_members_organization_id", "society_organization_members", ["organization_id"])
        op.create_index("ix_society_organization_members_npc_id", "society_organization_members", ["npc_id"])

    if not _has_table("society_governance_proposals"):
        op.create_table(
            "society_governance_proposals",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("proposal_id", sa.String(length=140), nullable=False),
            sa.Column("organization_id", sa.String(length=120), nullable=True),
            sa.Column("district_id", sa.String(length=96), nullable=True),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
            sa.Column("votes_for", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("votes_against", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("resolved_day", sa.Integer(), nullable=True),
            sa.Column("proposal_metadata", sa.JSON(), nullable=False),
            sa.UniqueConstraint("proposal_id"),
        )
        op.create_index("ix_society_governance_proposals_proposal_id", "society_governance_proposals", ["proposal_id"])
        op.create_index("ix_society_governance_proposals_organization_id", "society_governance_proposals", ["organization_id"])
        op.create_index("ix_society_governance_proposals_district_id", "society_governance_proposals", ["district_id"])
        op.create_index("ix_society_governance_proposals_status", "society_governance_proposals", ["status"])

    if not _has_table("society_community_reputation"):
        op.create_table(
            "society_community_reputation",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("subject_type", sa.String(length=24), nullable=False),
            sa.Column("subject_id", sa.String(length=120), nullable=False),
            sa.Column("community", sa.String(length=80), nullable=False),
            sa.Column("score", sa.Float(), nullable=False, server_default="0.5"),
            sa.Column("history", sa.JSON(), nullable=False),
            sa.Column("updated_day", sa.Integer(), nullable=False, server_default="0"),
        )
        op.create_index("ix_society_community_reputation_subject_type", "society_community_reputation", ["subject_type"])
        op.create_index("ix_society_community_reputation_subject_id", "society_community_reputation", ["subject_id"])
        op.create_index("ix_society_community_reputation_community", "society_community_reputation", ["community"])

    if not _has_table("player_progression"):
        op.create_table(
            "player_progression",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.String(length=255), nullable=False),
            sa.Column("level", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("reputation", sa.Float(), nullable=False, server_default="0.5"),
            sa.Column("social_influence", sa.Float(), nullable=False, server_default="0.1"),
            sa.Column("career", sa.String(length=80), nullable=False, server_default="resident"),
            sa.Column("skills", sa.JSON(), nullable=False),
            sa.Column("achievements", sa.JSON(), nullable=False),
            sa.Column("legacy", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id"),
        )
        op.create_index("ix_player_progression_user_id", "player_progression", ["user_id"])

    if not _has_table("player_progression_events"):
        op.create_table(
            "player_progression_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("event_id", sa.String(length=160), nullable=False),
            sa.Column("user_id", sa.String(length=255), nullable=False),
            sa.Column("day_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("kind", sa.String(length=40), nullable=False),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("event_id"),
        )
        op.create_index("ix_player_progression_events_event_id", "player_progression_events", ["event_id"])
        op.create_index("ix_player_progression_events_user_id", "player_progression_events", ["user_id"])
        op.create_index("ix_player_progression_events_day_index", "player_progression_events", ["day_index"])
        op.create_index("ix_player_progression_events_kind", "player_progression_events", ["kind"])


def downgrade() -> None:
    for table, indexes in [
        ("player_progression_events", ["ix_player_progression_events_kind","ix_player_progression_events_day_index","ix_player_progression_events_user_id","ix_player_progression_events_event_id"]),
        ("player_progression", ["ix_player_progression_user_id"]),
        ("society_community_reputation", ["ix_society_community_reputation_community","ix_society_community_reputation_subject_id","ix_society_community_reputation_subject_type"]),
        ("society_governance_proposals", ["ix_society_governance_proposals_status","ix_society_governance_proposals_district_id","ix_society_governance_proposals_organization_id","ix_society_governance_proposals_proposal_id"]),
        ("society_organization_members", ["ix_society_organization_members_npc_id","ix_society_organization_members_organization_id"]),
        ("society_organizations", ["ix_society_organizations_status","ix_society_organizations_leader_npc_id","ix_society_organizations_destination_id","ix_society_organizations_district_id","ix_society_organizations_organization_id"]),
    ]:
        if _has_table(table):
            for idx in indexes:
                op.drop_index(idx, table_name=table)
            op.drop_table(table)
