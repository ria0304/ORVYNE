"""District infrastructure capacity and traffic load."""
from __future__ import annotations

from typing import Any, Dict

from .common import districts, operational_buildings, set_meta

ZONE_TRAFFIC = {"downtown": 1.3, "industrial": 1.2, "residential_suburb": 0.8, "garden": 0.7}


def advance_infrastructure(db: Any, *, day: int, limit: int) -> Dict[str, Any]:
    by_district: Dict[str, list] = {}
    for building in operational_buildings(db):
        by_district.setdefault(building.district_id, []).append(building)
    overloaded = []
    for district in districts(db)[:limit]:
        local = by_district.get(district.district_id, [])
        level = int(district.development_level or 1)
        civic = sum(1 for b in local if b.building_type == "civic")
        roads = 4 + len(local) // 2 + level // 2
        network = {
            "road_segments": roads,
            "intersections": max(1, roads // 3),
            "crossings": max(1, roads // 2),
            "transit_stops": 1 + level // 4 + civic,
            "utility_capacity": 300 + 120 * level + 150 * civic,
        }
        users = int(district.population or 0) + sum(int(b.jobs or 0) for b in local)
        road_capacity = roads * 60 + network["transit_stops"] * 80
        network["traffic_load"] = round(
            users * ZONE_TRAFFIC.get(str(district.zone_type or ""), 1.0) / road_capacity, 3)
        network["utility_load"] = round(int(district.population or 0) / network["utility_capacity"], 3)
        network["overload"] = round(
            max(0.0, max(network["traffic_load"], network["utility_load"]) - 1.0), 3)
        if network["overload"]:
            overloaded.append(district.district_id)
        set_meta(district, "district_metadata", "network", network)
    db.flush()
    return {"overloaded": overloaded, "day": day}
