"""Wholesale supply orders for player boutiques."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0024_fashion_supply_orders"
down_revision = "0023_world_history_dedupe"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("fashion_supply_orders"):
        return
    op.create_table(
        "fashion_supply_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.String(64), nullable=False),
        sa.Column("boutique_id", sa.String(64), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("supplier_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("item_id", sa.String(80), nullable=False),
        sa.Column("name", sa.String(120), nullable=False, server_default=""),
        sa.Column("sku", sa.String(64), nullable=False, server_default=""),
        sa.Column("qty", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("unit_cost", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_cost", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="delivered"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_fashion_supply_orders_order_id", "fashion_supply_orders", ["order_id"], unique=True)
    op.create_index("ix_fashion_supply_orders_boutique_id", "fashion_supply_orders", ["boutique_id"])
    op.create_index("ix_fashion_supply_orders_owner_id", "fashion_supply_orders", ["owner_id"])


def downgrade() -> None:
    if _has_table("fashion_supply_orders"):
        op.drop_table("fashion_supply_orders")
