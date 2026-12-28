"""Add multi-project BATISSE ownership links on integration_metadata.

Revision ID: 0044_batisse_project_ownership
Revises: 0043_luna_tasks
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0044_batisse_project_ownership"
down_revision = "0043_luna_tasks"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    return column in {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_table("integration_metadata"):
        return
    if not _has_column("integration_metadata", "batisse_project_ids"):
        op.add_column(
            "integration_metadata",
            sa.Column("batisse_project_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        )
    if not _has_column("integration_metadata", "active_batisse_project_id"):
        op.add_column(
            "integration_metadata",
            sa.Column("active_batisse_project_id", sa.Integer(), nullable=True),
        )
    # Preserve existing single-project links as both list membership and active.
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute(
            "UPDATE integration_metadata "
            "SET batisse_project_ids = json_build_array(batisse_project_id), "
            "active_batisse_project_id = batisse_project_id "
            "WHERE batisse_project_id IS NOT NULL "
            "AND (batisse_project_ids IS NULL OR batisse_project_ids::text = '[]')"
        )
    else:
        op.execute(
            "UPDATE integration_metadata "
            "SET batisse_project_ids = '[' || batisse_project_id || ']', "
            "active_batisse_project_id = batisse_project_id "
            "WHERE batisse_project_id IS NOT NULL "
            "AND (batisse_project_ids IS NULL OR batisse_project_ids = '[]')"
        )
    op.execute(
        "UPDATE integration_metadata SET active_batisse_project_id = batisse_project_id "
        "WHERE active_batisse_project_id IS NULL AND batisse_project_id IS NOT NULL"
    )


def downgrade() -> None:
    if not _has_table("integration_metadata"):
        return
    if _has_column("integration_metadata", "active_batisse_project_id"):
        op.drop_column("integration_metadata", "active_batisse_project_id")
    if _has_column("integration_metadata", "batisse_project_ids"):
        op.drop_column("integration_metadata", "batisse_project_ids")
