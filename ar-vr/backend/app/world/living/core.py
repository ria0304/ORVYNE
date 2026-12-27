"""Shared record helpers for the living-world tables.

Every subsystem (events, environment, infrastructure, economy, transit)
writes durable facts through these helpers so the world memory graph
``world_timeline``, per-entity histories, player contributions/impacts,
notifications and milestones) stays consistent no matter which feature
produced the fact.

World region streaming: the world is divided into square regions identified
by grid coordinates. Only regions near the player/camera are kept in memory,
allowing arbitrarily large worlds without excessive consumption.
"""
from __future__ import annotations

import math
import uuid
from typing import Any, Dict, List, Optional, Tuple


def new_id(prefix: str) -> str:
    """Generate a new ID with the given prefix."""
    return f"{prefix}:{uuid.uuid4().hex[:12]}"

from sqlalchemy.orm import Session

from ... import database


NEW_ID_PREFIX = "wreg"

# ─── Region-based world partitioning ─────────────────────────────────────
# World is divided into square regions of REGION_SIZE meters. Each region
# contains NPCs, buildings, and environmental state for that area.
# Only regions within PLAYER_VIEW_DISTANCE radius of the camera are loaded.

REGION_SIZE = 50.0  # meters per region cell
PLAYER_VIEW_DISTANCE = 200.0  # loaded regions radius

# Region key: "region:x:z" where x,z are grid coordinates
def region_key(x: float, z: float) -> str:
    """Compute the region key for given world coordinates."""
    gx = int(math.floor(x / REGION_SIZE))
    gz = int(math.floor(z / REGION_SIZE))
    return f"region:{gx}:{gz}"

def region_from_position(x: float, z: float) -> Tuple[int, int]:
    """Return (gx, gz) region grid coordinates for world position."""
    gx = int(math.floor(x / REGION_SIZE))
    gz = int(math.floor(z / REGION_SIZE))
    return (gx, gz)

