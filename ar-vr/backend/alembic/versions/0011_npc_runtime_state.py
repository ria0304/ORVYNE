"""NPC runtime state: gateway lease ownership and runtime bookkeeping.

Idempotent column addition on ``npc_life_states``. down_revision chain:
follows 0010_npc_movement_state.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0011_npc_runtime_state"
down_revision = "0010_npc_movement_state"
branch_labels = None
depends_on = None

_COLUMNS = {
    "sim_owner": sa.String(80),
    "sim_lease_until": sa.Float(),
    "runtime": sa.JSON(),
}


def _existing() -> set[str]:
    inspector = sa.inspect(context.get_bind())
    return {column["name"] for column in inspector.get_columns("npc_life_states")}


def upgrade() -> None:
    existing = _existing()
    for name, type_ in _COLUMNS.items():
        if name not in existing:
            op.add_column("npc_life_states", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    existing = _existing()
    for name in reversed(list(_COLUMNS)):
        if name in existing:
            op.drop_column("npc_life_states", name)
