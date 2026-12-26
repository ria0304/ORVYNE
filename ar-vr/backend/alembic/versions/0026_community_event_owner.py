"""Link community events to their community."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026_community_event_owner"
down_revision = "0025_boutique_partners"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "community_id" in _columns("community_events"):
        return
    with op.batch_alter_table("community_events") as batch_op:
        batch_op.add_column(sa.Column("community_id", sa.String(64), nullable=True))
        batch_op.create_index("ix_community_events_community_id", ["community_id"])


def downgrade() -> None:
    if "community_id" in _columns("community_events"):
        with op.batch_alter_table("community_events") as batch_op:
            batch_op.drop_index("ix_community_events_community_id")
            batch_op.drop_column("community_id")
