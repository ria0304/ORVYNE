"""Real spatial NPC partitioning, player-aware LOD scheduling and persistence."""
from __future__ import annotations

import time
from types import SimpleNamespace

from app import database
from app.npc import spatial


def _npc(db, npc_id: str, place: str):
    row = database.NpcLifeState(
        npc_id=npc_id,
        name=npc_id.title(),
        home_place=place,
        current_place=place,
        runtime={},
    )
    db.add(row)
    db.flush()
    return row


def test_region_key_and_place_coordinates_use_real_graph():
    assert spatial.region_key(0.0, 0.0) == "region:0,0"
    assert spatial.region_key(60.0, 60.0) == "region:1,1"
    coords = spatial.place_coordinates("cafe")
    assert coords is not None
    x, z, source = coords
    assert source == "world_anchors"
    assert (x, z) == (42.6, 2.0)
    assert spatial.place_coordinates("hill_home") == (-90.0, 40.0, "place_graph")


def test_journey_coordinates_interpolate_current_leg():
    npc = SimpleNamespace(movement={
        "journey": {
            "elapsed": 5.0,
            "legs": [{"from": "home", "to": "plaza", "minutes": 10.0}],
        },
    })
    point = spatial.journey_coordinates(npc)
    assert point is not None
    # Halfway between the world anchors home (0, 0) and plaza (0, -48).
    assert abs(point[0] - 0.0) < 0.01
    assert abs(point[1] - (-24.0)) < 0.01


def test_snapshot_assigns_distance_tier_and_region():
    near = SimpleNamespace(
        npc_id="near", current_place="plaza", home_place="plaza",
        relationships={}, reputation={},
    )
    far = SimpleNamespace(
        npc_id="far", current_place="hill_home", home_place="hill_home",
        relationships={}, reputation={},
    )
    players = [{"user_id": "p1", "x": 0.0, "z": -48.0}]
    snapshot = spatial.build_snapshot([near, far], db=None, players=players)
    by_id = {entry["npc_id"]: entry for entry in snapshot}
    assert by_id["near"]["tier"] == "full"
    assert by_id["far"]["tier"] == "lite"
    assert spatial.tier_for_distance(250.0) == "lod"
    assert by_id["near"]["region"] != by_id["far"]["region"]
    regions = spatial.partition_by_region(snapshot)
    assert "near" in regions[by_id["near"]["region"]]


def test_pass_persists_schedule_and_gates_frequency(db_session):
    plaza = _npc(db_session, "plaza-npc", "plaza")
    far = _npc(db_session, "far-npc", "hill_home")

    first = spatial.run_spatial_pass(
        db_session, day=1.0, tick=1, player_positions=[(0.0, -48.0)],
    )
    assert first["total"] == 2
    assert first["updated"] == 2
    assert plaza.runtime["spatial"]["next_due_tick"] == 1
    # hill_home is ~162 m away -> lite tier -> 15-pass cadence.
    assert far.runtime["spatial"]["next_due_tick"] == 15

    second = spatial.run_spatial_pass(
        db_session, day=1.0, tick=2, player_positions=[(0.0, -48.0)],
    )
    processed_ids = {detail["npc_id"] for detail in second["details"]}
    assert second["updated"] == 1
    assert processed_ids == {"plaza-npc"}


def test_budget_defers_excess_due_npcs(db_session):
    for index in range(3):
        _npc(db_session, f"budget-{index}", "plaza")
    result = spatial.run_spatial_pass(
        db_session, day=2.0, tick=10, player_positions=[(0.0, -48.0)], budget=1,
    )
    assert result["processed"] == 1
    assert result["deferred"] == 2
    assert result["skipped"] == 2


def test_collect_player_positions_reads_durable_session(db_session):
    db_session.add(database.PlayerWorldSessions(
        session_id="sess-1",
        user_id="player-xyz",
        instance_id="inst-1",
        destination_id="orvyne-lane",
        position={"x": 11.0, "y": 0.0, "z": -7.0},
        expires_epoch=time.time() + 3600,
    ))
    db_session.commit()
    players = spatial.collect_player_positions(db_session)
    match = next(p for p in players if p["user_id"] == "player-xyz")
    assert match["x"] == 11.0 and match["z"] == -7.0
