"""Dynamic city district landmarks and long-term history tracking."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database

logger = logging.getLogger(__name__)

LANDMARK_TYPES = ("fountain", "statue", "monument", "gallery", "plaza", "arch", "tower", "bridge")

LANDMARK_QUALITY = ("temporary", "permanent", "iconic")

def record_district_landmark(
    db: Session,
    *,
    district_id: str,
    destination_id: str,
    landmark_type: str,
    name: str,
    description: str = "",
    quality: str = "permanent",
    initiated_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Record a new district landmark."""
    if landmark_type not in LANDMARK_TYPES:
        raise LookupError(f"unknown landmark type: {landmark_type}")
    if quality not in LANDMARK_QUALITY:
        raise LookupError(f"unknown landmark quality: {quality}")
    from ... import city_development
    row = database.DistrictLandmark(
        landmark_id=f"landmark:{landmark_type}:{district_id}:{int(datetime.now().timestamp())}",
        district_id=district_id,
        destination_id=destination_id,
        name=name,
        description=description or f"{name} in {destination_id}",
        landmark_type=landmark_type,
        quality=quality,
        created_day=0,
        metadata={},
    )
    db.add(row)
    db.flush()
    core.record_player_impact(
        db, initiated_by or "city", action_type="landmark_create", target_id=row.landmark_id,
        target_type="landmark", effect_on="district",
        effect_description=f"created {landmark_type} landmark {name} in {district_id}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:landmark:{row.landmark_id}",
        event_type="construction",
        title=f"Landmark created: {name}",
        day_index=0,
        destination_id=destination_id,
        actor_user_id=initiated_by,
        metadata={"source": "city_development", "landmark_type": landmark_type, "district_id": district_id},
    )
    db.flush()
    return {"landmark_id": row.landmark_id, "name": row.name, "type": row.landmark_type, "quality": row.quality}

def list_district_landmarks(
    db: Session,
    district_id: str,
) -> List[Dict[str, Any]]:
    """List all landmarks in a district."""
    return [
        {
            "landmark_id": row.landmark_id,
            "district_id": row.district_id,
            "destination_id": row.destination_id,
            "name": row.name,
            "description": row.description or "",
            "landmark_type": row.landmark_type,
            "quality": row.quality,
            "created_day": row.created_day,
            "metadata": dict(row.metadata or {}),
        }
        for row in db.query(database.DistrictLandmark).filter_by(district_id=district_id).all()
    ]

def update_landmark_quality(
    db: Session,
    landmark_id: str,
    quality: str,
    modified_by: str,
) -> Dict[str, Any]:
    """Update a landmark's quality (e.g., from permanent to iconic)."""
    row = db.query(database.DistrictLandmark).filter_by(landmark_id=landmark_id).first()
    if row is None:
        raise LookupError(f"unknown landmark: {landmark_id}")
    row.quality = quality
    row.metadata = dict(row.metadata or {})
    row.metadata["last_updated"] = datetime.now().isoformat()
    row.metadata["modified_by"] = modified_by
    db.flush()
    core.record_player_impact(
        db, modified_by, action_type="landmark_update", target_id=landmark_id,
        target_type="landmark", effect_on="district",
        effect_description=f"updated {landmark_id} quality to {quality}",
    )
    db.flush()
    return {"landmark_id": row.landmark_id, "quality": row.quality}

def city_district_history_summary(db: Session, district_id: str) -> Dict[str, Any]:
    """Get a summary of a district's long-term history and landmarks."""
    from ... import city_development
    # Get district info
    district = db.query(database.CityDistrict).filter_by(district_id=district_id).first()
    if district is None:
        raise LookupError(f"unknown district: {district_id}")
    # Get landmarks
    landmarks = list_district_landmarks(db, district_id)
    # Get project completion count
    projects = db.query(database.CityDevelopmentProject).filter_by(district_id=district_id).all()
    completed_projects = [p for p in projects if p.status == "completed"]
    # Get building history count
    buildings = db.query(database.BuildingHistory).filter(
        database.BuildingHistory.change_type == "construct"
    ).all()
    # Count unique destinations referenced
    destinations = set()
    for b in buildings:
        dest = b.new_state.get("destination_id") if isinstance(b.new_state, dict) else None
        if dest:
            destinations.add(dest)
    # Get timeline entries for this district
    timelines = db.query(database.WorldTimelineEntry).filter(
        database.WorldTimelineEntry.destination_id == district_id
    ).limit(20).all()
    timeline_summary = [
        {
            "event_id": row.event_id,
            "event_type": row.event_type,
            "title": row.title,
            "day_index": row.day_index,
            "destination_id": row.destination_id,
        }
        for row in timelines
    ]
    return {
        "district_id": district_id,
        "district_name": district.name,
        "development_level": int(district.development_level or 1),
        "population": int(district.population or 0),
        "landmark_count": len(landmarks),
        "landmarks": landmarks,
        "completed_projects": len(completed_projects),
        "total_buildings_constructed": len(buildings),
        "unique_destinations_referenced": len(destinations),
        "timeline_events": len(timeline_summary),
        "timeline_summary": timeline_summary,
    }

__all__ = [
    "LANDMARK_TYPES",
    "LANDMARK_QUALITY",
    "record_district_landmark",
    "list_district_landmarks",
    "update_landmark_quality",
    "city_district_history_summary",
]
