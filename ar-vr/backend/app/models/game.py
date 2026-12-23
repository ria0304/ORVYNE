"""Avatar/garment/game progression persistence models (split from database.py)."""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)

from ..db_base import Base, BaseModelMixin, Column


class GarmentRepresentations(Base):
    """Local presentation cache for a genuine WYA garment record.

    WYA remains authoritative for the garment itself. This table stores only
    the generated asset reference, source fingerprint and fidelity report.
    Additional sustainability fields track environmental impact, usage patterns,
    and end-of-life guidance for each garment.
    """

    __tablename__ = "garment_representations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    item_id = Column(String(255), nullable=False, index=True)
    source_hash = Column(String(64), nullable=False)
    category = Column(String(120), nullable=True)
    garment_kind = Column(String(32), nullable=False)
    fidelity = Column(String(40), nullable=False)
    color = Column(String(32), nullable=True)
    filename = Column(String(255), nullable=True)
    source_url = Column(Text, nullable=True)
    stale = Column(Boolean, nullable=False, default=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    environmental_impact = Column(JSON, nullable=True, default=dict)
    times_worn = Column(Integer, nullable=False, default=0)
    last_worn_at = Column(DateTime(timezone=True), nullable=True)
    material_impact = Column(JSON, nullable=True, default=dict)
    end_of_life_guidance = Column(JSON, nullable=True, default=dict)

    __table_args__ = (Index("ux_garment_representation", "user_id", "item_id", unique=True),)


class AvatarProfiles(Base):
    """The signed-in user's persistent in-world avatar identity."""

    __tablename__ = "avatar_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    display_name = Column(String(80), nullable=False, default="")
    avatar_type = Column(String(32), nullable=False, default="human")
    primary_color = Column(String(16), nullable=False, default="#6c5ce7")
    secondary_color = Column(String(16), nullable=False, default="#a29bfe")
    full_body_image = Column(Text, nullable=True)
    model_spec = Column(Text, nullable=True)
    generation_status = Column(String(32), nullable=False, default="none")
    model_format = Column(String(32), nullable=False, default="parametric-v1")
    generated_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AvatarConsents(Base):
    """Per-user consent record for photo-based avatar reconstruction."""

    __tablename__ = "avatar_consents"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    consent_version = Column(String(64), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=False, default=lambda: __import__("datetime").datetime.now(__import__("datetime").timezone.utc))
    keep_raw_photo = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AvatarVersions(Base):
    """Versioned reconstruction history for one avatar (keeps the last N)."""

    __tablename__ = "avatar_versions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    asset_id = Column(String(64), nullable=False)
    base_spec = Column(Text, nullable=False)
    spec = Column(Text, nullable=False)
    fidelity = Column(JSON, nullable=False, default=dict)
    estimated_regions = Column(JSON, nullable=False, default=list)
    meta = Column(JSON, nullable=False, default=dict)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_avatar_version_user_version", "user_id", "version", unique=True),)


class HouseAssignments(BaseModelMixin, Base):
    """A persistent residential lot and house identity for one ORVYNE account.

    The lot is deterministic from the account id (so it survives restarts even
    if the row is recreated) and the row is the authoritative record once it
    exists. Other users' private interiors never use this table.
    """

    __tablename__ = "house_assignments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    lot_index = Column(Integer, nullable=False)
    street = Column(String(80), nullable=False, default="Orvyne Lane")
    address = Column(String(80), nullable=False, default="1 Orvyne Lane")
    house_seed = Column(Integer, nullable=False, default=1)
    source = Column(String(32), nullable=False, default="starter")
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AvatarEquippedItems(Base):
    """Persistent clothing and jewellery currently worn by an avatar."""

    __tablename__ = "avatar_equipped_items"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    slot = Column(String(32), nullable=False)
    source = Column(String(32), nullable=False, default="custom")
    item_id = Column(String(255), nullable=False)
    name = Column(String(255), nullable=False, default="")
    category = Column(String(100), nullable=False, default="")
    color = Column(String(100), nullable=True)
    preview_url = Column(Text, nullable=True)
    asset_url = Column(Text, nullable=True)
    detail = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_avatar_equipped_user_slot", "user_id", "slot", unique=True),)


class GarmentWears(Base):
    """Server-side wear history for garments equipped on the avatar.

    WYA owns canonical wardrobe data; equipping a garment on the ORVYNE
    avatar is an ORVYNE-side event. This table is its durable record
    (count + last worn per garment, per user) so the history survives
    devices and browsers instead of living only in one browser's storage.
    """

    __tablename__ = "garment_wears"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    item_id = Column(String(255), nullable=False)
    count = Column(Integer, nullable=False, default=0)
    last_worn_at = Column(String(64), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_garment_wears_user_item", "user_id", "item_id", unique=True),)


class NpcStates(Base):
    """Per-user interaction history for the world's scheduled inhabitants."""

    __tablename__ = "npc_states"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    npc_id = Column(String(80), nullable=False, index=True)
    enabled = Column(Boolean, nullable=False, default=True)
    interaction_count = Column(Integer, nullable=False, default=0)
    last_interaction = Column(DateTime(timezone=True), nullable=True)
    last_dialogue = Column(String(500), nullable=True)
    dialogue_history = Column(JSON, nullable=False, default=list)
    familiarity = Column(Integer, nullable=False, default=0)
    affinity = Column(Integer, nullable=False, default=0)
    topics = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_npc_state_user_npc", "user_id", "npc_id", unique=True),)


class ActivityEvents(Base):
    """A private history of the user's creative and exploratory actions."""

    __tablename__ = "activity_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    event_id = Column(String(80), nullable=False, index=True)
    kind = Column(String(64), nullable=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_activity_event_user_id", "user_id", "event_id", unique=True),)


class ResourceNodeState(Base):
    __tablename__ = "resource_node_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    node_id = Column(String(120), nullable=False)
    resource_id = Column(String(64), nullable=False)
    room_id = Column(String(120), nullable=False, default="free")
    pos_x = Column(Float, nullable=False)
    pos_y = Column(Float, nullable=False, default=0.0)
    pos_z = Column(Float, nullable=False)
    ready_at = Column(DateTime(timezone=True), nullable=True)
    generation = Column(Integer, nullable=False, default=0)
    last_request_id = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_resource_node_user_node", "user_id", "node_id", unique=True),)


class ResourceCollectionLog(Base):
    __tablename__ = "resource_collection_log"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    request_id = Column(String(120), nullable=False)
    node_id = Column(String(120), nullable=False)
    resource_id = Column(String(64), nullable=False)
    quantity = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_resource_collection_user_request", "user_id", "request_id", unique=True),)


class CraftingStationState(Base):
    __tablename__ = "crafting_station_state"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    station_id = Column(String(120), nullable=False)
    station = Column(String(64), nullable=False)
    room_id = Column(String(120), nullable=False, default="free")
    pos_x = Column(Float, nullable=False)
    pos_y = Column(Float, nullable=False, default=0.0)
    pos_z = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_crafting_station_user_id", "user_id", "station_id", unique=True),)


class CraftingProgress(Base):
    __tablename__ = "crafting_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    resources_collected = Column(Integer, nullable=False, default=0)
    items_crafted = Column(Integer, nullable=False, default=0)
    xp = Column(Integer, nullable=False, default=0)
    level = Column(Integer, nullable=False, default=1)
    recipes_discovered = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CraftingJob(Base):
    __tablename__ = "crafting_job"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    job_id = Column(String(120), nullable=False)
    request_id = Column(String(120), nullable=False)
    recipe_id = Column(String(64), nullable=False)
    station_id = Column(String(120), nullable=False)
    status = Column(String(24), nullable=False, default="running")
    output_item_id = Column(String(120), nullable=False)
    output_quantity = Column(Integer, nullable=False, default=1)
    inputs = Column(JSON, nullable=False, default=dict)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ready_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    completion_request_id = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_crafting_job_user_job", "user_id", "job_id", unique=True),
        Index("ux_crafting_job_user_request", "user_id", "request_id", unique=True),
        Index("ux_crafting_job_user_completion_request", "user_id", "completion_request_id", unique=True),
    )


class MasteryProgress(Base):
    """Unified five-pillar Lifestyle Mastery state for one ORVYNE user."""

    __tablename__ = "mastery_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    global_xp = Column(Integer, nullable=False, default=0)
    global_level = Column(Integer, nullable=False, default=1)
    active_title = Column(String(64), nullable=False, default="Newcomer")
    unlocked_titles = Column(JSON, nullable=False, default=list)
    unlocked_blueprints = Column(JSON, nullable=False, default=list)
    unlocked_cosmetics = Column(JSON, nullable=False, default=list)
    pillar_xp = Column(JSON, nullable=False, default=dict)
    pillar_levels = Column(JSON, nullable=False, default=dict)
    milestones_claimed = Column(JSON, nullable=False, default=list)

    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ProgressionEvent(Base):
    """Idempotent XP ledger preventing duplicate progression awards."""

    __tablename__ = "progression_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    dedupe_key = Column(String(160), nullable=False)
    pillar = Column(String(32), nullable=False)
    xp_awarded = Column(Integer, nullable=False, default=0)
    source_kind = Column(String(64), nullable=False)
    detail = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_progression_event_user_dedupe", "user_id", "dedupe_key", unique=True),)


class GameMissionProgress(Base):
    """Persistent state of one authored game mission for one ORVYNE player."""

    __tablename__ = "game_mission_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    mission_id = Column(String(120), nullable=False)
    status = Column(String(24), nullable=False, default="available")
    step = Column(Integer, nullable=False, default=0)
    stars = Column(Integer, nullable=True)
    score = Column(JSON, nullable=False, default=dict)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "mission_id", name="ux_game_mission_user_mission"),
        Index("ix_game_mission_user_status", "user_id", "status"),
    )


