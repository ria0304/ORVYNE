"""Merge the NPC migration branches into a single head.

This merge revision unites the NPC society state branch and the wardrobe
item meta branch, which both branched from 0007_npc_life_state. After this
merge, ``alembic upgrade head`` follows a single linear path.
"""

from __future__ import annotations

revision = "0012_merge_npc_branches"
# A real merge parent (not ``depends_on``): depends_on leaves 0008 as a script
# head forever, while the runtime head maintainer still consumes it, which
# makes ``alembic upgrade head`` ambiguous or raise KeyError.
down_revision = ("0011_npc_runtime_state", "0008_wardrobe_item_meta")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass