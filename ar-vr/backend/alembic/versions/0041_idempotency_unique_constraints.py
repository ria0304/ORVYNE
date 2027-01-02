"""Additional idempotency unique constraints for deployed databases."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0041_idempotency_unique_constraints"
down_revision = "0040_durable_domain_events"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _index_names(table_name: str) -> set:
    return {row["name"] for row in sa.inspect(op.get_bind()).get_indexes(table_name)} if _has_table(table_name) else set()


def upgrade() -> None:
    if _has_table("marketplace_refunds"):
        names = _index_names("marketplace_refunds")
        if "ux_marketplace_refund_purchase_status" not in names:
            op.create_index(
                "ux_marketplace_refund_purchase_status",
                "marketplace_refunds",
                ["purchase_id", "status"],
                unique=True,
            )
    if _has_table("mall_wardrobe_purchases"):
        names = _index_names("mall_wardrobe_purchases")
        if "ux_mall_wardrobe_user_key" not in names:
            op.create_index(
                "ux_mall_wardrobe_user_key",
                "mall_wardrobe_purchases",
                ["user_id", "idempotency_key"],
                unique=True,
            )
    if _has_table("transit_rides"):
        names = _index_names("transit_rides")
        if "ux_transit_rides_trip_id" not in names:
            op.create_index("ux_transit_rides_trip_id", "transit_rides", ["trip_id"], unique=True)


def downgrade() -> None:
    if _has_table("transit_rides"):
        op.drop_index("ux_transit_rides_trip_id", table_name="transit_rides")
    if _has_table("mall_wardrobe_purchases"):
        op.drop_index("ux_mall_wardrobe_user_key", table_name="mall_wardrobe_purchases")
    if _has_table("marketplace_refunds"):
        op.drop_index("ux_marketplace_refund_purchase_status", table_name="marketplace_refunds")
