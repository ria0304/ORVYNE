"""Collaborative building lifecycle: upgrade, demolish and rebuild.

Completed construction is placed geometry owned by its funder. These tests
cover the full lifecycle over that geometry: level/capacity growth with a
credit cost, demolition freeing capacity and the navigation door, rebuild
restoring it, plus ownership permission and optimistic revision conflicts.
"""

from __future__ import annotations

import pytest
from app import database, mall
from app.world import city_development, navigation_graph
from fashion_support import make_account, seed_wallet

OWNER = "lifecycle-owner"
OTHER = "lifecycle-stranger"


def _completed_building(db_session, user_id: str = OWNER, seed: int = 1000):
    make_account(db_session, user_id)
    seed_wallet(db_session, user_id, seed)
    city_development.ensure_city(db_session)
    project = city_development.propose_city_project(
        db_session,
        user_id,
        district_id="district:orvyne-lane",
        name="Lifecycle Hall",
        project_type="commercial",
        required_progress=20,
        required_credits=20,
    )
    result = city_development.contribute_to_city_project(
        db_session, user_id, project["project_id"], 20,
    )
    assert result["status"] == "completed"
    return db_session.query(database.CityBuilding).filter_by(
        building_id=result["completed_building_id"],
    ).one()


def _district(db_session):
    return city_development._find_district(db_session, "district:orvyne-lane")


def _revision(building) -> int:
    return int((building.building_metadata or {}).get("geometry_revision") or 1)


def _wallet(db_session, user_id: str) -> int:
    return int(mall.get_wallet(db_session, user_id)["credits"])


def _history_count(db_session, building_id: str, change_type: str) -> int:
    return db_session.query(database.BuildingHistory).filter_by(
        building_id=building_id, change_type=change_type,
    ).count()


def _event_seen(db_session, event_type: str, building_id: str) -> bool:
    rows = db_session.query(database.WorldDomainEvent).filter_by(event_type=event_type).all()
    return any((row.payload or {}).get("building_id") == building_id for row in rows)


def _door_node(db_session, building_id: str):
    navigation_graph.sync_navigation_graph(db_session)
    return db_session.query(database.NavigationNode).filter_by(
        node_id=f"door:{building_id}",
    ).first()


def test_upgrade_grows_level_capacity_geometry_and_charges(db_session):
    building = _completed_building(db_session)
    district = _district(db_session)
    db_session.flush()
    capacity_before = int(district.commercial_capacity or 0)
    revision_before = _revision(building)
    floors_before = building.building_metadata["footprint"]["floors"]
    wallet_before = _wallet(db_session, OWNER)

    payload = city_development.upgrade_building(
        db_session, OWNER, building.building_id, expected_revision=revision_before, day=4,
    )

    assert payload["level"] == int(building.level or 1)
    assert payload["level"] > 1
    expected_cost = city_development.UPGRADE_COST_PER_LEVEL * payload["level"]
    assert payload["cost_credits"] == expected_cost
    assert _wallet(db_session, OWNER) == wallet_before - expected_cost
    assert _revision(building) == revision_before + 1
    assert building.building_metadata["footprint"]["floors"] > floors_before
    assert int(district.commercial_capacity or 0) > capacity_before
    assert _history_count(db_session, building.building_id, "upgrade") == 1
    assert _event_seen(db_session, "city.building_upgraded", building.building_id)


def test_upgrade_rejects_stale_revision_and_non_owner(db_session):
    building = _completed_building(db_session)
    make_account(db_session, OTHER)
    seed_wallet(db_session, OTHER, 1000)
    revision = _revision(building)

    with pytest.raises(city_development.RevisionConflictError):
        city_development.upgrade_building(
            db_session, OWNER, building.building_id, expected_revision=revision + 9,
        )
    with pytest.raises(PermissionError):
        city_development.upgrade_building(db_session, OTHER, building.building_id)
    assert _revision(building) == revision


