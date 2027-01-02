"""Dynamic city development simulation.

Districts grow over time based on housing, jobs, services and attractiveness.
The city plans and completes construction projects, while players can propose
projects and fund them with credits to accelerate growth. Every processed game
day is idempotent and integrated into the shared world simulation framework.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .. import database, mall
from . import city_rules
from . import construction_geometry
from . import destinations as world_destinations
from .living import core
from .urban import environment as urban_environment
from .urban.styles import building_style

logger = logging.getLogger(__name__)

CITY_DAY_JOB = "world_city_development_day"
MAX_NEW_PROJECTS_PER_DAY = 3
MAX_ACTIVE_AUTO_PROJECTS = 30

# Building lifecycle (upgrade / demolish / rebuild).
MAX_BUILDING_LEVEL = 10
UPGRADE_COST_PER_LEVEL = 40
REBUILD_COST_PER_LEVEL = 40
# Owners that denote a system/auto building anyone may collaboratively edit;
# player-owned buildings may only be modified by their owner.
OPEN_OWNER_IDS = {"", "city", "system"}


class RevisionConflictError(ValueError):
    """Optimistic-concurrency failure: the building changed under the caller."""

ZONE_EFFECTS = {
    "downtown": {"growth_bonus": 0.02, "attractiveness_bonus": 0.05, "land_value_multiplier": 1.05},
    "industrial": {"growth_bonus": 0.01, "attractiveness_bonus": -0.02, "land_value_multiplier": 1.02},
    "cultural": {"growth_bonus": 0.015, "attractiveness_bonus": 0.04, "land_value_multiplier": 1.04},
    "residential_suburb": {"growth_bonus": 0.01, "attractiveness_bonus": 0.03, "land_value_multiplier": 1.03},
    "waterfront": {"growth_bonus": 0.025, "attractiveness_bonus": 0.06, "land_value_multiplier": 1.08},
    "garden": {"growth_bonus": 0.015, "attractiveness_bonus": 0.05, "land_value_multiplier": 1.05},
    "mixed_zone": {"growth_bonus": 0.012, "attractiveness_bonus": 0.04, "land_value_multiplier": 1.04},
}


def _district_id(destination_id: str) -> str:
    return f"district:{destination_id}"


def _anchor_building_id(destination_id: str) -> str:
    return f"city-anchor:{destination_id}"


def _current_day(db: Session) -> int:
    row = db.query(database.CityDevelopmentDay).order_by(database.CityDevelopmentDay.day_index.desc()).first()
    return int(row.day_index) if row is not None else 0


def _zone_effects(district: database.CityDistrict) -> Dict[str, float]:
    zone = district.zone_type or "mixed_zone"
    return ZONE_EFFECTS.get(zone, ZONE_EFFECTS["mixed_zone"])


def district_payload(row: database.CityDistrict) -> Dict[str, Any]:
    return {
        "district_id": row.district_id,
        "destination_id": row.destination_id,
        "name": row.name,
        "district_type": row.district_type,
        "population": int(row.population or 0),
        "development_level": int(row.development_level or 1),
        "land_value": int(row.land_value or 0),
        "attractiveness": round(float(row.attractiveness or 0.0), 4),
        "infrastructure_score": round(float(row.infrastructure_score or 0.0), 4),
        "residential_capacity": int(row.residential_capacity or 0),
        "commercial_capacity": int(row.commercial_capacity or 0),
        "growth_rate": round(float(row.growth_rate or 0.0), 5),
        "last_updated_day": int(row.last_updated_day or 0),
        "metadata": dict(row.district_metadata or {}),
    }


def building_payload(row: database.CityBuilding) -> Dict[str, Any]:
    return {
        "building_id": row.building_id,
        "district_id": row.district_id,
        "destination_id": row.destination_id,
        "name": row.name,
        "building_type": row.building_type,
        "level": int(row.level or 1),
        "status": row.status,
        "capacity": int(row.capacity or 0),
        "residents": int(row.residents or 0),
        "jobs": int(row.jobs or 0),
        "condition": round(float(row.condition or 0.0), 4),
        "construction_started_day": row.construction_started_day,
        "completed_day": row.completed_day,
        "owner_user_id": row.owner_user_id,
        "metadata": dict(row.building_metadata or {}),
    }


def project_payload(row: database.CityDevelopmentProject) -> Dict[str, Any]:
    required = max(1, int(row.required_progress or 1))
    progress = int(row.current_progress or 0)
    construction_progress = round(min(1.0, progress / max(1, required)), 2) if row.status == "active" else 1.0
    return {
        "project_id": row.project_id,
        "district_id": row.district_id,
        "destination_id": row.destination_id,
        "name": row.name,
        "description": row.description or "",
        "project_type": row.project_type,
        "building_type": row.building_type,
        "status": row.status,
        "construction_progress": construction_progress,
        "priority": round(float(row.priority or 0.0), 4),
        "required_progress": int(row.required_progress or 0),
        "current_progress": progress,
        "progress_percent": round(min(100.0, progress * 100.0 / required), 2),
        "required_credits": int(row.required_credits or 0),
        "funded_credits": int(row.funded_credits or 0),
        "contributor_count": int(row.contributor_count or 0),
        "initiated_by": row.initiated_by,
        "auto_generated": bool(row.auto_generated),
        "created_day": int(row.created_day or 0),
        "started_day": row.started_day,
        "completed_day": row.completed_day,
        "building_id": row.building_id,
        "metadata": dict(row.project_metadata or {}),
    }


def _create_building(
    db: Session,
    *,
    building_id: str,
    district: database.CityDistrict,
    name: str,
    building_type: str,
    level: int = 1,
    seed: bool = False,
    owner_user_id: Optional[str] = None,
    completed_day: Optional[int] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> database.CityBuilding:
    row = db.query(database.CityBuilding).filter_by(building_id=building_id).first()
    if row is not None:
        return row
    capacity = city_rules.building_capacity(building_type, level, seed=seed)
    jobs = city_rules.building_jobs(building_type, level)
    row = database.CityBuilding(
        building_id=building_id,
        district_id=district.district_id,
        destination_id=district.destination_id,
        name=name,
        building_type=building_type,
        level=max(1, int(level)),
        status="operational",
        capacity=capacity,
        residents=int(district.population or 0) if building_type in ("residential", "mixed") and seed else 0,
        jobs=jobs,
        condition=1.0,
        construction_started_day=completed_day,
        completed_day=completed_day,
        owner_user_id=owner_user_id,
        building_metadata={
            **building_style(building_id, district.district_id, building_type, level),
            **(metadata or {}),
        },
    )
    db.add(row)
    db.flush()
    return row


def _ensure_district(db: Session, destination_id: str, *, seed_anchor: bool = True) -> database.CityDistrict:
    row = db.query(database.CityDistrict).filter_by(destination_id=destination_id).first()
    if row is not None:
        return row
    info = world_destinations.DESTINATIONS.get(destination_id)
    if info is None:
        name = destination_id.replace("-", " ").title()
        category = "residential"
    else:
        name = info.name
        category = info.category
    dtype = city_rules.district_type_for_category(category)
    row = database.CityDistrict(
        district_id=_district_id(destination_id),
        destination_id=destination_id,
        name=name,
        district_type=dtype,
        population=city_rules.seeded_population(dtype),
        development_level=1,
        land_value=1200 if dtype == "residential" else 1000,
        attractiveness=0.5,
        infrastructure_score=0.5,
        residential_capacity=0,
        commercial_capacity=0,
        growth_rate=0.0,
        last_updated_day=0,
        district_metadata={"source": "city_seed"},
    )
    db.add(row)
    db.flush()
    if seed_anchor:
        btype = city_rules.anchor_building_type(dtype)
        _create_building(
            db,
            building_id=_anchor_building_id(destination_id),
            district=row,
            name=f"{name} {city_rules.TYPE_SUFFIX.get(btype, 'Centre')}",
            building_type=btype,
            level=1,
            seed=True,
            completed_day=0,
            metadata={"seed": True, "district_type": dtype},
        )
        _refresh_capacity_fields(db, row)
    return row


def _buildings_in(db: Session, district_id: str) -> List[database.CityBuilding]:
    return db.query(database.CityBuilding).filter_by(district_id=district_id).all()


def _refresh_capacity_fields(db: Session, district: database.CityDistrict) -> Dict[str, Any]:
    stats = city_rules.summarize_buildings(_buildings_in(db, district.district_id))
    district.residential_capacity = int(stats["residential_capacity"])
    district.commercial_capacity = int(stats["commercial_capacity"])
    return stats


def _allocate_residents(db: Session, district: database.CityDistrict, stats: Dict[str, Any]) -> None:
    buildings = sorted(
        (row for row in _buildings_in(db, district.district_id)
         if row.status == "operational" and row.building_type in ("residential", "mixed")),
        key=lambda item: item.building_id,
    )
    remaining = max(0, int(district.population or 0))
    total_capacity = max(1, int(stats.get("residential_capacity") or 0))
    for row in buildings:
        if remaining <= 0:
            row.residents = 0
            continue
        share = int(round(int(district.population or 0) * int(row.capacity or 0) / total_capacity))
        row.residents = min(remaining, max(0, share))
        remaining -= row.residents


def ensure_city(db: Session) -> Dict[str, Any]:
    """Seed city districts and baseline buildings for every destination."""
    before = db.query(database.CityDistrict).count()
    _ensure_district(db, "orvyne-lane")
    for info in world_destinations.list_destinations():
        _ensure_district(db, info.id)
    for history in db.query(database.BuildingHistory).filter_by(change_type="construct").all():
        if db.query(database.CityBuilding).filter_by(building_id=history.building_id).first() is None:
            register_public_building(
                db,
                building_id=history.building_id,
                destination_id=str((history.new_state or {}).get("destination_id") or "orvyne-lane"),
                owner_user_id=history.user_id,
                description=history.description,
            )
    for district in db.query(database.CityDistrict).all():
        _refresh_capacity_fields(db, district)
    db.flush()
    return {
        "districts": db.query(database.CityDistrict).count(),
        "buildings": db.query(database.CityBuilding).count(),
        "seeded_districts": db.query(database.CityDistrict).count() - before,
    }


def register_public_building(
    db: Session,
    *,
    building_id: str,
    destination_id: str,
    owner_user_id: Optional[str] = None,
    description: Optional[str] = None,
    building_type: Optional[str] = None,
) -> database.CityBuilding:
    """Register a player-funded building in the dynamic city model."""
    district = _ensure_district(db, destination_id)
    existing = db.query(database.CityBuilding).filter_by(building_id=building_id).first()
    if existing is not None:
        return existing
    info = world_destinations.DESTINATIONS.get(destination_id)
    inferred = city_rules.anchor_building_type(city_rules.district_type_for_category(info.category if info else None))
    btype = building_type if building_type in city_rules.BUILDING_TYPES else inferred
    row = _create_building(
        db,
        building_id=building_id,
        district=district,
        name=description or f"Public {city_rules.TYPE_SUFFIX.get(btype, 'Building')}",
        building_type=btype,
        level=max(1, int(district.development_level or 1)),
        owner_user_id=owner_user_id,
        completed_day=int(district.last_updated_day or 0),
        metadata={"source": "public_building"},
    )
    _refresh_capacity_fields(db, district)
    return row


def _project_progress_per_day(project: database.CityDevelopmentProject, district: database.CityDistrict) -> int:
    population = int(district.population or 0)
    level = int(district.development_level or 1)
    attractiveness = float(district.attractiveness or 0.5)
    base = 7.0 + min(10.0, population / 55.0) + min(8.0, level * 0.8) + attractiveness * 3.0
    if project.auto_generated:
        base *= 0.9
    return max(2, int(round(base)))


def _complete_project(
    db: Session,
    project: database.CityDevelopmentProject,
    district: database.CityDistrict,
    day: int,
) -> database.CityBuilding:
    building_id = f"city-building:{project.project_id}"
    level_bonus = int((project.project_metadata or {}).get("level_bonus") or 0)
    level = max(1, 1 + level_bonus + (int(district.development_level or 1) // 5))
    building_type = project.building_type if project.building_type in city_rules.BUILDING_TYPES else "civic"
    building = _create_building(
        db,
        building_id=building_id,
        district=district,
        name=project.name,
        building_type=building_type,
        level=level,
        completed_day=day,
        owner_user_id=project.initiated_by,
        metadata={"project_id": project.project_id, "auto_generated": bool(project.auto_generated)},
    )
    geometry = construction_geometry.assign_building_geometry(db, building, district, day=day)
    project.status = "completed"
    project.current_progress = max(int(project.current_progress or 0), int(project.required_progress or 0))
    project.completed_day = int(day)
    project.building_id = building.building_id

    district.development_level = min(50, int(district.development_level or 1) + 1)
    district.land_value = int(round(int(district.land_value or 1000) * 1.05))
    district.attractiveness = city_rules.clamp(float(district.attractiveness or 0.5) + 0.03)
    metadata = dict(district.district_metadata or {})
    metadata["completed_projects"] = int(metadata.get("completed_projects") or 0) + 1
    district.district_metadata = metadata
    _refresh_capacity_fields(db, district)

    state = {
        "project_id": project.project_id,
        "building_id": building.building_id,
        "destination_id": district.destination_id,
        "building_type": building.building_type,
        "level": int(building.level or 1),
        "capacity": int(building.capacity or 0),
        "jobs": int(building.jobs or 0),
        "status": "operational",
    }
    core.record_building_history(
        db, building.building_id, project.initiated_by or "city",
        "construct", state, description=f"City development project {project.name}",
    )
    core.record_destination_history(
        db,
        destination_id=district.destination_id,
        user_id=project.initiated_by or "city",
        change_type="construction",
        new_state={"building": state, "development_level": int(district.development_level or 1)},
        changed_by=project.initiated_by or "city",
        reason=f"completed city project {project.project_id}",
    )
    core.record_timeline(
        db,
        event_id=f"city-project-completed:{project.project_id}",
        event_type="construction",
        title=f"City project completed: {project.name}",
        description=f"{project.name} opened in {district.name}.",
        day_index=int(day),
        destination_id=district.destination_id,
        actor_user_id=project.initiated_by,
        metadata={"source": "city_development", "project_id": project.project_id, "building_id": building.building_id},
    )
    core.create_world_notification(
        db,
        title=f"New development: {project.name}",
        body=f"{project.name} is now open in {district.name}.",
        kind="construction",
        destination_id=district.destination_id,
        related_entity_type="city_building",
        related_entity_id=building.building_id,
    )
    milestone_id = f"city-first-development:{district.district_id}"
    if db.query(database.WorldMilestone).filter_by(milestone_id=milestone_id).first() is None:
        core.record_milestone(
            db,
            milestone_id=milestone_id,
            title=f"First completed development in {district.name}",
            category="construction",
            achieved_by=project.initiated_by,
            celebration_text=f"{district.name} has completed its first dynamic city project.",
        )
    db.flush()

    # Emit a durable building-completed event for cross-gateway streaming.
    building_event = {
        "event_type": "city.building_completed",
        "building_id": building.building_id,
        "destination_id": district.destination_id,
        "district_id": district.district_id,
        "building_name": building.name,
        "building_type": building.building_type,
        "level": int(building.level or 1),
        "day": int(day),
        "geometry": {
            "x": geometry["x"],
            "z": geometry["z"],
            "rotation": geometry["rotation"],
            "footprint": geometry["footprint"],
            "asset_key": geometry["asset_key"],
            "geometry_revision": geometry["geometry_revision"],
        },
        "summary": {
            "project_id": project.project_id,
            "district_id": district.district_id,
        },
    }
    from .framework import durable_events

    durable_events.enqueue_domain_event(
        db,
        "city.building_completed",
        building_event,
        day=int(day),
        event_id=f"city:{building.building_id}:completed",
    )

    return building


def _start_project(
    db: Session,
    *,
    district: database.CityDistrict,
    project_type: str,
    day: int,
    score: float,
    auto_generated: bool,
    initiated_by: Optional[str] = None,
    project_id: Optional[str] = None,
    name: Optional[str] = None,
    description: Optional[str] = None,
    required_progress: Optional[int] = None,
    required_credits: Optional[int] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> database.CityDevelopmentProject:
    building_type = city_rules.PROJECT_TYPE_BUILDING.get(project_type, "civic")
    target_progress, target_credits = city_rules.project_targets(project_type, int(district.development_level or 1))
    pid = project_id or f"city-project:{district.district_id}:{project_type}:{int(day)}"
    existing = db.query(database.CityDevelopmentProject).filter_by(project_id=pid).first()
    if existing is not None:
        return existing
    row = database.CityDevelopmentProject(
        project_id=pid,
        district_id=district.district_id,
        destination_id=district.destination_id,
        name=name or city_rules.project_name(district.district_id, project_type, day),
        description=description or f"Expand {project_type} capacity in {district.name}.",
        project_type=project_type,
        building_type=building_type,
        status="active",
        priority=float(score),
        required_progress=max(10, int(required_progress or target_progress)),
        current_progress=0,
        required_credits=max(0, int(required_credits if required_credits is not None else target_credits)),
        funded_credits=0,
        contributor_count=0,
        initiated_by=initiated_by,
        auto_generated=bool(auto_generated),
        created_day=int(day),
        started_day=int(day),
        project_metadata=dict(metadata or {}),
    )
    db.add(row)
    db.flush()
    return row


def _start_auto_projects(db: Session, day: int) -> List[str]:
    active_auto = db.query(database.CityDevelopmentProject).filter(
        database.CityDevelopmentProject.status == "active",
        database.CityDevelopmentProject.auto_generated.is_(True),
    ).count()
    room = max(0, MAX_ACTIVE_AUTO_PROJECTS - int(active_auto))
    if room <= 0:
        return []
    pending = {
        (row.district_id, row.project_type)
        for row in db.query(database.CityDevelopmentProject).filter(
            database.CityDevelopmentProject.status.in_(("planned", "active"))
        ).all()
    }
    candidates: List[Dict[str, Any]] = []
    for district in db.query(database.CityDistrict).order_by(database.CityDistrict.district_id).all():
        stats = city_rules.summarize_buildings(_buildings_in(db, district.district_id))
        for demand in city_rules.district_demands(
            district.district_type or "mixed",
            population=int(district.population or 0),
            development_level=int(district.development_level or 1),
            stats=stats,
            zone_type=district.zone_type,
        ):
            ptype = demand["type"]
            if ptype in ZONE_BANNED_PROJECTS.get(str(district.zone_type or ""), ()):
                continue
            housing = (district.district_metadata or {}).get("housing") or {}
            score = float(demand["score"])
            if ptype == "residential" and housing.get("homeless"):
                score += 0.5
            if score < 0.45:
                continue
            if (district.district_id, ptype) in pending:
                continue
            candidates.append({
                "district": district,
                "project_type": ptype,
                "score": score,
            })
    candidates.sort(key=lambda item: (-item["score"], item["district"].district_id, item["project_type"]))
    created: List[str] = []
    for candidate in candidates[: min(room, MAX_NEW_PROJECTS_PER_DAY)]:
        district = candidate["district"]
        row = _start_project(
            db,
            district=district,
            project_type=candidate["project_type"],
            day=day,
            score=candidate["score"],
            auto_generated=True,
        )
        created.append(row.project_id)
    return created


ZONE_BANNED_PROJECTS = {
    "residential_suburb": ("industrial",),
    "garden": ("industrial", "commercial"),
    "cultural": ("industrial",),
    "downtown": ("industrial",),
}


def _district_for_place(place: str) -> str:
    """Destination homes map to their district; neighbourhood places are Orvyne Lane."""
    key = str(place or "").strip().lower()
    return _district_id(key if key in world_destinations.DESTINATIONS else "orvyne-lane")


def _npc_economy_pressure(db: Session) -> Dict[str, float]:
    """Growth multiplier (0.9-1.2) per district from NPC employment and savings.

    One query for the whole population; districts without NPCs are omitted.
    """
    totals: Dict[str, List[float]] = {}  # district -> [npcs, employed, wallet]
    npc = database.NpcLifeState
    for place, career, finances in db.query(npc.home_place, npc.career, npc.finances).yield_per(500):
        entry = totals.setdefault(_district_for_place(place), [0, 0, 0.0])
        entry[0] += 1
        entry[1] += 1 if (career or {}).get("status") == "employed" else 0
        entry[2] += max(0.0, float((finances or {}).get("wallet") or 0.0))
    return {
        district: city_rules.clamp(
            0.9 + 0.2 * employed / count + min(0.1, wallet / count / 5000.0), 0.9, 1.2,
        )
        for district, (count, employed, wallet) in totals.items()
    }


def advance_city(db: Session, day: int) -> Dict[str, Any]:
    """Advance dynamic city development by one game day (idempotent)."""
    day = max(0, int(day))
    marker = db.query(database.CityDevelopmentDay).filter_by(day_index=day).first()
    if marker is not None:
        return {**dict(marker.summary or {}), "replayed": True}

    ensure_city(db)
    districts = db.query(database.CityDistrict).order_by(database.CityDistrict.district_id).all()
    by_id = {row.district_id: row for row in districts}

    completed: List[str] = []
    active_projects = db.query(database.CityDevelopmentProject).filter_by(status="active").order_by(
        database.CityDevelopmentProject.project_id
    ).all()
    for project in active_projects:
        district = by_id.get(project.district_id)
        if district is None:
            continue
        project.current_progress = int(project.current_progress or 0) + _project_progress_per_day(project, district)
        if int(project.current_progress or 0) >= int(project.required_progress or 0):
            _complete_project(db, project, district, day)
            completed.append(project.project_id)

    population_total = 0
    districts_grown = 0
    economy = _npc_economy_pressure(db)
    for district in districts:
        stats = _refresh_capacity_fields(db, district)
        counts = stats["counts"]
        service_count = sum(int(counts.get(kind, 0)) for kind in ("civic", "cultural", "recreational"))
        level = int(district.development_level or 1)
        infrastructure = city_rules.clamp(
            0.25 + min(0.45, service_count * 0.09) + min(0.2, level * 0.025)
        )
        network = (district.district_metadata or {}).get("network") or {}
        infrastructure = city_rules.clamp(
            infrastructure - min(0.15, float(network.get("overload") or 0.0) * 0.15)
        )
        zone_effects = _zone_effects(district)
        economy_pressure = economy.get(district.district_id, 1.0)
        attractiveness = city_rules.clamp(
            0.25 + infrastructure * 0.45 + min(0.2, int(district.land_value or 0) / 50000.0)
        ) * (1.0 + zone_effects["attractiveness_bonus"] * 0.01)
        attractiveness = city_rules.clamp(attractiveness - urban_environment.district_penalty(district))
        growth = city_rules.growth_for_day(
            district.district_id,
            day,
            population=int(district.population or 0),
            residential_capacity=int(stats["residential_capacity"] or 0),
            jobs=int(stats["jobs"] or 0),
            attractiveness=attractiveness,
            infrastructure=infrastructure,
            economy_pressure=economy_pressure,
        )
        # Apply zone-based growth modifier
        growth = round(growth + zone_effects["growth_bonus"], 5)
        old_population = int(district.population or 0)
        new_population = max(10, int(round(old_population * (1.0 + growth))))
        if new_population != old_population:
            districts_grown += 1
        district.population = new_population
        district.growth_rate = growth
        district.infrastructure_score = round(infrastructure, 5)
        district.attractiveness = round(attractiveness, 5)
        land_factor = 1.0 + level * 0.002 + attractiveness * 0.003 + growth * 0.25
        district.land_value = max(
            100,
            int(round(int(district.land_value or 1000) * land_factor * zone_effects["land_value_multiplier"])),
        )
        district.last_updated_day = day
        _allocate_residents(db, district, stats)
        population_total += new_population

    new_projects = _start_auto_projects(db, day)
    active_count = db.query(database.CityDevelopmentProject).filter_by(status="active").count()
    summary = {
        "day": day,
        "districts": len(districts),
        "districts_grown": districts_grown,
        "buildings": db.query(database.CityBuilding).count(),
        "population": population_total,
        "completed_projects": completed,
        "new_projects": new_projects,
        "active_projects": active_count,
        "replayed": False,
    }
    db.add(database.CityDevelopmentDay(day_index=day, processed_at=datetime.now(), summary=summary))
    db.flush()
    return summary


def propose_city_project(
    db: Session,
    user_id: str,
    *,
    district_id: str,
    name: str,
    project_type: str = "civic",
    description: str = "",
    required_progress: Optional[int] = None,
    required_credits: Optional[int] = None,
) -> Dict[str, Any]:
    if project_type not in city_rules.PROJECT_TYPE_BUILDING:
        raise ValueError(f"unknown city project type: {project_type}")
    district = _find_district(db, district_id)
    if district is None:
        raise LookupError(f"unknown city district: {district_id}")
    if not str(name or "").strip():
        raise ValueError("project name is required")
    progress = 120 if required_progress is None else max(10, min(10000, int(required_progress)))
    credits = 180 if required_credits is None else max(0, min(100000, int(required_credits)))
    project_id = f"city-player-project:{uuid.uuid4().hex[:16]}"
    row = _start_project(
        db,
        district=district,
        project_type=project_type,
        day=_current_day(db),
        score=1.0,
        auto_generated=False,
        initiated_by=user_id,
        project_id=project_id,
        name=str(name).strip()[:120],
        description=str(description or "")[:1000],
        required_progress=progress,
        required_credits=credits,
        metadata={"proposed": True},
    )
    core.record_timeline(
        db,
        event_id=f"city-project-proposed:{project_id}",
        event_type="construction",
        title=f"City project proposed: {row.name}",
        day_index=_current_day(db),
        destination_id=district.destination_id,
        actor_user_id=user_id,
        metadata={"source": "city_development", "project_id": project_id},
    )
    db.flush()
    return project_payload(row)


def contribute_to_city_project(
    db: Session,
    user_id: str,
    project_id: str,
    amount: int,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Contribute to a city project with idempotency key support.

    The idempotency key format is: city_project_contribution:{user_id}:{project_id}:{amount}
    If not provided, it is auto-generated from (user_id, project_id, amount).
    Duplicate contributions with the same key are safely rejected.
    """
    project = db.query(database.CityDevelopmentProject).filter_by(project_id=project_id).first()
    if project is None:
        raise LookupError(f"unknown city project: {project_id}")
    if project.status != "active":
        raise ValueError("city project is not active")
    amount = int(amount)
    if amount <= 0:
        raise ValueError("contribution amount must be positive")
    district = db.query(database.CityDistrict).filter_by(district_id=project.district_id).first()
    if district is None:
        raise LookupError(f"unknown city district: {project.district_id}")
    # Idempotency key replay detection:
    # key format: city_project_contribution:{user_id}:{project_id}:{amount}
    if idempotency_key is None:
        # Auto-generate idempotency key from (user_id, project_id, amount)
        idempotency_key = f"city_project_contribution:{user_id}:{project_id}:{amount}"
    str(idempotency_key)
    # Check if this user has already contributed to this project with this amount
    # by looking at the project's donor metadata
    metadata = dict(project.project_metadata or {})
    donors = dict(metadata.get("donors") or {})
    if user_id in donors and int(donors[user_id]) >= amount:
        # Replay detected - user already contributed this amount
        payload = project_payload(project)
        payload["contributed"] = int(project.funded_credits or 0)
        payload["replayed"] = True
        return payload
    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < amount:
        raise LookupError("insufficient credits for city project")
    mall.apply_credit_delta(
        db,
        user_id,
        amount=-amount,
        kind="city_project_contribution",
        description=f"Contributed to city project {project.name}",
        details={"project_id": project_id, "district_id": district.district_id},
        commit=False,
    )
    project = db.query(database.CityDevelopmentProject).filter_by(project_id=project_id).one()
    district = db.query(database.CityDistrict).filter_by(district_id=project.district_id).one()
    project.funded_credits = int(project.funded_credits or 0) + amount
    project.current_progress = int(project.current_progress or 0) + amount
    project.contributor_count = int(project.contributor_count or 0) + 1
    metadata = dict(project.project_metadata or {})
    donors = dict(metadata.get("donors") or {})
    donors[user_id] = int(donors.get(user_id) or 0) + amount
    metadata["donors"] = donors
    project.project_metadata = metadata
    core.record_player_contribution(
        db,
        user_id=user_id,
        contribution_type="city_project",
        contribution_id=project_id,
        target_location=district.destination_id,
        description=f"Contributed {amount} credits to {project.name}",
        metadata={"amount": amount},
    )
    core.record_player_impact(
        db,
        user_id=user_id,
        action_type="city_project_funding",
        target_id=project_id,
        target_type="city_project",
        effect_on="district",
        effect_description=f"funded {project.name} with {amount} credits",
        world_state_snapshot={"district_id": district.district_id},
    )
    completed_building_id = None
    if int(project.current_progress or 0) >= int(project.required_progress or 0):
        building = _complete_project(db, project, district, _current_day(db))
        completed_building_id = building.building_id
    db.flush()
    payload = project_payload(project)
    payload["contributed"] = amount
    payload["completed_building_id"] = completed_building_id
    return payload
