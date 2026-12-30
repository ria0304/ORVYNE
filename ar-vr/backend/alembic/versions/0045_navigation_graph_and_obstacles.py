"""Add persistent navigation graph, shared obstacles and gateway revision state.

Revision ID: 0045_navigation_graph_and_obstacles
Revises: 0044_batisse_project_ownership
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0045_navigation_graph_and_obstacles"
down_revision = "0044_batisse_project_ownership"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("navigation_graph_state"):
        op.create_table(
            "navigation_graph_state",
            sa.Column("scope", sa.String(64), primary_key=True),
            sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("fingerprint", sa.String(128), nullable=False, server_default=""),
            sa.Column("node_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("edge_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("blocked_edge_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("generated_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    if not _has_table("navigation_nodes"):
        op.create_table(
            "navigation_nodes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("node_id", sa.String(160), nullable=False, unique=True),
            sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("x", sa.Float(), nullable=False),
            sa.Column("z", sa.Float(), nullable=False),
            sa.Column("kind", sa.String(32), nullable=False, server_default="junction"),
            sa.Column("destination_id", sa.String(128), nullable=True),
            sa.Column("region_key", sa.String(64), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )
        op.create_index("ix_navigation_nodes_revision", "navigation_nodes", ["revision"])
        op.create_index("ix_navigation_nodes_destination_id", "navigation_nodes", ["destination_id"])
        op.create_index("ix_navigation_nodes_revision_region", "navigation_nodes", ["revision", "region_key"])
    if not _has_table("navigation_edges"):
        op.create_table(
            "navigation_edges",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("edge_id", sa.String(240), nullable=False, unique=True),
            sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("from_node", sa.String(160), nullable=False),
            sa.Column("to_node", sa.String(160), nullable=False),
            sa.Column("distance", sa.Float(), nullable=False),
            sa.Column("feature", sa.String(32), nullable=False, server_default="street"),
            sa.Column("blocked", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("block_reason", sa.String(160), nullable=True),
            sa.Column("region_key", sa.String(64), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )
        op.create_index("ix_navigation_edges_revision", "navigation_edges", ["revision"])
        op.create_index("ix_navigation_edges_from_node", "navigation_edges", ["from_node"])
        op.create_index("ix_navigation_edges_to_node", "navigation_edges", ["to_node"])
        op.create_index("ix_navigation_edges_blocked", "navigation_edges", ["blocked"])
        op.create_index("uq_navigation_edge_pair", "navigation_edges", ["revision", "from_node", "to_node"], unique=True)
        op.create_index("ix_navigation_edges_revision_region", "navigation_edges", ["revision", "region_key"])
    if not _has_table("navigation_obstacles"):
        op.create_table(
            "navigation_obstacles",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("obstacle_id", sa.String(160), nullable=False, unique=True),
            sa.Column("kind", sa.String(32), nullable=False, server_default="temporary"),
            sa.Column("x", sa.Float(), nullable=False),
            sa.Column("z", sa.Float(), nullable=False),
            sa.Column("radius", sa.Float(), nullable=False, server_default="5.0"),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("durable", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("source", sa.String(120), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("last_seen", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )
        op.create_index("ix_navigation_obstacles_active", "navigation_obstacles", ["active"])
        op.create_index("ix_navigation_obstacles_active_kind", "navigation_obstacles", ["active", "kind"])


def downgrade() -> None:
    for table in (
        "navigation_obstacles",
        "navigation_edges",
        "navigation_nodes",
        "navigation_graph_state",
    ):
        if _has_table(table):
            op.drop_table(table)
