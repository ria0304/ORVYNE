"""Add durable Luna task plans for multi-step execution.

Revision ID: 0043_luna_tasks
Revises: 0042_utilities_and_landmarks
Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0043_luna_tasks"
down_revision = "0042_utilities_and_landmarks"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("luna_tasks"):
        op.create_table(
            "luna_tasks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_id", sa.String(length=80), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("goal", sa.String(length=240), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
            sa.Column("current_step", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("steps", sa.JSON(), nullable=False),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_luna_tasks_task_id", "luna_tasks", ["task_id"])
        op.create_index("ix_luna_tasks_user_id", "luna_tasks", ["user_id"])
        op.create_index("ux_luna_task_user_task", "luna_tasks", ["user_id", "task_id"], unique=True)


def downgrade() -> None:
    if _has_table("luna_tasks"):
        op.drop_index("ux_luna_task_user_task", table_name="luna_tasks")
        op.drop_index("ix_luna_tasks_user_id", table_name="luna_tasks")
        op.drop_index("ix_luna_tasks_task_id", table_name="luna_tasks")
        op.drop_table("luna_tasks")
