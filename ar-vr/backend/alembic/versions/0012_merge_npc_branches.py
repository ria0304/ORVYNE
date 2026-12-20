"""Merge the NPC migration branches into a single head.

This merge revision unites the NPC society state branch and the wardrobe
item meta branch, which both branched from 0007_npc_life_state. After this
merge, ``alembic upgrade head`` follows a single linear path.
"""

from __future__ import annotations

revision = "0012_merge_npc_branches"
down_revision = "0011_npc_runtime_state"
branch_labels = None
depends_on = "0008_wardrobe_item_meta"


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass