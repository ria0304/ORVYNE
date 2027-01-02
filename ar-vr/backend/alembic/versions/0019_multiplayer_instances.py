"""Multiplayer instances, members, player sessions and lifecycle events."""

from __future__ import annotations

from alembic import context
from app import database

revision = "0019_multiplayer_instances"
down_revision = "0018_environmental_evolution"
branch_labels = None
depends_on = None

_TABLES = (
    database.WorldInstances,
    database.WorldInstanceMembers,
    database.PlayerWorldSessions,
    database.WorldSessionEventKeys,
    database.WorldInstanceEvents,
)


def upgrade() -> None:
    bind = context.get_bind()
    for model in _TABLES:
        model.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = context.get_bind()
    for model in reversed(_TABLES):
        model.__table__.drop(bind=bind, checkfirst=True)
