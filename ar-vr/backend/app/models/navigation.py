"""Persistent navigation graph, shared obstacles and gateway-visible revisions."""
from __future__ import annotations

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text, func

from ..db_base import Base, Column


class NavigationGraphState(Base):
    __tablename__ = "navigation_graph_state"

    scope = Column(String(64), primary_key=True)
    revision = Column(Integer, nullable=False, default=1)
    fingerprint = Column(String(128), nullable=False, default="")
    node_count = Column(Integer, nullable=False, default=0)
    edge_count = Column(Integer, nullable=False, default=0)
    blocked_edge_count = Column(Integer, nullable=False, default=0)
    generated_day = Column(Integer, nullable=False, default=0)
    details = Column("metadata", JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class NavigationNode(Base):
    __tablename__ = "navigation_nodes"

    id = Column(Integer, primary_key=True, index=True)
    node_id = Column(String(160), nullable=False, unique=True, index=True)
    revision = Column(Integer, nullable=False, default=1, index=True)
    x = Column(Float, nullable=False)
    z = Column(Float, nullable=False)
    kind = Column(String(32), nullable=False, default="junction")
    destination_id = Column(String(128), nullable=True, index=True)
    region_key = Column(String(64), nullable=True, index=True)
    details = Column("metadata", JSON, nullable=False, default=dict)

    __table_args__ = (
        Index("ix_navigation_nodes_revision_region", "revision", "region_key"),
    )


class NavigationEdge(Base):
    __tablename__ = "navigation_edges"

    id = Column(Integer, primary_key=True, index=True)
    edge_id = Column(String(240), nullable=False, unique=True, index=True)
    revision = Column(Integer, nullable=False, default=1, index=True)
    from_node = Column(String(160), nullable=False, index=True)
    to_node = Column(String(160), nullable=False, index=True)
    distance = Column(Float, nullable=False)
    feature = Column(String(32), nullable=False, default="street")
    blocked = Column(Boolean, nullable=False, default=False, index=True)
    block_reason = Column(String(160), nullable=True)
    region_key = Column(String(64), nullable=True, index=True)
    details = Column("metadata", JSON, nullable=False, default=dict)

    __table_args__ = (
        Index("uq_navigation_edge_pair", "revision", "from_node", "to_node", unique=True),
        Index("ix_navigation_edges_revision_region", "revision", "region_key"),
    )


class NavigationObstacle(Base):
    __tablename__ = "navigation_obstacles"

    id = Column(Integer, primary_key=True, index=True)
    obstacle_id = Column(String(160), nullable=False, unique=True, index=True)
    kind = Column(String(32), nullable=False, default="temporary")
    x = Column(Float, nullable=False)
    z = Column(Float, nullable=False)
    radius = Column(Float, nullable=False, default=5.0)
    description = Column(Text, nullable=False, default="")
    active = Column(Boolean, nullable=False, default=True, index=True)
    durable = Column(Boolean, nullable=False, default=False)
    source = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    last_seen = Column(Float, nullable=False, default=0.0)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    details = Column("metadata", JSON, nullable=False, default=dict)

    __table_args__ = (
        Index("ix_navigation_obstacles_active_kind", "active", "kind"),
    )


__all__ = [
    "NavigationEdge",
    "NavigationGraphState",
    "NavigationNode",
    "NavigationObstacle",
]