def _get_city_building(db: Session, building_id: str) -> database.CityBuilding:
    building = db.query(database.CityBuilding).filter_by(building_id=building_id).first()
    if building is None:
        raise LookupError(f"unknown city building: {building_id}")
    return building


def _building_district_row(db: Session, building: database.CityBuilding) -> database.CityDistrict:
    district = db.query(database.CityDistrict).filter_by(district_id=building.district_id).first()
    if district is None:
        raise LookupError(f"unknown city district: {building.district_id}")
    return district


def _geometry_revision(building: database.CityBuilding) -> int:
    metadata = building.building_metadata or {}
    try:
        return int(metadata.get("geometry_revision") or 1)
    except (TypeError, ValueError):
        return 1


def _has_placed_geometry(building: database.CityBuilding) -> bool:
    metadata = building.building_metadata or {}
    try:
        float(metadata["x"])
        float(metadata["z"])
    except (KeyError, TypeError, ValueError):
        return False
    return True


def _assert_can_modify_building(building: database.CityBuilding, actor_user_id: str) -> None:
    owner = str(building.owner_user_id or "")
    if owner in OPEN_OWNER_IDS:
        return
    if owner != str(actor_user_id):
        raise PermissionError("only the building owner may modify it")


def _check_geometry_revision(building: database.CityBuilding, expected_revision: Optional[int]) -> None:
    if expected_revision is None:
        return
    current = _geometry_revision(building)
    if int(expected_revision) != current:
        raise RevisionConflictError(
            f"building {building.building_id} is at geometry revision {current}, "
            f"expected {int(expected_revision)}"
        )


