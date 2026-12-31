"""Living-world persistence models.

These models mirror the schema introduced by the world-events
(0015), player-impact (0016), world-memory (0017), environmental
evolution (0018) and world-economy (0019) migrations, plus the transit
tables added by the living-world transit migration. They exist so the
development/test schema (``Base.metadata.create_all``) matches the
Alembic-managed production schema; production never creates them.
"""
from __future__ import annotations

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text, UniqueConstraint, func

from ..db_base import Base, Column

# ─── World events (0015) ─────────────────────────────────────────────────────


class WorldEvent(Base):
    """A scheduled or player-created world event."""

    __tablename__ = "world_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(128), nullable=False, unique=True, index=True)
    event_type = Column(String(32), nullable=False)  # daily|weekly|monthly|seasonal|popup|surprise
    title = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    season = Column(String(16), nullable=True)
    day_index_within_season = Column(Integer, nullable=True)
    start_hour = Column(Integer, nullable=False, default=8)
    duration_hours = Column(Integer, nullable=False, default=8)
    target_destination = Column(String(120), nullable=True)
    max_participants = Column(Integer, nullable=True)
    participant_count = Column(Integer, nullable=False, default=0)
    is_running = Column(Boolean, nullable=False, default=False)
    event_data = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    expires_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_world_events_type_running", "event_type", "is_running"),
        Index("ix_world_events_destination", "target_destination"),
        Index("ix_world_events_expires", "expires_at"),
    )


class WorldEventRegistration(Base):
    """Player registration for a world event."""

    __tablename__ = "world_event_registrations"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(128), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    registered_at = Column(DateTime, nullable=False, server_default=func.now())
    attended = Column(Boolean, nullable=False, default=False)
    reward_claimed = Column(Boolean, nullable=False, default=False)
    attendance_quality = Column(String(16), nullable=True)  # poor|average|good|excellent

    __table_args__ = (
        Index("ix_event_reg_event_user", "event_id", "user_id"),
        Index("ix_event_reg_user_events", "user_id"),
    )


class WorldEventReward(Base):
    """A claimed reward for a world event participation."""

    __tablename__ = "world_event_rewards"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(128), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    reward_type = Column(String(32), nullable=False)  # xp|coins|item|unlock
    reward_amount = Column(Integer, nullable=False, default=0)
    claimed_at = Column(DateTime, nullable=False, server_default=func.now())
    dedupe_key = Column(String(128), nullable=True, unique=True, index=True)

    __table_args__ = (Index("ix_event_reward_event_user", "event_id", "user_id"),)


class WorldEventHistory(Base):
    """Append-only history of world-event registrations and attendance."""

    __tablename__ = "world_event_history"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(128), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    action = Column(String(32), nullable=False)  # registered|attended|reward_claimed
    timestamp = Column(DateTime, nullable=False, server_default=func.now())
    world_state_snapshot = Column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_event_history_event", "event_id"),
        Index("ix_event_history_user", "user_id", "timestamp"),
    )


# ─── Player impact (0016) ────────────────────────────────────────────────────


class PlayerContribution(Base):
    """A player-created or contributed object/event/business/place."""

    __tablename__ = "player_contributions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    contribution_type = Column(String(32), nullable=False)  # object|event|business|decoration|project
    contribution_id = Column(String(128), nullable=False)
    target_location = Column(String(120), nullable=True)
    contributed_at = Column(DateTime, nullable=False, server_default=func.now())
    description = Column(Text, nullable=True)
    contribution_metadata = Column("metadata", JSON, nullable=True)

    __table_args__ = (
        Index("ix_player_contributions_user", "user_id"),
        Index("ix_player_contributions_type", "contribution_type"),
        Index("ix_player_contributions_location", "target_location"),
        Index("ix_player_contributions_user_type", "user_id", "contribution_type"),
    )