class GameRewardGrant(Base):
    """Audit of the one-time coin/XP/unlock reward for a completed mission."""

    __tablename__ = "game_reward_grants"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    mission_id = Column(String(120), nullable=False)
    reward_kind = Column(String(24), nullable=False, default="")
    grant_key = Column(String(160), nullable=False)
    coins = Column(Integer, nullable=False, default=0)
    xp = Column(Integer, nullable=False, default=0)
    unlock_key = Column(String(160), nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "grant_key", name="ux_game_reward_user_grant"),
        UniqueConstraint("user_id", "mission_id", "reward_kind", name="ux_game_reward_user_mission_kind"),
    )


class MallWardrobePurchase(Base):
    """Links one idempotent mall clothing checkout to the WYA wardrobe item it created."""

    __tablename__ = "mall_wardrobe_purchases"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    idempotency_key = Column(String(128), nullable=False)
    product_id = Column(String(120), nullable=False)
    wya_item_id = Column(String(120), nullable=False)
    order_id = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="ux_mall_wardrobe_user_key"),
    )


class GameUnlock(Base):
    """An item, title, street or invitation permanently unlocked by a player."""

    __tablename__ = "game_unlocks"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    unlock_key = Column(String(160), nullable=False)
    unlock_kind = Column(String(32), nullable=False, default="item")
    label = Column(String(160), nullable=False, default="")
    source = Column(String(160), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "unlock_key", name="ux_game_unlock_user_key"),
    )


