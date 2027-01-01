"""Indexed spatial scheduling, district economy and zoning demand."""
from __future__ import annotations

from app import database
from app.npc import spatial
from app.world import city_development, city_rules


def _npc(db, npc_id: str, place: str, status: str = "employed"):
    db.add(database.NpcLifeState(
        npc_id=npc_id, name=npc_id, home_place=place, current_place=place, runtime={},
        career={"status": status}, finances={"wallet": 100.0},
    ))
    db.flush()


def test_pass_loads_only_due_npcs(db_session):
    for index in range(5):
        _npc(db_session, f"far-{index}", "hill_home")
    spatial.run_spatial_pass(db_session, tick=1, player_positions=[(5000.0, 5000.0)])
    later = spatial.run_spatial_pass(db_session, tick=2, player_positions=[(5000.0, 5000.0)])
    assert later["total"] == 5
    assert later["loaded"] == 0


def test_approaching_player_promotes_npc(db_session):
    _npc(db_session, "far", "hill_home")
    spatial.run_spatial_pass(db_session, tick=1, player_positions=[(5000.0, 5000.0)])
    result = spatial.run_spatial_pass(db_session, tick=2, player_positions=[(-90.0, 40.0)])
    assert result["updated"] == 1
    assert result["details"][0]["tier"] == "full"


def test_pass_counter_increments(db_session):
    first = spatial.run_spatial_pass(db_session)["tick"]
    assert spatial.run_spatial_pass(db_session)["tick"] == first + 1


def test_local_places_count_toward_orvyne_lane(db_session):
    _npc(db_session, "a", "market")
    _npc(db_session, "b", "plaza", status="unemployed")
    pressure = city_development._npc_economy_pressure(db_session)
    assert 0.9 <= pressure["district:orvyne-lane"] <= 1.2


def test_zone_changes_demand():
    def score(zone):
        demands = city_rules.district_demands(
            "mixed", population=300, development_level=2, stats={}, zone_type=zone,
        )
        return {d["type"]: d["score"] for d in demands}

    assert score("downtown")["commercial"] > score(None)["commercial"]
    assert score("industrial")["residential"] < score(None)["residential"]