class PlayerImpactLog(Base):
    """Consequential trace of a player action on the world."""

    __tablename__ = "player_impact_log"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    action_type = Column(String(32), nullable=False)  # object_place|object_interact|event_register|event_attend|business_create|business_update|vote|project_complete
    target_id = Column(String(128), nullable=False)
    target_type = Column(String(32), nullable=False)  # object|event|destination|business
    effect_on = Column(String(64), nullable=True)  # destination|economy|activity|reputation
    effect_description = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    world_state_snapshot = Column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_player_impact_user", "user_id", "created_at"),
        Index("ix_player_impact_target", "target_type", "target_id"),
    )


class CommunityVote(Base):
    """One member's weighted vote on a development proposal."""

    __tablename__ = "community_votes"

    id = Column(Integer, primary_key=True, index=True)
    proposal_id = Column(String(128), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    vote = Column(String(16), nullable=False)  # yes|no|abstain
    voted_at = Column(DateTime, nullable=False, server_default=func.now())
    weight = Column(Float, nullable=False, default=1.0)

    __table_args__ = (UniqueConstraint("proposal_id", "user_id", name="ux_proposal_user_vote"),)


class WorldNotification(Base):
    """A world-wide notification generated by an event or player action."""

    __tablename__ = "world_notifications"

    id = Column(Integer, primary_key=True, index=True)
    notification_id = Column(String(128), nullable=False, unique=True, index=True)
    title = Column(String(120), nullable=False)
    body = Column(Text, nullable=False)
    kind = Column(String(32), nullable=False)  # info|event|maintenance|construction|seasonal|player_creation
    related_entity_type = Column(String(32), nullable=True)  # object|event|destination|business
    related_entity_id = Column(String(128), nullable=True)
    target_audience = Column(String(32), nullable=False, default="all")  # all|destination|user
    destination_id = Column(String(120), nullable=True)
    is_read = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    expires_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_world_notifications_destination", "destination_id"),
        Index("ix_world_notifications_audience", "target_audience"),
        Index("ix_world_notifications_created", "created_at"),
    )


# ─── World memory (0017) ─────────────────────────────────────────────────────


class WorldTimelineEntry(Base):
    """Global chronological timeline of world events."""

    __tablename__ = "world_timeline"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(128), nullable=False, unique=True, index=True)
    event_type = Column(String(32), nullable=False)  # system|player|seasonal|milestone|disaster|construction
    title = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    season = Column(String(16), nullable=True)
    day_index = Column(Integer, nullable=False)
    destination_id = Column(String(120), nullable=True)
    actor_user_id = Column(String(255), nullable=True)
    timeline_metadata = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_world_timeline_day", "day_index"),
        Index("ix_world_timeline_destination", "destination_id"),
        Index("ix_world_timeline_type", "event_type"),
        Index("ix_world_timeline_actor", "actor_user_id"),
    )


class DestinationHistory(Base):
    """Historical record per destination."""

    __tablename__ = "destination_history"

    id = Column(Integer, primary_key=True, index=True)
    destination_id = Column(String(120), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    change_type = Column(String(32), nullable=False)  # weather|economy|business|construction|event|environment
    previous_state = Column(JSON, nullable=True)
    new_state = Column(JSON, nullable=False)
    changed_by = Column(String(255), nullable=True)
    changed_at = Column(DateTime, nullable=False, server_default=func.now())
    reason = Column(Text, nullable=True)

    __table_args__ = (Index("ix_destination_history_dest", "destination_id", "changed_at"),)


class BuildingHistory(Base):
    """Historical record of building/structure changes."""

    __tablename__ = "building_history"

    id = Column(Integer, primary_key=True, index=True)
    building_id = Column(String(128), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    change_type = Column(String(32), nullable=False)  # construct|renovate|demolish|expand|repair
    previous_state = Column(JSON, nullable=True)
    new_state = Column(JSON, nullable=False)
    constructed_at = Column(DateTime, nullable=False, server_default=func.now())
    description = Column(Text, nullable=True)

    __table_args__ = (
        Index("ix_building_history_building", "building_id"),
        Index("ix_building_history_user", "user_id"),
    )


class BusinessHistory(Base):
    """Historical record of business changes."""

    __tablename__ = "business_history"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(String(128), nullable=False, index=True)
    user_id_or_owner = Column(String(255), nullable=False, index=True)
    change_type = Column(String(32), nullable=False)  # open|close|renovate|upgrade|transfer|bankrupt
    previous_state = Column(JSON, nullable=True)
    new_state = Column(JSON, nullable=False)
    changed_at = Column(DateTime, nullable=False, server_default=func.now())
    reason = Column(Text, nullable=True)

    __table_args__ = (
        Index("ix_business_history_business", "business_id"),
        Index("ix_business_history_owner", "user_id_or_owner"),
    )


class CommunityProjectHistory(Base):
    """History of community-funded projects."""

    __tablename__ = "community_project_history"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(String(128), nullable=False, index=True)
    project_name = Column(String(120), nullable=False)
    objective = Column(Text, nullable=True)
    target_amount = Column(Integer, nullable=False)
    current_amount = Column(Integer, nullable=False, default=0)
    donor_count = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="active")  # active|completed|cancelled
    started_at = Column(DateTime, nullable=False, server_default=func.now())
    completed_at = Column(DateTime, nullable=True)
    final_description = Column(Text, nullable=True)
    contributors_metadata = Column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_community_project_status", "status"),
        Index("ix_community_project_started", "started_at"),
    )


class EnvironmentalSnapshot(Base):
    """Periodic environmental state snapshots (per user)."""

    __tablename__ = "environmental_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    snapshot_id = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    season = Column(String(16), nullable=False)
    weather = Column(String(16), nullable=False)
    time_of_day = Column(Float, nullable=False)
    vegetation_density = Column(" vegetation_density", Float, nullable=True)  # 0.0..1.0
    litter_level = Column(Float, nullable=True)
    pollution_index = Column(Float, nullable=True)
    noise_level = Column(Float, nullable=True)
    water_availability = Column(Float, nullable=True)
    electricity_available = Column(Boolean, nullable=True)
    snapshot_at = Column(DateTime, nullable=False, server_default=func.now())
    world_state_snapshot = Column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_environmental_snapshot_user", "user_id"),
        Index("ix_environmental_snapshot_at", "snapshot_at"),
    )


class WorldMilestone(Base):
    """Significant world milestones."""

    __tablename__ = "world_milestones"

    id = Column(Integer, primary_key=True, index=True)
    milestone_id = Column(String(128), nullable=False, unique=True, index=True)
    title = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(32), nullable=False)  # player|system|seasonal|economic|construction
    trigger_condition = Column(JSON, nullable=True)
    achieved_at = Column(DateTime, nullable=True)
    achieved_by = Column(String(255), nullable=True)
    celebration_text = Column(Text, nullable=True)
    milestone_metadata = Column("metadata", JSON, nullable=True)

    __table_args__ = (Index("ix_world_milestones_category", "category"),)


class WorldStatistics(Base):
    """Periodic world-wide statistical summaries."""

    __tablename__ = "world_statistics"

    id = Column(Integer, primary_key=True, index=True)
    stat_date = Column(DateTime, nullable=False, unique=True, index=True)
    total_active_users = Column(Integer, nullable=False, default=0)
    total_online_users = Column(Integer, nullable=False, default=0)
    active_destinations = Column(Integer, nullable=False, default=0)
    total_events_running = Column(Integer, nullable=False, default=0)
    total_player_contributions = Column(Integer, nullable=False, default=0)
    new_buildings_this_period = Column(Integer, nullable=False, default=0)
    communities_active = Column(Integer, nullable=False, default=0)
    world_events_participation_count = Column(Integer, nullable=False, default=0)
    average_season = Column(String(16), nullable=True)
    generated_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (Index("ix_world_statistics_date", "stat_date"),)


class PlayerPersonalHistory(Base):
    """Player-accessible personal world history."""

    __tablename__ = "player_personal_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, unique=True, index=True)
    personal_milestones = Column(JSON, nullable=False, default=list)
    visited_destinations = Column(JSON, nullable=False, default=list)
    created_objects = Column(JSON, nullable=False, default=list)
    participated_events = Column(JSON, nullable=False, default=list)
    contributed_projects = Column(JSON, nullable=False, default=list)
    world_firsts = Column(JSON, nullable=False, default=list)
    last_login_at = Column(DateTime, nullable=True)
    last_world_state_snapshot = Column(JSON, nullable=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


# ─── Environmental evolution (0018) ──────────────────────────────────────────


class EnvironmentalState(Base):
    """Per-destination environmental state."""

    __tablename__ = "environmental_state"

    id = Column(Integer, primary_key=True, index=True)
    destination_id = Column(String(120), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    season = Column(String(16), nullable=False, default="spring")
    weather = Column(String(16), nullable=False, default="clear")
    vegetation_density = Column(Float, nullable=False, default=0.5)
    litter_level = Column(Float, nullable=False, default=0.0)  # 0.0=clean, 1.0=very messy
    pollution_index = Column(Float, nullable=False, default=0.0)  # 0.0..1.0
    noise_level = Column(Float, nullable=False, default=0.0)  # 0.0..1.0
    water_availability = Column(Float, nullable=False, default=1.0)  # 0.0..1.0
    electricity_available = Column(Boolean, nullable=False, default=True)
    snow_depth = Column(Float, nullable=False, default=0.0)  # meters
    last_updated = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_environmental_state_dest_user", "destination_id", "user_id"),
        Index("ix_environmental_state_season", "season"),
    )


class EnvironmentalDayAdvance(Base):
    """Durable marker that a game day's environmental advance was applied."""

    __tablename__ = "environmental_day_advances"

    day_index = Column(Integer, primary_key=True)
    processed_at = Column(DateTime, nullable=False, server_default=func.now())


class EnvironmentalChangeLog(Base):
    """Log of environmental changes over time."""

    __tablename__ = "environmental_change_log"

    id = Column(Integer, primary_key=True, index=True)
    destination_id = Column(String(120), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    change_type = Column(String(32), nullable=False)  # season_shift|weather_change|vegetation_growth|litter_accumulation|snow_accumulation|snow_melt|pollution_spike|cleanup
    change_description = Column(Text, nullable=True)
    change_severity = Column(String(16), nullable=True)  # mild|moderate|severe
    previous_state = Column(JSON, nullable=True)
    new_state = Column(JSON, nullable=False)
    changed_at = Column(DateTime, nullable=False, server_default=func.now())
    world_state_snapshot = Column(JSON, nullable=True)

    __table_args__ = (Index("ix_env_change_log_dest", "destination_id"),)


class SeasonalVegetation(Base):
    """Per-season vegetation growth parameters."""

    __tablename__ = "seasonal_vegetation"

    id = Column(Integer, primary_key=True, index=True)
    season = Column(String(16), nullable=False, index=True)
    vegetation_growth_rate = Column(Float, nullable=False, default=0.02)
    leaf_drop_chance = Column(Float, nullable=False, default=0.1)
    snow_accumulation_rate = Column(Float, nullable=False, default=0.01)
    snow_melt_rate = Column(Float, nullable=False, default=0.005)
    litter_generation_rate = Column(Float, nullable=False, default=0.003)
    cleanup_efficiency = Column(Float, nullable=False, default=0.1)

    __table_args__ = (UniqueConstraint("season", name="ux_seasonal_vegetation_season"),)


# ─── World economy (0019) ─────────────────────────────────────────────────────


class LocalResource(Base):
    """Resource production and availability per destination."""

    __tablename__ = "local_resources"

    id = Column(Integer, primary_key=True, index=True)
    destination_id = Column(String(120), nullable=False, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    resource_type = Column(String(32), nullable=False)  # water|electricity|timber|ore|food|fabric|metal|stone
    quantity = Column(Integer, nullable=False, default=0)
    capacity = Column(Integer, nullable=False, default=100)
    production_rate = Column(Float, nullable=False, default=0.0)
    consumption_rate = Column(Float, nullable=False, default=0.0)
    last_harvested = Column(DateTime, nullable=True)
    is_depleted = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        Index("ix_local_resources_dest", "destination_id"),
        Index("ix_local_resources_type", "resource_type"),
    )


class BusinessFinances(Base):
    """Per-business economic state."""

    __tablename__ = "business_finances"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(String(128), nullable=False, index=True)
    owner_user_id = Column(String(255), nullable=False, index=True)
    capital = Column(Integer, nullable=False, default=1000)
    weekly_income = Column(Integer, nullable=False, default=0)
    weekly_expenses = Column(Integer, nullable=False, default=0)
    rent_owed = Column(Integer, nullable=False, default=0)
    last_transaction = Column(DateTime, nullable=True)
    financial_health = Column(String(16), nullable=False, default="stable")  # stable|struggling|thriving|bankrupt
    last_updated = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_business_finances_owner", "owner_user_id"),
        Index("ix_business_finances_business", "business_id"),
    )


class PropertyValue(Base):
    """Property market values and demand."""

    __tablename__ = "property_values"

    id = Column(Integer, primary_key=True, index=True)
    property_id = Column(String(128), nullable=False, index=True)
    user_id = Column(String(255), nullable=True, index=True)
    location_type = Column(String(32), nullable=False)  # home|commercial|residential|land|park|industrial|cultural|waterfront|garden|mixed
    current_value = Column(Integer, nullable=False, default=5000)
    market_demand = Column(Float, nullable=False, default=0.5)
    last_sold = Column(DateTime, nullable=True)
    sale_history = Column(JSON, nullable=True)
    last_updated = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_property_values_user", "user_id"),
        Index("ix_property_values_type", "location_type"),
    )


class WorldEconomyStatistics(Base):
    """Periodic economic summaries."""

    __tablename__ = "world_economy_statistics"

    id = Column(Integer, primary_key=True, index=True)
    stat_date = Column(DateTime, nullable=False, unique=True, index=True)
    total_market_value = Column(Integer, nullable=False, default=0)
    average_property_value = Column(Integer, nullable=False, default=5000)
    total_active_businesses = Column(Integer, nullable=False, default=0)
    total_employment = Column(Integer, nullable=False, default=0)
    average_income = Column(Integer, nullable=False, default=0)
    resource_shortages = Column(Integer, nullable=False, default=0)
    new_construction = Column(Integer, nullable=False, default=0)
    generated_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (Index("ix_world_economy_date", "stat_date"),)


# ─── Public transport (living-world transit migration) ────────────────────────


class TransitLine(Base):
    """A transit line (bus, train or metro)."""

    __tablename__ = "transit_lines"

    line_id = Column(String(64), primary_key=True, index=True)
    line_name = Column(String(120), nullable=False)
    kind = Column(String(16), nullable=False, default="bus")  # bus|train|metro
    color = Column(String(16), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)


class TransitStation(Base):
    """A station on a transit line."""

    __tablename__ = "transit_stations"

    station_id = Column(String(64), primary_key=True, index=True)
    line_id = Column(String(64), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    zone = Column(String(64), nullable=True)

    __table_args__ = (Index("ix_transit_stations_line", "line_id"),)


class TransitRide(Base):
    """One completed transit ride (player or NPC)."""

    __tablename__ = "transit_rides"

    ride_id = Column(String(64), primary_key=True, index=True)
    user_id = Column(String(255), nullable=False, index=True)
    line_id = Column(String(64), nullable=False)
    from_station = Column(String(64), nullable=False)
    to_station = Column(String(64), nullable=False)
    trip_id = Column(String(128), nullable=True, index=True)
    day_index = Column(Integer, nullable=True, index=True)
    fare = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_transit_rides_user", "user_id"),
        Index("ux_transit_rides_trip_id", "trip_id", unique=True),
    )



# ─── Shared world simulation framework ───────────────────────────────────────


class WorldSimulationRun(Base):
    """One durable, idempotent execution of a world simulation day."""

    __tablename__ = "world_simulation_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(String(64), nullable=False, unique=True, index=True)
    tick_key = Column(String(128), nullable=False, unique=True, index=True)
    day_index = Column(Integer, nullable=False, default=0, index=True)
    version = Column(Integer, nullable=False, default=1, index=True)
    status = Column(String(16), nullable=False, default="completed")
    lease_owner = Column(String(120), nullable=True, index=True)
    fencing_token = Column(String(64), nullable=True, default=None, index=True)
    steps = Column(JSON, nullable=False, default=list)
    result = Column(JSON, nullable=False, default=dict)
    started_at = Column(DateTime, nullable=False, server_default=func.now())
    completed_at = Column(DateTime, nullable=True)


