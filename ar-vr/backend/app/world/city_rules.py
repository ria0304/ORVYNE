"""Deterministic rules for dynamic city growth and construction demand."""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Tuple

BUILDING_TYPES = ("residential", "commercial", "civic", "cultural", "recreational", "mixed")

ZONE_TYPES = ("downtown", "industrial", "cultural", "residential_suburb", "waterfront", "garden", "mixed_zone")

ZONE_TYPES = ("downtown", "industrial", "cultural", "residential_suburb", "waterfront", "garden", "mixed_zone")

BUILDING_PROFILES: Dict[str, Dict[str, Any]] = {
    "residential": {"capacity": 180, "jobs": 14, "progress": 120, "credits": 180},
    "commercial": {"capacity": 80, "jobs": 60, "progress": 100, "credits": 160},
    "civic": {"capacity": 120, "jobs": 15, "progress": 130, "credits": 220},
    "cultural": {"capacity": 100, "jobs": 12, "progress": 120, "credits": 200},
    "recreational": {"capacity": 90, "jobs": 10, "progress": 110, "credits": 170},
    "mixed": {"capacity": 90, "jobs": 25, "progress": 115, "credits": 190},
}

INITIAL_POPULATION = {
    "residential": 120,
    "commercial": 80,
    "civic": 65,
    "cultural": 55,
    "recreational": 40,
    "mixed": 70,
}

PROJECT_TYPE_BUILDING = {
    "residential": "residential",
    "commercial": "commercial",
    "civic": "civic",
    "cultural": "cultural",
    "recreational": "recreational",
    "infrastructure": "civic",
    "mixed": "mixed",
}

NAME_PARTS = {
    "residential": ("Maple", "Harbor", "Sunrise", "Garden", "Willow"),
    "commercial": ("Market", "Lantern", "Atrium", "Exchange", "Arcade"),
    "civic": ("Civic", "Library", "Transit", "Health", "Community"),
    "cultural": ("Gallery", "Theatre", "Heritage", "Studio", "Museum"),
    "recreational": ("Park", "Plaza", "Promenade", "Sports", "Waterfront"),
    "mixed": ("Quarter", "Court", "Commons", "Terrace", "Crossing"),
}

TYPE_SUFFIX = {
    "residential": "Residences",
    "commercial": "Market",
    "civic": "Centre",
    "cultural": "Hall",
    "recreational": "Park",
    "mixed": "Commons",
}


def _fraction(*parts: Any) -> float:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def district_type_for_category(category: str | None) -> str:
    category = str(category or "").lower()
    if category in ("residential", "commercial", "cultural", "recreational"):
        return category
    return "mixed"


def anchor_building_type(district_type: str) -> str:
    return district_type if district_type in BUILDING_PROFILES else "mixed"


def seeded_population(district_type: str) -> int:
    return int(INITIAL_POPULATION.get(district_type, 60))


def building_capacity(building_type: str, level: int = 1, *, seed: bool = False) -> int:
    base = int(BUILDING_PROFILES.get(building_type, BUILDING_PROFILES["civic"])["capacity"])
    return base if seed else int(round(base * max(1, int(level))))


def building_jobs(building_type: str, level: int = 1) -> int:
    base = int(BUILDING_PROFILES.get(building_type, BUILDING_PROFILES["civic"])["jobs"])
    return int(round(base * max(1, int(level))))


def project_name(district_id: str, project_type: str, day: int) -> str:
    parts = NAME_PARTS.get(project_type, NAME_PARTS["civic"])
    first = parts[int(_fraction(district_id, project_type, day, "name") * len(parts))]
    suffix = TYPE_SUFFIX.get(project_type, "Project")
    return f"{first} {suffix}"


def project_targets(project_type: str, development_level: int = 1) -> Tuple[int, int]:
    profile = BUILDING_PROFILES.get(PROJECT_TYPE_BUILDING.get(project_type, "civic"), BUILDING_PROFILES["civic"])
    scale = 1.0 + max(0, int(development_level) - 1) * 0.08
    return int(round(profile["progress"] * scale)), int(round(profile["credits"] * scale))


def summarize_buildings(buildings: Iterable[Any]) -> Dict[str, Any]:
    capacity_by_type: Dict[str, int] = {}
    jobs = 0
    residential_capacity = 0
    commercial_capacity = 0
    counts_by_type: Dict[str, int] = {}
    for row in buildings:
        if str(row.status) != "operational":
            continue
        btype = str(row.building_type or "civic")
        counts_by_type[btype] = counts_by_type.get(btype, 0) + 1
        jobs += int(row.jobs or 0)
        if btype in ("residential", "mixed"):
            residential_capacity += int(row.capacity or 0)
        if btype in ("commercial", "mixed"):
            commercial_capacity += int(row.jobs or 0)
        capacity_by_type[btype] = capacity_by_type.get(btype, 0) + int(row.capacity or 0)
    return {
        "residential_capacity": residential_capacity,
        "commercial_capacity": commercial_capacity,
        "jobs": jobs,
        "counts": counts_by_type,
        "capacity_by_type": capacity_by_type,
    }


def district_demands(
    district_type: str,
    *,
    population: int,
    development_level: int,
    stats: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Rank new construction needs for one district (highest first)."""
    population = max(0, int(population))
    level = max(1, int(development_level))
    counts = stats.get("counts") or {}
    jobs = int(stats.get("jobs") or 0)
    res_cap = int(stats.get("residential_capacity") or 0)
    demands: List[Dict[str, Any]] = []

    housing_gap = max(0, population + max(12, population // 12) - res_cap)
    if housing_gap > 0:
        demands.append({"type": "residential", "score": round(housing_gap / 25.0, 3)})

    target_jobs = int(round(population * 0.55 + level * 10))
    job_gap = max(0, target_jobs - jobs)
    if job_gap > 0:
        demands.append({"type": "commercial", "score": round(job_gap / 20.0, 3)})

    service_targets = (
        ("civic", 120, 1.0),
        ("cultural", 160, 0.8),
        ("recreational", 190, 0.7),
    )
    for btype, people_per_building, weight in service_targets:
        target_count = max(1 if counts.get(btype, 0) else 0, (population + people_per_building - 1) // people_per_building)
        gap = max(0, target_count - int(counts.get(btype, 0)))
        if gap > 0:
            demands.append({"type": btype, "score": round(gap * weight, 3)})

    preference = {
        "residential": 1.15,
        "commercial": 1.1,
        "civic": 0.9,
        "cultural": 0.85,
        "recreational": 0.8,
        "mixed": 0.7,
    }.get(district_type, 1.0)
    # Apply zone-based score modifiers
    zone_modifiers = {
        "downtown": {"residential": 1.1, "commercial": 1.2, "cultural": 1.3, "recreational": 1.15, "industrial": 0.8, "residential_suburb": 0.9, "waterfront": 1.15, "mixed_zone": 1.05},
        "industrial": {"industrial": 1.3, "commercial": 1.1, "residential": 0.8, "cultural": 0.7, "recreational": 0.6, "residential_suburb": 0.5, "waterfront": 0.9, "mixed_zone": 0.95},
        "cultural": {"cultural": 1.3, "recreational": 1.2, "civic": 1.1, "residential": 1.05, "commercial": 1.0, "industrial": 0.7, "residential_suburb": 0.8, "waterfront": 1.1, "mixed_zone": 1.05},
        "residential_suburb": {"residential": 1.2, "commercial": 0.9, "civic": 1.0, "cultural": 0.8, "recreational": 0.7, "industrial": 0.5, "waterfront": 1.0, "mixed_zone": 1.0},
        "waterfront": {"residential": 1.2, "commercial": 1.15, "cultural": 1.1, "recreational": 1.3, "industrial": 0.6, "residential_suburb": 0.9, "waterfront": 1.0, "mixed_zone": 1.1},
        "garden": {"recreational": 1.2, "cultural": 1.15, "residential": 1.1, "civic": 1.0, "commercial": 0.9, "industrial": 0.5, "residential_suburb": 0.8, "waterfront": 1.1, "mixed_zone": 1.05},
        "mixed_zone": {"mixed": 1.15, "residential": 1.1, "commercial": 1.1, "civic": 1.0, "cultural": 1.05, "recreational": 1.0, "industrial": 0.8, "residential_suburb": 0.9, "waterfront": 1.05},
    }
    zone = district_type or "mixed_zone"
    zone_effect = zone_modifiers.get(zone, {})
    for demand in demands:
        t = demand["type"]
        multiplier = zone_effect.get(t, 1.0)
        demand["score"] = round(demand["score"] * preference * multiplier, 3)
    zone_modifiers = {
        "downtown": {"residential": 1.1, "commercial": 1.2, "cultural": 1.3, "recreational": 1.15, "industrial": 0.8, "residential_suburb": 0.9, "waterfront": 1.15, "mixed_zone": 1.05},
        "industrial": {"industrial": 1.3, "commercial": 1.1, "residential": 0.8, "cultural": 0.7, "recreational": 0.6, "residential_suburb": 0.5, "waterfront": 0.9, "mixed_zone": 0.95},
        "cultural": {"cultural": 1.3, "recreational": 1.2, "civic": 1.1, "residential": 1.05, "commercial": 1.0, "industrial": 0.7, "residential_suburb": 0.8, "waterfront": 1.1, "mixed_zone": 1.05},
        "residential_suburb": {"residential": 1.2, "commercial": 0.9, "civic": 1.0, "cultural": 0.8, "recreational": 0.7, "industrial": 0.5, "waterfront": 1.0, "mixed_zone": 1.0},
        "waterfront": {"residential": 1.2, "commercial": 1.15, "cultural": 1.1, "recreational": 1.3, "industrial": 0.6, "residential_suburb": 0.9, "waterfront": 1.0, "mixed_zone": 1.1},
        "garden": {"recreational": 1.2, "cultural": 1.15, "residential": 1.1, "civic": 1.0, "commercial": 0.9, "industrial": 0.5, "residential_suburb": 0.8, "waterfront": 1.1, "mixed_zone": 1.05},
        "mixed_zone": {"mixed": 1.15, "residential": 1.1, "commercial": 1.1, "civic": 1.0, "cultural": 1.05, "recreational": 1.0, "industrial": 0.8, "residential_suburb": 0.9, "waterfront": 1.05},
    }
    zone = district_type or "mixed_zone"
    zone_effect = zone_modifiers.get(zone, {})
    for demand in demands:
        t = demand["type"]
        multiplier = zone_effect.get(t, 1.0)
        demand["score"] = round(demand["score"] * multiplier, 3)
    return sorted(demands, key=lambda item: (-item["score"], item["type"]))


def growth_for_day(
    district_id: str,
    day: int,
    *,
    population: int,
    residential_capacity: int,
    jobs: int,
    attractiveness: float,
    infrastructure: float,
    economy_pressure: float = 1.0,
) -> float:
    if population <= 0:
        return 0.0
    headroom = int(residential_capacity) - int(population)
    employment = clamp(int(jobs) / max(1, int(population)), 0.0, 1.2)
    base = 0.004 + float(attractiveness) * 0.006 + float(infrastructure) * 0.003
    base *= 0.55 + employment * 0.65
    base *= economy_pressure  # NPC economy influence: more earnings → faster growth
    base += (_fraction(district_id, day, "growth") - 0.5) * 0.0015
    if headroom <= 0:
        return min(-0.001, round(-0.002 - (_fraction(district_id, day, "crowding") * 0.002), 5))
    return round(min(base, max(0.0, headroom * 0.25 / max(1, population))), 5)


def next_capacity_fields(district_type: str, *, population: int, stats: Dict[str, Any]) -> Tuple[int, int]:
    res_cap = int(stats.get("residential_capacity") or 0)
    if res_cap <= 0 and district_type in ("residential", "mixed"):
        res_cap = max(1, population)
    return res_cap, int(stats.get("commercial_capacity") or 0)


__all__ = [
    "BUILDING_PROFILES",
    "BUILDING_TYPES",
    "PROJECT_TYPE_BUILDING",
    "anchor_building_type",
    "building_capacity",
    "building_jobs",
    "clamp",
    "district_demands",
    "district_type_for_category",
    "growth_for_day",
    "project_name",
    "project_targets",
    "seeded_population",
    "summarize_buildings",
]
