"""Vehicle rules, NPC depth and Luna autonomy."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from app import auth, database, vehicle_rules, vehicle_sessions
from app.luna import autonomy as luna_autonomy
from app.main import app
from app.npc import depth as npc_depth
from app.world import signals as world_signals
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/depth.db", future=True, connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def act(client: Client, user: str, vehicle: str, action: str, **body):
    r = client.post(f"/api/vehicles/{vehicle}/session", headers=headers(user), json={"action": action, **body})
    assert r.status_code == 200, r.text
    return r.json()["session"]


Client = TestClient


# ---- Personas / schedules -------------------------------------------------

def test_24_personas_three_archetypes_deterministic_traits():
    ps = npc_depth.personas()
    assert len(ps) == 24
    from collections import Counter
    counts = Counter(p["archetype"] for p in ps)
    assert counts == {"shopkeeper": 8, "shopper": 8, "socialiser": 8}
    again = npc_depth.personas()
    assert ps == again  # deterministic
    for p in ps:
        assert set(p["traits"]) == {"warmth", "curiosity", "sociability", "punctuality"}
        assert all(0.0 <= v <= 1.0 for v in p["traits"].values())


def test_schedule_segments_on_game_clock():
    assert npc_depth.schedule_at("shopkeeper", 5)["activity"] == "open_shop"
    assert npc_depth.schedule_at("shopkeeper", 13)["activity"] == "serve_customers"
    assert npc_depth.schedule_at("shopkeeper", 22)["activity"] == "close_shop"
    assert npc_depth.schedule_at("shopper", 9)["place"] == "market"
    assert npc_depth.schedule_at("socialiser", 18)["activity"] == "join_activity"
    s = npc_depth.schedule_at("shopkeeper", 13)
    assert s["next_change_hour"] == 18


def test_world_signals_neutral_default_and_provider_clamp():
    world_signals.clear_provider()
    sig = world_signals.get_world_signals()
    assert sig["source"] == "neutral-default" and sig["district_mood"] == "neutral"
    world_signals.register_provider(lambda db, u, d: {"district_mood": "festive", "style_vector": {"warmth": 5}})
    try:
        sig2 = world_signals.get_world_signals(district="plaza")
        assert sig2["district_mood"] == "festive"
        assert sig2["style_vector"]["warmth"] == 1.0  # clamped
        assert sig2["style_vector"]["playfulness"] == 0.5  # neutral filled
    finally:
        world_signals.clear_provider()


def test_npc_interaction_evolves_and_persists(client: Client):
    h = headers("depth-player")
    r = client.get("/api/npc-depth/state?npc_id=ines&hour=10", headers=h)
    assert r.status_code == 200, r.text
    before = r.json()
    assert before["shop_open"] is True and before["llm_used"] is False
    assert before["stock"] == 8
    # buy twice: stock drops, goal progresses, affinity rises
    for _ in range(2):
        r = client.post("/api/npc-depth/interact?npc_id=ines", headers=h,
                        json={"kind": "buy", "hour": 10, "outfit": "red coat"})
        assert r.status_code == 200, r.text
    after = r.json()
    assert after["stock"] == 6
    assert after["goal"]["progress"] == 2
    assert after["affinity"] > before["affinity"]
    assert "red coat" in after["seen_outfits"]
    # repeat outfit is recognised in dialogue
    r = client.post("/api/npc-depth/interact?npc_id=ines", headers=h,
                    json={"kind": "chat", "hour": 10, "outfit": "red coat"})
    assert "wore that red coat before" in r.json()["dialogue"]
    # closed at night: honest dialogue, no contradiction
    r = client.post("/api/npc-depth/interact?npc_id=ines", headers=h, json={"kind": "chat", "hour": 23})
    body = r.json()
    assert body["shop_open"] is False
    assert "closed" in body["dialogue"]
    # persistence: fresh read keeps memory
    r = client.get("/api/npc-depth/state?npc_id=ines&hour=10", headers=h)
    assert r.json()["interactions"] >= 4
    assert r.json()["goal"]["progress"] == 2


def test_npc_shopper_and_socialiser_goals(client: Client):
    h = headers("depth-player-2")
    r = client.post("/api/npc-depth/interact?npc_id=suki", headers=h, json={"kind": "buy", "hour": 13})
    assert r.json()["bags_carried"] == 1
    r = client.post("/api/npc-depth/interact?npc_id=mara", headers=h, json={"kind": "chat", "hour": 13})
    assert r.json()["goal"]["progress"] == 0.5
    # gift raises affinity more than a plain chat
    a = client.post("/api/npc-depth/interact?npc_id=jun", headers=h, json={"kind": "chat", "hour": 9}).json()
    b = client.post("/api/npc-depth/interact?npc_id=jun", headers=h, json={"kind": "gift", "gift": True, "hour": 9}).json()
    assert b["affinity"] > a["affinity"] and b["gifts"] == 1


def test_mara_friendship_persists_across_reads(client: Client):
    """Acceptance: become friends with Mara, leave, return — relationship
    and remembered interactions stay consistent."""
    h = headers("mara-persist")
    r = client.post("/api/npc-depth/interact?npc_id=mara", headers=h,
                    json={"kind": "chat", "hour": 10})
    assert r.status_code == 200, r.text
    for _ in range(8):
        r = client.post("/api/npc-depth/interact?npc_id=mara", headers=h,
                        json={"kind": "chat", "hour": 10})
        assert r.status_code == 200, r.text
    s = r.json()
    assert s["relationship"] in ("friend", "rival")
    # leave the game: a fresh read (fresh "session") keeps the state
    r2 = client.get("/api/npc-depth/state?npc_id=mara&hour=10", headers=h)
    body = r2.json()
    assert body["relationship"] == s["relationship"]
    assert body["interactions"] >= 9
    assert "Hey, friend" in s["dialogue"] or "Hey, you again" in s["dialogue"] or "friend" in s["dialogue"]


def test_npc_dialogue_deterministic(db_session):
    s1 = npc_depth.state_payload(db_session, "u1", "theo", hour=9, weather="rain")
    d1 = npc_depth.dialogue(s1)
    d2 = npc_depth.dialogue(npc_depth.state_payload(db_session, "u1", "theo", hour=9, weather="rain"))
    assert d1 == d2
    assert "rain" in d1.lower()


# ---- Vehicle rules ----------------------------------------------------------

def test_parking_zones_and_nearest():
    assert vehicle_rules.is_valid_parking([3, 0, -7])  # cruiser-home
    assert vehicle_rules.parking_zone_at([3, 0, -7]) == "cruiser-home"
    assert vehicle_rules.is_valid_parking([20, 0, 0])  # lane-streets fallback
    # Avenue stretch of the seamless street network stays parkable in place
    # (no snap back into the Lane square).
    assert vehicle_rules.is_valid_parking([0, 0, -80])
    assert vehicle_rules.parking_zone_at([0, 0, -80]) == "avenues"
    assert vehicle_rules.nearest_parking([0, 0, -80]) == [0.0, 0.0, -80.0]
    assert not vehicle_rules.is_valid_parking([200, 0, 200])
    snapped = vehicle_rules.nearest_parking([200, 0, 200])
    assert vehicle_rules.is_valid_parking(snapped)


def test_seat_assignment_and_teleport_rule():
    assert vehicle_rules.seat_assignment(["a", "b", "c"], "b") == {"b": 0, "a": 1, "c": 2}
    assert vehicle_rules.implies_teleport([0, 0, 0], [500, 0, 500], 1.0)
    assert not vehicle_rules.implies_teleport([0, 0, 0], [4, 0, 5], 5.0)
    assert vehicle_rules.pedestrian_clear([0, 0, 0], [{"x": 10, "z": 10}])
    assert not vehicle_rules.pedestrian_clear([0, 0, 0], [{"x": 1, "z": 0}])


def test_vehicle_seats_handover_autopark_and_teleport_rejection(client: Client):
    a, b, c = "drive-a", "drive-b", "drive-c"
    s = act(client, a, "shared-van", "enter", position=[3, 0, -7])
    assert s["seats"] == {a: 0} and s["seat"] == 0
    s = act(client, b, "shared-van", "enter")
    assert s["seats"][b] == 1 and s["role"] == "passenger"
    # passenger cannot move the vehicle
    r = client.post("/api/vehicles/shared-van/session", headers=headers(b),
                    json={"action": "heartbeat", "position": [4, 0, 5]})
    assert r.status_code == 403
    # driver teleport rejected
    r = client.post("/api/vehicles/shared-van/session", headers=headers(a),
                    json={"action": "heartbeat", "position": [900, 0, 900]})
    assert r.status_code == 422
    act(client, c, "shared-van", "enter")
    # driver leaves -> b promoted to seat 0
    s = act(client, a, "shared-van", "exit", position=[5, 0, -5])
    assert s["driver_user_id"] == b and s["seats"][b] == 0
    # last occupant leaves far outside zones -> auto-park snaps into a valid zone
    act(client, b, "shared-van", "exit", position=[300, 0, 300])
    s = act(client, c, "shared-van", "exit")
    assert s["parked"] is True and s["occupants"] == []
    assert s["park_valid"] is True


def test_vehicle_sweep_stale_parks_and_disconnect_recovers(db_session):
    user = "stale-driver"
    vehicle_sessions.enter(db_session, "stale-van", user, position=[3, 0, -7])
    row = db_session.query(database.VehicleSessions).filter_by(vehicle_id="stale-van").one()
    row.updated_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db_session.commit()
    assert vehicle_sessions.sweep_stale(db_session) == 1
    db_session.refresh(row)
    assert row.parked is True and row.occupants == []
    # fresh vehicle is not swept
    vehicle_sessions.enter(db_session, "fresh-van", user, position=[3, 0, -7])
    assert vehicle_sessions.sweep_stale(db_session, stale_seconds=90) == 0
    # disconnect = exit with handover
    vehicle_sessions.enter(db_session, "fresh-van", "second-driver", position=[3, 0, -7])
    out = vehicle_sessions.disconnect(db_session, "fresh-van", user)
    assert out["session"]["driver_user_id"] == "second-driver"


# ---- Luna autonomy ----------------------------------------------------------

def test_luna_behaviour_modes():
    assert luna_autonomy.resolve_behaviour({"activity": "driving"})["mode"] == "ride"
    assert luna_autonomy.resolve_behaviour({"activity": "venue", "same_place": False})["mode"] == "wait_at_threshold"
    assert luna_autonomy.resolve_behaviour({"activity": "venue", "same_place": True})["mode"] == "follow_interior"
    assert luna_autonomy.resolve_behaviour({"activity": "on_foot", "distance": 9})["mode"] == "approach"
    assert luna_autonomy.resolve_behaviour({"activity": "home", "distance": 0.2})["mode"] == "stay"


def test_luna_stuck_recovery_and_honest_speech():
    samples = [{"x": 1.0, "z": 2.0}] * 6
    assert luna_autonomy.detect_stuck(samples)
    assert not luna_autonomy.detect_stuck([{"x": i, "z": 0} for i in range(6)])
    t = luna_autonomy.recovery_target({"x": 10, "z": 20}, yaw=0.0)
    assert t["x"] == 10.95 and t["z"] == 19.75
    # unknown context -> honest, no invented facts
    assert "don't know" in luna_autonomy.context_speech({})
    assert "ride along" in luna_autonomy.context_speech({"activity": "driving"})
    assert "Day 3" not in luna_autonomy.context_speech({"place_name": "Cafe"}, known_facts={})


def test_luna_proactive_gate_mute_and_cooldown():
    assert luna_autonomy.proactive_allowed({"enabled": True}, 0, 1000)
    assert not luna_autonomy.proactive_allowed({"enabled": True, "quiet_mode": True}, 0, 1000)
    assert not luna_autonomy.proactive_allowed({"enabled": False}, 0, 1000)
    assert not luna_autonomy.proactive_allowed({"enabled": True}, 900, 1000)
    assert not luna_autonomy.proactive_allowed({"enabled": True, "per_category": {"autonomy": False}}, 0, 1000)


def test_luna_routes_context(client: Client):
    h = headers("luna-player")
    r = client.post("/api/luna/autonomy/context", headers=h, json={"activity": "driving", "location": "lane"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["behaviour"]["mode"] == "ride" and body["llm_used"] is False
    assert body["world_signals"]["source"] == "neutral-default"


def test_depth_state_includes_unified_deep_state(client):
    h = headers("npc-unified-state")
    response = client.post("/api/npc-depth/interact?npc_id=mara", headers=h,
                           json={"kind": "chat", "hour": 10})
    assert response.status_code == 200, response.text
    deep = response.json()["deep_state"]
    assert deep["npc_id"] == "mara"
    assert deep["source"] == "npc_depth"
    assert deep["sources"] == {"life": False, "depth": True, "legacy": False}
    assert deep["player"]["interactions"] == 1
    assert deep["player"]["relationship"] in ("neutral", "friend", "rival")
    assert deep["summary"]["activity"]
    fetched = client.get("/api/npc-depth/state?npc_id=mara&hour=10", headers=h).json()
    assert fetched["deep_state"]["player"]["interactions"] == 1
