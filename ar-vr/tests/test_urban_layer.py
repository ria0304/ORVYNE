"""Housing, business, consistency, recovery and cross-system behaviour."""
from __future__ import annotations

from app import database
from app.world import city_development, urban
from app.world.urban import budgets, consistency, observability


def _city(db, npcs: int = 4):
    city_development.ensure_city(db)
    for i in range(npcs):
        db.add(database.NpcLifeState(
            npc_id=f"u-{i}", name=f"U{i}", home_place="lane", current_place="lane", runtime={},
        ))
    db.flush()


def _tower(db, building_id: str, building_type: str = "mixed", capacity: int = 50):
    district = db.query(database.CityDistrict).filter_by(district_id="district:orvyne-lane").one()
    row = city_development._create_building(
        db, building_id=building_id, district=district, name=building_id,
        building_type=building_type, level=2,
    )
    row.capacity, row.jobs = capacity, 10
    db.flush()
    return row


def _npcs(db):
    return db.query(database.NpcLifeState).filter(database.NpcLifeState.npc_id.like("u-%")).all()


def test_households_are_allocated_to_real_buildings(db_session):
    _city(db_session)
    _tower(db_session, "city-building:t1")
    result = urban.advance_urban(db_session, day=1)
    assert result["households"]["homeless"] == 0
    assert all(n.housing["building_id"] for n in _npcs(db_session))


def test_demolition_relocates_residents_and_stays_consistent(db_session):
    _city(db_session)
    tower = _tower(db_session, "city-building:t1")
    urban.advance_urban(db_session, day=1)
    tower.status = "demolished"
    db_session.flush()
    urban.advance_urban(db_session, day=2)
    assert all(n.housing["building_id"] != tower.building_id for n in _npcs(db_session))
    assert all(n.career.get("employer_id") != tower.building_id for n in _npcs(db_session))
    assert sum(consistency.reconcile(db_session, repair=False).values()) == 0


def test_business_trades_once_per_day(db_session):
    _city(db_session)
    shop = _tower(db_session, "city-building:shop", "commercial")
    urban.advance_urban(db_session, day=1)
    first = dict(shop.building_metadata["business"])
    urban.advance_urban(db_session, day=1)
    assert shop.building_metadata["business"] == first


def test_rollback_restores_previous_world_state(db_session):
    _city(db_session)
    _tower(db_session, "city-building:t1")
    urban.advance_urban(db_session, day=1)
    db_session.commit()
    before = {n.npc_id: dict(n.housing) for n in _npcs(db_session)}
    db_session.query(database.CityBuilding).filter_by(building_id="city-building:t1").one().status = "demolished"
    urban.advance_urban(db_session, day=2)
    db_session.rollback()  # simulated crash before commit
    assert {n.npc_id: dict(n.housing) for n in _npcs(db_session)} == before


def test_background_work_is_deferred_under_load():
    limits = budgets.plan(1, 0.5)
    assert limits["households"] > 0 and limits["businesses"] == 0
    assert budgets.plan(3, 0.5)["businesses"] > 0


def test_metrics_report_regions(db_session):
    from app.npc import spatial

    _city(db_session)
    spatial.run_spatial_pass(db_session, player_positions=[(0.0, 0.0)])
    assert sum(observability.simulation_metrics(db_session)["npcs_per_region"].values()) >= 4