class WorldSimulationStepLedger(Base):
    """Per-step execution ledger for durable, replay-safe day recovery."""

    __tablename__ = "world_simulation_step_ledger"

    id = Column(Integer, primary_key=True, index=True)
    tick_key = Column(String(128), nullable=False, index=True)
    run_id = Column(String(64), nullable=False, index=True)
    step_id = Column(String(120), nullable=False, index=True)
    day_index = Column(Integer, nullable=False, default=0, index=True)
    status = Column(String(16), nullable=False, default="running")
    attempts = Column(Integer, nullable=False, default=1)
    duration_ms = Column(Integer, nullable=False, default=0)
    result = Column(JSON, nullable=False, default=dict)
    error = Column(String(500), nullable=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("uq_world_sim_step_ledger_tick_step", "tick_key", "step_id", unique=True),
    )


class WorldDomainEvent(Base):
    """Durable, ordered domain event journal shared across gateway processes."""

    __tablename__ = "world_domain_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(160), nullable=False, unique=True, index=True)
    event_type = Column(String(120), nullable=False, index=True)
    day_index = Column(Integer, nullable=False, default=0, index=True)
    source = Column(String(120), nullable=False, index=True)
    payload = Column(JSON, nullable=False, default=dict)
    occurred_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_world_domain_events_type_day", "event_type", "day_index"),
    )


class WorldDomainEventCursor(Base):
    """Per-gateway delivery cursor over the durable domain event journal."""

    __tablename__ = "world_domain_event_cursors"

    gateway_id = Column(String(120), primary_key=True)
    last_event_id = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, server_default=func.now())


class UtilityService(Base):
    """A utility a player has installed at a destination."""

    __tablename__ = "utility_services"

    id = Column(Integer, primary_key=True)
    service_id = Column(String(512), nullable=False, unique=True)
    user_id = Column(String(255), nullable=False, index=True)
    utility_type = Column(String(32), nullable=False)
    destination_id = Column(String(128), nullable=False, default="")
    status = Column(String(16), nullable=False, default="operational")
    installed_day = Column(Integer, nullable=False, default=0)
    last_maintenance = Column(Integer, nullable=False, default=0)
    efficiency = Column(Float, nullable=False, default=1.0)


class DistrictLandmark(Base):
    """A landmark recorded in a city district."""

    __tablename__ = "district_landmarks"

    id = Column(Integer, primary_key=True)
    landmark_id = Column(String(255), nullable=False, unique=True)
    district_id = Column(String(128), nullable=False, index=True)
    destination_id = Column(String(128), nullable=False, default="")
    name = Column(String(160), nullable=False)
    description = Column(Text, nullable=False, default="")
    landmark_type = Column(String(32), nullable=False)
    quality = Column(String(16), nullable=False, default="permanent")
    created_day = Column(Integer, nullable=False, default=0)
    # "metadata" is reserved on declarative classes.
    details = Column("metadata", JSON, nullable=False, default=dict)


__all__ = [
    "BuildingHistory",
    "BusinessFinances",
    "BusinessHistory",
    "CommunityProjectHistory",
    "CommunityVote",
    "DestinationHistory",
    "DistrictLandmark",
    "EnvironmentalChangeLog",
    "EnvironmentalDayAdvance",
    "EnvironmentalSnapshot",
    "EnvironmentalState",
    "LocalResource",
    "PlayerContribution",
    "PlayerImpactLog",
    "PlayerPersonalHistory",
    "PropertyValue",
    "SeasonalVegetation",
    "TransitLine",
    "TransitRide",
    "TransitStation",
    "UtilityService",
    "WorldDomainEvent",
    "WorldDomainEventCursor",
    "WorldEconomyStatistics",
    "WorldEvent",
    "WorldEventHistory",
    "WorldEventRegistration",
    "WorldEventReward",
    "WorldMilestone",
    "WorldNotification",
    "WorldSimulationRun",
    "WorldSimulationStepLedger",
    "WorldStatistics",
    "WorldTimelineEntry",
]
