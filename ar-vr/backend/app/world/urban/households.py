"""NPC households in real buildings: vacancy, rent, relocation and employment."""
from __future__ import annotations

from typing import Any, Dict

from ... import database
from ...npc import society as npc_society
from .common import HOUSING_TYPES, districts, operational_buildings, set_meta

OVERCROWD_LIMIT = 1.25
RENT_SHARE = 0.45  # of daily salary


def _market_rent(district: Any, building: Any) -> float:
    land = int(district.land_value or 1000)
    return round(6.0 + land / 200.0 + int(building.level or 1), 2)


def _affordable(state: Any, rent: float) -> bool:
    career, finances = state.career or {}, state.finances or {}
    income = float(career.get("salary_per_day") or 0.0) + float(finances.get("pension_per_day") or 0.0)
    cushion = (float(finances.get("wallet") or 0.0) + float(finances.get("savings") or 0.0)) / 30.0
    return rent <= income * RENT_SHARE + cushion


def _district_of(place: str, known: Dict[str, Any]) -> str:
    direct = f"district:{str(place or '').strip().lower()}"
    return direct if direct in known else "district:orvyne-lane"


def advance_households(db: Any, *, day: int, limit: int) -> Dict[str, Any]:
    model = database.NpcLifeState
    known = {d.district_id: d for d in districts(db)}
    buildings = {b.building_id: b for b in operational_buildings(db)}
    homes = [b for b in buildings.values() if b.building_type in HOUSING_TYPES and (b.capacity or 0) > 0]

    occupancy: Dict[str, int] = {}
    staffed: Dict[str, int] = {}
    for housing, career in db.query(model.housing, model.career).yield_per(500):
        home = (housing or {}).get("building_id")
        work = (career or {}).get("employer_id")
        if home in buildings:
            occupancy[home] = occupancy.get(home, 0) + 1
        if work in buildings:
            staffed[work] = staffed.get(work, 0) + 1

    # Rotate through the population so each NPC is revisited.
    anchor = known.get("district:orvyne-lane")
    cursor = int((anchor.district_metadata or {}).get("household_cursor") or 0) if anchor else 0
    rows = db.query(model).filter(model.id > cursor).order_by(model.id).limit(limit).all()
    if len(rows) < limit:
        seen = {r.id for r in rows}
        rows += [r for r in db.query(model).order_by(model.id).limit(limit - len(rows)) if r.id not in seen]

    moved = homeless = overcrowded = hired = 0
    for state in rows:
        npc_society.ensure_society(state)
        district_id = _district_of(state.home_place, known)
        housing = dict(state.housing or {})
        current = buildings.get(housing.get("building_id"))
        if current is not None:
            rent = _market_rent(known.get(current.district_id, anchor), current)
            if not _affordable(state, rent):
                occupancy[current.building_id] -= 1
                current = None
        if current is None:
            choices = []
            for b in homes:
                used, capacity = occupancy.get(b.building_id, 0), int(b.capacity)
                rent = _market_rent(known.get(b.district_id, anchor), b)
                if used + 1 <= capacity * OVERCROWD_LIMIT and _affordable(state, rent):
                    # Prefer free space, then the home district, then lower rent.
                    choices.append((used >= capacity, b.district_id != district_id, rent, b.building_id))
            if choices:
                current = buildings[min(choices)[3]]
                occupancy[current.building_id] = occupancy.get(current.building_id, 0) + 1
                housing["moved_in_day"] = day
                moved += 1
        housing["building_id"] = current.building_id if current is not None else None
        housing["homeless"] = current is None
        housing["market_rent"] = (
            _market_rent(known.get(current.district_id, anchor), current) if current is not None else 0.0
        )
        housing["overcrowded"] = bool(
            current is not None and occupancy.get(current.building_id, 0) > int(current.capacity))
        homeless += int(current is None)
        overcrowded += int(housing["overcrowded"])
        state.housing = housing

        career = dict(state.career or {})
        employer = career.get("employer_id")
        # Only manage city-building jobs; NPC-run enterprises keep their own ids.
        stale = str(employer or "").startswith("city-building:") and employer not in buildings
        if career.get("status") == "employed" and (not employer or stale):
            openings = [
                (b.district_id != district_id, b.building_id) for b in buildings.values()
                if b.building_id.startswith("city-building:")
                and staffed.get(b.building_id, 0) < int(b.jobs or 0)
            ]
            career["employer_id"] = min(openings)[1] if openings else None
            if openings:
                staffed[career["employer_id"]] = staffed.get(career["employer_id"], 0) + 1
                hired += 1
            state.career = career
    if anchor is not None and rows:
        set_meta(anchor, "district_metadata", "household_cursor", rows[-1].id)

    for b in buildings.values():
        if b.building_type in HOUSING_TYPES:
            set_meta(b, "building_metadata", "npc_residents", occupancy.get(b.building_id, 0))
        set_meta(b, "building_metadata", "npc_employees", staffed.get(b.building_id, 0))
    db.flush()
    _update_districts(db, known, buildings, occupancy)
    return {"processed": len(rows), "moved": moved, "homeless": homeless,
            "overcrowded": overcrowded, "hired": hired}


def _update_districts(db: Any, known: Dict[str, Any], buildings: Dict[str, Any],
                      occupancy: Dict[str, int]) -> None:
    model = database.NpcLifeState
    homeless: Dict[str, int] = {}
    for place, housing in db.query(model.home_place, model.housing).yield_per(500):
        if (housing or {}).get("homeless"):
            key = _district_of(place, known)
            homeless[key] = homeless.get(key, 0) + 1
    for district_id, district in known.items():
        local = [b for b in buildings.values()
                 if b.district_id == district_id and b.building_type in HOUSING_TYPES]
        housed = sum(occupancy.get(b.building_id, 0) for b in local)
        capacity = sum(int(b.capacity or 0) for b in local)
        set_meta(district, "district_metadata", "housing", {
            "npc_residents": housed, "capacity": capacity,
            "vacancies": max(0, capacity - housed), "homeless": homeless.get(district_id, 0),
        })
        # The abstract population can never be smaller than the people living there.
        district.population = max(int(district.population or 0), housed)
