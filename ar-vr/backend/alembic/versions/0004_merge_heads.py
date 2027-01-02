"""Merge the feature-branch migration lines into a single head.

Before this merge the only revision head was the NPC-depth revision below:
the earlier feature work shipped no separate Alembic revision (its schema
lands through the 0001 ``create_all`` baseline plus idempotent ``init_db``
model parity), so there is no second head to union. This merge revision
therefore has that single parent and is a no-op — it exists so the merged
line has one explicit, named head and ``alembic heads`` shows exactly one
head. The parent revision identifier is kept unchanged.
"""

from __future__ import annotations

revision = "0004_merge_heads"
down_revision = ("a2_0003_npc_depth",)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