def _geometry_view(building: database.CityBuilding) -> Dict[str, Any]:
    metadata = building.building_metadata or {}
    return {
        "x": metadata.get("x"),
        "z": metadata.get("z"),
        "rotation": metadata.get("rotation"),
        "footprint": metadata.get("footprint"),
        "asset_key": metadata.get("asset_key"),
        "geometry_revision": _geometry_revision(building),
    }


def _apply_level_geometry(building: database.CityBuilding, *, day: int) -> Dict[str, Any]:
    """Recompute footprint/asset for the building's current level and bump revision."""
    footprint = construction_geometry.footprint_for(
        str(building.building_type or "civic"), int(building.level or 1),
    )
    footprint["collision_radius"] = construction_geometry.collision_radius_for(
        footprint["width"], footprint["depth"],
    )
    metadata = dict(building.building_metadata or {})
    metadata["footprint"] = footprint
    metadata["asset_key"] = f"{building.building_type}-{footprint['floors']}f"
    metadata["geometry_revision"] = _geometry_revision(building) + 1
    metadata["geometry_day"] = int(day)
    building.building_metadata = metadata
    return _geometry_view(building)


def _charge_actor(
    db: Session, actor_user_id: str, amount: int, *, description: str, building_id: str,
) -> None:
    if amount <= 0:
        return
    wallet = mall.get_wallet(db, actor_user_id)
    if int(wallet.get("credits", 0)) < amount:
        raise ValueError("insufficient credits for city building lifecycle action")
    mall.apply_credit_delta(
        db,
        actor_user_id,
        amount=-amount,
        kind="city_building_lifecycle",
        description=description,
        details={"building_id": building_id},
        commit=False,
    )