class NpcFriendship(Base):
    """Per-user friendship with one Lane neighbour (Pack 3, F3.2).

    Points accumulate from conversations (+1 base, outfit bonuses on top);
    level 0-5 derives from LEVEL_THRESHOLDS in npc_friendship.py. seen_looks
    keeps the last few outfit signatures this neighbour has seen, so repeats
    are recognised ("you wore that here on day N").
    """

    __tablename__ = "npc_friendships"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    npc_id = Column(String(64), nullable=False)
    points = Column(Integer, nullable=False, default=0)
    talks = Column(Integer, nullable=False, default=0)
    topics = Column(JSON, nullable=False, default=list)
    seen_looks = Column(JSON, nullable=False, default=list)
    # Meaningful shared moments (visits, purchases, home changes, festivals,
    # conversations). Bounded in npc_friendship.py so rows stay small.
    memories = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "npc_id", name="ux_npc_friendship_user_npc"),
    )


class EconomicEvent(Base):
    """Authoritative economic event ledger — single source of truth for all
    currency creation, destruction, item movement, trading volume, and
    reward distribution. Every significant economic operation records
    exactly one row here; replays are idempotent by (user_id, event_type,
    dedupe_key)."""

    __tablename__ = "economic_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    event_type = Column(String(32), nullable=False)  # grant|destroy|trade|market|reward
    amount = Column(Integer, nullable=False, default=0)
    item_id = Column(String(120), nullable=False, default="")
    description = Column(String(255), nullable=False, default="")
    details = Column(JSON, nullable=False, default=dict)
    dedupe_key = Column(String(160), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "event_type", "dedupe_key", name="ux_economy_user_type_key"),
        Index("ix_economy_user_type", "user_id", "event_type"),
    )


