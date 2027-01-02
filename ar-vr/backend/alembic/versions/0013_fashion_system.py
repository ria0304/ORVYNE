"""Fashion system 2.0 schema creation.

Creates all fashion system tables for existing production databases.
This migration is run after the NPC migration chain head.
"""

from __future__ import annotations

from alembic import context
from app.database import Base

revision = "0013_fashion_system"
down_revision = "0012_merge_npc_branches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = context.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = context.get_bind()
    Base.metadata.drop_all(bind=bind)