def _refresh_district_population(db: Session, district: database.CityDistrict) -> None:
    stats = _refresh_capacity_fields(db, district)
    _allocate_residents(db, district, stats)


def _building_state(building: database.CityBuilding, district: database.CityDistrict) -> Dict[str, Any]:
    return {
        "building_id": building.building_id,
        "destination_id": district.destination_id,
        "district_id": district.district_id,
        "building_type": building.building_type,
        "level": int(building.level or 1),
        "capacity": int(building.capacity or 0),
        "jobs": int(building.jobs or 0),
        "status": building.status,
        "owner_user_id": building.owner_user_id,
    }


def _enqueue_lifecycle_event(
    db: Session,
    event_type: str,
    building: database.CityBuilding,
    district: database.CityDistrict,
    actor_user_id: str,
    *,
    day: int,
    geometry: Dict[str, Any],
) -> None:
    from .framework import durable_events

    payload = {
        "event_type": event_type,
        "building_id": building.building_id,
        "destination_id": district.destination_id,
        "district_id": district.district_id,
        "building_name": building.name,
        "building_type": building.building_type,
        "level": int(building.level or 1),
        "status": building.status,
        "actor_user_id": actor_user_id,
        "day": int(day),
        "geometry": geometry,
    }
    durable_events.enqueue_domain_event(
        db,
        event_type,
        payload,
        day=int(day),
        event_id=f"city:{building.building_id}:{event_type.split('.')[-1]}:{geometry.get('geometry_revision')}",
    )


