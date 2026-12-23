"""Server-anchored game clock + venue NPC state persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from app import auth, database
from app.game import clock as game_clock
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'game_clock.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _set_anchor(user_id: str, anchor: datetime) -> None:
    db = database.get_db_session()
    try:
        row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        if row is None:
            row = database.WorldStates(user_id=user_id)
            db.add(row)
        row.game_clock_anchor_at = anchor
        db.commit()
    finally:
        db.close()


def test_clock_anchor_is_idempotent_and_derives_day(isolated_client):
    user = "clock-user"
    first = isolated_client.post("/api/game/clock", headers=headers(user))
    assert first.status_code == 200, first.text
    assert first.json()["anchored"] is True
    assert first.json()["day_index"] == 0
    again = isolated_client.post("/api/game/clock", headers=headers(user))
    assert again.json()["anchor_at"] == first.json()["anchor_at"]

    # Backdate the anchor by 2400s+84 -> derived day 10 regardless of body day.
    _set_anchor(user, datetime.now(timezone.utc) - timedelta(seconds=2400))
    db = database.get_db_session()
    try:
        assert game_clock.resolve_day(db, user, 9999) == 10
        db.commit()
    finally:
        db.close()
    payload = isolated_client.get("/api/game/clock", headers=headers(user)).json()
    assert payload["day_index"] == 10


def test_unanchored_user_keeps_body_day(isolated_client):
    user = "clock-legacy-user"
    payload = isolated_client.get("/api/game/clock", headers=headers(user)).json()
    assert payload["anchored"] is False
    # GET never anchors.
    payload2 = isolated_client.get("/api/game/clock", headers=headers(user)).json()
    assert payload2["anchored"] is False
    db = database.get_db_session()
    try:
        assert game_clock.resolve_day(db, user, 7) == 7
        db.commit()
    finally:
        db.close()


def test_anchored_runway_ignores_client_day(isolated_client):
    user = "clock-runway-user"
    hdrs = headers(user)
    assert isolated_client.post("/api/game/clock", headers=hdrs).status_code == 200
    body = {"items": [], "day_index": 9999, "rhythm_score": 90}
    first = isolated_client.post("/api/game/events/runway/submit", headers=hdrs, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["replayed"] is False
    # A different invented day still maps to the same derived day -> replay.
    second = isolated_client.post(
        "/api/game/events/runway/submit", headers=hdrs,
        json={"items": [], "day_index": 424242, "rhythm_score": 90},
    )
    assert second.json()["replayed"] is True


def test_venue_npc_state_roundtrip_and_partial_put_preserves_weather(isolated_client):
    user = "npc-state-user"
    hdrs = headers(user)
    put = isolated_client.put("/api/world/state", headers=hdrs, json={"weather": "rain"})
    assert put.status_code == 200, put.text

    snapshot = {
        "orvyne-museum:lumi": {
            "x": 1.25, "z": -2.5, "target": [3.0, 4.0],
            "greeted": True, "memories": ["likes tea"] * 10,
        },
        "bad-key": {"x": "nope", "z": 1},
    }
    saved = isolated_client.put("/api/world/state", headers=hdrs, json={"venue_npc_state": snapshot})
    assert saved.status_code == 200, saved.text

    state = isolated_client.get("/api/world/state", headers=hdrs).json()
    assert state["weather"] == "rain"  # partial PUT preserved it
    entry = state["venue_npc_state"]["orvyne-museum:lumi"]
    assert entry["x"] == 1.25 and entry["z"] == -2.5
    assert entry["target"] == [3.0, 4.0]
    assert entry["greeted"] is True
    assert len(entry["memories"]) == 6  # sanitizer caps at 6
    assert "bad-key" not in state["venue_npc_state"]


def test_destination_timezone_offset_shifts_local_clock(isolated_client):
    user = "clock-tz-user"
    hdrs = headers(user)
    assert isolated_client.post("/api/game/clock", headers=hdrs).status_code == 200
    db = database.get_db_session()
    try:
        fixed = datetime.now(timezone.utc)
        base = game_clock.compute_local_time(db, user, real_now=fixed)
        island = game_clock.compute_local_time(
            db, user, destination_id="island-getaway", real_now=fixed,
        )
        unknown = game_clock.compute_local_time(
            db, user, destination_id="not-a-place", real_now=fixed,
        )
    finally:
        db.close()

    assert base["offset_minutes"] == 0
    assert island["offset_minutes"] == 120
    assert unknown["offset_minutes"] == 0
    delta = (island["time_of_day_fraction"] - base["time_of_day_fraction"]) % 1.0
    assert abs(delta - 120 / (24 * 60)) < 2e-6


def test_current_hour_is_none_until_anchored_then_follows_the_clock(isolated_client):
    user = "clock-hour-user"
    headers(user)
    db = database.get_db_session()
    try:
        assert game_clock.current_hour(db, user) is None
    finally:
        db.close()
    # 08:24 at day 0 => anchor offset START_ELAPSED (84s of a 240s day).
    _set_anchor(user, datetime.now(timezone.utc))
    db = database.get_db_session()
    try:
        hour = game_clock.current_hour(db, user)
        assert hour is not None
        assert 8.0 <= hour < 9.0
    finally:
        db.close()

    _set_anchor(user, datetime.now(timezone.utc) - timedelta(seconds=60))
    db = database.get_db_session()
    try:
        # 60s later on a 240s day is six game hours.
        later = game_clock.current_hour(db, user)
        assert later is not None
        assert 14.0 <= later < 15.0
    finally:
        db.close()
