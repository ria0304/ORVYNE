"""Shared helpers for the urban layer."""
from __future__ import annotations

from typing import Any, Dict, List

from ... import database

HOUSING_TYPES = ("residential", "mixed")
BUSINESS_TYPES = ("commercial", "mixed", "industrial")


def districts(db: Any) -> List[Any]:
    return db.query(database.CityDistrict).order_by(database.CityDistrict.district_id).all()


def operational_buildings(db: Any) -> List[Any]:
    return (db.query(database.CityBuilding).filter_by(status="operational")
            .order_by(database.CityBuilding.building_id).all())


def set_meta(row: Any, field: str, key: str, value: Any) -> None:
    """Reassign the JSON column so SQLAlchemy persists the change."""
    data: Dict[str, Any] = dict(getattr(row, field) or {})
    data[key] = value
    setattr(row, field, data)
