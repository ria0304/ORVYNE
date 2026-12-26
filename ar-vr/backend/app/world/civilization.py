"""Autonomous civilization simulation (Phase 5 foundation).

Connects population/families/city development into a daily, idempotent
civilization snapshot with deep behavioral and economic consequences:
- interconnected economic relationships between districts
- population migration driven by housing/job market signals
- governance decisions with persistent consequences
- housing market dynamics (rent, construction, vacancy)
- job market dynamics (wages, employment, unemployment)
- district interdependencies and cascading pressure effects
- long-term community development metrics
"""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from .. import database
from ..npc import autonomous as npc_autonomous
from ..npc import families as npc_families
from . import city_development
from .living import core

# Infrastructure tracking
ELECTRICITY_AVAILABLE = "electricity_available"
WATER_AVAILABLE = "water_available"
PUBLIC_SERVICE_CAPACITY = "public_service_capacity"
ENVIRONMENTAL_QUALITY = "environmental_quality"
POLUTION_LEVEL = "pollution_level"
SEASON = "season"

CIVILIZATION_DAY_JOB = "world_civilization_day"


def _record_historical_event(db: Session, day: int, event_type: str, detail: Dict[str, Any]) -> None:
    """Record a historical event for timeline querying.

    Event types: demographic, economic, infrastructure, environmental,
    construction, family, migration, population, district_change.
    """
    row = database.CivilizationHistory(
        day_index=int(day),
        event_type=event_type,
        detail=detail,
    )
    db.add(row)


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
    household_counts: Dict[str, int] = {}
    for _member, family in members:
        district_id = str(family.district_id or "")
        if district_id:
            counts[district_id] = counts.get(district_id, 0) + 1
            # Track households (family units) per district
            household_key = district_id + ":households"
            household_counts[household_key] = household_counts.get(household_key, 0) + 1
    # Return both population and household counts
    result = dict(counts)
    result["_households"] = household_counts
    return result


def _compute_economic_signals(db: Session, day: int) -> Dict[str, Dict[str, Any]]:
    """Compute district-level economic signals: demand, supply, wages, vacancy rates."""
    signals: Dict[str, Dict[str, Any]] = {}
    for district in db.query(database.CityDistrict).order_by(database.CityDistrict.district_id.asc()).all():
        dist_id = district.district_id
        population = int(district.population or 0)
        residential_capacity = int(district.residential_capacity or 0)
        commercial_capacity = int(district.commercial_capacity or 0)

        housing_supply = max(0, residential_capacity - population)
        housing_demand = max(0, population - residential_capacity)
        jobs_supply = max(0, commercial_capacity * 2 - population)
        jobs_demand = max(0, population - commercial_capacity * 2)

        # Wage pressure: excess demand for jobs pushes wages up
        wage_pressure = jobs_demand / max(1, commercial_capacity) if commercial_capacity > 0 else 0.0

        # Vacancy rates
        residential_vacancy = (residential_capacity > 0 and housing_supply / residential_capacity) or 0.0
        commercial_vacancy = (commercial_capacity > 0 and jobs_supply / commercial_capacity) or 0.0

        # Average wage signal for the district
        avg_wage = round(1000.0 * (1.0 + wage_pressure * 0.5), 2)

        signals[dist_id] = {
            "population": population,
            "residential_capacity": residential_capacity,
            "commercial_capacity": commercial_capacity,
            "housing_supply": housing_supply,
            "housing_demand": housing_demand,
            "jobs_supply": jobs_supply,
            "jobs_demand": jobs_demand,
            "wage_pressure": round(wage_pressure, 4),
            "immigration_rate": round(max(0.0, 0.02 - float(district.land_value or 0.0) * 0.001 - housing_demand / max(1, residential_capacity) * 0.01), 4),
            "emigration_rate": round(max(0.0, float(district.land_value or 0.0) * 0.002 + housing_demand / max(1, residential_capacity) * 0.02), 4),
            "residential_vacancy_rate": round(residential_vacancy, 4),
            "commercial_vacancy_rate": round(commercial_vacancy, 4),
            "avg_wage": avg_wage,
        }
    return signals


