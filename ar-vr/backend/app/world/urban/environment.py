"""Persistent pollution, cleanliness and building wear."""
from __future__ import annotations

from typing import Any, Dict

from .common import districts, operational_buildings, set_meta

WEAR = {"rain": 0.002, "storm": 0.008, "snow": 0.005}


def advance_environment(db: Any, *, day: int, limit: int, weather: str = "clear") -> Dict[str, Any]:
    by_district: Dict[str, list] = {}
    for building in operational_buildings(db):
        by_district.setdefault(building.district_id, []).append(building)
    for district in districts(db)[:limit]:
        meta = district.district_metadata or {}
        old = meta.get("environment") or {}
        if old.get("day") == day:
            continue
        local = by_district.get(district.district_id, [])
        industrial = sum(1 for b in local if b.building_type == "industrial")
        green = sum(1 for b in local if b.building_type == "recreational")
        services = sum(1 for b in local if b.building_type == "civic")
        traffic = float((meta.get("network") or {}).get("traffic_load") or 0.0)
        source = min(1.0, max(0.0, 0.1 * industrial + 0.25 * traffic - 0.08 * green))
        if weather in ("rain", "storm"):
            source *= 0.7
        # Inertia: conditions drift toward today's sources instead of jumping.
        pollution = 0.8 * float(old.get("pollution", source)) + 0.2 * source
        cleanliness = min(1.0, max(0.0, 1.0 - pollution - 0.05 * traffic + 0.05 * services))
        set_meta(district, "district_metadata", "environment", {
            "day": day, "pollution": round(pollution, 4), "cleanliness": round(cleanliness, 4),
        })
        repair = 0.003 if services else 0.0005
        for building in local:
            wear = WEAR.get(weather, 0.001)
            condition = float(1.0 if building.condition is None else building.condition)
            building.condition = round(min(1.0, max(0.2, condition - wear + repair)), 4)
    db.flush()
    return {"weather": weather}


def district_penalty(district: Any) -> float:
    """Attractiveness lost to pollution, homelessness and failing businesses."""
    meta = district.district_metadata or {}
    pollution = float((meta.get("environment") or {}).get("pollution") or 0.0)
    homeless = int((meta.get("housing") or {}).get("homeless") or 0)
    health = float(meta.get("business_health", 1.0))
    share = homeless / max(1, int(district.population or 1))
    return min(0.25, 0.1 * pollution + 0.3 * share + 0.05 * (1.0 - health))
