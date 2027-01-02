"""Public transport: seeded lines/stations, route options and fare charging."""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ...job_worker import register_handler
from . import core

logger = logging.getLogger(__name__)

TRANSIT_SEED: tuple[Dict[str, Any], ...] = (
    {"line_id": "bus-loop", "line_name": "City Loop", "kind": "bus", "color": "#38bdf8", "stations": ["harbor-square", "market-square", "arts-quarter", "riverside"]},
    {"line_id": "metro-red", "line_name": "Red Line", "kind": "metro", "color": "#ef4444", "stations": ["central-station", "university", "tech-district", "gallery"]},
    {"line_id": "train-north", "line_name": "North Line", "kind": "train", "color": "#f59e0b", "stations": ["north-terminal", "hilltop", "countryside"]},
)

FARE_BY_KIND: Dict[str, int] = {"bus": 2, "metro": 5, "train": 10}

POPULATION_MIGRATION = {"bus": 0.3, "metro": 0.5, "train": 0.8}

TRANSIT_SEED_JOB = "living_transit_seed"

DEPARTURE_HOURS: tuple[int, ...] = (6, 8, 10, 12, 14, 16, 18, 20, 22)


def seed_transit(db: Session) -> Dict[str, Any]:
    """Seed the default transit lines and stations (idempotent)."""
    seeded_lines = 0
    seeded_stations = 0
    for spec in TRANSIT_SEED:
        if db.query(database.TransitLine).filter_by(line_id=spec["line_id"]).first() is not None:
            continue
        db.add(database.TransitLine(
            line_id=spec["line_id"],
            line_name=spec["line_name"],
            kind=spec["kind"],
            color=spec["color"],
        ))
        db.flush()
        seeded_lines += 1
        for station_id in spec["stations"]:
            db.add(database.TransitStation(line_id=spec["line_id"], station_id=station_id, name=station_id))
            db.flush()
            seeded_stations += 1
    return {"lines": seeded_lines, "stations": seeded_stations}


def list_transit_lines(db: Session) -> List[Dict[str, Any]]:
    return [
        {
            "line_id": row.line_id,
            "line_name": row.line_name,
            "kind": row.kind,
            "color": row.color,
            "is_active": bool(row.is_active),
        }
        for row in db.query(database.TransitLine).all()
    ]


def list_transit_stations(db: Session, line_id: Optional[str] = None) -> List[Dict[str, Any]]:
    query = db.query(database.TransitStation)
    if line_id is not None:
        query = query.filter_by(line_id=line_id)
    return [
        {"station_id": row.station_id, "line_id": row.line_id, "name": row.name, "zone": row.zone}
        for row in query.all()
    ]


def transit_options(db: Session, origin: str, destination: str) -> List[Dict[str, Any]]:
    """Lines that serve both the origin and destination stations."""
    station_rows = db.query(database.TransitStation).filter(
        database.TransitStation.station_id.in_([origin, destination])
    ).all()
    station_ids = {row.station_id for row in station_rows}
    if origin not in station_ids or destination not in station_ids:
        return []
    shared = set()
    for row in station_rows:
        line = db.query(database.TransitLine).filter_by(line_id=row.line_id).first()
        if line is not None:
            shared.add((row.line_id, line.kind))
    return [
        {"line_id": line_id, "kind": kind, "stations": [origin, destination]}
        for line_id, kind in sorted(shared)
    ]


def next_departure_hour(line_id: str, hour: float) -> int:
    """Deterministic next departure hour for a line at ``hour``."""
    digest = hashlib.sha256(line_id.encode("utf-8")).digest()
    offset = int.from_bytes(digest[:4], "big") % len(DEPARTURE_HOURS)
    for candidate in DEPARTURE_HOURS[offset:] + DEPARTURE_HOURS[:offset]:
        if candidate >= int(hour):
            return candidate
    return DEPARTURE_HOURS[0]


