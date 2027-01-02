"""Tables for installed utilities and district landmarks."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0042_utilities_and_landmarks"
down_revision = "0041_idempotency_unique_constraints"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("utility_services"):
        op.create_table(
            "utility_services",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("service_id", sa.String(length=512), nullable=False, unique=True),
            sa.Column("user_id", sa.String(length=255), nullable=False),
            sa.Column("utility_type", sa.String(length=32), nullable=False),
            sa.Column("destination_id", sa.String(length=128), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="operational"),
            sa.Column("installed_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_maintenance", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("efficiency", sa.Float(), nullable=False, server_default="1.0"),
        )
        op.create_index("ix_utility_services_user_id", "utility_services", ["user_id"])
    if not _has_table("district_landmarks"):
        op.create_table(
            "district_landmarks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("landmark_id", sa.String(length=255), nullable=False, unique=True),
            sa.Column("district_id", sa.String(length=128), nullable=False),
            sa.Column("destination_id", sa.String(length=128), nullable=False, server_default=""),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("landmark_type", sa.String(length=32), nullable=False),
            sa.Column("quality", sa.String(length=16), nullable=False, server_default="permanent"),
            sa.Column("created_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("metadata", sa.JSON(), nullable=False),
        )
        op.create_index("ix_district_landmarks_district_id", "district_landmarks", ["district_id"])


def downgrade() -> None:
    for name in ("district_landmarks", "utility_services"):
        if _has_table(name):
            op.drop_table(name)