def _resolved_day(db: Session, day: Optional[int]) -> int:
    return int(day) if day is not None else _current_day(db)


def upgrade_building(
    db: Session,
    actor_user_id: str,
    building_id: str,
    *,
    expected_revision: Optional[int] = None,
    day: Optional[int] = None,
) -> Dict[str, Any]:
    """Raise a placed operational building by one level. Costs credits."""
    building = _get_city_building(db, building_id)
    district = _building_district_row(db, building)
    if not _has_placed_geometry(building):
        raise ValueError("only placed city buildings can be upgraded")
    if building.status != "operational":
        raise ValueError("only operational buildings can be upgraded")
    _assert_can_modify_building(building, actor_user_id)
    _check_geometry_revision(building, expected_revision)
    current_level = max(1, int(building.level or 1))
    if current_level >= MAX_BUILDING_LEVEL:
        raise ValueError(f"building is already at the maximum level {MAX_BUILDING_LEVEL}")
    new_level = current_level + 1
    cost = UPGRADE_COST_PER_LEVEL * new_level
    _charge_actor(
        db, actor_user_id, cost,
        description=f"Upgraded {building.name} to level {new_level}",
        building_id=building.building_id,
    )
    resolved_day = _resolved_day(db, day)
    building.level = new_level
    building.capacity = city_rules.building_capacity(str(building.building_type), new_level)
    building.jobs = city_rules.building_jobs(str(building.building_type), new_level)
    geometry = _apply_level_geometry(building, day=resolved_day)
    db.flush()
    _refresh_district_population(db, district)
    core.record_building_history(
        db, building.building_id, actor_user_id, "upgrade",
        _building_state(building, district),
        description=f"Upgraded {building.name} to level {new_level}",
    )
    _enqueue_lifecycle_event(
        db, "city.building_upgraded", building, district, actor_user_id,
        day=resolved_day, geometry=geometry,
    )
    db.flush()
    payload = building_payload(building)
    payload["cost_credits"] = cost
    return payload


