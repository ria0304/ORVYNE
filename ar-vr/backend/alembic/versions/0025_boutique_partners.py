"""Shared boutique ownership and sale payout records."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0025_boutique_partners"
down_revision = "0024_fashion_supply_orders"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    boutique_columns = _columns("fashion_boutiques")
    if "partners" not in boutique_columns:
        with op.batch_alter_table("fashion_boutiques") as batch_op:
            batch_op.add_column(sa.Column("partners", sa.JSON(), nullable=False, server_default="[]"))
    sale_columns = _columns("fashion_boutique_sales")
    if "payouts" not in sale_columns:
        with op.batch_alter_table("fashion_boutique_sales") as batch_op:
            batch_op.add_column(sa.Column("payouts", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    if "partners" in _columns("fashion_boutiques"):
        with op.batch_alter_table("fashion_boutiques") as batch_op:
            batch_op.drop_column("partners")
    if "payouts" in _columns("fashion_boutique_sales"):
        with op.batch_alter_table("fashion_boutique_sales") as batch_op:
            batch_op.drop_column("payouts")
