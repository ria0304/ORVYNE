"""NPC 2.0 world-scoped life state (identity, memory, emotions, routine).

Fresh installs get the table from create_all; existing databases get it via
checkfirst create. down_revision chain: follows 0006_world_parties.
"""

from __future__ import annotations

from alembic import context
from app import database

revision = "0007_npc_life_state"
down_revision = "0006_world_parties"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = context.get_bind()
    database.NpcLifeState.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = context.get_bind()
    database.NpcLifeState.__table__.drop(bind=bind, checkfirst=True)
