"""Player vehicle garage and customisation."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0030_vehicle_garage"
down_revision = "0029_community_projects_proposals"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("vehicle_garage"):
        return
    op.create_table(
        "vehicle_garage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("vehicle_id", sa.String(64), nullable=False),
        sa.Column("nickname", sa.String(64), nullable=False, server_default="Personal Cruiser"),
        sa.Column("model_type", sa.String(32), nullable=False, server_default="cruiser"),
        sa.Column("primary_color", sa.String(16), nullable=False, server_default="#38bdf8"),
        sa.Column("trim_color", sa.String(16), nullable=False, server_default="#0f172a"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "vehicle_id", name="ux_vehicle_garage_user_vid"),
    )
    op.create_index("ix_vehicle_garage_user_id", "vehicle_garage", ["user_id"])
    op.create_index("ix_vehicle_garage_vehicle_id", "vehicle_garage", ["vehicle_id"])


def downgrade() -> None:
    if _has_table("vehicle_garage"):
        op.drop_table("vehicle_garage")