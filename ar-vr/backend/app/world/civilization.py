"""Autonomous civilization simulation (Phase 5 foundation).

Connects population/families/city development into a daily, idempotent
civilization snapshot and applies lightweight autonomous pressure:
- demographics and household pressure
- housing/jobs pressure signals
- district population sync from active NPC households
- city growth pressure hooks
"""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from .. import database
from ..npc import autonomous as npc_autonomous
from ..npc import families as npc_families
from . import city_development
from .living import core

CIVILIZATION_DAY_JOB = "world_civilization_day"


def _metric(db: Session, *, day: int, key: str, value: int, details: Dict[str, Any]) -> None:
    row = database.CivilizationMetric(day_index=int(day), metric_key=str(key), value=int(value), details=details)
    db.add(row)


def _district_population(db: Session) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    members = (
        db.query(database.NpcFamilyMember, database.NpcFamily)
        .join(database.NpcFamily, database.NpcFamily.family_id == database.NpcFamilyMember.family_id)
        .filter(database.NpcFamilyMember.status == "active")
        .all()
    )
    for _member, family in members:
        district_id = str(family.district_id or "")
        if district_id:
            counts[district_id] = counts.get(district_id, 0) + 1
    return counts


def _sync_city_population(db: Session, *, day: int) -> List[Dict[str, Any]]:
    city_development.ensure_city(db)
    counts = _district_population(db)
    changes: List[Dict[str, Any]] = []
    for district in db.query(database.CityDistrict).order_by(database.CityDistrict.district_id.asc()).all():
        if district.district_id not in counts:
            continue
        target = int(counts[district.district_id])
        old = int(district.population or 0)
        if target == old:
            continue
        district.population = target
        # Pressure influences attractiveness/growth modestly and deterministically.
        residential_gap = max(0, target - int(district.residential_capacity or 0))
        jobs_gap = max(0, target - int(district.commercial_capacity or 0) * 2)
        pressure = residential_gap + jobs_gap
        if pressure > 0:
            district.attractiveness = max(0.05, round(float(district.attractiveness or 0.5) - min(0.08, pressure * 0.002), 4))
            district.growth_rate = max(-0.05, round(float(district.growth_rate or 0.0) - min(0.02, pressure * 0.0005), 5))
        else:
            district.attractiveness = min(1.0, round(float(district.attractiveness or 0.5) + 0.01, 4))
            district.growth_rate = min(0.15, round(float(district.growth_rate or 0.0) + 0.002, 5))
        district.last_updated_day = int(day)
        changes.append({
            "district_id": district.district_id,
            "destination_id": district.destination_id,
            "population_before": old,
            "population_after": target,
            "housing_gap": residential_gap,
            "jobs_gap": jobs_gap,
        })
    db.flush()
    return changes


def civilization_overview(db: Session) -> Dict[str, Any]:
    city = city_development.city_overview(db)
    families = npc_families.family_overview(db)
    society = npc_autonomous.society_overview(db, limit=10)
    districts = city.get("districts") or []
    housing_gap = sum(max(0, int(d.get("population") or 0) - int(d.get("residential_capacity") or 0)) for d in districts)
    jobs_gap = sum(max(0, int(d.get("population") or 0) - int(d.get("commercial_capacity") or 0) * 2) for d in districts)
    return {
        "city": city.get("city") or {},
        "families": families.get("world") or {},
        "society": {
            "population": society.get("population", 0),
            "relationships": society.get("relationships", 0),
            "friendships": society.get("friendships", 0),
            "conflicts": society.get("conflicts", 0),
            "romance_bonds": society.get("romance_bonds", 0),
        },
        "pressure": {
            "housing_gap": housing_gap,
            "jobs_gap": jobs_gap,
            "districts_under_pressure": sum(1 for d in districts if int(d.get("population") or 0) > int(d.get("residential_capacity") or 0)),
        },
        "recent_society_events": society.get("recent_events") or [],
    }


def advance_civilization(db: Session, day: int) -> Dict[str, Any]:
    day = max(0, int(day))
    existing = db.query(database.CivilizationDay).filter_by(day_index=day).first()
    if existing is not None:
        return {"day": day, "replayed": True, **dict(existing.summary or {})}

    city_development.ensure_city(db)
    families = npc_families.ensure_families(db)
    population_changes = _sync_city_population(db, day=day)
    overview = civilization_overview(db)

    summary = {
        "day": day,
        "families": {
            "families": int(families.get("families") or 0),
            "members": int(families.get("members") or 0),
        },
        "population_changes": population_changes,
        "pressure": overview["pressure"],
        "society": overview["society"],
    }

    _metric(db, day=day, key="population", value=int(overview["families"].get("members") or 0), details=overview["families"])
    _metric(db, day=day, key="housing_gap", value=int(overview["pressure"]["housing_gap"]), details=overview["pressure"])
    _metric(db, day=day, key="jobs_gap", value=int(overview["pressure"]["jobs_gap"]), details=overview["pressure"])

    if population_changes:
        core.record_timeline(
            db,
            event_id=f"civilization:{day}:population-sync",
            event_type="civilization",
            title="Civilization population shifted",
            description=f"Population changed across {len(population_changes)} district(s) on day {day}.",
            day_index=day,
            metadata={"changes": population_changes[:20]},
        )
    db.add(database.CivilizationDay(day_index=day, summary=summary))
    db.flush()
    return {"day": day, "replayed": False, **summary}


__all__ = ["CIVILIZATION_DAY_JOB", "advance_civilization", "civilization_overview"]