class GroupMembers(BaseModelMixin, Base):
    """Members of a player group or community."""

    __tablename__ = "group_members"

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(String(120), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(32), nullable=False, default="member")  # member|admin|creator
    joined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    left_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("group_id", "user_id", name="ux_group_member_group_user"),
    )


class GroupEvents(BaseModelMixin, Base):
    """Events posted to a group's timeline."""

    __tablename__ = "group_events"

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(String(120), nullable=False, index=True)
    author_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(32), nullable=False)  # announcement|invitation|achievement|system
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=True)
    # The SQL column stays "metadata"; the Python attribute must not shadow
    # Declarative's reserved ``metadata`` attribute.
    event_metadata = Column("metadata", JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GroupInvites(BaseModelMixin, Base):
    """Pending group invitations."""

    __tablename__ = "group_invitations"

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(String(120), nullable=False, index=True)
    inviter_id = Column(String(64), nullable=False, index=True)
    invitee_id = Column(String(64), nullable=False, index=True)
    status = Column(String(16), nullable=False, default="pending")  # pending|accepted|declined|expired
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expired_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("group_id", "invitee_id", name="ux_group_invite_group_invitee"),
    )


class PersonalProjects(BaseModelMixin, Base):
    """Player's personal projects and long-term goals."""

    __tablename__ = "personal_projects"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=True)
    kind = Column(String(32), nullable=False)  # decoration|fashion|crafting|social|exploration
    goal_value = Column(Integer, nullable=False, default=0)
    current_value = Column(Integer, nullable=False, default=0)
    target_value = Column(Integer, nullable=False, default=0)
    unit = Column(String(32), nullable=False, default="")  # e.g., "items", "missions", "stars"
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, default="active")  # active|completed|abandoned
    project_metadata = Column("metadata", JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CommunityEvents(BaseModelMixin, Base):
    """Community-wide events that multiple players can participate in."""

    __tablename__ = "community_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(120), nullable=False, unique=True, index=True)
    community_id = Column(String(64), nullable=True, index=True)
    title = Column(String(120), nullable=False)
    description = Column(String(500), nullable=False)
    start_at = Column(DateTime(timezone=True), nullable=False)
    end_at = Column(DateTime(timezone=True), nullable=True)
    location_id = Column(String(120), nullable=True)
    kind = Column(String(32), nullable=False)  # festival|competition|celebration|challenge
    status = Column(String(16), nullable=False, default="scheduled")  # scheduled|active|completed|cancelled
    max_participants = Column(Integer, nullable=True)
    current_participants = Column(Integer, nullable=False, default=0)
    community_metadata = Column("metadata", JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GameAchievementUnlock(Base):
    """One row per earned Codex achievement (Pack 3, F3.5). Idempotent."""

    __tablename__ = "game_achievement_unlocks"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    achievement_id = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "achievement_id", name="ux_game_achievement_user_id"),
    )
