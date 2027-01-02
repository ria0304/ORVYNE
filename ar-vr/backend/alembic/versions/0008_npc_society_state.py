"""NPC society columns: career, finances, housing, family, education.

Idempotent column addition on ``npc_life_states``. Fresh installs get the
columns from create_all; existing databases get them here via inspect+add.
down_revision chain: follows 0007_npc_life_state.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0008_npc_society_state"
down_revision = "0007_npc_life_state"
branch_labels = None
depends_on = None

_COLUMNS = ("career", "finances", "housing", "family", "education")


def _existing() -> set[str]:
    inspector = sa.inspect(context.get_bind())
    return {column["name"] for column in inspector.get_columns("npc_life_states")}


def upgrade() -> None:
    existing = _existing()
    for name in _COLUMNS:
        if name not in existing:
            op.add_column("npc_life_states", sa.Column(name, sa.JSON(), nullable=True))


def downgrade() -> None:
    existing = _existing()
    for name in reversed(_COLUMNS):
        if name in existing:
            op.drop_column("npc_life_states", name)
