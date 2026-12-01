"""Add luna_proactive_state and the confirmation expiry index.

Idempotent: safe on databases that already have them (fresh installs get them
from the 0001 baseline's create_all). Existing delivery history is backfilled
so cooldowns and dismissals survive the upgrade.
"""

from __future__ import annotations

from alembic import context, op

from app import database

revision = "0002_luna_proactive_state"
down_revision = "0001_coordination_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = context.get_bind()
    database.LunaProactiveState.__table__.create(bind=bind, checkfirst=True)
    for index in database.LunaConfirmation.__table__.indexes:
        if index.name == "ix_luna_confirmation_expires_at":
            index.create(bind=bind, checkfirst=True)
    op.execute(
        "INSERT INTO luna_proactive_state (user_id, category, last_delivered_epoch, dismissed_at) "
        "SELECT s.user_id, s.category, COALESCE(MAX(s.delivered_epoch), 0), MAX(s.dismissed_at) "
        "FROM luna_proactive_suggestions s "
        "WHERE NOT EXISTS (SELECT 1 FROM luna_proactive_state t "
        "WHERE t.user_id = s.user_id AND t.category = s.category) "
        "GROUP BY s.user_id, s.category"
    )


def downgrade() -> None:
    bind = context.get_bind()
    database.LunaProactiveState.__table__.drop(bind=bind, checkfirst=True)
