"""Daily trading for commercial buildings: hours, stock, customers, money."""
from __future__ import annotations

from typing import Any, Dict

from .common import BUSINESS_TYPES, districts, operational_buildings, set_meta

HOURS = {"commercial": (9, 21), "mixed": (8, 20), "industrial": (6, 18)}
WEATHER_FOOTFALL = {"rain": 0.75, "storm": 0.4, "snow": 0.6, "fog": 0.9}
PRICE, STOCK_COST, WAGE, UPKEEP, RESTOCK_TO = 8.0, 3.0, 20.0, 15.0, 120


def advance_businesses(db: Any, *, day: int, limit: int, weather: str = "clear") -> Dict[str, Any]:
    known = {d.district_id: d for d in districts(db)}
    shops = [b for b in operational_buildings(db) if b.building_type in BUSINESS_TYPES]
    per_district: Dict[str, int] = {}
    for shop in shops:
        per_district[shop.district_id] = per_district.get(shop.district_id, 0) + 1
    # Oldest-updated first, so a small budget still reaches every business.
    shops.sort(key=lambda b: (((b.building_metadata or {}).get("business") or {}).get("day", -1), b.building_id))

    results: Dict[str, list] = {}
    for shop in shops[:limit]:
        district = known.get(shop.district_id)
        if district is None:
            continue
        book = dict((shop.building_metadata or {}).get("business") or {})
        if book.get("day") == day:
            continue
        employees = int((shop.building_metadata or {}).get("npc_employees") or 0)
        demand = int(district.population or 0) * float(district.attractiveness or 0.5)
        demand *= 0.25 * WEATHER_FOOTFALL.get(weather, 1.0) / per_district[shop.district_id]
        stock = int(book.get("inventory", RESTOCK_TO))
        served = min(stock, int(demand), (employees + int(shop.level or 1)) * 40)
        restock = RESTOCK_TO - (stock - served)
        revenue = served * PRICE
        expenses = restock * STOCK_COST + employees * WAGE + UPKEEP * int(shop.level or 1)
        losses = int(book.get("loss_days", 0)) + 1 if revenue < expenses else 0
        opens, closes = HOURS[shop.building_type]
        set_meta(shop, "building_metadata", "business", {
            "day": day, "open_hour": opens, "close_hour": closes, "employees": employees,
            "inventory": RESTOCK_TO, "demand": int(demand), "customers": served,
            "revenue": round(revenue, 2), "expenses": round(expenses, 2),
            "balance": round(float(book.get("balance", 500.0)) + revenue - expenses, 2),
            "loss_days": losses, "struggling": losses >= 7,
        })
        results.setdefault(shop.district_id, []).append(revenue >= expenses)
    for district_id, outcomes in results.items():
        set_meta(known[district_id], "district_metadata", "business_health",
                 round(sum(outcomes) / len(outcomes), 3))
    db.flush()
    return {"traded": sum(len(v) for v in results.values())}
