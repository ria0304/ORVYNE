"""Merge the world-persistence and multiplayer-instance branches.

Two real heads existed after the living-world work:
  - 0019_multiplayer_instances (descends from 0018_environmental_evolution)
  - 0020_world_administration (continues 0019_world_economy)

``0008_wardrobe_item_meta`` is only an *effective* head: 0012 already depends
on it via ``depends_on``, so it is not a branch parent and must not be listed
here (doing so makes Alembic's head maintainer raise KeyError at runtime).

This revision joins the real branches so ``alembic upgrade head`` is
unambiguous again. It performs no schema changes.
"""

from __future__ import annotations

revision = "0021_merge_world_branches"
down_revision = (
    "0019_multiplayer_instances",
    "0020_world_administration",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass