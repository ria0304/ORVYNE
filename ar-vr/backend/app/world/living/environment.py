"""Environmental simulation: seasonal evolution, litter/pollution, cleanup.

The environment advances once per game day (idempotent job
``living_environment_tick``). Each known destination keeps an
``environmental_state`` row; changes are logged in
``environmental_change_log`` and the world's ``environmental_quality``
is updated from the cleanliness of the destinations.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any, Dict, Optional, Set

from sqlalchemy.orm import Session

from ... import database
from ...job_worker import register_handler
from ..simulation import season_for_day, weather_for
from . import core

logger = logging.getLogger(__name__)

ENV_TICK_JOB = "living_environment_tick"

CLAMP = lambda value: max(0.0, min(1.0, float(value)))  # noqa: E731


def _stable_choice(key: str, probability: float) -> bool:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64) < float(probability)


def _destination_ids(db: Session) -> Set[str]:
    ids: Set[str] = set()
    for row in db.query(database.EnvironmentalState).all():
        ids.add(row.destination_id)
    for row in db.query(database.WorldStates).all():
        destinations = getattr(row, "npc_destinations", None) or {}
        if isinstance(destinations, dict):
            for value in destinations.values():
                if isinstance(value, str) and value:
                    ids.add(value)
    return ids


def _log_environment_change(
    db: Session,
    destination_id: str,
    user_id: str,
    change_type: str,
    new_state: Dict[str, Any],
) -> None:
    """Append one environmental change log entry plus a destination history row."""
    core.record_destination_history(
        db,
        destination_id=destination_id,
        user_id=user_id,
        change_type="environment",
        new_state={"environmental": new_state},
        changed_by="system",
        reason=f"environmental change {change_type}",
    )
    db.add(
        database.EnvironmentalChangeLog(
            destination_id=destination_id,
            user_id=user_id,
            change_type=change_type,
            new_state=new_state,
        )
    )
    db.flush()


def advance_environment(db: Session, day_index: int, *, step: float = 1.0) -> Dict[str, Any]:
    """Advance every known destination's environment by one game day.

    Idempotent per ``day_index``: the first call records a durable processed-day
    marker, and later calls for the same day replay without mutating state.
    """
    day_index = int(day_index)
    existing_day = (
        db.query(database.EnvironmentalDayAdvance)
        .filter_by(day_index=day_index)
        .first()
    )
    if existing_day is not None:
        return {
            "day": day_index,
            "destinations": len(_destination_ids(db)),
            "changes": 0,
            "replayed": True,
        }
    season = season_for_day(day_index)
    ensure = core.ensure_seasonal_vegetation(db)
    destination_ids = _destination_ids(db)
    counts = {"season_shift": 0, "vegetation_growth": 0, "leaf_drop": 0, "snow": 0, "litter": 0, "pollution": 0}
    for destination_id in sorted(destination_ids):
        row = core.get_or_create_env_state(db, destination_id)
        previous = {
            "season": row.season,
            "vegetation_density": float(row.vegetation_density or 0.0),
            "litter_level": float(row.litter_level or 0.0),
            "pollution_index": float(row.pollution_index or 0.0),
            "snow_depth": float(row.snow_depth or 0.0),
        }
        params = ensure.get(season)
        new = dict(previous)
        if previous["season"] != season:
            new["season"] = season
            counts["season_shift"] += 1
        if params is not None:
            new["vegetation_density"] = CLAMP(
                previous["vegetation_density"] + float(params.vegetation_growth_rate or 0.0) * step
            )
            if season == "autumn" and _stable_choice(f"{destination_id}:{day_index}:leaf", float(params.leaf_drop_chance or 0.0)):
                new["vegetation_density"] = 0.0
                counts["leaf_drop"] += 1
            if season == "winter":
                new["snow_depth"] = CLAMP(previous["snow_depth"] + float(params.snow_accumulation_rate or 0.0) * step)
                counts["snow"] += 1
            else:
                new["snow_depth"] = max(0.0, previous["snow_depth"] - float(params.snow_melt_rate or 0.0) * step)
            new["litter_level"] = CLAMP(previous["litter_level"] + float(params.litter_generation_rate or 0.0) * step)
            if _stable_choice(f"{destination_id}:{day_index}:pollution", 0.05):
                new["pollution_index"] = CLAMP(previous["pollution_index"] + 0.02 * step)
                counts["pollution"] += 1
        row.season = season
        row.vegetation_density = new["vegetation_density"]
        row.litter_level = new["litter_level"]
        row.pollution_index = new["pollution_index"]
        row.snow_depth = new["snow_depth"]
        row.weather = weather_for(row.user_id, day_index, 12.0, season)
        row.last_updated = datetime.now()
        if new != previous:
            _log_environment_change(
                db, destination_id, row.user_id,
                "season_shift" if counts["season_shift"] else "environment",
                {
                    "season": new["season"],
                    "vegetation_density": new["vegetation_density"],
                    "litter_level": new["litter_level"],
                    "pollution_index": new["pollution_index"],
                    "snow_depth": new["snow_depth"],
                },
            )
        db.flush()
    db.add(database.EnvironmentalDayAdvance(day_index=day_index, processed_at=datetime.now()))
    db.flush()

    # NPC population/family progression is owned by world.framework simulation
    # steps (npc.families + npc.society + civilization). Keep this step focused
    # on environmental state only to avoid double-application across systems.
    npc_summary = {"skipped": True, "reason": "owned_by_simulation_steps"}

    # Mobility/environment feedback: bad weather raises transit usage signal via timeline metadata.
    weather = weather_for("world", day_index, 12.0, season)
    mobility = {"weather": weather, "transit_demand_multiplier": 1.2 if weather in ("rain", "storm", "snow") else 1.0}
    core.record_timeline(
        db,
        event_id=f"mobility:{day_index}",
        event_type="mobility",
        title="Mobility conditions updated",
        description=f"Mobility adjusted for {weather} on day {day_index}.",
        day_index=day_index,
        metadata=mobility,
    )

    return {
        "day": day_index,
        "destinations": len(destination_ids),
        "changes": sum(counts.values()),
        "mobility": mobility,
        "npc_population": npc_summary,
        "replayed": False,
    }


def cleanup_environment(
    db: Session,
    user_id: str,
    destination_id: str,
    *,
    cost: int = 5,
) -> Dict[str, Any]:
    """Pay to clean a destination: reduces litter and pollution."""
    from ... import mall

    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < int(cost):
        raise LookupError("insufficient credits for cleanup")
    mall.apply_credit_delta(
        db, user_id, amount=-int(cost), kind="environment_cleanup",
        description=f"Cleanliness cleanup at {destination_id}",
        idempotency_key=f"env-cleanup:{destination_id}:{user_id}",
    )
    row = core.get_or_create_env_state(db, destination_id, user_id=user_id)
    previous = {"litter_level": float(row.litter_level or 0.0), "pollution_index": float(row.pollution_index or 0.0)}
    params = core.get_seasonal_vegetation(db, row.season) if row.season else None
    efficiency = float(params.cleanup_efficiency or 0.1) if params else 0.1
    new = dict(previous)
    new["litter_level"] = CLAMP(previous["litter_level"] * (1.0 - efficiency))
    new["pollution_index"] = max(0.0, CLAMP(previous["pollution_index"] - 0.1))
    row.litter_level = new["litter_level"]
    row.pollution_index = new["pollution_index"]
    core.record_destination_history(
        db, destination_id=destination_id, user_id=user_id,
        change_type="environment", new_state={"cleanup": True},
        changed_by=user_id, reason="environment cleanup",
    )
    db.add(
        database.EnvironmentalChangeLog(
            destination_id=destination_id, user_id=user_id,
            change_type="cleanup", new_state=new,
        )
    )
    db.flush()
    return {"cleaned": destination_id, "cost": int(cost), "row": row}


def capture_snapshot(db: Session, user_id: str) -> Optional[database.EnvironmentalSnapshot]:
    """Record a personal environmental snapshot for one user."""
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if row is None:
        return None
    snapshot = database.EnvironmentalSnapshot(
        snapshot_id=f"env-snap:{user_id}",
        user_id=user_id,
        season=row.season or "spring",
        weather=row.weather or "clear",
        time_of_day=float(row.time_of_day or 0.35),
        vegetation_density=0.5,
        litter_level=0.0,
        pollution_index=0.0,
        noise_level=0.0,
        water_availability=1.0,
        electricity_available=True,
    )
    db.add(snapshot)
    db.flush()
    return snapshot


ENV_TICK_JOB = "living_environment_tick"


@register_handler(ENV_TICK_JOB)
def handle_environment_tick(db: Session, payload: Dict[str, Any]) -> Dict[str, Any]:
    day = int((payload or {}).get("day") or 0)
    return advance_environment(db, day)


__all__ = ["ENV_TICK_JOB", "advance_environment", "capture_snapshot", "cleanup_environment", "handle_environment_tick"]
