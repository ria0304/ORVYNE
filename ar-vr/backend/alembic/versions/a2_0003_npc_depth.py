"""a2_0003: Agent 2 NPC-depth state table (idempotent).

Fresh installs get the table from create_all; existing databases get it via
checkfirst create. down_revision chain: follows 0002_luna_proactive_state.
"""

from __future__ import annotations

from alembic import context

from app import database

revision = "a2_0003_npc_depth"
down_revision = "0002_luna_proactive_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = context.get_bind()
    database.NpcDepthState.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = context.get_bind()
    database.NpcDepthState.__table__.drop(bind=bind, checkfirst=True)
