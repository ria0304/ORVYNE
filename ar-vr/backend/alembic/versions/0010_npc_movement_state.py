"""NPC movement state: current journey, route and transport.

Idempotent column addition on ``npc_life_states``. down_revision chain:
follows 0009_npc_story_state.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0010_npc_movement_state"
down_revision = "0009_npc_story_state"
branch_labels = None
depends_on = None


def _existing() -> set[str]:
    inspector = sa.inspect(context.get_bind())
    return {column["name"] for column in inspector.get_columns("npc_life_states")}


def upgrade() -> None:
    if "movement" not in _existing():
        op.add_column("npc_life_states", sa.Column("movement", sa.JSON(), nullable=True))


def downgrade() -> None:
    if "movement" in _existing():
        op.drop_column("npc_life_states", "movement")