def _compute_migration_signals(db: Session, day: int, economic_signals: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Compute net migration flows between districts based on economic signals."""
    migration: Dict[str, Dict[str, Any]] = {}
    district_ids = list(economic_signals.keys())

    for i, dist_id_a in enumerate(district_ids):
        for dist_id_b in district_ids[i + 1:]:
            signal_a = economic_signals[dist_id_a]
            signal_b = economic_signals[dist_id_b]

            # People migrate from high-pressure to low-pressure areas
            pressure_a = signal_a["housing_demand"] + signal_a["jobs_demand"]
            pressure_b = signal_b["housing_demand"] + signal_b["jobs_demand"]

            net_flow = 0
            direction = None

            if pressure_a > pressure_b * 1.5:
                # Excess pressure in A drives migration TO B
                net_flow = min(signal_a["housing_demand"], signal_b["housing_supply"], signal_a["jobs_demand"], signal_b["jobs_supply"]) // 10
                direction = "A->B"
            elif pressure_b > pressure_a * 1.5:
                # Excess pressure in B drives migration TO A
                net_flow = min(signal_b["housing_demand"], signal_a["housing_supply"], signal_b["jobs_demand"], signal_a["jobs_supply"]) // 10
                direction = "B->A"

            if net_flow > 0:
                migration[f"{dist_id_a}_{dist_id_b}"] = {
                    "net_flow": net_flow,
                    "direction": direction,
                    "pressure_source": "high_housing_or_jobs_gap",
                }

    return migration


def _sync_city_population(db: Session, *, day: int) -> List[Dict[str, Any]]:
    city_development.ensure_city(db)
    counts = _district_population(db)
    economic_signals = _compute_economic_signals(db, day)
    migration = _compute_migration_signals(db, day, economic_signals)
    changes: List[Dict[str, Any]] = []
    for district in db.query(database.CityDistrict).order_by(database.CityDistrict.district_id.asc()).all():
        if district.district_id not in counts:
            continue
        target = int(counts[district.district_id])
        old = int(district.population or 0)
        if target == old and not migration.get(f"{district.district_id}_*"):
            continue
        district.population = target
        # Economic pressure influences attractiveness/growth.
        economic = economic_signals.get(district.district_id, {})
        residential_gap = max(0, target - int(district.residential_capacity or 0))
        jobs_gap = max(0, target - int(district.commercial_capacity or 0) * 2)
        pressure = residential_gap + jobs_gap

        if pressure > 0:
            # Attractiveness decreases with pressure
            district.attractiveness = max(0.05, round(float(district.attractiveness or 0.5) - min(0.1, pressure * 0.003), 4))
            district.growth_rate = max(-0.05, round(float(district.growth_rate or 0.0) - min(0.03, pressure * 0.0005), 5))
        else:
            district.attractiveness = min(1.0, round(float(district.attractiveness or 0.5) + 0.015, 4))
            district.growth_rate = min(0.2, round(float(district.growth_rate or 0.0) + 0.003, 5))

        # Apply migration flows
        applied_migration = 0
        for key, migration_data in migration.items():
            src_id, dst_id = key.split("_", 1)
            if dst_id == district.district_id and migration_data["direction"].endswith(f"->{district.district_id}"):
                applied_migration += migration_data["net_flow"]
            elif src_id == district.district_id and migration_data["direction"].startswith(f"{district.district_id}->"):
                applied_migration -= migration_data["net_flow"]

        # Adjust population by applied migration
        if applied_migration != 0:
            district.population = max(0, district.population + applied_migration)

        district.last_updated_day = int(day)
        changes.append({
            "district_id": district.district_id,
            "destination_id": district.destination_id,
            "population_before": old,
            "population_after": max(0, target + applied_migration),
            "housing_gap": residential_gap,
            "jobs_gap": jobs_gap,
            "migration_applied": applied_migration,
            "economic_signals": {k: v for k, v in economic.items()},
        })
    db.flush()
    return changes


def civilization_overview(db: Session) -> Dict[str, Any]:
    city = city_development.city_overview(db)
    families = npc_families.family_overview(db)
    society = npc_autonomous.society_overview(db, limit=10)
    districts = city.get("districts") or []
    economic_signals = _compute_economic_signals(db, day=0)
    housing_gap = sum(max(0, int(d.get("population") or 0) - int(d.get("residential_capacity") or 0)) for d in districts)
    jobs_gap = sum(max(0, int(d.get("population") or 0) - int(d.get("commercial_capacity") or 0) * 2) for d in districts)
    pressure = {
        "housing_gap": housing_gap,
        "jobs_gap": jobs_gap,
        "districts_under_pressure": sum(
            1 for d in districts
            if int(d.get("population") or 0) > int(d.get("residential_capacity") or 0)
            or int(d.get("population") or 0) > int(d.get("commercial_capacity") or 0) * 2
        ),
    }
    district_details = {}
    for d in districts:
        if not isinstance(d, dict):
            d = city_development.district_payload(d)
        sid = str(d.get("district_id") or "")
        sig = economic_signals.get(sid, {})
        district_details[sid] = {
            "population": int(d.get("population") or 0),
            "attractiveness": float(d.get("attractiveness") or 0.5),
            "growth_rate": float(d.get("growth_rate") or 0.0),
            "housing_vacancy_rate": sig.get("residential_vacancy_rate", 0.0),
            "jobs_vacancy_rate": sig.get("commercial_vacancy_rate", 0.0),
            "avg_wage": sig.get("avg_wage", 1000.0),
        }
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
        "pressure": pressure,
        "district_economic_details": district_details,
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
    _metric(db, day=day, key="economic_activity", value=int(sum(sig.get("avg_wage", 1000.0) for sig in overview.get("district_economic_details", {}).values())), details=overview.get("district_economic_details", {}))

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