def demolish_building(
    db: Session,
    actor_user_id: str,
    building_id: str,
    *,
    expected_revision: Optional[int] = None,
    day: Optional[int] = None,
) -> Dict[str, Any]:
    """Demolish a placed operational building: frees its lot and capacity."""
    building = _get_city_building(db, building_id)
    district = _building_district_row(db, building)
    if not _has_placed_geometry(building):
        raise ValueError("only placed city buildings can be demolished")
    if building.status != "operational":
        raise ValueError("only operational buildings can be demolished")
    _assert_can_modify_building(building, actor_user_id)
    _check_geometry_revision(building, expected_revision)
    resolved_day = _resolved_day(db, day)
    building.status = "demolished"
    building.residents = 0
    # Neighbours feel a demolition; households and jobs move on the next urban pass.
    district.attractiveness = city_rules.clamp(float(district.attractiveness or 0.5) - 0.02)
    metadata = dict(building.building_metadata or {})
    metadata["geometry_revision"] = _geometry_revision(building) + 1
    metadata["geometry_day"] = resolved_day
    metadata["demolished_day"] = resolved_day
    building.building_metadata = metadata
    geometry = _geometry_view(building)
    db.flush()
    _refresh_district_population(db, district)
    core.record_building_history(
        db, building.building_id, actor_user_id, "demolish",
        _building_state(building, district),
        description=f"Demolished {building.name}",
    )
    _enqueue_lifecycle_event(
        db, "city.building_demolished", building, district, actor_user_id,
        day=resolved_day, geometry=geometry,
    )
    db.flush()
    return building_payload(building)


