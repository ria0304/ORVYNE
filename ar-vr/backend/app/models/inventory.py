"""Unified owned-item persistence (single source of durable ownership).

One row per owned item record. This table is the authoritative ownership
record going forward; the legacy mall wallet ``owned`` map, WYA wardrobe and
thrift tables become projections/adapters while the migration completes.

The migration is additive and idempotent: ``transaction_id`` identifies the
purchase/event that created the row, so replaying the same checkout never
creates a duplicate.
"""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)

from ..db_base import Base, BaseModelMixin


class OwnedItems(BaseModelMixin, Base):
    """One durable ownership record for an item a user owns.

    ``kind`` is a coarse category (garment / jewellery / accessory /
    decoration / item). ``appearance`` carries render-relevant data (image,
    colours, preview type, slot, materials) and ``details`` carries
    source-specific metadata (mall product id, design parameters, …).
    """

    __tablename__ = "owned_items"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    item_id = Column(String(255), nullable=False, index=True)
    kind = Column(String(32), nullable=False, default="item")
    source = Column(String(32), nullable=False, default="mall")
    name = Column(String(255), nullable=False, default="")
    quantity = Column(Integer, nullable=False, default=1)
    appearance = Column(JSON, nullable=False, default=dict)
    details = Column(JSON, nullable=False, default=dict)
    transaction_id = Column(String(255), nullable=False, default="")
    acquired_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "user_id", "transaction_id", "item_id",
            name="ux_owned_items_user_txn_item",
        ),
        Index("ix_owned_items_user_kind", "user_id", "kind"),
    )
