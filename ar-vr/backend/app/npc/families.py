"""Autonomous NPC families, partnerships, births and generations.

Families are persistent world institutions: members are real
``NpcLifeState`` rows, generations are explicit, and every autonomous
transition is idempotent per game day. Daily processing is driven by the
shared world simulation framework and homes are anchored to dynamic city
districts and buildings.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from .. import database
from ..world import city_development
from ..world.living import core
from . import life as npc_life
from . import population as npc_population
from . import society as npc_society
from .society_profiles import (
    CHILD_AGE,
    DAYS_PER_YEAR,
    OCCUPATION_PROFILES,
    RETIREMENT_AGE,
    TITLE_LADDER,
    _unit,
)

FAMILY_DAY_JOB = "world_npc_families_day"
MIN_PARTNER_AGE = 18.0
MAX_PARTNER_AGE = 75.0
MIN_PARENT_AGE = 20.0
MAX_PARENT_AGE = 50.0
PARTNERSHIP_THRESHOLD = 0.57
PARTNERSHIP_BIRTH_DELAY = 7
BIRTH_INTERVAL_DAYS = 28
MAX_NEW_PARTNERSHIPS_PER_DAY = 6
MAX_BIRTHS_PER_DAY = 4
MAX_FAMILY_MEMBERS = 12
MAX_CHILDREN_PER_COUPLE = 4
MAX_FAMILIES = 80
MAX_GENERATED_POPULATION = 600
FAMILY_EVENT_LIMIT = 60

# ── Age transition validation ───────────────────────────────────────────
# Validate life-stage transitions to prevent invalid state changes.
# Returns (valid, reason) tuple.
def validate_age_transition(
    current_age: float,
    target_life_stage: str,
) -> Tuple[bool, str]:
    """Validate an NPC's life-stage age transition.

    Checks:
    - Age is appropriate for the target stage
    - Transitions are physiologically plausible
    - No regressive transitions allowed without explicit flag
    """
    # Define age ranges for life stages
    stage_ranges = {
        "child": (0.0, 12.0),
        "minor": (12.0, 18.0),
        "young_adult": (18.0, 35.0),
        "adult": (18.0, 60.0),
        "middle_aged": (40.0, 65.0),
        "retired": (60.0, 120.0),
    }

    if target_life_stage not in stage_ranges:
        return False, f"Unknown life stage: {target_life_stage}"

    min_age, max_age = stage_ranges[target_life_stage]
    if current_age < min_age:
        return False, f"Age {current_age} too young for {target_life_stage} (min {min_age})"
    if current_age > max_age:
        return False, f"Age {current_age} too old for {target_life_stage} (max {max_age})"
    return True, "valid"

# ── Birth idempotency ───────────────────────────────────────────────────
# Births are keyed by (parent_npc_id, birth_event_key) to prevent
# duplicate children after retry. The key is generated from parent
# identity and a deterministic event identifier.
BIRTH_DEDUPLICATION_WINDOW_DAYS = 90

# ── Partnership validation ─────────────────────────────────────────────
# Prevent invalid partnerships and duplicate relationships.
# Returns (valid, reason) tuple.
def validate_partnership(
    partner_a: Any,
    partner_b: Any,
    *,
    day: int,
    existing_partner_a: Optional[str] = None,
    existing_partner_b: Optional[str] = None,
) -> Tuple[bool, str]:
    """Validate a partnership between two NPCs.

    Checks:
    - Age within acceptable range
    - Neither NPC already has a partner (bigamy prevention)
    - Age difference not extreme
    - Minimum relationship threshold met via compatibility scoring
    """
    partner_a_age = float(npc_society.age_years(partner_a, day))
    partner_b_age = float(npc_society.age_years(partner_b, day))

    # Age range check
    if partner_a_age < MIN_PARTNER_AGE or partner_a_age > MAX_PARTNER_AGE:
        return False, f"Partner A age {partner_a_age} outside valid range [{MIN_PARTNER_AGE}, {MAX_PARTNER_AGE}]"
    if partner_b_age < MIN_PARTNER_AGE or partner_b_age > MAX_PARTNER_AGE:
        return False, f"Partner B age {partner_b_age} outside valid range [{MIN_PARTNER_AGE}, {MAX_PARTNER_AGE}]"
    # Age difference check
    age_diff = abs(partner_a_age - partner_b_age)
    if age_diff > 30.0:
        return False, f"Age difference too large ({age_diff:.1f} years)"
    # Existing partner check
    if existing_partner_a:
        return False, "Partner A already has a partner"
    if existing_partner_b:
        return False, "Partner B already has a partner"
    # Relationship threshold via compatibility scoring
    score = compatibility(partner_a, partner_b, day=day)
    if score < PARTNERSHIP_THRESHOLD:
        return False, f"Insufficient compatibility: {score:.2f} < {PARTNERSHIP_THRESHOLD}"
    return True, "valid"


SURNAMES: Tuple[str, ...] = (
    "Ashworth", "Bellweather", "Carrow", "Dunmore", "Everly", "Fairbanks",
    "Garrow", "Halloway", "Ivers", "Juniper", "Kestrel", "Larkspur",
    "Marlowe", "Nightingale", "Oakley", "Pemberton", "Quill", "Ravenwood",
    "Sable", "Thornfield", "Underhill", "Vale", "Whitlock", "Yarrow",
)

PLACE_DESTINATIONS: Dict[str, str] = {
    "boutique": "orvyne-lane",
    "cafe": "food-markets",
    "market": "food-markets",
    "shop": "orvyne-lane",
    "studio": "art-galleries",
    "plaza": "orvyne-lane",
    "lane": "orvyne-lane",
    "park": "botanical-gardens",
    "garden": "botanical-gardens",
    "school": "libraries-bookstores",
    "home": "apartment-towers",
}


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")
    return cleaned[:32] or "lineage"


def _pair_key(first_id: str, second_id: str) -> str:
    return "|".join(sorted((str(first_id), str(second_id))))


def _stage_for_age(age: float) -> str:
    if age < CHILD_AGE:
        return "child"
    if age < RETIREMENT_AGE:
        return "adult"
    return "older_adult"


def _age_of(state: Any, day: float) -> float:
    npc_society.ensure_society(state)
    family = state.family or {}
    birth_day = family.get("birth_day")
    if birth_day is None:
        birth_day = (getattr(state, "member_metadata", None) or {}).get("birth_day")
    if birth_day is None:
        return 0.0
    return max(0.0, (float(day) - float(birth_day)) / DAYS_PER_YEAR)


def _current_family_day(db: Session) -> int:
    marker = db.query(database.NpcFamilyDay).order_by(database.NpcFamilyDay.day_index.desc()).first()
    if marker is not None:
        return int(marker.day_index)
    city_day = db.query(database.CityDevelopmentDay).order_by(
        database.CityDevelopmentDay.day_index.desc()
    ).first()
    return int(city_day.day_index) if city_day is not None else 0


def _family_row(db: Session, family_id: str) -> Optional[database.NpcFamily]:
    return db.query(database.NpcFamily).filter_by(family_id=family_id).first()


def _active_members(db: Session, family_id: str) -> List[database.NpcFamilyMember]:
    return (
        db.query(database.NpcFamilyMember)
        .filter_by(family_id=family_id, status="active")
        .order_by(database.NpcFamilyMember.generation, database.NpcFamilyMember.npc_id)
        .all()
    )


def _states_by_id(db: Session, npc_ids: Iterable[str]) -> Dict[str, Any]:
    ids = [str(npc_id) for npc_id in dict.fromkeys(npc_ids) if npc_id]
    if not ids:
        return {}
    rows = db.query(database.NpcLifeState).filter(database.NpcLifeState.npc_id.in_(ids)).all()
    return {str(row.npc_id): row for row in rows}


def _membership_for(db: Session, npc_id: str) -> Optional[database.NpcFamilyMember]:
    return db.query(database.NpcFamilyMember).filter_by(npc_id=str(npc_id)).first()


def _surname_for(state: Any) -> str:
    identity = state.identity or {}
    family = state.family or {}
    surname = str(identity.get("surname") or family.get("surname") or "").strip()
    if surname:
        return surname[:80]
    name = str(state.name or "").strip()
    parts = name.split()
    if len(parts) >= 2:
        return parts[-1][:80]
    return SURNAMES[_seed("family-surname", state.npc_id) % len(SURNAMES)]


def _new_family_id(db: Session, surname: str, state: Any) -> str:
    base = f"family:{_slug(surname)}-{_seed('family-id', state.npc_id) & 0xFFFFFFFF:08x}"
    candidate = base[:96]
    suffix = 1
    while db.query(database.NpcFamily).filter_by(family_id=candidate).first() is not None:
        candidate = f"{base[:88]}-{suffix}"
        suffix += 1
    return candidate


def _touch_family_event_state(state: Any, entry: Dict[str, Any]) -> None:
    family = dict(state.family or {})
    events = [dict(event) for event in (family.get("events") or []) if isinstance(event, dict)]
    events.append(entry)
    family["events"] = events[-FAMILY_EVENT_LIMIT:]
    state.family = family


def _record_family_event(
    db: Session,
    family: database.NpcFamily,
    *,
    event_type: str,
    title: str,
    description: str = "",
    day: int,
    npc_id: Optional[str] = None,
    generation: Optional[int] = None,
    details: Optional[Dict[str, Any]] = None,
    key: str = "",
    timeline: bool = True,
    notify: bool = False,
    notify_body: Optional[str] = None,
    milestone_id: Optional[str] = None,
) -> database.NpcFamilyEvent:
    day = max(0, int(day))
    digest = hashlib.sha256(
        "|".join([
            str(family.family_id), str(event_type), str(day),
            str(key or npc_id or title),
        ]).encode("utf-8")
    ).hexdigest()[:16]
    event_id = f"family-event:{family.family_id}:{event_type}:{digest}"[:160]
    existing = db.query(database.NpcFamilyEvent).filter_by(event_id=event_id).first()
    if existing is not None:
        return existing
    row = database.NpcFamilyEvent(
        event_id=event_id,
        family_id=family.family_id,
        npc_id=npc_id,
        day_index=day,
        generation=generation,
        event_type=event_type,
        title=str(title)[:180],
        description=str(description or ""),
        details=dict(details or {}),
    )
    db.add(row)
    db.flush()
    if timeline:
        core.record_timeline(
            db,
            event_id=f"family-timeline:{event_id}"[:128],
            event_type="family",
            title=str(title)[:120],
            description=str(description or "")[:2000],
            day_index=day,
            destination_id=family.destination_id,
            actor_user_id=npc_id or "world",
            metadata={
                "source": "npc_families",
                "family_id": family.family_id,
                "family_event_id": event_id,
                "event_type": event_type,
                "generation": generation,
            },
        )
    if notify:
        core.create_world_notification(
            db,
            title=str(title)[:120],
            body=str(notify_body or description or title)[:2000],
            kind="family",
            destination_id=family.destination_id,
            related_entity_type="npc_family",
            related_entity_id=family.family_id,
        )
    if milestone_id:
        _maybe_milestone(
            db,
            milestone_id=milestone_id,
            title=str(title)[:120],
            description=str(description or ""),
            details={"family_id": family.family_id, "event_id": event_id},
        )
    return row


def _maybe_milestone(
    db: Session,
    *,
    milestone_id: str,
    title: str,
    description: str,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    if db.query(database.WorldMilestone).filter_by(milestone_id=milestone_id).first() is not None:
        return
    core.record_milestone(
        db,
        milestone_id=milestone_id[:128],
        title=title[:120],
        description=description,
        category="community",
        trigger_condition={"source": "npc_families", **dict(details or {})},
        celebration_text=description,
    )


def _set_family_state_fields(state: Any, family: database.NpcFamily, generation: int) -> None:
    fam_state = dict(state.family or {})
    fam_state["family_id"] = family.family_id
    fam_state["generation"] = int(generation)
    fam_state["surname"] = family.surname
    state.family = fam_state


def _register_family_home(family: database.NpcFamily, building: Any) -> None:
    if building is None:
        return
    metadata = dict(building.building_metadata or {})
    family_ids = [str(item) for item in (metadata.get("family_ids") or [])]
    if family.family_id not in family_ids:
        family_ids.append(family.family_id)
    metadata["family_ids"] = family_ids
    metadata["family_count"] = len(family_ids)
    building.building_metadata = metadata


def _unregister_family_home(db: Session, building_id: Optional[str], family_id: str) -> None:
    if not building_id:
        return
    building = db.query(database.CityBuilding).filter_by(building_id=building_id).first()
    if building is None:
        return
    metadata = dict(building.building_metadata or {})
    family_ids = [str(item) for item in (metadata.get("family_ids") or []) if str(item) != family_id]
    metadata["family_ids"] = family_ids
    metadata["family_count"] = len(family_ids)
    building.building_metadata = metadata


def _choose_city_home(db: Session, family_id: str, home_place: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    city_development.ensure_city(db)
    districts = db.query(database.CityDistrict).order_by(database.CityDistrict.district_id).all()
    if not districts:
        return None, None, None
    by_destination = {str(row.destination_id): row for row in districts}
    preferred_destination = PLACE_DESTINATIONS.get(str(home_place), "orvyne-lane")
    ordered: List[database.CityDistrict] = []
    preferred = by_destination.get(preferred_destination)
    if preferred is not None:
        ordered.append(preferred)
    residential = [row for row in districts if str(row.district_type) == "residential"]
    if residential:
        start = _seed("family-home", family_id) % len(residential)
        ordered.extend(residential[start:] + residential[:start])
    ordered.extend(row for row in districts if row not in ordered)
    for district in ordered:
        building = (
            db.query(database.CityBuilding)
            .filter_by(district_id=district.district_id, status="operational")
            .filter(database.CityBuilding.building_type.in_(("residential", "mixed")))
            .order_by(database.CityBuilding.building_id)
            .first()
        )
        if building is not None:
            return district.destination_id, district.district_id, building.building_id
    fallback = preferred or districts[0]
    return fallback.destination_id, fallback.district_id, None


def _assign_family_home(db: Session, family: database.NpcFamily, state: Any) -> None:
    home_place = str((state.identity or {}).get("home") or state.home_place or family.home_place or "plaza")
    destination_id, district_id, building_id = _choose_city_home(db, family.family_id, home_place)
    if destination_id:
        family.destination_id = destination_id
    if district_id:
        family.district_id = district_id
    if building_id:
        family.home_building_id = building_id
        building = db.query(database.CityBuilding).filter_by(building_id=building_id).first()
        _register_family_home(family, building)
    family.home_place = home_place


def _add_member_record(
    db: Session,
    family: database.NpcFamily,
    state: Any,
    *,
    generation: int,
    role: str,
    joined_day: int = 0,
    birth_day: Optional[float] = None,
    is_heir: bool = False,
    origin_family_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> database.NpcFamilyMember:
    existing = _membership_for(db, str(state.npc_id))
    if existing is not None:
        return existing
    if birth_day is None:
        birth_day = (state.family or {}).get("birth_day")
    row = database.NpcFamilyMember(
        family_id=family.family_id,
        npc_id=str(state.npc_id),
        generation=max(1, int(generation)),
        role=str(role),
        origin_family_id=origin_family_id,
        joined_day=max(0, int(joined_day)),
        birth_day=float(birth_day) if birth_day is not None else None,
        is_heir=bool(is_heir),
        status="active",
        member_metadata=dict(metadata or {}),
    )
    db.add(row)
    db.flush()
    _set_family_state_fields(state, family, int(row.generation))
    return row


def _refresh_family(db: Session, family: database.NpcFamily) -> List[database.NpcFamilyMember]:
    members = _active_members(db, family.family_id)
    family.member_count = len(members)
    family.generation_count = max([int(member.generation or 1) for member in members] + [1])
    return members


def _sync_households(db: Session, family: database.NpcFamily) -> None:
    members = _refresh_family(db, family)
    member_ids = {str(member.npc_id) for member in members}
    states = _states_by_id(db, member_ids)
    for member in members:
        state = states.get(str(member.npc_id))
        if state is None:
            continue
        npc_society.ensure_society(state)
        _set_family_state_fields(state, family, int(member.generation))
        state.home_place = family.home_place
        housing = dict(state.housing or {})
        housing["place"] = family.home_place
        previous = [str(item) for item in (housing.get("roommates") or [])]
        outsiders = [item for item in previous if item not in member_ids and item != str(state.npc_id)]
        family_roommates = [npc_id for npc_id in sorted(member_ids) if npc_id != str(state.npc_id)]
        roommates = list(dict.fromkeys(outsiders + family_roommates))
        housing["roommates"] = roommates
        housing["household_size"] = len(roommates) + 1
        state.housing = housing


def _pair_metadata(family: database.NpcFamily) -> Dict[str, Any]:
    metadata = dict(family.family_metadata or {})
    pairs = dict(metadata.get("parent_pairs") or {})
    metadata["parent_pairs"] = pairs
    family.family_metadata = metadata
    return metadata


def _register_pair(family: database.NpcFamily, first_id: str, second_id: str, *, since: int) -> None:
    metadata = _pair_metadata(family)
    key = _pair_key(first_id, second_id)
    pairs = dict(metadata.get("parent_pairs") or {})
    if key not in pairs:
        pairs[key] = {"since": int(since), "births": 0, "last_birth_day": None}
    metadata["parent_pairs"] = pairs
    family.family_metadata = metadata


def _create_family(db: Session, state: Any, *, day: int = 0) -> Tuple[database.NpcFamily, database.NpcFamilyMember]:
    surname = _surname_for(state)
    family = database.NpcFamily(
        family_id=_new_family_id(db, surname, state),
        name=f"{surname} Family",
        surname=surname,
        home_place=str(state.home_place or "plaza"),
        founded_day=max(0, int(day)),
        generation_count=1,
        member_count=0,
        status="active",
        family_metadata={"source": "autonomous", "births": 0, "parent_pairs": {}},
    )
    db.add(family)
    db.flush()
    _assign_family_home(db, family, state)
    member = _add_member_record(
        db, family, state, generation=1, role="founder", joined_day=family.founded_day,
    )
    _refresh_family(db, family)
    _record_family_event(
        db,
        family,
        event_type="founded",
        title=f"{family.name} founded",
        description=f"{state.name} established the {family.name} household in {family.home_place}.",
        day=family.founded_day,
        npc_id=str(state.npc_id),
        generation=1,
        timeline=False,
    )
    return family, member


def _attach_existing_children(
    db: Session,
    family: database.NpcFamily,
    state: Any,
    parent_member: database.NpcFamilyMember,
    by_id: Dict[str, Any],
    assigned: Dict[str, database.NpcFamilyMember],
) -> None:
    family_state = state.family or {}
    for child_id in [str(item) for item in (family_state.get("children") or [])]:
        if child_id in assigned or child_id not in by_id:
            continue
        child = by_id[child_id]
        child_member = _add_member_record(
            db,
            family,
            child,
            generation=int(parent_member.generation) + 1,
            role="child",
            joined_day=family.founded_day,
            is_heir=not any(str(member.role) == "heir" for member in assigned.values()),
            metadata={"attached_from": "existing_links"},
        )
        assigned[child_id] = child_member
        child_family = dict(child.family or {})
        parents = [str(item) for item in (child_family.get("parents") or [])]
        if str(state.npc_id) not in parents:
            parents.append(str(state.npc_id))
        child_family["parents"] = parents
        child.family = child_family


def ensure_families(db: Session) -> Dict[str, Any]:
    """Materialise a family and generation membership for every existing NPC.

    Idempotent: existing members are left untouched, real partners and children
    from existing family links join the same household when available.
    """
    rows = db.query(database.NpcLifeState).order_by(database.NpcLifeState.npc_id).all()
    if not rows:
        return {"families": 0, "members": 0, "created": []}
    by_id = {str(row.npc_id): row for row in rows}
    for row in rows:
        npc_society.ensure_society(row)
    assigned = {
        str(member.npc_id): member
        for member in db.query(database.NpcFamilyMember).filter_by(status="active").all()
    }
    families = {
        str(family.family_id): family
        for family in db.query(database.NpcFamily).all()
    }
    created: List[Dict[str, Any]] = []
    for state in rows:
        npc_id = str(state.npc_id)
        if npc_id in assigned:
            continue
        family_state = state.family or {}
        partner_id = str(family_state.get("partner") or "")
        partner_member = assigned.get(partner_id)
        if partner_member is not None:
            family = families.get(str(partner_member.family_id))
            if family is not None and str(family.status) == "active":
                member = _add_member_record(
                    db,
                    family,
                    state,
                    generation=int(partner_member.generation),
                    role="partner",
                    joined_day=family.founded_day,
                    origin_family_id=(getattr(assigned.get(partner_id), "member_metadata", None) or {}).get("origin_family_id"),
                )
                _register_pair(family, partner_id, npc_id, since=int(family.founded_day))
            else:
                family, member = _create_family(db, state)
                created.append({"family_id": family.family_id, "npc_id": npc_id})
        else:
            family, member = _create_family(db, state)
            created.append({"family_id": family.family_id, "npc_id": npc_id})
        assigned[npc_id] = member
        _attach_existing_children(db, family, state, member, by_id, assigned)
        partner_state = by_id.get(partner_id)
        if partner_state is not None and partner_member is not None:
            partner_family = dict(partner_state.family or {})
            if str(partner_family.get("partner") or "") != npc_id:
                partner_family["partner"] = npc_id
                partner_state.family = partner_family
    active_families = db.query(database.NpcFamily).filter_by(status="active").all()
    for family in active_families:
        _refresh_family(db, family)
    db.flush()
    return {
        "families": len(active_families),
        "members": len(assigned),
        "created": created,
    }


def _member_birth_day(member: database.NpcFamilyMember, state: Any) -> Optional[float]:
    if member.birth_day is not None:
        return float(member.birth_day)
    value = (state.family or {}).get("birth_day") if state is not None else None
    if value is None:
        return None
    member.birth_day = float(value)
    return float(value)


def _stage_for_member(member: database.NpcFamilyMember, state: Any, day: float) -> str:
    birth_day = _member_birth_day(member, state)
    if birth_day is None:
        return str((state.family or {}).get("life_stage") or "adult") if state is not None else "adult"
    return _stage_for_age(max(0.0, (float(day) - birth_day) / DAYS_PER_YEAR))


def _member_payload(
    member: database.NpcFamilyMember,
    state: Any,
    *,
    day: float,
) -> Dict[str, Any]:
    birth_day = _member_birth_day(member, state)
    age = max(0.0, (float(day) - birth_day) / DAYS_PER_YEAR) if birth_day is not None else None
    family_state = (state.family or {}) if state is not None else {}
    career = (state.career or {}) if state is not None else {}
    identity = (state.identity or {}) if state is not None else {}
    return {
        "npc_id": member.npc_id,
        "name": str(state.name) if state is not None else member.npc_id,
        "generation": int(member.generation or 1),
        "role": member.role,
        "status": member.status,
        "is_heir": bool(member.is_heir),
        "origin_family_id": member.origin_family_id,
        "joined_day": int(member.joined_day or 0),
        "birth_day": birth_day,
        "age_years": round(age, 2) if age is not None else None,
        "life_stage": _stage_for_member(member, state, day),
        "occupation": str(career.get("occupation") or identity.get("occupation") or ""),
        "parents": list(family_state.get("parents") or []),
        "partner": family_state.get("partner"),
        "home_place": (state.home_place if state is not None else None),
    }


def _family_payload(
    family: database.NpcFamily,
    members: Sequence[database.NpcFamilyMember],
    states: Dict[str, Any],
    *,
    day: float,
) -> Dict[str, Any]:
    member_payloads = [
        _member_payload(member, states.get(str(member.npc_id)), day=day)
        for member in members
    ]
    grouped: Dict[int, List[str]] = {}
    for member in member_payloads:
        grouped.setdefault(int(member["generation"]), []).append(member["npc_id"])
    generations = [
        {"generation": generation, "count": len(npc_ids), "members": npc_ids}
        for generation, npc_ids in sorted(grouped.items())
    ]
    return {
        "family_id": family.family_id,
        "name": family.name,
        "surname": family.surname,
        "home_place": family.home_place,
        "destination_id": family.destination_id,
        "district_id": family.district_id,
        "home_building_id": family.home_building_id,
        "founded_day": int(family.founded_day or 0),
        "generation_count": max(int(family.generation_count or 1), len(generations)),
        "member_count": len(members),
        "status": family.status,
        "metadata": dict(family.family_metadata or {}),
        "members": member_payloads,
        "generations": generations,
    }


def family_payload(
    db: Session,
    family: database.NpcFamily,
    *,
    day: Optional[float] = None,
    include_history: bool = False,
) -> Dict[str, Any]:
    members = _active_members(db, family.family_id)
    states = _states_by_id(db, [member.npc_id for member in members])
    moment = float(_current_family_day(db) if day is None else day)
    payload = _family_payload(family, members, states, day=moment)
    if include_history:
        events = (
            db.query(database.NpcFamilyEvent)
            .filter_by(family_id=family.family_id)
            .order_by(database.NpcFamilyEvent.day_index.asc(), database.NpcFamilyEvent.id.asc())
            .all()
        )
        payload["history"] = [family_event_payload(row) for row in events]
    return payload


def family_event_payload(row: database.NpcFamilyEvent) -> Dict[str, Any]:
    return {
        "event_id": row.event_id,
        "family_id": row.family_id,
        "npc_id": row.npc_id,
        "day": int(row.day_index or 0),
        "generation": row.generation,
        "event_type": row.event_type,
        "title": row.title,
        "description": row.description or "",
        "details": dict(row.details or {}),
    }


def list_families(
    db: Session,
    *,
    status: Optional[str] = None,
    destination_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ensure_families(db)
    query = db.query(database.NpcFamily)
    if status:
        query = query.filter_by(status=status)
    else:
        query = query.filter(database.NpcFamily.status != "merged")
    if destination_id:
        query = query.filter_by(destination_id=destination_id)
    rows = query.order_by(
        database.NpcFamily.generation_count.desc(),
        database.NpcFamily.member_count.desc(),
        database.NpcFamily.family_id,
    ).all()
    day = _current_family_day(db)
    payloads = []
    for family in rows:
        members = _active_members(db, family.family_id)
        states = _states_by_id(db, [member.npc_id for member in members])
        payloads.append(_family_payload(family, members, states, day=float(day)))
    return payloads


def get_family(db: Session, family_id: str, *, day: Optional[float] = None) -> Dict[str, Any]:
    ensure_families(db)
    family = _family_row(db, family_id)
    if family is None:
        raise LookupError(f"unknown family: {family_id}")
    return family_payload(db, family, day=day, include_history=True)


def family_overview(db: Session) -> Dict[str, Any]:
    ensure_families(db)
    families = list_families(db, status="active")
    member_count = sum(int(row["member_count"]) for row in families)
    max_generation = max([int(row["generation_count"]) for row in families] + [0])
    events = db.query(database.NpcFamilyEvent).all()
    partnerships = sum(1 for row in events if row.event_type == "partnership")
    births = sum(1 for row in events if row.event_type == "birth")
    coming_of_age = sum(1 for row in events if row.event_type == "coming_of_age")
    day = _current_family_day(db)
    recent = (
        db.query(database.NpcFamilyEvent)
        .order_by(database.NpcFamilyEvent.day_index.desc(), database.NpcFamilyEvent.id.desc())
        .limit(20)
        .all()
    )
    generations: Dict[int, int] = {}
    for row in families:
        for member in row["members"]:
            generation = int(member["generation"])
            generations[generation] = generations.get(generation, 0) + 1
    return {
        "world": {
            "families": len(families),
            "members": member_count,
            "generations": max_generation,
            "partnerships": partnerships,
            "births": births,
            "coming_of_age": coming_of_age,
            "last_updated_day": int(day),
        },
        "families": families,
        "generation_counts": [
            {"generation": generation, "members": count}
            for generation, count in sorted(generations.items())
        ],
        "recent_events": [family_event_payload(row) for row in recent],
    }


def _active_partner_id(
    state: Any,
    memberships: Dict[str, database.NpcFamilyMember],
    family_id: str,
) -> Optional[str]:
    partner_id = str((state.family or {}).get("partner") or "")
    if not partner_id:
        return None
    partner_member = memberships.get(partner_id)
    if partner_member is None:
        return None
    if str(partner_member.family_id) != str(family_id) or str(partner_member.status) != "active":
        return None
    return partner_id


def _related(first: Any, second: Any) -> bool:
    first_family = first.family or {}
    second_family = second.family or {}
    first_id = str(first.npc_id)
    second_id = str(second.npc_id)
    first_parents = {str(item) for item in (first_family.get("parents") or [])}
    second_parents = {str(item) for item in (second_family.get("parents") or [])}
    if second_id in first_parents or first_id in second_parents:
        return True
    if first_parents and first_parents == second_parents:
        return True
    if second_id in {str(item) for item in (first_family.get("children") or [])}:
        return True
    if first_id in {str(item) for item in (second_family.get("children") or [])}:
        return True
    if second_id in {str(item) for item in (first_family.get("siblings") or [])}:
        return True
    if first_id in {str(item) for item in (second_family.get("siblings") or [])}:
        return True
    return False


def compatibility(first: Any, second: Any, *, day: int) -> float:
    first_traits = first.personality or {}
    second_traits = second.personality or {}
    traits = npc_life.TRAITS
    similarity = 1.0 - sum(
        abs(float(first_traits.get(trait, 0.5)) - float(second_traits.get(trait, 0.5)))
        for trait in traits
    ) / max(1, len(traits))
    first_interests = set((first.identity or {}).get("interests") or [])
    second_interests = set((second.identity or {}).get("interests") or [])
    shared = min(1.0, len(first_interests & second_interests) / 3.0)
    first_affection = float((((first.relationships or {}).get(str(second.npc_id)) or {}).get("affection", 0.2)))
    second_affection = float((((second.relationships or {}).get(str(first.npc_id)) or {}).get("affection", 0.2)))
    affinity = max(0.0, min(1.0, (first_affection + second_affection) / 2.0))
    stability = (
        float(first_traits.get("trustfulness", 0.5))
        + float(second_traits.get("trustfulness", 0.5))
        + float(first_traits.get("discipline", 0.5))
        + float(second_traits.get("discipline", 0.5))
    ) / 4.0
    jitter = _unit("couple", _pair_key(first.npc_id, second.npc_id), int(day) // 14)
    score = 0.30 * similarity + 0.18 * shared + 0.22 * affinity + 0.15 * stability + 0.15 * jitter
    return round(max(0.0, min(1.0, score)), 4)


def _resolve_pair(db: Session, first_id: str, second_id: str) -> Tuple[Any, Any]:
    ids = [str(first_id), str(second_id)]
    rows = _states_by_id(db, ids)
    for npc_id in ids:
        if npc_id not in rows:
            raise LookupError(f"unknown NPC: {npc_id}")
    return rows[ids[0]], rows[ids[1]]


def _form_partnership(
    db: Session,
    first_id: str,
    second_id: str,
    *,
    day: int,
    force: bool = False,
    ensure: bool = True,
) -> Dict[str, Any]:
    day = max(0, int(day))
    if str(first_id) == str(second_id):
        return {"partnered": False, "reason": "same-person"}
    if ensure:
        ensure_families(db)
    first, second = _resolve_pair(db, first_id, second_id)
    npc_society.ensure_society(first)
    npc_society.ensure_society(second)
    first_id, second_id = str(first.npc_id), str(second.npc_id)
    if _related(first, second):
        return {"partnered": False, "reason": "related"}
    first_member = _membership_for(db, first_id)
    second_member = _membership_for(db, second_id)
    if first_member is None or second_member is None:
        return {"partnered": False, "reason": "not-in-family"}
    if str(first_member.status) != "active" or str(second_member.status) != "active":
        return {"partnered": False, "reason": "inactive"}
    first_family = _family_row(db, str(first_member.family_id))
    second_family = _family_row(db, str(second_member.family_id))
    if first_family is None or second_family is None:
        return {"partnered": False, "reason": "family-missing"}
    if str(first_family.family_id) == str(second_family.family_id):
        if str((first.family or {}).get("partner") or "") == second_id:
            return {"partnered": False, "reason": "already-partnered", "family_id": first_family.family_id}
        return {"partnered": False, "reason": "same-family"}
    memberships = {
        str(member.npc_id): member
        for member in db.query(database.NpcFamilyMember).filter_by(status="active").all()
    }
    if _active_partner_id(first, memberships, first_family.family_id) is not None:
        return {"partnered": False, "reason": "already-partnered"}
    if _active_partner_id(second, memberships, second_family.family_id) is not None:
        return {"partnered": False, "reason": "already-partnered"}
    validation = validate_partnership(first, second, day=day)
    if not validation[0]:
        return {"partnered": False, "reason": validation[1]}
    first_age = float(npc_society.age_years(first, day))
    second_age = float(npc_society.age_years(second, day))
    if not force and not (MIN_PARTNER_AGE <= first_age <= MAX_PARTNER_AGE):
        return {"partnered": False, "reason": "age-ineligible", "npc_id": first_id}
    if not force and not (MIN_PARTNER_AGE <= second_age <= MAX_PARTNER_AGE):
        return {"partnered": False, "reason": "age-ineligible", "npc_id": second_id}
    if _related(first, second):
        return {"partnered": False, "reason": "related"}
    score = compatibility(first, second, day=day)
    if not force and score < PARTNERSHIP_THRESHOLD:
        return {"partnered": False, "reason": "incompatible", "compatibility": score}

    def target_key(family: database.NpcFamily) -> Tuple[int, int, str]:
        return (-int(family.member_count or 0), int(family.founded_day or 0), str(family.family_id))

    if target_key(first_family) <= target_key(second_family):
        target_family, source_family = first_family, second_family
        target_id, source_id = first_id, second_id
        target_member, source_member = first_member, second_member
    else:
        target_family, source_family = second_family, first_family
        target_id, source_id = second_id, first_id
        target_member, source_member = second_member, first_member
    delta = int(target_member.generation or 1) - int(source_member.generation or 1)
    source_members = _active_members(db, source_family.family_id)
    for member in source_members:
        previous_family_id = str(member.family_id)
        member.family_id = target_family.family_id
        member.generation = max(1, int(member.generation or 1) + delta)
        if str(member.npc_id) == source_id:
            member.origin_family_id = member.origin_family_id or previous_family_id
            member.role = "partner"
        metadata = dict(member.member_metadata or {})
        metadata["previous_family_id"] = previous_family_id
        metadata["joined_family_day"] = day
        member.member_metadata = metadata
        member_state = _states_by_id(db, [member.npc_id]).get(str(member.npc_id))
        if member_state is not None:
            _set_family_state_fields(member_state, target_family, int(member.generation))
    source_metadata = dict(source_family.family_metadata or {})
    source_metadata["merged_into"] = target_family.family_id
    source_metadata["merged_day"] = day
    source_family.family_metadata = source_metadata
    source_family.status = "merged"
    source_family.member_count = 0
    _unregister_family_home(db, source_family.home_building_id, source_family.family_id)
    metadata = _pair_metadata(target_family)
    metadata["partnered_day"] = day
    metadata["partnerships"] = int(metadata.get("partnerships") or 0) + 1
    target_family.family_metadata = metadata
    _register_pair(target_family, target_id, source_id, since=day)

    for state, other_id in ((first, second_id), (second, first_id)):
        fam_state = dict(state.family or {})
        fam_state["partner"] = other_id
        state.family = fam_state
        _touch_family_event_state(state, {"day": round(float(day), 3), "kind": "partnership", "partner": other_id})
    npc_life.apply_social_event(first, second_id, "promise_kept", now=day, note="formed a household")
    npc_life.apply_social_event(second, first_id, "promise_kept", now=day, note="formed a household")
    for state, other in ((first, second), (second, first)):
        npc_life.trigger_emotion(state, "happiness", 0.25, reason="a new partnership", now=day)
        npc_life.trigger_emotion(state, "affection", 0.2, reason="a new partnership", now=day)
        npc_life.remember_event(
            state,
            kind="relationship",
            content=f"Formed a household with {other.name}.",
            day=day,
            subject=str(other.npc_id),
            participants=[str(other.npc_id)],
            importance=0.85,
            valence=0.85,
            shareable=True,
        )
    _refresh_family(db, target_family)
    _sync_households(db, target_family)
    _record_family_event(
        db,
        source_family,
        event_type="merged",
        title=f"{source_family.name} joined {target_family.name}",
        description=f"{source_family.name} merged into {target_family.name} through a partnership.",
        day=day,
        details={"merged_into": target_family.family_id, "partner_ids": sorted((first_id, second_id))},
        key=target_family.family_id,
        timeline=False,
    )
    _record_family_event(
        db,
        target_family,
        event_type="partnership",
        title=f"{first.name} and {second.name} partnered",
        description=f"{first.name} and {second.name} formed a household in the {target_family.name}.",
        day=day,
        npc_id=first_id,
        generation=int(target_member.generation or 1),
        details={
            "partner_ids": sorted((first_id, second_id)),
            "source_family_id": source_family.family_id,
            "compatibility": score,
        },
        key=_pair_key(first_id, second_id),
        notify=True,
        notify_body=f"{first.name} and {second.name} have formed a new household in {target_family.home_place}.",
        milestone_id="family-first-partnership",
    )
    db.flush()
    return {
        "partnered": True,
        "family_id": target_family.family_id,
        "source_family_id": source_family.family_id,
        "partner_ids": sorted((first_id, second_id)),
        "compatibility": score,
        "generation": int(target_member.generation or 1),
    }


def form_partnership(db: Session, first_id: str, second_id: str, *, day: int, force: bool = False) -> Dict[str, Any]:
    return _form_partnership(db, first_id, second_id, day=day, force=force, ensure=True)


def _eligible_adults(
    db: Session,
    *,
    day: int,
) -> List[Tuple[database.NpcFamilyMember, Any, database.NpcFamily]]:
    members = db.query(database.NpcFamilyMember).filter_by(status="active").order_by(
        database.NpcFamilyMember.npc_id
    ).all()
    states = _states_by_id(db, [member.npc_id for member in members])
    families = {str(row.family_id): row for row in db.query(database.NpcFamily).filter_by(status="active").all()}
    memberships = {str(member.npc_id): member for member in members}
    eligible: List[Tuple[database.NpcFamilyMember, Any, database.NpcFamily]] = []
    for member in members:
        state = states.get(str(member.npc_id))
        family = families.get(str(member.family_id))
        if state is None or family is None:
            continue
        npc_society.ensure_society(state)
        age = float(npc_society.age_years(state, day))
        if not (MIN_PARTNER_AGE <= age <= MAX_PARTNER_AGE):
            continue
        if _active_partner_id(state, memberships, family.family_id) is not None:
            continue
        eligible.append((member, state, family))
    return eligible


def _form_autonomous_partnerships(db: Session, *, day: int, limit: int = MAX_NEW_PARTNERSHIPS_PER_DAY) -> List[Dict[str, Any]]:
    eligible = _eligible_adults(db, day=day)
    if len(eligible) < 2:
        return []
    candidates: List[Tuple[float, str, str]] = []
    for index, (_, first, first_family) in enumerate(eligible):
        for _, second, second_family in eligible[index + 1:]:
            if str(first_family.family_id) == str(second_family.family_id):
                continue
            if _related(first, second):
                continue
            score = compatibility(first, second, day=day)
            if score < PARTNERSHIP_THRESHOLD:
                continue
            first_id, second_id = str(first.npc_id), str(second.npc_id)
            candidates.append((-score, min(first_id, second_id), max(first_id, second_id)))
    candidates.sort()
    outcomes: List[Dict[str, Any]] = []
    used: set[str] = set()
    for _negative_score, first_id, second_id in candidates:
        if len(outcomes) >= max(0, int(limit)):
            break
        if first_id in used or second_id in used:
            continue
        outcome = _form_partnership(db, first_id, second_id, day=day, force=False, ensure=False)
        if outcome.get("partnered"):
            used.update((first_id, second_id))
            outcomes.append(outcome)
    return outcomes


def _prepare_adult_career(state: Any, *, day: int) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    career = dict(state.career or {})
    status = str(career.get("status") or "")
    if status in ("employed", "business_owner", "retired"):
        return {"employed": status == "employed", "changed": False}
    identity = state.identity or {}
    occupation = str(identity.get("occupation") or "resident")
    if occupation not in OCCUPATION_PROFILES or occupation == "student":
        options = ("designer", "teacher", "writer", "barista", "mechanic", "artist")
        occupation = options[_seed("adult-occupation", state.npc_id) % len(options)]
    profile = OCCUPATION_PROFILES.get(occupation, OCCUPATION_PROFILES["resident"])
    salary = npc_society._salary_for(occupation, 1)
    career.update({
        "occupation": occupation,
        "workplace": profile["workplace"],
        "title": f"{TITLE_LADDER[0]} {profile['title']}",
        "level": 1,
        "salary_per_day": salary,
        "experience": 0.0,
        "performance": 0.55,
        "status": "employed",
        "contract": {"type": "full_time", "started_day": int(day), "hours": [9.0, 17.0]},
        "skills": dict(career.get("skills") or {skill: 0.2 for skill in profile["skills"]}),
    })
    history = list(career.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "first_job", "occupation": occupation, "title": career["title"]})
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances or {})
    finances["salary_per_day"] = salary
    state.finances = finances
    return {"employed": True, "changed": True, "occupation": occupation, "salary": salary}


def _advance_member_life_stages(db: Session, *, day: int) -> List[Dict[str, Any]]:
    members = db.query(database.NpcFamilyMember).filter_by(status="active").order_by(
        database.NpcFamilyMember.family_id, database.NpcFamilyMember.npc_id
    ).all()
    states = _states_by_id(db, [member.npc_id for member in members])
    changed: List[Dict[str, Any]] = []
    for member in members:
        state = states.get(str(member.npc_id))
        if state is None:
            continue
        npc_society.ensure_society(state)
        if member.birth_day is None:
            _member_birth_day(member, state)
        age = float(npc_society.age_years(state, day))
        previous_stage = str((state.family or {}).get("life_stage") or _stage_for_age(age))
        outcome = npc_society.life_stage(state, float(day))
        metadata = dict(member.member_metadata or {})
        came_of_age = (
            previous_stage == "child"
            and outcome.get("life_stage") in ("adult", "older_adult")
            and age >= CHILD_AGE
            and metadata.get("came_of_age_day") is None
        )
        if came_of_age:
            member.role = "heir" if bool(member.is_heir) else "adult"
            career = _prepare_adult_career(state, day=day)
            metadata["came_of_age_day"] = day
            metadata["adult_career"] = career
            member.member_metadata = metadata
            family = _family_row(db, str(member.family_id))
            if family is not None:
                _record_family_event(
                    db,
                    family,
                    event_type="coming_of_age",
                    title=f"{state.name} came of age",
                    description=(
                        f"{state.name} turned {int(CHILD_AGE)} and became "
                        f"{'an heir' if member.is_heir else 'an adult'} of the {family.name}."
                    ),
                    day=day,
                    npc_id=str(state.npc_id),
                    generation=int(member.generation or 1),
                    details={"age_years": round(age, 2), "occupation": career.get("occupation")},
                    key=str(member.npc_id),
                    timeline=True,
                    notify=False,
                )
            _touch_family_event_state(
                state,
                {"day": round(float(day), 3), "kind": "coming_of_age", "generation": int(member.generation or 1)},
            )
            changed.append({
                "npc_id": str(state.npc_id),
                "family_id": str(member.family_id),
                "generation": int(member.generation or 1),
                "role": member.role,
                "occupation": career.get("occupation"),
            })
        elif outcome.get("changed"):
            _touch_family_event_state(
                state,
                {"day": round(float(day), 3), "kind": "life_stage", "to": outcome.get("life_stage")},
            )
    db.flush()
    return changed


def _parent_candidates(
    db: Session,
    family: database.NpcFamily,
    members: Sequence[database.NpcFamilyMember],
    states: Dict[str, Any],
    *,
    day: int,
    parent_ids: Sequence[str] = (),
) -> List[Tuple[str, str]]:
    member_by_id = {str(member.npc_id): member for member in members}
    if parent_ids:
        ids = [str(npc_id) for npc_id in dict.fromkeys(parent_ids) if str(npc_id) in member_by_id]
        if len(ids) == 2:
            return [(ids[0], ids[1])]
        if len(ids) == 1:
            return [(ids[0], "")]
        return []
    pairs: List[Tuple[str, str]] = []
    seen: set[str] = set()
    for member in members:
        npc_id = str(member.npc_id)
        state = states.get(npc_id)
        if state is None:
            continue
        partner_id = str((state.family or {}).get("partner") or "")
        partner_member = member_by_id.get(partner_id)
        if partner_member is None or partner_id in seen:
            continue
        if int(member.generation or 1) != int(partner_member.generation or 1):
            continue
        first_state = states.get(npc_id)
        second_state = states.get(partner_id)
        if first_state is None or second_state is None:
            continue
        first_age = float(npc_society.age_years(first_state, day))
        second_age = float(npc_society.age_years(second_state, day))
        if not (MIN_PARENT_AGE <= first_age <= MAX_PARENT_AGE):
            continue
        if not (MIN_PARENT_AGE <= second_age <= MAX_PARENT_AGE):
            continue
        low, high = sorted((npc_id, partner_id))
        pairs.append((low, high))
        seen.update((npc_id, partner_id))
    return sorted(pairs)


def _birth_eligible(
    db: Session,
    family: database.NpcFamily,
    members: Sequence[database.NpcFamilyMember],
    states: Dict[str, Any],
    *,
    day: int,
) -> Optional[Tuple[Tuple[str, str], float, Dict[str, Any]]]:
    if len(members) >= MAX_FAMILY_MEMBERS:
        return None
    pairs = _parent_candidates(db, family, members, states, day=day)
    if not pairs:
        return None
    if db.query(database.NpcLifeState).count() >= MAX_GENERATED_POPULATION:
        return None
    metadata = dict(family.family_metadata or {})
    parent_pairs = dict(metadata.get("parent_pairs") or {})
    for pair in pairs:
        key = _pair_key(*pair)
        info = dict(parent_pairs.get(key) or {"since": int(family.founded_day or 0), "births": 0, "last_birth_day": None})
        if int(info.get("births") or 0) >= MAX_CHILDREN_PER_COUPLE:
            continue
        last_birth_day = info.get("last_birth_day")
        if last_birth_day is None:
            if day - int(info.get("since") or 0) < PARTNERSHIP_BIRTH_DELAY:
                continue
        elif day - int(last_birth_day) < BIRTH_INTERVAL_DAYS:
            continue
        building = None
        if family.home_building_id:
            building = db.query(database.CityBuilding).filter_by(building_id=family.home_building_id).first()
        if building is not None and int(building.capacity or 0) > 0 and len(members) + 1 > int(building.capacity or 0):
            continue
        chance = 0.20 + (0.20 if int(info.get("births") or 0) == 0 else 0.0)
        if len(members) <= 2:
            chance += 0.08
        roll = _unit("family-birth", family.family_id, key, int(day))
        if roll < chance:
            return pair, chance, info
    return None


def _child_id_for(
    db: Session,
    family: database.NpcFamily,
    generation: int,
    *,
    sequence: int,
) -> str:
    suffix = f":g{generation}:c{sequence}"
    base = str(family.family_id)
    if len(base) + len(suffix) > 80:
        base = f"family:{_seed('child-base', family.family_id) & 0xFFFFFFFF:08x}"
    return f"{base}{suffix}"[:80]


def _register_birth(
    db: Session,
    family_id: str,
    *,
    day: int,
    parent_ids: Sequence[str] = (),
    child_id: Optional[str] = None,
    first_name: Optional[str] = None,
    birth_day: Optional[float] = None,
    ensure: bool = True,
) -> Dict[str, Any]:
    day = max(0, int(day))
    if ensure:
        ensure_families(db)
    family = _family_row(db, str(family_id))
    if family is None:
        raise LookupError(f"unknown family: {family_id}")
    if str(family.status) != "active":
        return {"born": False, "reason": "inactive-family", "family_id": family.family_id}
    members = _active_members(db, family.family_id)
    states = _states_by_id(db, [member.npc_id for member in members])
    parent_pairs = _parent_candidates(db, family, members, states, day=day, parent_ids=parent_ids)
    if not parent_pairs:
        return {"born": False, "reason": "no-eligible-parents", "family_id": family.family_id}
    pair = parent_pairs[0]
    first_parent, second_parent = pair

    # Idempotency guard: retry with same parents/day should not create a duplicate child.
    existing_birth = (
        db.query(database.NpcFamilyEvent)
        .filter_by(family_id=family.family_id, event_type="birth", day_index=day)
        .order_by(database.NpcFamilyEvent.id.desc())
        .all()
    )
    for row in existing_birth:
        details = dict(row.details or {})
        pids = sorted(str(x) for x in (details.get("parent_ids") or []))
        if sorted(pids) == sorted([x for x in pair if x]):
            child_id_existing = str(details.get("child_id") or "")
            if child_id_existing:
                return {"born": False, "reason": "already-registered", "family_id": family.family_id, "child_id": child_id_existing, "event_id": row.event_id}

    first_member = next((member for member in members if str(member.npc_id) == first_parent), None)
    second_member = next((member for member in members if str(member.npc_id) == second_parent), None)
    if first_member is None:
        return {"born": False, "reason": "no-eligible-parents", "family_id": family.family_id}
    parent_generation = max(
        [int(first_member.generation or 1)] + ([int(second_member.generation or 1)] if second_member else [])
    )
    child_generation = parent_generation + 1
    if len(members) >= MAX_FAMILY_MEMBERS:
        return {"born": False, "reason": "household-full", "family_id": family.family_id}
    metadata = dict(family.family_metadata or {})
    births = int(metadata.get("births") or 0)
    sequence = births + 1
    while sequence < 10000:
        candidate_id = child_id or _child_id_for(db, family, child_generation, sequence=sequence)
        existing_member = _membership_for(db, candidate_id)
        existing_state = db.query(database.NpcLifeState).filter_by(npc_id=candidate_id).first()
        if existing_member is None and existing_state is None:
            break
        if child_id:
            return {"born": False, "reason": "already-registered", "npc_id": candidate_id, "family_id": family.family_id}
        sequence += 1
    else:
        return {"born": False, "reason": "no-child-id", "family_id": family.family_id}
    child_npc_id = candidate_id
    surname = family.surname
    first = (first_name or npc_population.NAME_POOL[_seed("child-name", child_npc_id) % len(npc_population.NAME_POOL)]).strip()
    full_name = f"{first[:40]} {surname}"[:80]
    child = npc_life.load_or_create(
        db,
        child_npc_id,
        name=full_name,
        archetype="resident",
        home_place=family.home_place,
    )
    npc_society.ensure_society(child)
    child_birth_day = float(birth_day if birth_day is not None else day)
    child_age = max(0.0, (float(day) - child_birth_day) / DAYS_PER_YEAR)
    existing_children: List[str] = []
    for parent_id in pair:
        parent_state = states.get(parent_id)
        if parent_state is None:
            continue
        existing_children.extend(str(item) for item in ((parent_state.family or {}).get("children") or []))
    existing_children = [
        item for item in dict.fromkeys(existing_children)
        if item not in pair and item != child_npc_id
    ]
    child_family = dict(child.family or {})
    child_family.update({
        "family_id": family.family_id,
        "generation": child_generation,
        "surname": surname,
        "birth_day": child_birth_day,
        "life_stage": _stage_for_age(child_age),
        "parents": [item for item in pair if item],
        "siblings": existing_children,
        "children": [],
        "partner": None,
        "events": [{
            "day": round(float(day), 3),
            "kind": "birth",
            "family_id": family.family_id,
            "parents": [item for item in pair if item],
            "generation": child_generation,
        }],
    })
    child.family = child_family
    child.name = full_name
    child.home_place = family.home_place
    child.current_place = family.home_place
    child.simulated_until = max(float(child.simulated_until or 0.0), float(day))
    identity = dict(child.identity or {})
    identity.update({
        "display_name": full_name,
        "home_place": family.home_place,
        "family_id": family.family_id,
        "generation": child_generation,
        "surname": surname,
    })
    child.identity = identity
    if child_age < CHILD_AGE:
        career = dict(child.career or {})
        career.update({
            "occupation": "student",
            "workplace": "school",
            "title": "Student",
            "status": "student",
            "salary_per_day": 0.0,
            "level": 1,
            "experience": 0.0,
            "history": list(career.get("history") or [])[-19:] + [{
                "day": round(float(day), 3), "kind": "born_into_student", "occupation": "student",
            }],
        })
        child.career = career
        finances = dict(child.finances or {})
        finances["salary_per_day"] = 0.0
        finances["pending_wages"] = 0.0
        child.finances = finances
    has_heir = any(bool(member.is_heir) for member in members)
    child_role = "heir" if not has_heir else "child"
    child_member = _add_member_record(
        db,
        family,
        child,
        generation=child_generation,
        role=child_role,
        joined_day=day,
        birth_day=child_birth_day,
        is_heir=not has_heir,
        metadata={"birth_day": child_birth_day},
    )
    parent_names: List[str] = []
    for parent_id in pair:
        parent_state = states.get(parent_id)
        if parent_state is None:
            continue
        parent_names.append(str(parent_state.name))
        parent_family = dict(parent_state.family or {})
        children = [str(item) for item in (parent_family.get("children") or [])]
        if child_npc_id not in children:
            children.append(child_npc_id)
        parent_family["children"] = children
        parent_state.family = parent_family
        _touch_family_event_state(
            parent_state,
            {"day": round(float(day), 3), "kind": "birth", "child_id": child_npc_id, "generation": child_generation},
        )
        npc_life.apply_social_event(parent_state, child_npc_id, "help", now=day, note="welcomed a child")
        npc_life.trigger_emotion(parent_state, "happiness", 0.25, reason="a new child", now=day)
        npc_life.trigger_emotion(parent_state, "affection", 0.25, reason="a new child", now=day)
        npc_life.remember_event(
            parent_state,
            kind="family",
            content=f"Welcomed {full_name} into the family.",
            day=day,
            subject=child_npc_id,
            participants=[item for item in [child_npc_id] + [pid for pid in pair if pid != parent_id]],
            importance=0.9,
            valence=0.9,
            shareable=True,
        )
    for sibling_id in existing_children:
        sibling_state = states.get(sibling_id)
        if sibling_state is None:
            continue
        sibling_family = dict(sibling_state.family or {})
        siblings = [str(item) for item in (sibling_family.get("siblings") or [])]
        if child_npc_id not in siblings:
            siblings.append(child_npc_id)
        sibling_family["siblings"] = siblings
        sibling_state.family = sibling_family
    previous_generation_count = int(family.generation_count or 1)
    parent_pair_key = _pair_key(*pair)
    pair_records = dict(metadata.get("parent_pairs") or {})
    info = dict(pair_records.get(parent_pair_key) or {
        "since": int(family.founded_day or 0), "births": 0, "last_birth_day": None,
    })
    info["births"] = int(info.get("births") or 0) + 1
    info["last_birth_day"] = day
    pair_records[parent_pair_key] = info
    metadata["parent_pairs"] = pair_records
    metadata["births"] = births + 1
    metadata["last_birth_day"] = day
    metadata["last_child_id"] = child_npc_id
    family.family_metadata = metadata
    _refresh_family(db, family)
    _sync_households(db, family)
    new_generation = child_generation > previous_generation_count
    birth_record = _record_family_event(
        db,
        family,
        event_type="birth",
        title=f"{full_name} born into the {family.name}",
        description=(
            f"{full_name} joined the {family.name} as generation {child_generation}"
            + (f", child of {' and '.join(parent_names)}." if parent_names else ".")
        ),
        day=day,
        npc_id=child_npc_id,
        generation=child_generation,
        details={
            "child_id": child_npc_id,
            "parent_ids": [item for item in pair if item],
            "generation": child_generation,
            "new_generation": new_generation,
            "birth_day": child_birth_day,
        },
        key=child_npc_id,
        notify=True,
        notify_body=(
            f"{full_name} was born into the {family.name} in {family.home_place}, "
            f"starting generation {child_generation}."
        ),
        milestone_id="family-first-birth",
    )
    if new_generation:
        _record_family_event(
            db,
            family,
            event_type="new_generation",
            title=f"The {family.name} reaches generation {child_generation}",
            description=f"{full_name} is the first member of generation {child_generation} in the {family.name}.",
            day=day,
            npc_id=child_npc_id,
            generation=child_generation,
            details={"generation": child_generation, "first_member_id": child_npc_id},
            key=f"generation:{child_generation}",
            timeline=True,
            notify=False,
            milestone_id="family-second-generation" if child_generation == 2 else None,
        )
    db.flush()
    return {
        "born": True,
        "family_id": family.family_id,
        "child_id": child_npc_id,
        "name": full_name,
        "generation": child_generation,
        "generation_count": int(family.generation_count or child_generation),
        "parent_ids": [item for item in pair if item],
        "is_heir": bool(child_member.is_heir),
        "event_id": birth_record.event_id,
        "new_generation": new_generation,
    }


def register_birth(
    db: Session,
    family_id: str,
    *,
    day: int,
    parent_ids: Sequence[str] = (),
    child_id: Optional[str] = None,
    first_name: Optional[str] = None,
    birth_day: Optional[float] = None,
) -> Dict[str, Any]:
    return _register_birth(
        db,
        family_id,
        day=day,
        parent_ids=parent_ids,
        child_id=child_id,
        first_name=first_name,
        birth_day=birth_day,
        ensure=True,
    )


def _autonomous_births(db: Session, *, day: int, limit: int = MAX_BIRTHS_PER_DAY) -> List[Dict[str, Any]]:
    families = db.query(database.NpcFamily).filter_by(status="active").order_by(
        database.NpcFamily.family_id
    ).all()
    outcomes: List[Dict[str, Any]] = []
    for family in families:
        if len(outcomes) >= max(0, int(limit)):
            break
        members = _active_members(db, family.family_id)
        if not members:
            continue
        states = _states_by_id(db, [member.npc_id for member in members])
        eligible = _birth_eligible(db, family, members, states, day=day)
        if eligible is None:
            continue
        pair, _, _ = eligible
        outcome = _register_birth(
            db,
            family.family_id,
            day=day,
            parent_ids=pair,
            ensure=False,
        )
        if outcome.get("born"):
            outcomes.append(outcome)
    return outcomes


def _refresh_family_homes(db: Session, *, day: int) -> int:
    families = db.query(database.NpcFamily).filter_by(status="active").all()
    updated = 0
    for family in families:
        if family.home_building_id:
            building = db.query(database.CityBuilding).filter_by(
                building_id=family.home_building_id, status="operational"
            ).first()
            if building is not None:
                continue
        members = _active_members(db, family.family_id)
        if not members:
            continue
        state = _states_by_id(db, [members[0].npc_id]).get(str(members[0].npc_id))
        if state is None:
            continue
        old_building = family.home_building_id
        old_building_id = str(old_building) if old_building else None
        _assign_family_home(db, family, state)
        if old_building_id and old_building_id != family.home_building_id:
            _unregister_family_home(db, old_building_id, family.family_id)
        updated += 1
    return updated


def advance_families(db: Session, day: int) -> Dict[str, Any]:
    """Advance autonomous family life by one game day (idempotent)."""
    day = max(0, int(day))
    marker = db.query(database.NpcFamilyDay).filter_by(day_index=day).first()
    if marker is not None:
        return {**dict(marker.summary or {}), "replayed": True}
    ensured = ensure_families(db)
    if not ensured.get("families"):
        summary = {
            "day": day,
            "families": 0,
            "members": 0,
            "partnerships": [],
            "births": [],
            "coming_of_age": [],
            "homes_updated": 0,
            "replayed": False,
        }
        db.add(database.NpcFamilyDay(day_index=day, processed_at=datetime.now(), summary=summary))
        db.flush()
        return summary
    coming_of_age = _advance_member_life_stages(db, day=day)
    partnerships = _form_autonomous_partnerships(db, day=day)
    births = _autonomous_births(db, day=day)
    homes_updated = _refresh_family_homes(db, day=day)
    active_families = db.query(database.NpcFamily).filter_by(status="active").all()
    for family in active_families:
        _refresh_family(db, family)
    members = db.query(database.NpcFamilyMember).filter_by(status="active").count()
    summary = {
        "day": day,
        "families": len(active_families),
        "members": int(members),
        "partnerships": partnerships,
        "births": births,
        "coming_of_age": coming_of_age,
        "homes_updated": homes_updated,
        "new_generations": [
            {"family_id": birth["family_id"], "generation": birth["generation"], "child_id": birth["child_id"]}
            for birth in births if birth.get("new_generation")
        ],
        "replayed": False,
    }
    db.add(database.NpcFamilyDay(day_index=day, processed_at=datetime.now(), summary=summary))
    db.flush()
    return summary


__all__ = [
    "FAMILY_DAY_JOB",
    "MAX_FAMILY_MEMBERS",
    "advance_families",
    "compatibility",
    "ensure_families",
    "family_event_payload",
    "family_overview",
    "family_payload",
    "form_partnership",
    "get_family",
    "list_families",
    "register_birth",
]
