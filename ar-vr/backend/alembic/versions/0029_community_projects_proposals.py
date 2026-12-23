"""Community collaborative projects and governance proposals."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0029_community_projects_proposals"
down_revision = "0028_home_build_history"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("community_projects"):
        op.create_table(
            "community_projects",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("project_id", sa.String(64), nullable=False),
            sa.Column("community_id", sa.String(64), nullable=False),
            sa.Column("creator_id", sa.String(64), nullable=False),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.String(500), nullable=False, server_default=""),
            sa.Column("goal_points", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("current_points", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reward_xp", sa.Integer(), nullable=False, server_default="40"),
            sa.Column("status", sa.String(16), nullable=False, server_default="active"),
            sa.Column("contributors", sa.JSON(), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_community_projects_project_id", "community_projects", ["project_id"], unique=True)
        op.create_index("ix_community_projects_community_id", "community_projects", ["community_id"])
        op.create_index("ix_community_projects_creator_id", "community_projects", ["creator_id"])

    if not _has_table("community_proposals"):
        op.create_table(
            "community_proposals",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("proposal_id", sa.String(64), nullable=False),
            sa.Column("community_id", sa.String(64), nullable=False),
            sa.Column("author_id", sa.String(64), nullable=False),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.String(500), nullable=False, server_default=""),
            sa.Column("kind", sa.String(24), nullable=False, server_default="rule"),
            sa.Column("status", sa.String(16), nullable=False, server_default="open"),
            sa.Column("yes_votes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("no_votes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_community_proposals_proposal_id", "community_proposals", ["proposal_id"], unique=True)
        op.create_index("ix_community_proposals_community_id", "community_proposals", ["community_id"])
        op.create_index("ix_community_proposals_author_id", "community_proposals", ["author_id"])

    if not _has_table("community_proposal_votes"):
        op.create_table(
            "community_proposal_votes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("proposal_id", sa.String(64), nullable=False),
            sa.Column("user_id", sa.String(64), nullable=False),
            sa.Column("vote", sa.String(8), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("proposal_id", "user_id", name="ux_community_proposal_vote"),
        )
        op.create_index("ix_community_proposal_votes_proposal_id", "community_proposal_votes", ["proposal_id"])
        op.create_index("ix_community_proposal_votes_user_id", "community_proposal_votes", ["user_id"])


def downgrade() -> None:
    if _has_table("community_proposal_votes"):
        op.drop_table("community_proposal_votes")
    if _has_table("community_proposals"):
        op.drop_table("community_proposals")
    if _has_table("community_projects"):
        op.drop_table("community_projects")