def ride_transit(
    db: Session,
    user_id: str,
    line_id: str,
    from_station: str,
    to_station: str,
    trip_id: Optional[str] = None,
    day_index: Optional[int] = None,
    day: Optional[int] = None,
) -> Dict[str, Any]:
    """Ride a transit line between two stations: charge the fare once per trip.

    Replay protection is scoped to an explicit ``trip_id`` and/or ``day_index``
    when supplied (so a player can take the same route again as a new trip).
    Legacy callers that omit both keep the old route-only replay behaviour.
    """
    if day_index is None and day is not None:
        day_index = day
    if isinstance(trip_id, int) and not isinstance(trip_id, bool) and day_index is None:
        day_index = trip_id
        trip_id = None
    if trip_id is not None:
        trip_id = str(trip_id)
    if day_index is not None:
        day_index = int(day_index)

    line = db.query(database.TransitLine).filter_by(line_id=line_id).first()
    if line is None:
        raise LookupError(f"unknown transit line: {line_id}")
    stations = db.query(database.TransitStation).filter(database.TransitStation.line_id == line_id).all()
    station_ids = {row.station_id for row in stations}
    if from_station not in station_ids or to_station not in station_ids:
        raise LookupError("unknown station on this line")
    if from_station == to_station:
        raise ValueError("origin and destination must differ")
    existing_query = db.query(database.TransitRide).filter_by(
        user_id=user_id, line_id=line_id,
        from_station=from_station, to_station=to_station,
    )
    if trip_id is not None:
        existing_query = existing_query.filter_by(trip_id=trip_id)
    if day_index is not None:
        existing_query = existing_query.filter_by(day_index=day_index)
    existing_ride = existing_query.first()
    if existing_ride is not None:
        return {
            "ride_id": existing_ride.ride_id,
            "line_id": line_id,
            "from_station": from_station,
            "to_station": to_station,
            "fare": int(existing_ride.fare or 0),
            "trip_id": existing_ride.trip_id,
            "day_index": existing_ride.day_index,
            "replayed": True,
        }
    fare = int(FARE_BY_KIND.get(line.kind, 0))
    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < fare:
        raise LookupError("insufficient credits for transit fare")
    ride_id = core.new_id("transit-ride")
    mall.apply_credit_delta(
        db, user_id, amount=-fare, kind="transit_ride",
        description=f"Transit ride {line_id}: {from_station} -> {to_station}",
        idempotency_key=f"transit-fare:{ride_id}",
    )
    db.add(database.TransitRide(
        ride_id=ride_id,
        user_id=user_id,
        line_id=line_id,
        from_station=from_station,
        to_station=to_station,
        trip_id=trip_id,
        day_index=day_index,
        fare=fare,
    ))
    core.record_player_impact(
        db, user_id=user_id, action_type="transport_ride", target_id=ride_id,
        target_type="destination", effect_on="economy",
        effect_description=f"rode {line_id}: {from_station} -> {to_station}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:{ride_id}",
        event_type="player",
        title=f"Transit ride: {from_station} -> {to_station}",
        day_index=0,
        actor_user_id=user_id,
        metadata={"source": "transit", "ride_id": ride_id, "line_id": line_id},
    )
    db.flush()
    return {
        "ride_id": ride_id, "line_id": line_id,
        "from_station": from_station, "to_station": to_station,
        "fare": fare, "trip_id": trip_id, "day_index": day_index,
        "replayed": False,
    }




@register_handler(TRANSIT_SEED_JOB)
def handle_transit_seed(db: Session, payload: Dict[str, Any]) -> Dict[str, Any]:
    return seed_transit(db)


__all__ = [
    "TRANSIT_SEED",
    "TRANSIT_SEED_JOB",
    "handle_transit_seed",
    "list_transit_lines",
    "list_transit_stations",
    "next_departure_hour",
    "ride_transit",
    "seed_transit",
    "transit_options",
]