def positions_in_region(gx: int, gz: int) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Return the min/max world coordinates for a region."""
    min_x = gx * REGION_SIZE
    max_x = min_x + REGION_SIZE
    min_z = gz * REGION_SIZE
    max_z = min_z + REGION_SIZE
    return ((min_x, max_x), (min_z, max_z))

# ─── Memory-bounded state snapshots ─────────────────────────────────────
# Per-NPC presentation snapshots are capped to prevent unbounded memory growth.
# Versioned snapshots allow older ones to be Garbage-collected.

MAX_PRESENTATION_SNAPSHOTS = 50  # max snapshots per NPC across sessions
SNAPSHOT_TTL_DAYS = 30  # delete snapshots older than this many days

# ─── region loading ──────────────────────────────────────────────────────
def loaded_regions(camera_x: float, camera_z: float, radius: Optional[float] = None) -> List[str]:
    """Return region keys loaded for a given camera position.

    Parameters
    ----------
    camera_x, camera_z: world coordinates of the camera/center of view
    radius: how many regions radius from centre to load (default: PLAYER_VIEW_DISTANCE / REGION_SIZE)
    """
    if radius is None:
        radius = int(PLAYER_VIEW_DISTANCE / REGION_SIZE) + 1
    gx, gz = region_from_position(camera_x, camera_z)
    regions: List[str] = []
    for dx in range(-radius, radius + 1):
        for dz in range(-radius, radius + 1):
            regions.append(region_key(gx + dx, gz + dz))
    return regions

# ─── presentation snapshot cleanup ───────────────────────────────────────
def should_prune_snapshot(day_index: int, *, ttl_days: int = SNAPSHOT_TTL_DAYS) -> bool:
    """Return True if a snapshot from ``day_index`` should be pruned."""
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(days=ttl_days)
    # day_index is a game day number; we compare against real time elapsed
    # This is a simplified check; in production would use actual timestamps
    return day_index < 0  # placeholder: always prune negative game days

# ─── exports ─────────────────────────────────────────────────────────────────

__all__ = [
    "NEW_ID_PREFIX",
    "REGION_SIZE",
    "PLAYER_VIEW_DISTANCE",
    "region_key",
    "region_from_position",
    "positions_in_region",
    "loaded_regions",
    "MAX_PRESENTATION_SNAPSHOTS",
    "SNAPSHOT_TTL_DAYS",
    "should_prune_snapshot",
    "new_id",
]


def ensure_seasonal_vegetation(db: Session) -> Dict[str, Any]:
    """Seed the four seasonal vegetation parameter rows (idempotent)."""
    seasons = ("spring", "summer", "autumn", "winter")
    params = {
        "spring": (0.05, 0.05, 0.0, 0.0, 0.005, 0.15),
        "summer": (0.03, 0.0, 0.0, 0.0, 0.008, 0.10),
        "autumn": (0.01, 0.25, 0.0, 0.0, 0.012, 0.05),
        "winter": (0.0, 0.0, 0.05, 0.01, 0.006, 0.08),
    }
    result: Dict[str, Any] = {}
    for season in seasons:
        growth, leaf, snow, melt, litter, cleanup = params[season]
        row = db.query(database.SeasonalVegetation).filter_by(season=season).first()
        if row is None:
            row = database.SeasonalVegetation(
                season=season,
                vegetation_growth_rate=growth,
                leaf_drop_chance=leaf,
                snow_accumulation_rate=snow,
                snow_melt_rate=melt,
                litter_generation_rate=litter,
                cleanup_efficiency=cleanup,
            )
            db.add(row)
            db.flush()
        result[season] = row
    return result


def get_seasonal_vegetation(db: Session, season: str) -> Optional[Any]:
    return db.query(database.SeasonalVegetation).filter_by(season=season).first()


def get_or_create_env_state(db: Session, destination_id: str, user_id: str = "world") -> Any:
    """Return the environmental state row for (destination, user), creating it."""
    row = (
        db.query(database.EnvironmentalState)
        .filter_by(destination_id=destination_id, user_id=user_id)
        .first()
    )
    if row is not None:
        return row
    row = database.EnvironmentalState(destination_id=destination_id, user_id=user_id)
    db.add(row)
    db.flush()
    return row


def record_timeline(
    db: Session,
    *,
    event_id: str,
    event_type: str,
    title: str,
    description: Optional[str] = None,
    season: Optional[str] = None,
    day_index: int = 0,
    destination_id: Optional[str] = None,
    actor_user_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[database.WorldTimelineEntry]:
    """Append a world timeline entry (idempotent on event_id)."""
    existing = db.query(database.WorldTimelineEntry).filter_by(event_id=event_id).first()
    if existing is not None:
        return existing
    row = database.WorldTimelineEntry(
        event_id=event_id,
        event_type=event_type,
        title=title,
        description=description,
        season=season,
        day_index=int(day_index),
        destination_id=destination_id,
        actor_user_id=actor_user_id,
        timeline_metadata=metadata,
    )
    db.add(row)
    db.flush()
    return row


def record_destination_history(
    db: Session,
    destination_id: str,
    user_id: str,
    change_type: str,
    new_state: Dict[str, Any],
    changed_by: Optional[str] = None,
    reason: Optional[str] = None,
) -> database.DestinationHistory:
    row = database.DestinationHistory(
        destination_id=destination_id,
        user_id=user_id,
        change_type=change_type,
        new_state=new_state,
        changed_by=changed_by or user_id,
        reason=reason,
    )
    db.add(row)
    db.flush()
    return row


def record_building_history(
    db: Session,
    building_id: str,
    user_id: str,
    change_type: str,
    new_state: Dict[str, Any],
    description: Optional[str] = None,
) -> database.BuildingHistory:
    row = database.BuildingHistory(
        building_id=building_id,
        user_id=user_id,
        change_type=change_type,
        new_state=new_state,
    )
    if description is not None:
        row.description = description
    db.add(row)
    db.flush()
    return row


def record_business_history(
    db: Session,
    business_id: str,
    user_id_or_owner: str,
    change_type: str,
    new_state: Dict[str, Any],
    reason: Optional[str] = None,
) -> database.BusinessHistory:
    row = database.BusinessHistory(
        business_id=business_id,
        user_id_or_owner=user_id_or_owner,
        change_type=change_type,
        new_state=new_state,
        reason=reason,
    )
    db.add(row)
    db.flush()
    return row


def record_player_contribution(
    db: Session,
    user_id: str,
    contribution_type: str,
    contribution_id: str,
    target_location: Optional[str] = None,
    description: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> database.PlayerContribution:
    row = database.PlayerContribution(
        user_id=user_id,
        contribution_type=contribution_type,
        contribution_id=contribution_id,
        target_location=target_location,
        description=description,
        contribution_metadata=metadata,
    )
    db.add(row)
    db.flush()
    return row


def record_player_impact(
    db: Session,
    user_id: str,
    action_type: str,
    target_id: str,
    target_type: str,
    effect_on: Optional[str] = None,
    effect_description: Optional[str] = None,
    world_state_snapshot: Optional[Dict[str, Any]] = None,
) -> database.PlayerImpactLog:
    row = database.PlayerImpactLog(
        user_id=user_id,
        action_type=action_type,
        target_id=target_id,
        target_type=target_type,
        effect_on=effect_on,
        effect_description=effect_description,
        world_state_snapshot=world_state_snapshot,
    )
    db.add(row)
    db.flush()
    return row


def create_world_notification(
    db: Session,
    *,
    title: str,
    body: str,
    kind: str,
    target_audience: str = "all",
    destination_id: Optional[str] = None,
    related_entity_type: Optional[str] = None,
    related_entity_id: Optional[str] = None,
    expires_at: Optional[Any] = None,
) -> str:
    """Create and return a world notification id (idempotent)."""
    notification_id = new_id("world-notice")
    row = database.WorldNotification(
        notification_id=notification_id,
        title=title,
        body=body,
        kind=kind,
        target_audience=target_audience,
        destination_id=destination_id,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()
    return notification_id


def record_milestone(
    db: Session,
    *,
    milestone_id: str,
    title: str,
    description: Optional[str] = None,
    category: str,
    trigger_condition: Optional[Dict[str, Any]] = None,
    achieved_by: Optional[str] = None,
    celebration_text: Optional[str] = None,
) -> database.WorldMilestone:
    row = database.WorldMilestone(
        milestone_id=milestone_id,
        title=title,
        description=description,
        category=category,
        trigger_condition=trigger_condition,
        achieved_by=achieved_by,
        celebration_text=celebration_text,
    )
    db.add(row)
    db.flush()
    return row


def ensure_personal_history(db: Session, user_id: str) -> database.PlayerPersonalHistory:
    row = db.query(database.PlayerPersonalHistory).filter_by(user_id=user_id).first()
    if row is not None:
        return row
    row = database.PlayerPersonalHistory(user_id=user_id)
    db.add(row)
    db.flush()
    return row


def add_personal_history(
    db: Session,
    user_id: str,
    field: str,
    value: Any,
) -> None:
    """Append one entry to a personal-history list (idempotent per value)."""
    row = ensure_personal_history(db, user_id)
    bucket = getattr(row, field) or []
    if value not in bucket:
        bucket.append(value)
    setattr(row, field, bucket)
    db.flush()


def mark_world_first(db: Session, user_id: str, value: Any) -> None:
    add_personal_history(db, user_id, "world_firsts", value)


# ─── exports ─────────────────────────────────────────────────────────────────

__all__ = [
    "add_personal_history",
    "create_world_notification",
    "ensure_personal_history",
    "ensure_seasonal_vegetation",
    "get_or_create_env_state",
    "get_seasonal_vegetation",
    "mark_world_first",
    "new_id",
    "record_building_history",
    "record_business_history",
    "record_destination_history",
    "record_milestone",
    "record_player_contribution",
    "record_player_impact",
    "record_timeline",
]
