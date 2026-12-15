"""Priority 5 backend: the expanded Lane cast (shopkeepers, market vendor,
night watch, shoppers) holds real conversations with memory — personas,
friendship points, outfit comments and relationship mentions — and the
game-state payload lists the whole cast."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, config, database
from app.main import app
from app.npc_friendship import PERSONAS, friendships_payload, process_talk
from auth_support import ensure_account


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/npc_city.db", future=True,
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


NEW_CAST = ("petra", "omar", "bea", "otto", "rhea")


def test_expanded_cast_personas_are_complete():
    for npc_id in NEW_CAST:
        persona = PERSONAS[npc_id]
        assert persona["name"]
        assert persona["role"]
        assert persona["fav_tags"]
        assert persona["relationships"], npc_id
        for other_id in persona["relationships"]:
            assert other_id in PERSONAS, f"{npc_id} -> unknown {other_id}"


def test_new_neighbours_talk_and_remember(client: TestClient):
    user = "npc-city-talker"
    for npc_id in NEW_CAST:
        res = client.post(
            f"/api/game/npcs/{npc_id}/talk",
            headers=headers(user),
            json={
                "items": [{"slot": "dress", "category": "dress", "name": "Burgundy wrap dress", "color": "#8D3F3A"}],
                "hour": 10,
                "weather": "clear",
                "day_index": 3,
                "location_id": "lane-boutique",
                "location_label": "Lane Boutique",
            },
        )
        assert res.status_code == 200, (npc_id, res.text)
        body = res.json()
        assert body["reply"]
        assert body["points"] >= 1

    # Repeating the same look is recognised (memory across encounters).
    repeat = client.post(
        "/api/game/npcs/petra/talk",
        headers=headers(user),
        json={
            "items": [{"slot": "dress", "category": "dress", "name": "Burgundy wrap dress", "color": "#8D3F3A"}],
            "hour": 11, "weather": "clear", "day_index": 4,
        },
    )
    assert repeat.status_code == 200, repeat.text
    assert "again" in repeat.json()["reply"] or "Consistency" in repeat.json()["reply"]

    state = client.get("/api/game/state", headers=headers(user))
    assert state.status_code == 200, state.text
    npcs = {row["npc_id"]: row for row in state.json()["npcs"]}
    for npc_id in NEW_CAST:
        assert npc_id in npcs
        assert npcs[npc_id]["talks"] >= 1
    assert npcs["petra"]["talks"] >= 2


VENUE_CAST = ("lumi", "orin", "mia", "sora", "noor", "juno")


def test_venue_and_home_cast_is_talkable_and_relationships_resolve():
    for npc_id in VENUE_CAST:
        persona = PERSONAS[npc_id]
        assert persona["name"] and persona["role"] and persona["interests"]
        for other_id in persona["relationships"]:
            assert other_id in PERSONAS, f"{npc_id} -> unknown {other_id}"


def test_venue_talk_keeps_one_friendship_across_locations(client: TestClient):
    user = "npc-venue-talker"
    first = client.post(
        "/api/game/npcs/lumi/talk",
        headers=headers(user),
        json={
            "items": [{"slot": "top", "category": "top", "name": "Sage linen shirt", "color": "#7C8C63"}],
            "hour": 10, "weather": "clear", "day_index": 3,
            "location_id": "orvyne-museum", "location_label": "ORVYNE Museum",
        },
    )
    assert first.status_code == 200, first.text
    assert first.json()["points"] >= 1

    # The same identity on the Lane continues the same relationship, so the
    # venue and street never fork into two separate friendships.
    second = client.post(
        "/api/game/npcs/lumi/talk",
        headers=headers(user),
        json={
            "items": [{"slot": "top", "category": "top", "name": "Sage linen shirt", "color": "#7C8C63"}],
            "hour": 11, "weather": "clear", "day_index": 4,
            "location_id": "lane-garden", "location_label": "Lane Garden",
        },
    )
    assert second.status_code == 200, second.text
    assert "again" in second.json()["reply"] or "Consistency" in second.json()["reply"]

    state = client.get("/api/game/state", headers=headers(user))
    row = next(item for item in state.json()["npcs"] if item["npc_id"] == "lumi")
    assert row["talks"] == 2
    assert row["points"] == second.json()["points"]


def test_friendships_payload_covers_the_whole_cast(client: TestClient):
    db = database.get_db_session()
    try:
        payload = friendships_payload(db, "npc-city-fresh")
        assert {row["npc_id"] for row in payload} >= set(PERSONAS)
        assert len(payload) >= 10
    finally:
        db.close()


def test_process_talk_unknown_persona_still_guarded():
    with pytest.raises(KeyError):
        db = database.get_db_session()
        try:
            process_talk(db, "npc-city-fresh", "nobody", {})
        finally:
            db.close()
