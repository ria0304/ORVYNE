"""Persistent parties, memberships and invitations."""

from __future__ import annotations

from alembic import context
from app import database

revision = "0006_world_parties"
down_revision = "0005_destination_commissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = context.get_bind()
    database.WorldParties.__table__.create(bind=bind, checkfirst=True)
    database.WorldPartyMembers.__table__.create(bind=bind, checkfirst=True)
    database.WorldPartyInvites.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = context.get_bind()
    database.WorldPartyInvites.__table__.drop(bind=bind, checkfirst=True)
    database.WorldPartyMembers.__table__.drop(bind=bind, checkfirst=True)
    database.WorldParties.__table__.drop(bind=bind, checkfirst=True)
