"""ORVYNE coordination baseline schema (through N31)."""

from __future__ import annotations

from alembic import context

from app.database import Base

revision = "0001_coordination_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = context.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = context.get_bind()
    Base.metadata.drop_all(bind=bind)
