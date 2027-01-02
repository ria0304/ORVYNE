"""NPC population, individuality and presentation.

Keeps the neighbourhood populated without ever duplicating a person, and turns
an NPC's state into the small presentation layer the client needs:

  - population plans by place, hour, day and event, with caps and budgets;
  - presentation spawn/despawn that never deletes a persistent NPC [24];
  - uniqueness checks across name, personality, interests, occupation, home,
    voice and wardrobe, with reproducible variants [25];
  - stable identity fingerprints so generated identities cannot silently
    change between sessions [25];
  - voice, speech style, lip-sync visemes, gestures, facial expressions and
    distance-aware dialogue, plus a text fallback when speech fails [26];
  - versioned presentation snapshots so players in different sessions see
    the same important NPC state [23, 26];
  - NPC migration between districts and dynamic population changes [27].

All functions are deterministic; nothing here uses randomness or wall time.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .. import database
from . import life as npc_life
from .primitives import _unit, clamp

MAX_TOTAL_POPULATION = 40

POPULATION_PROFILES: Dict[str, Dict[str, float]] = {
    "lane": {"residential": 8, "commercial": 4, "workplace": 2, "tourist": 0.2},
    "market": {"residential": 2, "commercial": 6, "workplace": 3, "tourist": 0.5},
    "cafe": {"residential": 0, "commercial": 4, "workplace": 2, "tourist": 0.6},
    "studio": {"residential": 0, "commercial": 3, "workplace": 4, "tourist": 0.3},
    "plaza": {"residential": 0, "commercial": 2, "workplace": 1, "tourist": 0.8},
    "park": {"residential": 0, "commercial": 0, "workplace": 0, "tourist": 0.7},
    "garden": {"residential": 1, "commercial": 0, "workplace": 1, "tourist": 0.4},
    "workplace": {"residential": 0, "commercial": 1, "workplace": 5, "tourist": 0.1},
    "school": {"residential": 0, "commercial": 0, "workplace": 5, "tourist": 0.1},
    "home": {"residential": 4, "commercial": 0, "workplace": 0, "tourist": 0.0},
}

# ─── Migration factors ───────────────────────────────────────────────────

# An NPC may migrate if: life stage changes, economic pressure, or random event
MIGRATION_CHANCE_CHILD = 0.01      # 1% per day for children moving out
MIGRATION_CHANCE_ADULT = 0.005     # 0.5% per day for adults
MIGRATION_CHANCE_RETIRED = 0.02    # 2% per day for retired (seasonal migration)
MIGRATION_ECONOMIC_PRESSURE = 0.15 # Additional chance if financial_pressure > 0.7
MIGRATION_LIFE_STAGE_TRANSITION = {
    "child->adult": 1.0, "adult->older_adult": 1.0, "older_adult->retired": 1.0
}  # Guaranteed on life stage change

PALETTES: Tuple[str, ...] = ("warm-neutrals", "jewel", "monochrome", "sun-washed", "cool-soft", "earth")
AVATAR_FORMS: Tuple[str, ...] = ("human", "stylised", "robot-companion")
WARDROBE_STYLES: Tuple[str, ...] = ("tailored", "layered", "practical", "expressive", "minimal", "vintage")
NAME_POOL: Tuple[str, ...] = (
    "Ada", "Bram", "Cleo", "Dario", "Elif", "Fen", "Gia", "Hadi", "Iris", "Jae", "Kira", "Leo",
    "Mina", "Nico", "Oona", "Pax", "Quinn", "Rosa", "Sam", "Tavi", "Uma", "Vik", "Wren", "Yara", "Zane",
)

FACIAL_EXPRESSIONS: Dict[str, str] = {
    "happiness": "soft smile", "sadness": "downcast", "anger": "tight jaw", "fear": "wide eyes",
    "excitement": "bright eyes", "anxiety": "fidgeting", "jealousy": "side glance",
    "embarrassment": "averted gaze", "frustration": "pressed lips", "loneliness": "quiet look",
    "affection": "warm smile", "disappointment": "sigh", "curiosity": "raised brow",
    "gratitude": "open smile", "confidence": "steady gaze", "exhaustion": "heavy lids",
}

GESTURES: Dict[str, str] = {
    "happiness": "light nod", "sadness": "hands in pockets", "anger": "sharp gesture",
    "fear": "steps back", "excitement": "quick hands", "anxiety": "touches collar",
    "jealousy": "crossed arms", "embarrassment": "rubs neck", "frustration": "runs a hand through hair",
    "loneliness": "looks away", "affection": "leans in", "disappointment": "shoulders drop",
    "curiosity": "tilts head", "gratitude": "hand on heart", "confidence": "stands tall",
    "exhaustion": "slows down",
}

VOWELS = set("aeiouy")
VISEME_LIMIT = 40


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _pick(options: Sequence[Any], seed: int) -> Any:
    return options[seed % len(options)] if options else None


# ── Population ────────────────────────────────────────────────────────

def _time_factors(hour: float, day: int) -> Tuple[float, float, float]:
    weekday = (int(day) % 7) < 5
    commercial = 1.0 if 9.0 <= hour < 18.0 else 0.4
    workplace = 1.0 if weekday and 8.0 <= hour < 18.0 else 0.2
    leisure = 1.0 if (hour >= 17.0 or hour < 2.0 or not weekday) else 0.5
    return commercial, workplace, leisure


def population_plan(
    *,
    hour: float,
    day: int,
    event: Optional[str] = None,
    active_players: int = 0,
) -> Dict[str, Any]:
    """Target head-count per place for a moment, with a hard global cap."""
    commercial, workplace, leisure = _time_factors(float(hour), int(day))
    event_multiplier = 1.0
    if event in ("festival", "market", "holiday"):
        event_multiplier = 1.5
    player_pull = max(0, int(active_players)) * 0.5
    raw: Dict[str, float] = {}
    for place, profile in POPULATION_PROFILES.items():
        raw[place] = (
            profile["residential"]
            + profile["commercial"] * commercial
            + profile["workplace"] * workplace
            + profile["tourist"] * leisure
        ) * event_multiplier + player_pull
    total = sum(raw.values())
    scale = min(1.0, MAX_TOTAL_POPULATION / total) if total > 0 else 1.0
    places = {place: int(round(value * scale)) for place, value in raw.items()}
    return {
        "hour": round(float(hour), 3),
        "day": int(day),
        "event": event,
        "places": places,
        "total": sum(places.values()),
        "scale": round(scale, 4),
    }


def unique_roster(npc_ids: Iterable[str]) -> List[str]:
    """De-duplicate the roster while preserving order."""
    seen: set[str] = set()
    result: List[str] = []
    for npc_id in npc_ids:
        value = str(npc_id)
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def distribute_population(
    states: Sequence[Any],
    plan: Dict[str, Any],
    *,
    hour: float,
    day: int,
) -> Dict[str, Any]:
    """Assign NPCs to places by routine, never exceeding the plan's capacity."""
    capacities = dict(plan.get("places") or {})
    assigned: Dict[str, List[str]] = {place: [] for place in capacities}
    unassigned: List[str] = []
    ordered = sorted(
        states,
        key=lambda state: (-npc_life.clamp(_importance_hint(state)), str(state.npc_id)),
    )
    moment = float(day) + float(hour) / 24.0
    for state in ordered:
        place = str(npc_life.routine_at(state, moment)["place"])
        if place not in assigned:
            place = str(state.home_place or "lane")
        if place not in assigned:
            unassigned.append(str(state.npc_id))
            continue
        if len(assigned[place]) < int(capacities.get(place, 0)):
            assigned[place].append(str(state.npc_id))
        else:
            home = str(state.home_place or "lane")
            if home in assigned and len(assigned[home]) < int(capacities.get(home, 0)):
                assigned[home].append(str(state.npc_id))
            else:
                unassigned.append(str(state.npc_id))
    return {"places": assigned, "unassigned": unassigned, "total": sum(len(ids) for ids in assigned.values())}


def _importance_hint(state: Any) -> float:
    relationships = len(state.relationships or {})
    standing = float(((state.reputation or {}).get("self") or {}).get("standing", 0.5))
    return min(1.0, 0.5 + 0.03 * relationships + 0.2 * standing)


def should_present(state: Any, *, place: str, active_count: int, capacity: int) -> Dict[str, Any]:
    """Presentation spawn rule: state is always kept, only the instance goes."""
    important = _importance_hint(state) >= 0.7
    if active_count < capacity:
        return {"present": True, "state_kept": True, "reason": "within-capacity", "place": place}
    if important:
        return {"present": True, "state_kept": True, "reason": "important-npc-override", "place": place}
    return {"present": False, "state_kept": True, "reason": "over-capacity-despawn-instance", "place": place}


def relocate_npc(state: Any, place: str, *, day: float) -> Dict[str, Any]:
    """Relocation keeps identity and history; only the home changes."""
    housing = dict(state.housing or {})
    previous = str(housing.get("place") or state.home_place)
    housing["place"] = place
    state.housing = housing
    state.home_place = place
    npc_life.remember_event(
        state, kind="location", content=f"Moved from {previous} to {place}.", day=day,
        importance=0.6, valence=0.2,
    )
    return {"relocated": True, "from": previous, "to": place}


def population_snapshot(states: Sequence[Any]) -> Dict[str, Any]:
    by_home: Dict[str, int] = {}
    social_ties = 0
    for state in states:
        home = str(state.home_place or "lane")
        by_home[home] = by_home.get(home, 0) + 1
        rel = getattr(state, "social_relationships", None)
        if isinstance(rel, dict):
            social_ties += len(rel)
    return {"total": len(states), "by_home": by_home, "social_ties": social_ties}


# ─── Migration ────────────────────────────────────────────────────────

def ensure_society(state: Any) -> None:
    """Lazily initialise social-relationship data if missing."""
    if not isinstance(getattr(state, "social_relationships", None), dict):
        try:
            state.social_relationships = {}
        except Exception:  # noqa: BLE001,S110
            pass


def _life_stage(state: Any) -> str:
    """Return the NPC's life stage from their family/age."""
    from . import society as npc_society

    family = getattr(state, "family", None) or {}
    if family.get("life_stage"):
        return str(family["life_stage"])
    try:
        age = npc_society.age_years(state, float(getattr(state, "simulated_until", 0.0) or 0.0))
        return str(npc_society._stage_for_age(age))
    except Exception:  # noqa: BLE001
        return "adult"


def _financial_pressure(state: Any) -> float:
    """Return financial pressure 0.0..1.0 (1 = most pressure)."""
    ensure_society(state)
    finances = state.finances or {}
    debt = finances.get("debt", 0.0)
    wallet = finances.get("wallet", 0.0)
    return npc_life.clamp(debt / 200.0 + max(0.0, 50.0 - wallet) / 100.0)


def _move_options(current_place: str) -> List[str]:
    """Places an NPC can move home to: residential places in the NPC world."""
    return [
        place
        for place, profile in POPULATION_PROFILES.items()
        if profile["residential"] > 0 and place != current_place
    ]


# Relative daily housing cost per neighbourhood place; a deterministic ranking
# signal in the same credit economy as NpcLifeState.finances.wallet.
PLACE_HOUSING_COST: Dict[str, float] = {
    "lane": 62.0, "home": 55.0, "market": 68.0, "cafe": 78.0, "studio": 88.0,
    "plaza": 82.0, "park": 44.0, "garden": 50.0, "workplace": 92.0, "school": 64.0,
}

# The ten neighbourhood places sit inside the single seeded lane district.
PLACE_DISTRICT_ID = "district:orvyne-lane"
DEFAULT_BUSINESS_STAFF_CAPACITY = 3


def _occupation_profile(occupation: str) -> Dict[str, Any]:
    from . import society_profiles

    return society_profiles.OCCUPATION_PROFILES.get(
        str(occupation or ""), society_profiles.DEFAULT_PROFILE,
    )


def _occupation_workplace(occupation: str) -> str:
    return str(_occupation_profile(occupation).get("workplace") or "workplace")


def _place_neighbours(place: str) -> List[str]:
    from . import world as npc_world

    node = npc_world.PLACE_GRAPH.get(place) or {}
    return [str(name) for name in (node.get("neighbours") or [])]


def _commute_score(occupation_workplace: str, home_place: str) -> float:
    """How short the commute is when living at ``home_place`` and working at the occupation workplace."""
    if not occupation_workplace or occupation_workplace == "home":
        return 0.5
    if home_place == occupation_workplace:
        return 1.0
    if occupation_workplace in _place_neighbours(home_place):
        return 0.85
    central = {"lane", "plaza", "cafe", "market", "studio", "workplace", "garden"}
    if home_place in central and occupation_workplace in central:
        return 0.55
    return 0.2


def _business_place(row: Any, business: Dict[str, Any]) -> str:
    explicit = str(business.get("place") or business.get("location") or "")
    if explicit in POPULATION_PROFILES:
        return explicit
    career = getattr(row, "career", None) or {}
    workplace = str((career or {}).get("workplace") or "")
    if workplace in POPULATION_PROFILES:
        return workplace
    current = str(getattr(row, "current_place", "") or "")
    if current in POPULATION_PROFILES:
        return current
    home = str(getattr(row, "home_place", "") or "")
    return home if home in POPULATION_PROFILES else "lane"


def _business_staff_capacity(business: Dict[str, Any]) -> int:
    explicit = business.get("staff_capacity") or business.get("max_employees")
    if explicit:
        try:
            return max(1, int(explicit))
        except (TypeError, ValueError):
            pass
    capacity = float(business.get("capacity", 1.0) or 1.0)
    level = int(business.get("level", 1) or 1)
    return max(
        1,
        int(round(
            DEFAULT_BUSINESS_STAFF_CAPACITY
            + 1.5 * max(0.0, capacity - 1.0)
            + 0.5 * max(0, level - 1),
        )),
    )


def _family_member_ids(npc: Any) -> List[str]:
    family = getattr(npc, "family", None) or {}
    ids: List[str] = []
    if isinstance(family, dict):
        for key in ("partner_id", "spouse_id", "parent_id", "mother_id", "father_id"):
            value = family.get(key)
            if value:
                ids.append(str(value))
        for key in ("members", "children", "child_ids", "member_ids", "dependents"):
            for value in family.get(key) or []:
                if isinstance(value, str):
                    ids.append(value)
                elif isinstance(value, dict) and value.get("npc_id"):
                    ids.append(str(value["npc_id"]))
    return list(dict.fromkeys(ids))


def build_migration_context(db: Any, rows: Sequence[Any]) -> Dict[str, Any]:
    """Aggregate real businesses, jobs, housing and district data once per pass.

    Every city lookup is read-only and defensive: lightweight unit tests may
    run without city rows, and a missing table must never break migration.
    """
    home_by_id: Dict[str, str] = {}
    businesses_by_place: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        npc_id = str(getattr(row, "npc_id", "") or "")
        if npc_id:
            home_by_id[npc_id] = str(getattr(row, "home_place", "") or "lane")
        career = getattr(row, "career", None) or {}
        business = career.get("business") if isinstance(career, dict) else None
        if isinstance(business, dict) and not business.get("closed_day"):
            businesses_by_place.setdefault(_business_place(row, business), []).append(business)

    employment: Dict[str, Dict[str, float]] = {}
    for place, businesses in businesses_by_place.items():
        jobs = 0
        vacancies = 0
        wages: List[float] = []
        for business in businesses:
            employees = list(business.get("employees") or [])
            jobs += len(employees)
            vacancies += max(0, _business_staff_capacity(business) - len(employees))
            for entry in employees:
                if isinstance(entry, dict):
                    try:
                        wages.append(float(entry.get("salary", 0.0) or 0.0))
                    except (TypeError, ValueError):
                        continue
        employment[place] = {
            "businesses": len(businesses),
            "jobs": jobs,
            "vacancies": vacancies,
            "avg_wage": round(sum(wages) / len(wages), 2) if wages else 0.0,
        }

    place_jobs: Dict[str, int] = {}
    lane_land_value = 1200.0
    lane_attractiveness = 0.5
    if db is not None:
        try:
            for district in db.query(database.CityDistrict).all():
                if str(district.district_id) == PLACE_DISTRICT_ID:
                    lane_land_value = float(district.land_value or lane_land_value)
                    lane_attractiveness = float(district.attractiveness or lane_attractiveness)
        except Exception:  # noqa: BLE001 - city district table optional in focused tests
            pass
        try:
            buildings = db.query(database.CityBuilding).all()
        except Exception:  # noqa: BLE001 - city building table optional in focused tests
            buildings = []
        for building in buildings:
            if str(getattr(building, "status", "operational")) in {
                "demolished", "planned", "under_construction",
            }:
                continue
            jobs = int(getattr(building, "jobs", 0) or 0)
            metadata = getattr(building, "building_metadata", None) or {}
            place_token = ""
            if isinstance(metadata, dict):
                place_token = str(metadata.get("place") or metadata.get("neighbourhood_place") or "")
            if place_token in POPULATION_PROFILES and jobs:
                place_jobs[place_token] = place_jobs.get(place_token, 0) + jobs

    return {
        "home_by_id": home_by_id,
        "employment": employment,
        "place_jobs": place_jobs,
        "land_value": lane_land_value,
        "attractiveness": lane_attractiveness,
    }


def score_migration_target(
    npc: Any,
    place: str,
    context: Dict[str, Any],
    *,
    intent: str = "lifestyle",
) -> Dict[str, Any]:
    """Rank one residential target for an NPC using job, housing and tie data."""
    career = getattr(npc, "career", None) or {}
    occupation = str(career.get("occupation") or "resident")
    workplace = _occupation_workplace(occupation)

    employment = (context.get("employment") or {}).get(place, {})
    vacancies = int(employment.get("vacancies", 0) or 0)
    jobs = int(employment.get("jobs", 0) or 0) + int((context.get("place_jobs") or {}).get(place, 0))
    avg_wage = float(employment.get("avg_wage", 0.0) or 0.0)
    cost = PLACE_HOUSING_COST.get(place, 70.0)

    home_by_id = context.get("home_by_id") or {}
    family_ids = set(_family_member_ids(npc))
    family_ties = sum(1 for member_id in family_ids if home_by_id.get(member_id) == place)
    social_ties = 0
    for other_id, record in (getattr(npc, "relationships", None) or {}).items():
        if isinstance(record, dict) and home_by_id.get(str(other_id)) == place:
            social_ties += 1

    commute = _commute_score(workplace, place)
    opportunity = clamp(
        0.5 * min(1.0, vacancies / 2.0)
        + 0.3 * min(1.0, jobs / 4.0)
        + 0.2 * commute,
    )
    affordability = clamp(1.0 - cost / 120.0)
    profile_salary = float(_occupation_profile(occupation).get("salary", 55.0) or 55.0)
    wage_signal = clamp(avg_wage / 120.0) if avg_wage > 0 else clamp(profile_salary / 200.0)
    residential = float(POPULATION_PROFILES.get(place, {}).get("residential", 0) or 0)
    housing = clamp(0.6 * affordability + 0.4 * min(1.0, residential / 8.0))
    ties = clamp((family_ties + min(3, social_ties) * 0.25) / 2.0)
    commercial = float(POPULATION_PROFILES.get(place, {}).get("commercial", 0) or 0)
    workplace_weight = float(POPULATION_PROFILES.get(place, {}).get("workplace", 0) or 0)
    amenity = clamp((commercial + workplace_weight) / 8.0)

    if intent == "career":
        score = 0.40 * opportunity + 0.25 * commute + 0.15 * wage_signal + 0.10 * housing + 0.10 * amenity
    elif intent == "economic":
        score = 0.30 * opportunity + 0.25 * affordability + 0.20 * wage_signal + 0.15 * housing + 0.10 * ties
    elif intent == "retire":
        score = 0.30 * amenity + 0.25 * housing + 0.25 * affordability + 0.20 * ties
    else:
        score = 0.25 * housing + 0.20 * amenity + 0.20 * commute + 0.20 * ties + 0.15 * opportunity

    return {
        "place": place,
        "score": round(clamp(score), 4),
        "commute": round(commute, 3),
        "vacancies": vacancies,
        "jobs": jobs,
        "avg_wage": round(avg_wage, 2),
        "housing_cost": cost,
        "family_ties": family_ties,
        "social_ties": social_ties,
        "occupation": occupation,
        "workplace": workplace,
    }


def rank_migration_targets(
    npc: Any,
    current_place: str,
    context: Dict[str, Any],
    *,
    intent: str = "lifestyle",
) -> List[Dict[str, Any]]:
    """Residential alternatives ranked for this NPC and intent."""
    candidates = _move_options(current_place)
    scored = [score_migration_target(npc, place, context, intent=intent) for place in candidates]
    scored.sort(key=lambda item: (-float(item["score"]), str(item["place"])))
    return scored


def choose_migration_target(
    npc: Any,
    current_place: str,
    context: Dict[str, Any],
    *,
    intent: str,
    seed_parts: Sequence[Any],
    top_k: int = 3,
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Pick deterministically among the best ``top_k`` ranked targets."""
    ranked = rank_migration_targets(npc, current_place, context, intent=intent)
    if not ranked:
        return None, None
    pool = ranked[: max(1, min(top_k, len(ranked)))]
    chosen = pool[_seed(*seed_parts) % len(pool)]
    return str(chosen["place"]), chosen


def migrate_npcs_between_districts(
    db: Any,
    *,
    day: float,
) -> Dict[str, Any]:
    """Move NPCs between districts based on life stage, economic pressure, and opportunity.

    Migration is deterministic and recorded in the NPC's history and family events.
    """
    rows = db.query(database.NpcLifeState).all()
    if not rows:
        return {"migrated": 0, "details": []}

    migration_context = build_migration_context(db, rows)
    
    # Group by current home place
    by_home: Dict[str, List[Any]] = {}
    for row in rows:
        home = str(row.home_place or "lane")
        by_home.setdefault(home, []).append(row)
    
    migrated: List[Dict[str, Any]] = []
    
    for home_place, npcs in by_home.items():
        for npc in npcs:
            npc_id = str(getattr(npc, "npc_id", "") or "")
            if not npc_id:
                continue
            fin = dict(getattr(npc, "finances", None) or {})
            if fin:
                fin["wallet"] = round(max(0.0, float(fin.get("wallet", 0.0) or 0.0)), 2)
                fin["debt"] = round(max(0.0, float(fin.get("debt", 0.0) or 0.0)), 2)
                npc.finances = fin
            stage = _life_stage(npc)
            pressure = _financial_pressure(npc)
            migrated_away = False
            reasons: List[str] = []
            target: Optional[str] = None
            target_score: Optional[Dict[str, Any]] = None
            employed = (npc.career or {}).get("status") == "employed"
            
            # Check for guaranteed migration on life stage transition
            if stage == "older_adult" and (npc.career or {}).get("status") == "employed":
                # Retirement migration - guaranteed
                target, target_score = choose_migration_target(
                    npc, home_place, migration_context, intent="retire",
                    seed_parts=("retire-mig", npc_id, int(day)),
                )
                if target is not None:
                    # Record the migration
                    npc_life.remember_event(
                        npc, kind="location", content=f"Migrated to {target} for retirement.",
                        day=day, importance=0.8, valence=0.4,
                    )
                    npc_life.apply_social_event(npc, "city", "moved", now=day, note=f"retired to {target}")
                    # Update home place
                    npc.home_place = target
                    npc.current_place = target
                    npc.activity_started_at = float(day)
                    npc.current_activity = "settling"
                    npc.activity_until = round(float(day) + 1.0/24.0, 4)
                    migrated_away = True
                    reasons.append(f"retirement migration to {target}")
            
            # Check for economic migration
            if not migrated_away and pressure > 0.7:
                # Economic pressure may drive migration
                target, target_score = choose_migration_target(
                    npc, home_place, migration_context, intent="economic",
                    seed_parts=("economic-mig2", npc_id, int(day)),
                )
                if target is not None and _unit("economic-mig", npc_id, int(day)) < 0.7:
                    # Emotional memory: migration creates lasting impact
                    npc_life.remember_event(
                        npc, kind="emotion", content=f"Migrated to {target} under economic pressure.",
                        day=day, importance=0.7, valence=-0.2,
                    )
                    npc.home_place = target
                    npc.current_place = target
                    npc.activity_started_at = float(day)
                    npc.current_activity = "settling"
                    npc.activity_until = round(float(day) + 1.0 / 24.0, 4)
                    migrated_away = True
                    reasons.append(f"economic migration to {target}")
            
            # Check for career-driven migration
            if not migrated_away and employed and _unit("career-mig", npc_id, int(day)) < 0.2:
                target, target_score = choose_migration_target(
                    npc, home_place, migration_context, intent="career",
                    seed_parts=("career-mig2", npc_id, int(day)),
                )
                if target is not None:
                    # Professional memory: career move for advancement
                    npc_life.remember_event(
                        npc, kind="career", content=f"Migrated to {target} for career advancement.",
                        day=day, importance=0.5, valence=0.3,
                    )
                    npc.home_place = target
                    npc.current_place = target
                    npc.activity_started_at = float(day)
                    npc.current_activity = "settling"
                    npc.activity_until = round(float(day) + 1.0 / 24.0, 4)
                    migrated_away = True
                    reasons.append(f"career migration to {target}")
            
            # Check for random migration by life stage
            if not migrated_away:
                migration_chance = {
                    "child": MIGRATION_CHANCE_CHILD,
                    "adult": MIGRATION_CHANCE_ADULT,
                    "older_adult": MIGRATION_CHANCE_RETIRED,
                }.get(stage, MIGRATION_CHANCE_ADULT)

                # Strong local social ties reduce random migration.
                rel = getattr(npc, "relationships", None)
                if not isinstance(rel, dict):
                    rel = getattr(npc, "social_relationships", None)
                if isinstance(rel, dict) and rel:
                    tie_values: List[float] = []
                    for tie in rel.values():
                        if isinstance(tie, dict):
                            tie_values.append(float(tie.get("trust", 0.0) or 0.0))
                        else:
                            try:
                                tie_values.append(float(tie))
                            except (TypeError, ValueError):
                                continue
                    if tie_values and sum(tie_values) / len(tie_values) > 0.35:
                        migration_chance *= 0.6
                
                if _unit("migration-roll", npc_id, stage, int(day)) < migration_chance:
                    target, target_score = choose_migration_target(
                        npc, home_place, migration_context, intent="lifestyle",
                        seed_parts=("migration-target", npc_id, stage, int(day)),
                    )
                    if target is not None:
                        npc_life.remember_event(
                            npc, kind="location", content=f"Migrated to {target}.",
                            day=day, importance=0.5, valence=0.1,
                        )
                        npc.home_place = target
                        npc.current_place = target
                        npc.activity_started_at = float(day)
                        npc.current_activity = "settling"
                        npc.activity_until = round(float(day) + 1.0/24.0, 4)
                        migrated_away = True
                        reasons.append(f"random migration to {target}")
            
            if migrated_away:
                # Record in history
                history = list(npc.history or [])
                history.append({
                    "day": round(float(day), 3),
                    "kind": "migration",
                    "from": home_place,
                    "to": npc.home_place,
                    "reasons": reasons,
                    "stage": stage,
                })
                npc.history = history[-60:]
                
                # Also record in family events if the NPC has family
                if npc.family:
                    family_events = list(npc.family.get("events") or [])
                    family_events.append({
                        "day": round(float(day), 3),
                        "kind": "migration",
                        "npc_id": npc.npc_id,
                        "from": home_place,
                        "to": npc.home_place,
                        "reasons": reasons,
                    })
                    npc.family = {**npc.family, "events": family_events[-30:]}
                
                migrated.append({
                    "npc_id": npc_id,
                    "name": npc.name,
                    "from": home_place,
                    "to": npc.home_place,
                    "stage": stage,
                    "reasons": reasons,
                    "match": target_score,
                })
    
    summary = {"migrated": len(migrated), "details": migrated}
    db.flush()
    return summary


def advance_population(db: Any, *, day: float) -> Dict[str, Any]:
    """Move NPCs between districts, once per game day.

    Families, careers and relationships already advance in their own tick
    steps; this adds only migration. District head counts belong to the city
    and civilization steps: there are far fewer named NPCs than residents.
    """
    day_index = int(day)
    marker = db.query(database.NpcPopulationDay).filter_by(day_index=day_index).first()
    if marker is not None:
        return {**dict(marker.summary or {}), "replayed": True}
    migration = migrate_npcs_between_districts(db, day=day_index)
    summary = {
        "day": day_index,
        "migrated": migration["migrated"],
    }
    db.add(database.NpcPopulationDay(day_index=day_index, summary=summary))
    db.flush()
    return {**summary, "replayed": False}


# ── Uniqueness ────────────────────────────────────────────────────────

def appearance_profile(state: Any) -> Dict[str, Any]:
    seed = _seed("appearance", state.npc_id)
    return {
        "palette": _pick(PALETTES, seed),
        "avatar_form": _pick(AVATAR_FORMS, seed >> 5),
        "wardrobe": _pick(WARDROBE_STYLES, seed >> 9),
        "silhouette": _pick(("compact", "tall", "angular", "soft"), seed >> 13),
        "accent": f"#{seed % 0xFFFFFF:06x}",
    }


def personality_distance(first: Any, second: Any) -> float:
    a = first.personality or {}
    b = second.personality or {}
    diffs = [abs(float(a.get(trait, 0.5)) - float(b.get(trait, 0.5))) for trait in npc_life.TRAITS]
    return round(sum(diffs) / len(diffs), 4)


def uniqueness_report(state: Any, peers: Sequence[Any]) -> Dict[str, Any]:
    """Collisions that would make two inhabitants feel like the same person."""
    collisions: List[Dict[str, Any]] = []
    for peer in peers:
        if str(peer.npc_id) == str(state.npc_id):
            continue
        distance = personality_distance(state, peer)
        same_name = str(state.name) == str(peer.name)
        same_job = str((state.career or {}).get("occupation")) == str((peer.career or {}).get("occupation")) or (
            str((state.identity or {}).get("occupation")) == str((peer.identity or {}).get("occupation"))
        )
        shared_interests = len(set((state.identity or {}).get("interests") or []) & set((peer.identity or {}).get("interests") or []))
        if distance < 0.02 or (same_name and same_job):
            collisions.append({
                "peer": str(peer.npc_id), "personality_distance": distance,
                "same_name": same_name, "same_job": same_job, "shared_interests": shared_interests,
            })
    return {"npc_id": str(state.npc_id), "unique": not collisions, "collisions": collisions}


def ensure_unique_identity(state: Any, peers: Sequence[Any]) -> Dict[str, Any]:
    """Apply a reproducible variant when an NPC collides with a peer."""
    report = uniqueness_report(state, peers)
    if report["unique"]:
        return {"adjusted": False, "variant": int((state.identity or {}).get("variant", 0))}
    identity = dict(state.identity or {})
    variant = int(identity.get("variant", 0)) + 1
    identity["variant"] = variant
    identity["display_name"] = _pick(NAME_POOL, _seed("variant-name", state.npc_id, variant))
    interests = list(identity.get("interests") or [])
    if interests:
        rotated = interests[1:] + interests[:1]
        identity["interests"] = rotated
    voice = dict(identity.get("voice") or {})
    voice["pitch"] = round(npc_life.clamp(float(voice.get("pitch", 0.5)) + 0.05 * variant), 4)
    identity["voice"] = voice
    identity["appearance"] = appearance_profile(state)
    state.identity = identity
    state.name = str(identity["display_name"])
    return {"adjusted": True, "variant": variant, "name": state.name}


def identity_fingerprint(state: Any) -> str:
    identity = state.identity or {}
    pieces = [
        str(state.npc_id), str(state.name), str(identity.get("display_name")),
        str(identity.get("occupation")), str(identity.get("home_place")),
        str(sorted((state.personality or {}).items())),
    ]
    return hashlib.sha256("|".join(pieces).encode("utf-8")).hexdigest()[:24]


def stamp_identity(state: Any) -> str:
    identity = dict(state.identity or {})
    fingerprint = identity_fingerprint(state)
    identity["fingerprint"] = fingerprint
    state.identity = identity
    return fingerprint


def verify_identity(state: Any) -> Dict[str, Any]:
    stored = (state.identity or {}).get("fingerprint")
    current = identity_fingerprint(state)
    return {"stable": stored is None or stored == current, "stored": stored, "current": current}


# ── Spatial regions ────────────────────────────────────────────────────

# World is divided into square regions of REGION_SIZE metres.
# Each region contains NPCs whose current_place falls within it.
# This enables locality-based updating: only NPCs near the player
# are processed each tick, while distant NPCs are updated less frequently.

REGION_SIZE = 48.0  # metres; matches CITY_GRID_STEP * 2
REGION_LOOKAHEAD = 2  # number of regions to check ahead/behind player

# Static anchors for the town's named places (metres). Unknown places fall back
# to a deterministic grid position derived from their name so region membership
# stays stable across gateways and restarts.
PLACE_ALIASES: Dict[str, Tuple[float, float]] = {
    "home": (0.0, 0.0),
    "lane": (0.0, 0.0),
    "residential": (0.0, 0.0),
    "residential-district": (0.0, 0.0),
    "plaza": (0.0, -48.0),
    "fountain-plaza": (0.0, -48.0),
    "central-plaza": (0.0, -48.0),
    "town-square": (0.0, -48.0),
    "park": (0.0, -48.0),
    "garden": (0.0, -48.0),
    "city": (0.0, 48.0),
    "city-hall": (0.0, 48.0),
    "mall": (48.0, 48.0),
    "market": (42.6, 2.0),
    "cafe": (42.6, 2.0),
    "studio": (53.4, 2.0),
    "workplace": (53.4, 2.0),
    "community": (0.0, -24.0),
    "community-centre": (0.0, -24.0),
}

_PLACE_COORD_CACHE: Dict[str, Tuple[float, float]] = {}


def _place_coordinates(place: str) -> Tuple[float, float]:
    key = str(place or "home").strip().lower()
    if key in _PLACE_COORD_CACHE:
        return _PLACE_COORD_CACHE[key]
    if key in PLACE_ALIASES:
        point = PLACE_ALIASES[key]
    else:
        try:
            from ..world.navigation_graph import SITE_ENTRANCES

            point = SITE_ENTRANCES.get(key)
        except Exception:
            point = None
        if point is None:
            digest = hashlib.sha1(key.encode("utf-8")).digest()
            span = 96.0
            x = ((int.from_bytes(digest[:4], "big") % 201) - 100) / 100.0 * span
            z = ((int.from_bytes(digest[4:8], "big") % 201) - 100) / 100.0 * span
            point = (round(x, 2), round(z, 2))
    _PLACE_COORD_CACHE[key] = point
    return point


def region_key(x: float, z: float) -> str:
    """Compute the region key for a position."""
    rx = int(math.floor(x / REGION_SIZE))
    rz = int(math.floor(z / REGION_SIZE))
    return f"region:{rx},{rz}"


def region_of_place(place: str, db: Any = None) -> str:
    """Get the region key for an NPC's current place."""
    x, z = _place_coordinates(place)
    return region_key(x, z)


def npc_in_region(npc: Any, region: str, db: Any = None) -> bool:
    """Check if an NPC's current place is in the given region."""
    place = str(getattr(npc, "current_place", "home") or "home")
    return region_of_place(place, db) == region

# ── Adaptive update frequency ────────────────────────────────────────

# NPCs get different update priorities based on distance from player:
# - Visible (<=24m): full update every tick
# - Nearby (24-96m): full update every 5 ticks
# - Far (96-192m): simplified update every 15 ticks
# - Distant (>192m): LOD update every 30 ticks (only activity flags)

UPDATE_FREQUENCY = {
    "full": 1,        # every tick
    "reduced": 5,     # every 5 ticks
    "lite": 15,       # every 15 ticks
    "lod": 30,        # every 30 ticks (LOD only)
}

UPDATE_PRIORITIES = ("full", "reduced", "lite", "lod")


def update_priority(distance: float) -> str:
    """Return the update frequency tier for an NPC at the given distance."""
    if distance <= 24.0:
        return "full"
    if distance <= 96.0:
        return "reduced"
    if distance <= 192.0:
        return "lite"
    return "lod"


def _ageing_priority_adjustment(age_ticks: int) -> int:
    """Increase priority weight based on how long an NPC has been deferred.

    Age ticks accumulate when an NPC is skipped. After certain thresholds,
    the effective priority is raised so deferred NPCs eventually get processed.
    """
    if age_ticks >= 100:
        return 3
    if age_ticks >= 50:
        return 2
    if age_ticks >= 20:
        return 1
    return 0

# ── Region-based population batching ────────────────────────────────

def batch_npcs_by_region(npcs: List[Any], db: Any = None) -> Dict[str, List[Any]]:
    """Group NPCs by their current region for batch processing."""
    batches: Dict[str, List[Any]] = {}
    for npc in npcs:
        place = str(getattr(npc, "current_place", "home") or "home")
        rkey = region_of_place(place, db)
        batches.setdefault(rkey, []).append(npc)
    return batches

# ── Spatial NPC update with adaptive frequency ─────────────────────

def update_npcs_spatial(
    db: Any,
    *,
    day: float,
    player_position: Tuple[float, float] | None = None,
    player_positions: Optional[Sequence[Any]] = None,
    budget: int = 24,
    capacity_factor: Optional[float] = None,
    stepwise: bool = False,
    weather: Optional[str] = None,
    max_steps: int = 24,
    commit: bool = False,
) -> Dict[str, Any]:
    """Update NPCs with fair region-partitioned scheduling.

    The spatial schedule (positions, regions, tiers, ageing and budget) is owned
    by :mod:`app.npc.spatial`. Only the NPCs selected by that fair pass receive
    a persistent life simulation, so the cost is bounded by the adaptive budget
    rather than by total population. No transaction is committed here: the
    coordinator owns the commit so a later step failure rolls everything back.
    """
    from . import runtime as npc_runtime
    from . import society as npc_society
    from . import spatial as npc_spatial

    schedule = npc_spatial.run_spatial_pass(
        db,
        day=day,
        player_position=player_position,
        player_positions=player_positions,
        budget=budget,
        capacity_factor=capacity_factor,
    )

    if weather is None:
        try:
            weather = str(npc_runtime.world_environment(db).get("weather") or "clear")
        except Exception:  # noqa: BLE001 - environment optional in focused tests
            weather = "clear"

    updates: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    lod_updates: List[Dict[str, Any]] = []
    region_counts: Dict[str, int] = {}
    for region, ids in schedule["regions"].items():
        region_counts[region] = len(ids)

    model = getattr(database, "NpcLifeState", None)
    if model is not None:
        by_id = {
            str(row.npc_id): row
            for row in db.query(model).filter(
                model.npc_id.in_([detail["npc_id"] for detail in schedule["details"]])
            ).all()
        } if schedule["details"] else {}
    else:
        by_id = {}

    region_by_id = {detail["npc_id"]: detail["region"] for detail in schedule["details"]}
    for detail in schedule["details"]:
        npc = by_id.get(detail["npc_id"])
        if npc is None:
            continue
        priority = detail["tier"]
        rkey = detail["region"]
        legacy_runtime = dict(getattr(npc, "runtime", None) or {})
        legacy_runtime["spatial_tick"] = detail["last_tick"]
        legacy_runtime["spatial_priority"] = priority
        legacy_runtime["spatial_region"] = rkey
        legacy_runtime["spatial_age_ticks"] = detail["age"]
        npc.runtime = legacy_runtime
        frequency = npc_spatial.UPDATE_FREQUENCY.get(priority, 30)
        on_beat = schedule["tick"] % frequency == 0
        if not on_beat and detail["age"] < npc_spatial.FAIRNESS_AGE_LIMIT:
            entry = {
                "npc_id": detail["npc_id"], "priority": priority,
                "reason": "frequency-interval", "region": rkey,
                "age_ticks": detail["age"],
            }
            if priority == "lod":
                lod_updates.append(entry)
            else:
                skipped.append(entry)
            continue
        try:
            simulated_until = float(getattr(npc, "simulated_until", 0.0) or 0.0)
            if simulated_until >= float(day):
                outcome = {"hours": 0.0, "reason": "already-current"}
            else:
                outcome = npc_life.simulate(
                    npc, now=float(day), weather=str(weather),
                    max_steps=max_steps, daily_hook=npc_society.society_day,
                )
                npc.version = int(getattr(npc, "version", 0) or 0) + 1
            updates.append({
                "npc_id": detail["npc_id"], "priority": priority,
                "result": True, "region": rkey,
                "hours": outcome.get("hours", 0.0) if isinstance(outcome, dict) else 0.0,
                "age": detail["age"],
            })
        except Exception as exc:  # noqa: BLE001 - one bad NPC must not abort the day
            errors.append({
                "npc_id": detail["npc_id"], "priority": priority,
                "region": rkey, "error": str(exc)[:100],
            })

    for npc_id, age in schedule.get("deferred_ages", {}).items():
        skipped.append({
            "npc_id": npc_id, "reason": "fair-budget",
            "age_ticks": age, "region": region_by_id.get(npc_id),
        })

    if commit and db is not None:
        db.commit()
    else:
        db.flush()

    return {
        "updated": len(updates),
        "skipped": len(skipped) + schedule["not_due"],
        "lod": len(lod_updates),
        "errors": errors,
        "regions": region_counts,
        "budget": schedule["budget"],
        "capacity_factor": schedule["capacity_factor"],
        "distance_queries": schedule["distance_queries"],
        "deferred_ages": schedule["deferred_ages"],
        "tick": schedule["tick"],
        "details": {
            "full_updates": updates,
            "reduced_skips": skipped,
            "lod_updates": lod_updates,
        },
    }


def voice_profile(state: Any) -> Dict[str, Any]:
    identity = state.identity or {}
    base = dict(identity.get("voice") or {})
    emotions = state.emotions or {}
    pitch = float(base.get("pitch", 0.5))
    pace = float(base.get("pace", 0.5))
    pitch = npc_life.clamp(pitch + 0.10 * float(emotions.get("fear", 0.0)) + 0.05 * float(emotions.get("excitement", 0.0)) - 0.08 * float(emotions.get("sadness", 0.0)))
    pace = npc_life.clamp(pace + 0.15 * float(emotions.get("anxiety", 0.0)) + 0.10 * float(emotions.get("excitement", 0.0)) - 0.10 * float(emotions.get("exhaustion", 0.0)))
    volume = npc_life.clamp(0.5 + 0.30 * float(emotions.get("anger", 0.0)) + 0.20 * float(emotions.get("confidence", 0.0)) - 0.20 * float(emotions.get("sadness", 0.0)))
    return {
        "npc_id": str(state.npc_id),
        "pitch": round(pitch, 4),
        "pace": round(pace, 4),
        "volume": round(volume, 4),
        "emotion": npc_life.dominant_emotion(state),
        "timbre": _pick(("soft", "clear", "husky", "bright", "low"), _seed("timbre", state.npc_id)),
    }


def speech_style(state: Any) -> Dict[str, Any]:
    style = dict((state.identity or {}).get("communication_style") or {})
    return {
        "directness": float(style.get("directness", 0.5)),
        "formality": float(style.get("formality", 0.5)),
        "verbosity": float(style.get("verbosity", 0.5)),
        "warmth": float(style.get("warmth", 0.5)),
        "humour": float(style.get("humour", 0.5)),
    }


def lip_sync(text: str) -> List[Dict[str, Any]]:
    """Coarse visemes derived from the text (client refines with audio)."""
    frames: List[Dict[str, Any]] = []
    for index, character in enumerate(text.lower()):
        if index >= VISEME_LIMIT:
            break
        if character in VOWELS:
            viseme = "A"
        elif character.isalpha():
            viseme = "M" if character in "mbp" else "E"
        else:
            continue
        frames.append({"t": round(index * 0.08, 3), "viseme": viseme})
    return frames


def animation_cues(state: Any, *, context: str = "talk", text: str = "") -> Dict[str, Any]:
    emotion = npc_life.dominant_emotion(state)
    personality = state.personality or {}
    eye_contact = npc_life.clamp(
        0.3 + 0.5 * float(personality.get("confidence", 0.5)) - 0.3 * float(personality.get("introversion", 0.5))
    )
    return {
        "facial_expression": FACIAL_EXPRESSIONS.get(emotion, "neutral"),
        "gesture": GESTURES.get(emotion, "subtle movement"),
        "eye_contact": round(eye_contact, 3),
        "body_language": "open" if float(state.mood or 0.0) >= 0.0 else "closed",
        "context": context,
        "lip_sync": lip_sync(text),
    }


def speech_timeline(state: Any, text: str, *, max_seconds: float = 8.0) -> Dict[str, Any]:
    """Emotion-paced viseme timeline for one spoken line."""
    voice = voice_profile(state)
    pace = 0.7 + 0.6 * float(voice["pace"])
    pause_marks = [
        (index, 0.15) for index, character in enumerate(str(text).lower()[:VISEME_LIMIT])
        if character in ".,!?;:"
    ]
    frames: List[Dict[str, Any]] = []
    for frame in lip_sync(text):
        index = round(float(frame["t"]) / 0.08)
        extra = sum(duration for position, duration in pause_marks if position <= index)
        moment = round((float(frame["t"]) + extra) / pace, 3)
        if moment <= max_seconds:
            frames.append({"t": moment, "viseme": frame["viseme"]})
    duration = round(min(max_seconds, frames[-1]["t"] + 0.2) if frames else 0.0, 3)
    return {
        "visemes": frames, "duration": duration, "voice": voice,
        "emotion": npc_life.dominant_emotion(state), "text_length": len(str(text)),
    }


def interruption_reaction(state: Any, *, kind: str = "interrupted", urgency: float = 0.5) -> Dict[str, Any]:
    """How the NPC visibly reacts when cut off mid-action or mid-sentence."""
    stability = float((state.personality or {}).get("emotional_stability", 0.5))
    urgency = npc_life.clamp(urgency)
    surprise = npc_life.clamp(0.3 + 0.4 * urgency - 0.2 * stability)
    expression = "startled" if surprise > 0.5 else "attentive"
    gesture = "hands up" if surprise > 0.5 else "turns toward sound"
    line = _pick(
        ("Sorry - what was that?", "One moment.", "Hold on, I lost my thought.", "Yes? I'm listening."),
        _seed("interrupt", state.npc_id, kind, int(urgency * 10)),
    )
    voice = voice_profile(state)
    voice["pitch"] = round(npc_life.clamp(float(voice["pitch"]) + 0.1 * surprise), 4)
    return {
        "kind": kind, "expression": expression, "gesture": gesture, "line": line,
        "voice": voice, "surprise": round(surprise, 4),
        "recover_seconds": round(1.0 + 2.0 * (1.0 - stability), 2),
    }


def dialogue_distance(metres: float) -> Dict[str, Any]:
    distance = max(0.0, float(metres))
    if distance > 12.0:
        return {"audible": False, "volume": 0.0, "style": "out-of-range"}
    if distance > 6.0:
        return {"audible": True, "volume": round(1.0 - distance / 15.0, 3), "style": "call"}
    if distance < 1.0:
        return {"audible": True, "volume": 1.0, "style": "whisper"}
    return {"audible": True, "volume": round(1.0 - distance / 15.0, 3), "style": "normal"}


def ambient_audio(place: str, hour: float) -> str:
    bucket = "morning" if 5 <= hour < 12 else ("day" if hour < 17 else ("evening" if hour < 22 else "night"))
    indoor = place in ("cafe", "studio", "boutique", "home", "workplace", "school")
    return f"{place}-{'indoor' if indoor else 'street'}-{bucket}"


def voice_fallback(state: Any) -> Dict[str, Any]:
    """Text-only presentation when speech generation is unavailable."""
    return {
        "mode": "text",
        "reason": "no-speech-provider",
        "style": speech_style(state),
        "voice": voice_profile(state),
    }


def presentation_state(state: Any, *, session_id: str, day: float = 0.0, text: str = "") -> Dict[str, Any]:
    """Versioned snapshot used to keep sessions consistent."""
    return {
        "npc_id": str(state.npc_id),
        "session_id": session_id,
        "version": int(state.version or 0),
        "day": round(float(day), 3),
        "place": str(state.current_place),
        "activity": str(state.current_activity),
        "voice": voice_profile(state),
        "animation": animation_cues(state, text=text),
        "speech": speech_timeline(state, text) if text else None,
        "appearance": appearance_profile(state),
    }


def merge_presentation(states: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Resolve per-NPC presentation conflicts by version (newer wins)."""
    by_npc: Dict[str, List[Dict[str, Any]]] = {}
    for state in states:
        by_npc.setdefault(str(state.get("npc_id")), []).append(state)
    merged: Dict[str, Any] = {}
    conflicts: List[Dict[str, Any]] = []
    for npc_id, versions in by_npc.items():
        versions.sort(key=lambda entry: int(entry.get("version", 0)), reverse=True)
        winner = versions[0]
        merged[npc_id] = winner
        tied = [entry for entry in versions if int(entry.get("version", 0)) == int(winner.get("version", 0))]
        if len(tied) > 1 and any(entry != tied[0] for entry in tied[1:]):
            conflicts.append({"npc_id": npc_id, "version": winner.get("version")})
    return {"merged": merged, "conflicts": conflicts}



__all__ = [
    "AVATAR_FORMS", "MAX_TOTAL_POPULATION", "NAME_POOL", "PALETTES", "POPULATION_PROFILES", "WARDROBE_STYLES",
    "ambient_audio", "animation_cues", "appearance_profile", "dialogue_distance", "distribute_population",
    "ensure_unique_identity", "identity_fingerprint", "interruption_reaction", "lip_sync", "merge_presentation",
    "migrate_npcs_between_districts", "personality_distance", "population_plan", "population_snapshot",
    "relocate_npc", "should_present", "speech_style", "speech_timeline", "stamp_identity", "unique_roster",
    "uniqueness_report", "verify_identity", "voice_fallback", "voice_profile",
]
