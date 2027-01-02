"""Find and repair broken city/NPC relationships."""
from __future__ import annotations

from typing import Any, Dict

from ... import database
from .common import operational_buildings


def reconcile(db: Any, *, repair: bool = True) -> Dict[str, int]:
    """Count (and by default fix) dangling references. Safe to run repeatedly."""
    model = database.NpcLifeState
    valid = {b.building_id for b in operational_buildings(db)}
    issues = {"dangling_homes": 0, "dangling_jobs": 0, "ghost_residents": 0, "orphan_slots": 0}
    for state in db.query(model).yield_per(500):
        housing = state.housing or {}
        if housing.get("building_id") and housing["building_id"] not in valid:
            issues["dangling_homes"] += 1
            if repair:
                state.housing = {**housing, "building_id": None, "homeless": True}
        career = state.career or {}
        employer = str(career.get("employer_id") or "")
        if employer.startswith("city-building:") and employer not in valid:
            issues["dangling_jobs"] += 1
            if repair:
                state.career = {**career, "employer_id": None}
    ghosts = db.query(database.CityBuilding).filter(
        database.CityBuilding.status != "operational", database.CityBuilding.residents > 0)
    for building in ghosts.all():
        issues["ghost_residents"] += 1
        if repair:
            building.residents = 0
    slot = database.NpcSpatialSlot
    orphans = [r[0] for r in db.query(slot.npc_id).outerjoin(
        model, model.npc_id == slot.npc_id).filter(model.npc_id.is_(None))]
    issues["orphan_slots"] = len(orphans)
    if repair and orphans:
        db.query(slot).filter(slot.npc_id.in_(orphans)).delete(synchronize_session=False)
    db.flush()
    return issues
