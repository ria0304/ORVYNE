"""Persistent NPC communities and organisations.

NPCs can form communities, guilds, neighbourhood associations, and other
organisations that persist across sessions and gateways. Communities have
owners, members with roles, projects, events, and shared world marks.

Every operation is server-authoritative: visibility, roles, and moderation
states are enforced. Communities can own land, run projects, and leave
persistent marks in the world state.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import String, DateTime, Integer, func, JSON as SA_JSON
from sqlalchemy.ext.mutable import MutableDict

from ..db_base import Base, Column


# Use the same MutableDict.as_mutable(JSON) pattern as existing models
JSON = MutableDict.as_mutable(SA_JSON)


# ─── SQLAlchemy table definitions ────────────────────────────────────────────

class NpcCommunities(Base):
    """An NPC community or organisation."""

    __tablename__ = "npc_communities"

    community_id = Column(String(32), primary_key=True, index=True)
    owner_npc_id = Column(String(80), nullable=False, index=True)
    name = Column(String(60), nullable=False)
    description = Column(String(500), nullable=True)
    category = Column(String(32), nullable=False, default="neighbourhood")
    visibility = Column(String(16), nullable=False, default="public")
    color = Column(String(7), nullable=False, default="#7fbfa8")
    rules = Column(String(1000), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class NpcCommunityMembers(Base):
    """A member of an NPC community."""

    __tablename__ = "npc_community_members"

    id = Column(Integer, primary_key=True, index=True)
    community_id = Column(String(32), nullable=False, index=True)
    npc_id = Column(String(80), nullable=False, index=True)
    role = Column(String(24), nullable=False, default="member")
    status = Column(String(16), nullable=False, default="active")
    joined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class NpcCommunityPosts(Base):
    """A post in an NPC community wall."""

    __tablename__ = "npc_community_posts"

    post_id = Column(String(32), primary_key=True, index=True)
    community_id = Column(String(32), nullable=False, index=True)
    npc_id = Column(String(80), nullable=False, index=True)
    body = Column(String(1000), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)


class NpcCommunityEvents(Base):
    """An event hosted by an NPC community."""

    __tablename__ = "npc_community_events"

    event_id = Column(String(32), primary_key=True, index=True)
    community_id = Column(String(32), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=True)
    kind = Column(String(16), nullable=False, default="gathering")
    start_at = Column(DateTime(timezone=True), nullable=False)
    end_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, default="scheduled")
    max_participants = Column(Integer, nullable=True)
    current_participants = Column(Integer, nullable=False, default=0)
    location_id = Column(String(120), nullable=True)
    community_metadata = Column(JSON, nullable=False, default=dict)


class NpcCommunityProjects(Base):
    """A collaborative project run by an NPC community."""

    __tablename__ = "npc_community_projects"

    project_id = Column(String(24), primary_key=True, index=True)
    community_id = Column(String(32), nullable=False, index=True)
    creator_npc_id = Column(String(80), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=True)
    kind = Column(String(16), nullable=False, default="improvement")
    goal_points = Column(Integer, nullable=False, default=50)
    current_points = Column(Integer, nullable=False, default=0)
    reward_xp = Column(Integer, nullable=False, default=20)
    status = Column(String(16), nullable=False, default="active")
    contributors = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class NpcCommunityInteractiveObjects(Base):
    """Shared world marks left by NPC communities."""

    __tablename__ = "npc_community_interactive_objects"

    object_key = Column(String(64), primary_key=True, index=True)
    user_id = Column(String(80), nullable=False, index=True)  # shared:<location_id>
    location_id = Column(String(120), nullable=False, index=True)
    kind = Column(String(32), nullable=False, default="info_display")
    state = Column(JSON, nullable=False, default=dict)
    interaction_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