def test_upgrade_insufficient_credits_leaves_building_unchanged(db_session):
    building = _completed_building(db_session, user_id="lifecycle-poor", seed=1000)
    building_id = building.building_id
    # Drain the wallet so the upgrade cannot be afforded.
    balance = _wallet(db_session, "lifecycle-poor")
    mall.apply_credit_delta(
        db_session, "lifecycle-poor", amount=-balance, kind="test_seed",
        description="drain for insufficient-funds test",
        idempotency_key="drain:lifecycle-poor",
    )
    db_session.flush()
    # Re-fetch building instance after wallet delta to get fresh state
    building = db_session.query(database.CityBuilding).filter_by(
        building_id=building_id,
    ).one()
    upgrade_cost = city_development.UPGRADE_COST_PER_LEVEL * (int(building.level or 1) + 1)
    assert _wallet(db_session, "lifecycle-poor") < upgrade_cost
    level_before = int(building.level or 1)
    with pytest.raises(ValueError):
        city_development.upgrade_building(db_session, "lifecycle-poor", building.building_id)
    assert int(building.level or 1) == level_before
    assert _history_count(db_session, building.building_id, "upgrade") == 0


def test_upgrade_at_max_level_is_rejected(db_session):
    building = _completed_building(db_session)
    building.level = city_development.MAX_BUILDING_LEVEL
    db_session.flush()
    with pytest.raises(ValueError):
        city_development.upgrade_building(db_session, OWNER, building.building_id)


def test_lifecycle_rejects_unplaced_seed_buildings_and_unknown_ids(db_session):
    city_development.ensure_city(db_session)
    seed_id = city_development._anchor_building_id("orvyne-lane")
    seed_building = db_session.query(database.CityBuilding).filter_by(building_id=seed_id).one()
    assert (seed_building.building_metadata or {}).get("x") is None

    with pytest.raises(ValueError):
        city_development.upgrade_building(db_session, OWNER, seed_id)
    with pytest.raises(ValueError):
        city_development.demolish_building(db_session, OWNER, seed_id)
    with pytest.raises(LookupError):
        city_development.upgrade_building(db_session, OWNER, "city-building:nope")


def test_demolish_frees_capacity_and_removes_nav_door(db_session):
    building = _completed_building(db_session)
    district = _district(db_session)
    db_session.flush()
    capacity_before = int(district.commercial_capacity or 0)
    assert _door_node(db_session, building.building_id) is not None

    payload = city_development.demolish_building(
        db_session, OWNER, building.building_id, expected_revision=_revision(building), day=5,
    )

    assert payload["status"] == "demolished"
    assert building.building_metadata["demolished_day"] == 5
    assert int(district.commercial_capacity or 0) < capacity_before
    assert _door_node(db_session, building.building_id) is None
    assert _history_count(db_session, building.building_id, "demolish") == 1
    assert _event_seen(db_session, "city.building_demolished", building.building_id)

    with pytest.raises(ValueError):
        city_development.demolish_building(db_session, OWNER, building.building_id)


def test_rebuild_restores_demolished_building(db_session):
    building = _completed_building(db_session)
    district = _district(db_session)
    db_session.flush()
    capacity_operational = int(district.commercial_capacity or 0)
    revision_constructed = _revision(building)

    city_development.demolish_building(db_session, OWNER, building.building_id, day=5)
    revision_demolished = _revision(building)
    assert revision_demolished == revision_constructed + 1
    with pytest.raises(ValueError):
        city_development.upgrade_building(db_session, OWNER, building.building_id)

    wallet_before = _wallet(db_session, OWNER)
    payload = city_development.rebuild_building(
        db_session, OWNER, building.building_id,
        expected_revision=revision_demolished, day=6,
    )

    assert payload["status"] == "operational"
    assert _revision(building) == revision_demolished + 1
    assert "demolished_day" not in (building.building_metadata or {})
    assert int(district.commercial_capacity or 0) == capacity_operational
    expected_cost = city_development.REBUILD_COST_PER_LEVEL * int(building.level or 1)
    assert payload["cost_credits"] == expected_cost
    assert _wallet(db_session, OWNER) == wallet_before - expected_cost
    assert _history_count(db_session, building.building_id, "rebuild") == 1
    assert _event_seen(db_session, "city.building_rebuilt", building.building_id)

    with pytest.raises(ValueError):
        city_development.rebuild_building(db_session, OWNER, building.building_id, day=7)
