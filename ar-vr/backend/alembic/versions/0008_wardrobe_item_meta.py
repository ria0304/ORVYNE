"""Wardrobe 2.0 organisation metadata (favourites, tags, design overlay).

Fresh installs get the table from create_all; existing databases get it via
checkfirst create. down_revision chain: follows 0007_npc_life_state.
"""

from __future__ import annotations

from alembic import context
from app import database

revision = "0008_wardrobe_item_meta"
down_revision = "0007_npc_life_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = context.get_bind()
    database.WardrobeItemMeta.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = context.get_bind()
    database.WardrobeItemMeta.__table__.drop(bind=bind, checkfirst=True)
