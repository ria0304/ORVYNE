"""Standing home-access grants for shared property management."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0027_home_access_grants"
down_revision = "0026_community_event_owner"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("home_access_grants"):
        return
    op.create_table(
        "home_access_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("grant_id", sa.String(64), nullable=False),
        sa.Column("host_user_id", sa.String(64), nullable=False),
        sa.Column("guest_user_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="visitor"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("note", sa.String(240), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("host_user_id", "guest_user_id", name="ux_home_access_host_guest"),
    )
    op.create_index("ix_home_access_grants_grant_id", "home_access_grants", ["grant_id"], unique=True)
    op.create_index("ix_home_access_grants_host_user_id", "home_access_grants", ["host_user_id"])
    op.create_index("ix_home_access_grants_guest_user_id", "home_access_grants", ["guest_user_id"])
    op.create_index("ix_home_access_guest_status", "home_access_grants", ["guest_user_id", "status"])


def downgrade() -> None:
    if _has_table("home_access_grants"):
        op.drop_table("home_access_grants")
