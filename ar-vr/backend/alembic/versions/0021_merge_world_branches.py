"""Merge the world-persistence, multiplayer-instance and wardrobe branches.

Three heads existed after the living-world work:
  - 0008_wardrobe_item_meta (wardrobe metadata branch, no descendants)
  - 0019_multiplayer_instances (descends from 0018_environmental_evolution)
  - 0020_world_administration (continues 0019_world_economy)

This revision joins them so ``alembic upgrade head`` is unambiguous again.
It performs no schema changes.
"""

from __future__ import annotations

revision = "0021_merge_world_branches"
down_revision = (
    "0008_wardrobe_item_meta",
    "0019_multiplayer_instances",
    "0020_world_administration",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass