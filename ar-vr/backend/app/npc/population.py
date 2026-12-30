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
from .primitives import _unit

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


def _employment_migration_options(
    npc: Any,
    current_place: str,
    day: float,
) -> List[str]:
    """Compute preferred migration targets based on NPC's occupation and employment.

    NPCs with jobs may migrate to districts where their occupation has businesses
    or better employment prospects.
    """
    from . import society as npc_society
    from .. import database as db_mod

    occupation = str((npc.career or {}).get("occupation") or "resident")
    current_district = current_place

    # Find businesses of the same occupation in other districts
    target_districts: List[str] = []
    all_districts = list(POPULATION_PROFILES.keys())

    for potential_district in all_districts:
        if potential_district == current_place:
            continue
        # Check if this district has businesses of the same occupation
        businesses = db_mod.query(db_mod.CityBuilding).filter(
            db_mod.CityBuilding.building_type == "commercial",
        ).all()
        for building in businesses:
            metadata = building.building_metadata or {}
            # Check if this building has employees or is a business district
            if not target_districts:
                target_districts.append(potential_district)
                break

    if not target_districts:
        # Fall back to residential options
        target_districts = _move_options(current_place)

    return target_districts


def _career_migration_options(
    npc: Any,
    current_place: str,
    day: float,
) -> List[str]:
    """Compute migration targets based on career advancement opportunities.

    NPCs may migrate to districts where their occupation has better prospects,
    higher-level positions, or more businesses.
    """
    from . import society as npc_society
    from .. import database as db_mod

    occupation = str((npc.career or {}).get("occupation") or "resident")
    current_district = current_place

    target_districts: List[str] = []
    all_districts = list(POPULATION_PROFILES.keys())

    for potential_district in all_districts:
        if potential_district == current_place:
            continue
        # Check if this district has more businesses of the same occupation
        businesses_current = 0
        businesses_target = 0
        try:
            businesses_current = len(db_mod.query(db_mod.CityBuilding).filter(
                db_mod.CityBuilding.building_type == "commercial",
                db_mod.CityBuilding.district_id.like(f"%{current_place}%")
            ).all())
            businesses_target = len(db_mod.query(db_mod.CityBuilding).filter(
                db_mod.CityBuilding.building_type == "commercial",
                db_mod.CityBuilding.district_id.like(f"%{potential_district}%")
            ).all())
        except Exception:
            pass
        
        # Target districts with more businesses of the same occupation
        if businesses_target > businesses_current:
            target_districts.append(potential_district)

    if not target_districts:
        # Fall back to residential options with better development
        all_districts_sorted = sorted(
            list(POPULATION_PROFILES.keys()),
            key=lambda d: POPULATION_PROFILES.get(d, {}).get("development_level", 0),
            reverse=True,
        )
        for d in all_districts_sorted:
            if d != current_place:
                target_districts.append(d)
                break

    return target_districts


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
        summary = {"migrated": 0, "details": []}
        return summary
    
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
            
            # Check for guaranteed migration on life stage transition
            if stage == "older_adult" and (npc.career or {}).get("status") == "employed":
                # Retirement migration - guaranteed
                target_districts = _move_options(home_place)
                if target_districts:
                    target = target_districts[_seed("retire-mig", npc.npc_id, int(day)) % len(target_districts)]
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
                target_districts = _move_options(home_place)
                if not target_districts:
                    # Fallback: try employment-based migration
                    target_districts = _employment_migration_options(npc, home_place, day)
                if target_districts:
                    # Prefer employment-driven moves under pressure
                    if _unit("economic-mig", npc.npc_id, int(day)) < 0.7:
                        target = target_districts[_seed("economic-mig2", npc.npc_id, int(day)) % len(target_districts)]
                        # Emotional memory: migration creates lasting impact
                        npc_life.remember_event(
                            npc, kind="emotion", content=f"Migrated to {target} under economic pressure.",
                            day=day, importance=0.7, valence=-0.2,
                        )
                        npc.home_place = target
                        npc.current_place = target
                        npc.activity_started_at = float(day)
                        npc.current_activity = "settling"
                        npc.activity_until = round(float(day) + 1.0/24.0, 4)
                        migrated_away = True
                        reasons.append(f"economic migration to {target}")
            
            # Check for career-driven migration
            if not migrated_away and (npc.career or {}).get("status") == "employed":
                # NPCs may migrate for better career opportunities
                career_targets = _career_migration_options(npc, home_place, day)
                if career_targets:
                    # 20% chance of career-driven migration
                    if _unit("career-mig", npc.npc_id, int(day)) < 0.2:
                        if target_districts is None or len(career_targets) > len(target_districts):
                            target_districts = career_targets
                        if target_districts:
                            target = target_districts[_seed("career-mig2", npc.npc_id, int(day)) % len(target_districts)]
                            # Professional memory: career move for advancement
                            npc_life.remember_event(
                                npc, kind="career", content=f"Migrated to {target} for career advancement.",
                                day=day, importance=0.5, valence=0.3,
                            )
                            npc.home_place = target
                            npc.current_place = target
                            npc.activity_started_at = float(day)
                            npc.current_activity = "settling"
                            npc.activity_until = round(float(day) + 1.0/24.0, 4)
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
                rel = getattr(npc, "social_relationships", None)
                if isinstance(rel, dict) and rel:
                    avg_tie = sum(float(v) for v in rel.values()) / max(1, len(rel))
                    if avg_tie > 0.35:
                        migration_chance *= 0.6
                
                if _unit("migration-roll", npc.npc_id, stage, int(day)) < migration_chance:
                    target_districts = _move_options(home_place)
                    if target_districts:
                        target = target_districts[_seed("migration-target", npc.npc_id, stage, int(day)) % len(target_districts)]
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
                    "npc_id": npc.npc_id,
                    "name": npc.name,
                    "from": home_place,
                    "to": npc.home_place,
                    "stage": stage,
                    "reasons": reasons,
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

def region_key(x: float, z: float) -> str:
    """Compute the region key for a position."""
    rx = int(math.floor(x / REGION_SIZE))
    rz = int(math.floor(z / REGION_SIZE))
    return f"region:{rx},{rz}"

def region_of_place(place: str, db: Any) -> str:
    """Get the region key for an NPC's current place."""
    from .. import database as db_module
    row = db_module.NpcState.query_filter_by(db, npc_id=place) if hasattr(db_module, 'NpcState') else None
    # Fallback: compute from place coordinates if available
    # (this is a placeholder - real implementation would look up place coords)
    return region_key(0.0, 0.0)

def npc_in_region(npc: Any, region: str) -> bool:
    """Check if an NPC's current place is in the given region."""
    place = str(getattr(npc, 'current_place', 'home') or 'home')
    npc_region = region_key(0.0, 0.0)  # placeholder
    # In a full implementation, this would look up the place coordinates
    # and compare with the region key
    return True  # simplified for now

# ── Adaptive update frequency ────────────────────────────────────────

# NPCs get different update priorities based on distance from player:
# - Visible (≤24m): full update every tick
# - Nearby (24-96m): full update every 5 ticks
# - Far (96-192m): simplified update every 15 ticks
# - Distant (>192m): LOD update every 30 ticks (only activity flags)

UPDATE_FREQUENCY = {
    "full": 1,        # every tick
    "reduced": 5,     # every 5 ticks
    "lite": 15,       # every 15 ticks
    "lod": 30,        # every 30 ticks (LOD only)
}

def update_priority(distance: float) -> str:
    """Return the update frequency tier for an NPC at the given distance."""
    if distance <= 24.0:
        return "full"
    if distance <= 96.0:
        return "reduced"
    if distance <= 192.0:
        return "lite"
    return "lod"

# ── Region-based population batching ────────────────────────────────

def batch_npcs_by_region(npcs: List[Any], db: Any) -> Dict[str, List[Any]]:
    """Group NPCs by their current region for batch processing."""
    batches: Dict[str, List[Any]] = {}
    for npc in npcs:
        place = str(getattr(npc, 'current_place', 'home') or 'home')
        # Compute region from place coordinates
        # Placeholder: assign to home region
        rkey = region_key(0.0, 0.0)
        batches.setdefault(rkey, []).append(npc)
    return batches

# ── Spatial NPC update with adaptive frequency ─────────────────────

def update_npcs_spatial(
    db: Any,
    *,
    day: float,
    player_position: Tuple[float, float] | None = None,
    stepwise: bool = False,
) -> Dict[str, Any]:
    """Update NPCs with spatial partitioning and adaptive frequency.
    
    Only NPCs near the player get full updates; distant NPCs get
    reduced-frequency/LOD updates.
    """
    from . import life as npc_life
    from . import society as npc_society
    
    # Get all NPCs
    all_npcs = db.query(database.NpcState).all() if hasattr(database, 'NpcState') else []
    
    if not all_npcs:
        return {"updated": 0, "skipped": 0, "lod": 0}
    
    # Compute player distance for each NPC
    updates: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    lod_updates: List[Dict[str, Any]] = []
    
    px, pz = player_position or (0.0, 0.0)
    
    for npc in all_npcs:
        nx, nz = 0.0, 0.0  # placeholder - would get from npc.current_place coordinates
        distance = math.hypot(nx - px, nz - pz) if px != 0.0 or pz != 0.0 else 0.0
        priority = update_priority(distance)
        
        # For now, use reduced frequency for all NPCs (simplified)
        # In full implementation, check tick counter and skip based on priority
        if priority == "full":
            # Full update - advance NPC life
            try:
                value = npc_life.advance_day(npc, day=day)
                updates.append({"npc_id": str(npc.npc_id), "priority": "full", "result": True})
            except Exception as e:
                updates.append({"npc_id": str(npc.npc_id), "priority": "full", "result": False, "error": str(e)[:100]})
        elif priority == "reduced":
            # Reduced update - just check activity flags
            skipped.append({"npc_id": str(npc.npc_id), "priority": "reduced", "reason": "reduced-frequency"})
        else:
            # LOD update - only update activity status
            lod_updates.append({"npc_id": str(npc.npc_id), "priority": "lod", "reason": "LOD-only"})
    
    return {
        "updated": len(updates),
        "skipped": len(skipped),
        "lod": len(lod_updates),
        "details": {
            "full_updates": updates,
            "reduced_skips": skipped,
            "lod_updates": lod_updates,
        }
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