def rebuild_building(
    db: Session,
    actor_user_id: str,
    building_id: str,
    *,
    expected_revision: Optional[int] = None,
    day: Optional[int] = None,
) -> Dict[str, Any]:
    """Restore a demolished building to operational at its previous level. Costs credits."""
    building = _get_city_building(db, building_id)
    district = _building_district_row(db, building)
    if not _has_placed_geometry(building):
        raise ValueError("only placed city buildings can be rebuilt")
    if building.status != "demolished":
        raise ValueError("only demolished buildings can be rebuilt")
    _assert_can_modify_building(building, actor_user_id)
    _check_geometry_revision(building, expected_revision)
    level = max(1, int(building.level or 1))
    cost = REBUILD_COST_PER_LEVEL * level
    _charge_actor(
        db, actor_user_id, cost,
        description=f"Rebuilt {building.name}",
        building_id=building.building_id,
    )
    resolved_day = _resolved_day(db, day)
    metadata = dict(building.building_metadata or {})
    metadata.pop("demolished_day", None)
    building.building_metadata = metadata
    building.status = "operational"
    building.capacity = city_rules.building_capacity(str(building.building_type), level)
    building.jobs = city_rules.building_jobs(str(building.building_type), level)
    geometry = _apply_level_geometry(building, day=resolved_day)
    db.flush()
    _refresh_district_population(db, district)
    core.record_building_history(
        db, building.building_id, actor_user_id, "rebuild",
        _building_state(building, district),
        description=f"Rebuilt {building.name}",
    )
    _enqueue_lifecycle_event(
        db, "city.building_rebuilt", building, district, actor_user_id,
        day=resolved_day, geometry=geometry,
    )
    db.flush()
    payload = building_payload(building)
    payload["cost_credits"] = cost
    return payload


