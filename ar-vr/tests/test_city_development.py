"""Dynamic city development: districts, growth, projects and player funding."""

from __future__ import annotations

from app import database, mall
from app.world import city_development
from app.world.living import infrastructure
from fashion_support import make_account, seed_wallet


def test_city_seeds_districts_and_anchor_buildings(db_session):
    summary = city_development.ensure_city(db_session)
    assert summary["districts"] > 0
    assert summary["buildings"] >= summary["districts"]

    districts = city_development.list_districts(db_session)
    assert districts
    assert all(row["population"] > 0 for row in districts)
    assert all(row["residential_capacity"] >= 0 for row in districts)

    lane = city_development.get_district(db_session, "orvyne-lane")
    assert lane["district_id"] == "district:orvyne-lane"
    assert lane["buildings"]


def test_city_day_growth_is_idempotent_and_completes_projects(db_session):
    first = city_development.advance_city(db_session, 1)
    replay = city_development.advance_city(db_session, 1)
    assert first["replayed"] is False
    assert replay["replayed"] is True
    assert replay["new_projects"] == first["new_projects"]
    assert db_session.query(database.CityDevelopmentDay).filter_by(day_index=1).count() == 1
    assert first["new_projects"]

    completed = []
    for day in range(2, 16):
        outcome = city_development.advance_city(db_session, day)
        completed.extend(outcome["completed_projects"])

    assert completed
    project = db_session.query(database.CityDevelopmentProject).filter_by(
        project_id=completed[0]
    ).one()
    assert project.status == "completed"
    assert project.building_id
    building = db_session.query(database.CityBuilding).filter_by(
        building_id=project.building_id
    ).one()
    assert building.status == "operational"
    assert building.capacity > 0
    assert db_session.query(database.BuildingHistory).filter_by(
        building_id=building.building_id, change_type="construct"
    ).count() == 1
    assert db_session.query(database.WorldNotification).filter_by(
        related_entity_id=building.building_id
    ).count() >= 1
    assert city_development.city_overview(db_session)["city"]["completed_projects"] >= 1


def test_player_proposes_and_funds_city_project(db_session):
    make_account(db_session, "city-planner")
    seed_wallet(db_session, "city-planner", 500)
    city_development.ensure_city(db_session)
    before = int(mall.get_wallet(db_session, "city-planner")["credits"])

    project = city_development.propose_city_project(
        db_session,
        "city-planner",
        district_id="district:orvyne-lane",
        name="Community Workshop",
        project_type="commercial",
        required_progress=20,
        required_credits=20,
    )
    assert project["status"] == "active"
    assert project["auto_generated"] is False

    result = city_development.contribute_to_city_project(
        db_session, "city-planner", project["project_id"], 20,
    )
    assert result["funded_credits"] == 20
    assert result["status"] == "completed"
    assert result["completed_building_id"] == f"city-building:{project['project_id']}"
    assert int(mall.get_wallet(db_session, "city-planner")["credits"]) == before - 20
    assert db_session.query(database.PlayerContribution).filter_by(
        contribution_type="city_project", contribution_id=project["project_id"]
    ).count() == 1
    building = db_session.query(database.CityBuilding).filter_by(
        building_id=result["completed_building_id"]
    ).one()
    assert building.name == "Community Workshop"
    assert building.building_type == "commercial"


def test_public_building_registers_in_city_model(db_session):
    make_account(db_session, "builder")
    seed_wallet(db_session, "builder", 500)
    infrastructure.construct_public_building(
        db_session, "builder", building_id="public-library-1",
        destination_id="libraries-bookstores", cost=50,
    )
    building = db_session.query(database.CityBuilding).filter_by(
        building_id="public-library-1"
    ).one()
    assert building.destination_id == "libraries-bookstores"
    assert building.status == "operational"
    assert building.owner_user_id == "builder"
