"""Living-world simulation: one clock, deterministic environment, persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from app import database
from app.npc import depth as npc_depth
from app.world import signals as world_signals
from app.world import simulation as world_simulation


def _row(db, user_id="sim-user", **kwargs):
    row = database.WorldStates(user_id=user_id, **kwargs)
    db.add(row)
    db.commit()
    return row


def test_seasons_cycle_from_the_day_index():
    assert world_simulation.season_for_day(0) == "spring"
    assert world_simulation.season_for_day(7) == "summer"
    assert world_simulation.season_for_day(14) == "autumn"
    assert world_simulation.season_for_day(21) == "winter"
    assert world_simulation.season_for_day(28) == "spring"


def test_weather_is_deterministic_per_user_day_and_segment():
    first = world_simulation.weather_for("alice", 3, 9.5, "summer")
    second = world_simulation.weather_for("alice", 3, 9.5, "summer")
    assert first == second
    assert first in world_simulation.WEATHER_TYPES
    # A different 6-hour segment may differ, and 30 days show real variety.
    seen = {world_simulation.weather_for("alice", day, 12, world_simulation.season_for_day(day)) for day in range(30)}
    assert len(seen) > 1


def test_event_definition_is_deterministic_and_windowed():
    event = world_simulation.event_for("alice", 5, "spring")
    assert event == world_simulation.event_for("alice", 5, "spring")
    if event["type"] != "none":
        assert event["end_hour"] - event["start_hour"] == world_simulation.EVENT_WINDOW_HOURS


def test_simulation_derives_state_and_persists_across_sessions(db_session):
    _row(db_session)
    first = world_simulation.WorldSimulation(db_session, "sim-user")
    state = first.advance_time()
    assert isinstance(state["day_index"], int)
    assert state["season"] in world_simulation.SEASONS
    assert state["weather"] in world_simulation.WEATHER_TYPES

    # A second, independent session sees the same persisted world.
    other = database.SessionLocal()
    try:
        again = world_simulation.WorldSimulation(other, "sim-user")
        assert again.get_sim_day() == first.get_sim_day()
        assert again.get_weather() == first.get_weather()
    finally:
        other.close()


def test_offline_time_advances_the_world_without_replay(db_session):
    two_days_ago = datetime.now(timezone.utc) - timedelta(days=2, hours=1)
    _row(db_session, game_clock_anchor_at=two_days_ago)
    sim = world_simulation.WorldSimulation(db_session, "sim-user")
    state = sim.advance_time()
    # Two game days (240 s each) of real time passed -> day index moved on.
    assert state["day_index"] >= 2


def test_manual_environment_is_kept_within_a_segment(db_session):
    _row(db_session, weather="rain", season="autumn", time_of_day=0.62)
    sim = world_simulation.WorldSimulation(db_session, "sim-user")
    state = sim.advance_time()
    assert state["weather"] == "rain"
    assert state["season"] == "autumn"
    assert abs(state["time_of_day"] - 0.62) < 1e-6


def test_signals_share_the_persisted_world_environment(db_session):
    _row(db_session, weather="storm", season="winter", time_of_day=0.8)
    sim = world_simulation.WorldSimulation(db_session, "sim-user")
    sim.advance_time()
    signals = world_signals.get_world_signals(db_session, "sim-user")
    assert signals["weather"] == "storm"
    assert signals["season"] == "winter"


def test_signals_are_deterministic_without_database():
    first = world_signals.neutral_signals("lane", season="summer", hour=9.0)
    second = world_signals.neutral_signals("lane", season="summer", hour=9.0)
    assert first == second


def test_rain_reaches_npc_outfit_hints(db_session):
    _row(db_session, weather="rain", time_of_day=0.5)
    payload = npc_depth.state_payload(db_session, "sim-user", "lumi", hour=12, weather="rain")
    assert payload["outfit_hint"]["palette"] == "rainproof"


def test_world_event_is_active_in_its_window(db_session, monkeypatch):
    _row(db_session)
    fixed = {
        "id": "festival:0", "type": "festival", "title": "Lane Festival", "day": 0,
        "start_hour": 0, "end_hour": 24, "active": False,
    }
    monkeypatch.setattr(world_simulation, "event_for", lambda *args, **kwargs: dict(fixed))
    status = world_simulation.world_event_status(db_session, "sim-user")
    assert status["active"] is True
    assert status["joined"] is False
    event = status["event"]
    assert event["type"] == "festival"


def test_joining_an_event_is_idempotent_and_persistent(db_session, monkeypatch):
    _row(db_session)
    fixed = {
        "id": "market:0", "type": "market", "title": "Market Day", "day": 0,
        "start_hour": 0, "end_hour": 24, "active": False,
    }
    monkeypatch.setattr(world_simulation, "event_for", lambda *args, **kwargs: dict(fixed))
    first = world_simulation.join_world_event(db_session, "sim-user")
    assert first == {**first, "joined": True, "replayed": False}
    replay = world_simulation.join_world_event(db_session, "sim-user")
    assert replay["joined"] is True and replay["replayed"] is True

    other = database.SessionLocal()
    try:
        sim = world_simulation.WorldSimulation(other, "sim-user")
        assert sim.get_event().get("joined") is True
    finally:
        other.close()


def test_joining_without_a_running_event_is_refused(db_session, monkeypatch):
    _row(db_session)
    fixed = {
        "id": "none:0", "type": "none", "day": 0, "start_hour": 0, "end_hour": 0, "active": False,
    }
    monkeypatch.setattr(world_simulation, "event_for", lambda *args, **kwargs: dict(fixed))
    result = world_simulation.join_world_event(db_session, "sim-user")
    assert result["joined"] is False


def test_world_events_shift_npc_schedules():
    # A holiday closes the shop early: at 11:00 the shopkeeper is serving.
    assert npc_depth.schedule_at("shopkeeper", 11)["activity"] == "open_shop"
    assert npc_depth.schedule_at("shopkeeper", 11, event="holiday")["activity"] == "serve_customers"


# ── HTTP integration: world event participation ──────────────────────────

@pytest.fixture
def event_client(tmp_path, monkeypatch):
    import sqlalchemy
    from app import auth, config
    from app.main import app
    from auth_support import ensure_account
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'world-event.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    database.init_db()

    fixed = {
        "id": "festival:0", "type": "festival", "title": "Lane Festival", "day": 0,
        "start_hour": 0, "end_hour": 24, "active": False,
    }
    monkeypatch.setattr(world_simulation, "event_for", lambda *args, **kwargs: dict(fixed))

    user_id = "world-event-user"
    ensure_account(user_id)
    headers = {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}
    client = TestClient(app)
    try:
        yield client, headers
    finally:
        client.close()
        engine.dispose()


def test_event_join_route_rewards_once(event_client):
    client, headers = event_client
    status = client.get("/api/world/event", headers=headers).json()
    assert status["active"] is True and status["joined"] is False

    before = client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]
    joined = client.post("/api/world/event/join", headers=headers)
    assert joined.status_code == 200, joined.text
    body = joined.json()
    assert body["joined"] is True and body["replayed"] is False
    assert body["reward_credits"] == 15

    after = client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]
    assert after == before + 15

    replay = client.post("/api/world/event/join", headers=headers)
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    assert client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"] == after
