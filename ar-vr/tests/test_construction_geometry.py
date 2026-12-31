"""Completed construction becomes real geometry, a nav entrance and a durable event."""
from __future__ import annotations

import math

from app import database
from app.world import city_development, construction_geometry, navigation_graph
from app.world.framework import relay
from fashion_support import make_account, seed_wallet


def _complete_project(db_session, user_id: str = "geo-planner"):
    make_account(db_session, user_id)
    seed_wallet(db_session, user_id, 500)
    city_development.ensure_city(db_session)
    project = city_development.propose_city_project(
        db_session,
        user_id,
        district_id="district:orvyne-lane",
        name="Geometry Workshop",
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


def test_completed_building_gets_deterministic_geometry(db_session):
    building = _complete_project(db_session)
    metadata = building.building_metadata or {}
    assert isinstance(metadata["x"], float)
    assert isinstance(metadata["z"], float)
    footprint = metadata["footprint"]
    assert footprint["width"] > 0 and footprint["depth"] > 0
    assert footprint["collision_radius"] > 0
    assert metadata["asset_key"]
    assert metadata["geometry_revision"] >= 1


def test_completed_building_enters_navigation_graph(db_session):
    building = _complete_project(db_session, "geo-nav")
    metadata = building.building_metadata

    navigation_graph.sync_navigation_graph(db_session)
    node = db_session.query(database.NavigationNode).filter_by(
        node_id=f"door:{building.building_id}",
    ).one()
    assert abs(node.x - float(metadata["x"])) < 0.01
    assert abs(node.z - float(metadata["z"])) < 0.01

    route = navigation_graph.plan_world_route(
        db_session, "orvyne-museum", building.building_id,
    )
    assert route["reachable"] is True
    assert route["route"][-1] == f"door:{building.building_id}"


def test_completion_emits_durable_geometry_event(db_session):
    building = _complete_project(db_session, "geo-event")
    event = db_session.query(database.WorldDomainEvent).filter_by(
        event_id=f"city:{building.building_id}:completed",
    ).one()
    assert event.event_type == "city.building_completed"
    assert event.payload["building_id"] == building.building_id
    assert event.payload["geometry"]["x"] == (building.building_metadata or {})["x"]
    assert "city.building_completed" in relay.RELAYED_EVENTS


def test_lot_allocation_is_deterministic_without_existing_lots(db_session):
    city_development.ensure_city(db_session)
    district = city_development._find_district(db_session, "district:orvyne-lane")
    first = construction_geometry.allocate_lot(
        db_session, district, building_type="commercial", level=1, seed_key="same-key",
    )
    second = construction_geometry.allocate_lot(
        db_session, district, building_type="commercial", level=1, seed_key="same-key",
    )
    assert (first["x"], first["z"]) == (second["x"], second["z"])
    office = construction_geometry.footprint_for("office", 3)
    assert office["floors"] >= 6


def _min_door_distance(x: float, z: float) -> float:
    return min(
        math.hypot(x - sx, z - sz)
        for sx, sz in navigation_graph.SITE_ENTRANCES.values()
    )


def test_safest_anchor_is_isolated_and_in_bounds():
    x, z = construction_geometry.safest_development_anchor()
    assert construction_geometry.BUILDABLE_MIN_X <= x <= construction_geometry.BUILDABLE_MAX_X
    assert construction_geometry.BUILDABLE_MIN_Z <= z <= construction_geometry.BUILDABLE_MAX_Z
    assert _min_door_distance(x, z) >= 30.0


def test_lane_anchor_is_not_inside_a_venue_cluster(db_session):
    city_development.ensure_city(db_session)
    district = city_development._find_district(db_session, "district:orvyne-lane")
    anchor = construction_geometry.district_anchor(db_session, district)
    assert anchor == construction_geometry.safest_development_anchor()
    assert _min_door_distance(*anchor) >= 25.0


def test_sequential_lane_lots_respect_bounds_clearance_and_nonoverlap(db_session):
    city_development.ensure_city(db_session)
    district = city_development._find_district(db_session, "district:orvyne-lane")
    placed = []
    for index in range(8):
        building = city_development._create_building(
            db_session,
            building_id=f"lot-invariant-{index}",
            district=district,
            name=f"Invariant Lot {index}",
            building_type="commercial",
            level=1,
            completed_day=1,
            metadata={},
        )
        geometry = construction_geometry.assign_building_geometry(
            db_session, building, district, day=1,
        )
        db_session.flush()
        radius = geometry["footprint"]["collision_radius"]
        assert construction_geometry.BUILDABLE_MIN_X <= geometry["x"] <= construction_geometry.BUILDABLE_MAX_X
        assert construction_geometry.BUILDABLE_MIN_Z <= geometry["z"] <= construction_geometry.BUILDABLE_MAX_Z
        for other_x, other_z, other_radius in placed:
            distance = math.hypot(geometry["x"] - other_x, geometry["z"] - other_z)
            assert distance > radius + other_radius + construction_geometry.LOT_GAP - 1e-6
        if index < 5:
            edge_clearance = _min_door_distance(geometry["x"], geometry["z"]) - radius
            assert edge_clearance >= construction_geometry.DOOR_CLEARANCE - 1e-6
        placed.append((geometry["x"], geometry["z"], radius))


def test_venue_district_allocation_stays_clear_of_its_own_door(db_session):
    city_development.ensure_city(db_session)
    district = city_development._find_district(db_session, "district:food-markets")
    geometry = construction_geometry.allocate_lot(
        db_session, district, building_type="commercial", level=1, seed_key="venue-test",
    )
    door_x, door_z = navigation_graph.SITE_ENTRANCES["food-markets"]
    assert math.hypot(geometry["x"] - door_x, geometry["z"] - door_z) > 18.0
    assert construction_geometry.BUILDABLE_MIN_X <= geometry["x"] <= construction_geometry.BUILDABLE_MAX_X
    assert construction_geometry.BUILDABLE_MIN_Z <= geometry["z"] <= construction_geometry.BUILDABLE_MAX_Z
