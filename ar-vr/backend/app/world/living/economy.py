"""Dynamic economy: local resources, business finances, property values and
periodic world/economy statistics."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ...job_worker import register_handler
from . import core

logger = logging.getLogger(__name__)

ECONOMY_TICK_JOB = "living_economy_tick"


def advance_local_resources(db: Session, day_index: int, *, step: float = 1.0) -> Dict[str, Any]:
    """Apply one day of production/consumption to every local resource.

    Idempotent per game day by a durable marker so retries/replays do not
    duplicate resource deltas.
    """
    day_index = int(day_index)
    marker_key = f"economy:resources:{day_index}"
    existing = db.query(database.EnvironmentalDayAdvance).filter_by(day_index=-100000 - day_index).first()  # legacy guard no-op
    # Use WorldSimulationRun-like durable marker table already present? fallback to WorldStateHistory idempotency not suitable.
    marker = db.query(database.WorldTimelineEntry).filter_by(event_id=f"economy-resources:{day_index}").first()
    if marker is not None:
        return {"day": day_index, "resources_updated": 0, "replayed": True}
    changed = 0
    for row in db.query(database.LocalResource).all():
        if row.is_depleted:
            continue
        new_quantity = int(row.quantity or 0)
        if float(row.production_rate or 0.0) > 0.0:
            new_quantity = min(int(row.capacity or 0), new_quantity + int(round(float(row.production_rate) * step)))
            row.last_harvested = datetime.now()
        elif float(row.consumption_rate or 0.0) > 0.0:
            new_quantity = max(0, new_quantity - int(round(float(row.consumption_rate) * step)))
        if new_quantity != int(row.quantity or 0):
            row.quantity = new_quantity
            changed += 1
        if new_quantity <= 0:
            row.is_depleted = True
    core.record_timeline(
        db,
        event_id=f"economy-resources:{day_index}",
        event_type="economy",
        title="Daily resource tick",
        description=f"Resources advanced for day {day_index}.",
        day_index=day_index,
        metadata={"resources_updated": changed},
    )
    db.flush()
    return {"day": day_index, "resources_updated": changed, "replayed": False}


def adjust_business_finances(
    db: Session,
    business_id: str,
    *,
    capital_delta: int = 0,
    weekly_income: Optional[int] = None,
    weekly_expenses: Optional[int] = None,
    rent_owed: Optional[int] = None,
    financial_health: Optional[str] = None,
) -> database.BusinessFinances:
    row = db.query(database.BusinessFinances).filter_by(business_id=business_id).first()
    if row is None:
        raise LookupError(f"unknown business finances: {business_id}")
    if capital_delta:
        row.capital = int(row.capital or 0) + int(capital_delta)
    if weekly_income is not None:
        row.weekly_income = int(weekly_income)
    if weekly_expenses is not None:
        row.weekly_expenses = int(weekly_expenses)
    if rent_owed is not None:
        row.rent_owed = int(rent_owed)
    if financial_health is not None:
        row.financial_health = financial_health
    db.flush()
    return row


def list_business_finances(db: Session) -> List[Dict[str, Any]]:
    return [
        {
            "business_id": row.business_id,
            "owner_user_id": row.owner_user_id,
            "capital": int(row.capital or 0),
            "weekly_income": int(row.weekly_income or 0),
            "weekly_expenses": int(row.weekly_expenses or 0),
            "rent_owed": int(row.rent_owed or 0),
            "financial_health": row.financial_health,
        }
        for row in db.query(database.BusinessFinances).all()
    ]


LAND_PARCEL_TYPES = ("residential", "commercial", "industrial", "cultural", "recreational", "agricultural", "mixed")

def list_properties(db: Session, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    query = db.query(database.PropertyValue)
    if user_id is not None:
        query = query.filter_by(user_id=user_id)
    return [
        {
            "property_id": row.property_id,
            "owner_user_id": row.user_id,
            "location_type": row.location_type,
            "current_value": int(row.current_value or 0),
            "market_demand": float(row.market_demand or 0.0),
        }
        for row in query.all()
    ]


def list_land_parcels(db: Session, user_id: Optional[str] = None, location_type: Optional[str] = None) -> List[Dict[str, Any]]:
    query = db.query(database.PropertyValue)
    if user_id is not None:
        query = query.filter_by(user_id=user_id)
    if location_type is not None:
        query = query.filter_by(location_type=location_type)
    # Filter to only land parcels (location_type starting with "land-" or specific land types)
    result = []
    for row in query.all():
        lt = row.location_type or ""
        if lt.startswith("land-") or lt in LAND_PARCEL_TYPES:
            result.append({
                "property_id": row.property_id,
                "owner_user_id": row.user_id,
                "location_type": row.location_type,
                "current_value": int(row.current_value or 0),
                "market_demand": float(row.market_demand or 0.0),
            })
    return result


def acquire_property(db: Session, user_id: str, property_id: str) -> Dict[str, Any]:
    """Buy a listed property at its current market value."""
    row = db.query(database.PropertyValue).filter_by(property_id=property_id).first()
    if row is None:
        raise LookupError(f"unknown property: {property_id}")
    if row.user_id not in (None, ""):
        if row.user_id == user_id:
            return {"property_id": property_id, "price": int(row.current_value or 0), "buyer": user_id, "replayed": True}
        raise LookupError(f"property already owned by {row.user_id}")
    price = int(row.current_value or 0)
    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < price:
        raise LookupError("insufficient credits for property")
    mall.apply_credit_delta(
        db, user_id, amount=-price, kind="property_acquire",
        description=f"Acquired property {property_id}",
        idempotency_key=f"property:{property_id}",
    )
    row.user_id = user_id
    row.last_sold = datetime.now()
    history = row.sale_history if isinstance(row.sale_history, list) else []
    history.append({"price": int(price or 0), "buyer": user_id, "sold_at": datetime.now().isoformat()})
    row.sale_history = history
    row.market_demand = min(1.0, float(row.market_demand or 0.0) + 0.1)
    core.record_player_impact(
        db, user_id=user_id, action_type="property_acquire", target_id=property_id,
        target_type="property", effect_on="economy",
        effect_description=f"acquired property {property_id}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:{property_id}",
        event_type="player",
        title=f"Property acquired: {property_id}",
        day_index=0,
        actor_user_id=user_id,
        metadata={"source": "property", "property_id": property_id},
    )
    db.flush()
    return {"property_id": property_id, "price": int(price or 0), "buyer": user_id, "replayed": False}


def set_property_demand(db: Session, property_id: str, demand: float) -> None:
    row = db.query(database.PropertyValue).filter_by(property_id=property_id).first()
    if row is None:
        raise LookupError(f"unknown property: {property_id}")
    row.market_demand = max(0.0, min(1.0, float(demand)))
    db.flush()


def record_world_statistics(db: Session) -> Dict[str, Any]:
    """Recompute and upsert the periodic world and economy statistics."""

    now = datetime.now()
    total_users = int(db.query(database.WorldStates).count())
    total_contributions = int(db.query(database.PlayerContribution).count())
    new_buildings = int(db.query(database.BuildingHistory).filter(
        database.BuildingHistory.change_type == "construct"
    ).count())
    running_events = int(db.query(database.WorldEvent).filter(database.WorldEvent.is_running.is_(True)).count())
    stats_row = db.query(database.WorldStatistics).filter_by(stat_date=now).first()
    if stats_row is None:
        stats_row = database.WorldStatistics(stat_date=now)
        db.add(stats_row)
    stats_row.total_active_users = total_users
    stats_row.total_player_contributions = total_contributions
    stats_row.new_buildings_this_period = new_buildings
    stats_row.total_events_running = running_events
    db.flush()

    env_shortages = int(db.query(database.LocalResource).filter(database.LocalResource.is_depleted.is_(True)).count())
    eco_row = db.query(database.WorldEconomyStatistics).filter_by(stat_date=now).first()
    if eco_row is None:
        eco_row = database.WorldEconomyStatistics(stat_date=now)
        db.add(eco_row)
    eco_row.total_active_businesses = len(list_business_finances(db))
    eco_row.resource_shortages = env_shortages
    eco_row.new_construction = new_buildings
    db.flush()
    return {"world": stats_row.id, "economy": eco_row.id}


ECONOMY_TICK_JOB = "living_economy_tick"


@register_handler(ECONOMY_TICK_JOB)
def handle_economy_tick(db: Session, payload: Dict[str, Any]) -> Dict[str, Any]:
    day = int((payload or {}).get("day") or 0)
    advance_local_resources(db, day)
    record_world_statistics(db)
    db.flush()
    return {"day": day}


__all__ = [
    "ECONOMY_TICK_JOB",
    "acquire_property",
    "adjust_business_finances",
    "advance_local_resources",
    "handle_economy_tick",
    "list_business_finances",
    "list_properties",
    "record_world_statistics",
    "set_property_demand",
]