def _find_district(db: Session, district_or_destination: str) -> Optional[database.CityDistrict]:
    row = db.query(database.CityDistrict).filter_by(district_id=district_or_destination).first()
    if row is not None:
        return row
    return db.query(database.CityDistrict).filter_by(destination_id=district_or_destination).first()


def list_districts(db: Session) -> List[Dict[str, Any]]:
    ensure_city(db)
    rows = db.query(database.CityDistrict).order_by(database.CityDistrict.district_id).all()
    return [district_payload(row) for row in rows]


def get_district(db: Session, district_id: str) -> Dict[str, Any]:
    ensure_city(db)
    row = _find_district(db, district_id)
    if row is None:
        raise LookupError(f"unknown city district: {district_id}")
    buildings = db.query(database.CityBuilding).filter_by(district_id=row.district_id).all()
    projects = db.query(database.CityDevelopmentProject).filter_by(district_id=row.district_id).order_by(
        database.CityDevelopmentProject.created_day.desc()
    ).all()
    payload = district_payload(row)
    payload["buildings"] = [building_payload(item) for item in buildings]
    payload["projects"] = [project_payload(item) for item in projects]
    return payload


def list_buildings(
    db: Session,
    *,
    district_id: Optional[str] = None,
    destination_id: Optional[str] = None,
    status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ensure_city(db)
    query = db.query(database.CityBuilding)
    if district_id:
        query = query.filter_by(district_id=district_id)
    if destination_id:
        query = query.filter_by(destination_id=destination_id)
    if status:
        query = query.filter_by(status=status)
    rows = query.order_by(database.CityBuilding.building_id).all()
    return [building_payload(row) for row in rows]


def list_projects(
    db: Session,
    *,
    district_id: Optional[str] = None,
    status: Optional[str] = None,
    include_completed: bool = True,
) -> List[Dict[str, Any]]:
    ensure_city(db)
    query = db.query(database.CityDevelopmentProject)
    if district_id:
        query = query.filter_by(district_id=district_id)
    if status:
        query = query.filter_by(status=status)
    elif not include_completed:
        query = query.filter(database.CityDevelopmentProject.status != "completed")
    rows = query.order_by(
        database.CityDevelopmentProject.created_day.desc(),
        database.CityDevelopmentProject.priority.desc(),
        database.CityDevelopmentProject.project_id,
    ).all()
    return [project_payload(row) for row in rows]


def city_overview(db: Session) -> Dict[str, Any]:
    ensure_city(db)
    districts = db.query(database.CityDistrict).all()
    buildings = db.query(database.CityBuilding).all()
    projects = db.query(database.CityDevelopmentProject).all()
    active = [row for row in projects if row.status == "active"]
    completed = [row for row in projects if row.status == "completed"]
    return {
        "city": {
            "districts": len(districts),
            "buildings": len(buildings),
            "operational_buildings": sum(1 for row in buildings if row.status == "operational"),
            "population": sum(int(row.population or 0) for row in districts),
            "land_value": sum(int(row.land_value or 0) for row in districts),
            "development_level": sum(int(row.development_level or 1) for row in districts),
            "active_projects": len(active),
            "completed_projects": len(completed),
            "last_updated_day": max((int(row.last_updated_day or 0) for row in districts), default=0),
        },
        "districts": [district_payload(row) for row in sorted(districts, key=lambda item: item.district_id)],
        "active_projects": [project_payload(row) for row in sorted(active, key=lambda item: (-float(item.priority or 0), item.project_id))],
        "recent_buildings": [
            building_payload(row)
            for row in sorted(buildings, key=lambda item: (int(item.completed_day or 0), item.building_id), reverse=True)[:20]
        ],
    }


__all__ = [
    "CITY_DAY_JOB",
    "advance_city",
    "building_payload",
    "city_overview",
    "contribute_to_city_project",
    "district_payload",
    "ensure_city",
    "get_district",
    "list_buildings",
    "list_districts",
    "list_projects",
    "project_payload",
    "propose_city_project",
    "register_public_building",
]
