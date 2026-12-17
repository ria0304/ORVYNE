"""Pack 6 backend contracts: plan validation, harmony, moodboard, housewarming."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, config, database
from app.home_build import harmony_score, moodboard_proposal, validate_plan
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/pack6.db", future=True,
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


def test_default_build_state_has_starter_rooms(client: TestClient):
    user = "pack6-default"
    res = client.get("/api/game/home/build", headers=headers(user))
    assert res.status_code == 200, res.text
    body = res.json()
    assert [r["id"] for r in body["rooms"]] == ["living", "bedroom", "kitchen", "bath"]
    assert body["harmony"]["score"] >= 0
    assert body["floorStyle"] == "wood"


def test_plan_validation_rejects_overlap_and_overflow():
    with pytest.raises(ValueError):
        validate_plan([
            {"id": "a", "x": 0, "z": 0, "w": 6, "d": 8},
            {"id": "b", "x": 5, "z": 0, "w": 5, "d": 8},
        ])
    with pytest.raises(ValueError):
        validate_plan([{"id": "a", "x": 9, "z": 0, "w": 2, "d": 2}])
    ok = validate_plan([{"id": "studio", "label": "Studio", "x": 0, "z": 0, "w": 10, "d": 8, "function": "studio"}])
    assert ok[0]["function"] == "studio"


def test_put_build_persists_furniture_and_paint(client: TestClient):
    user = "pack6-put"
    res = client.put("/api/game/home/build", json={
        "wall_colors": {"living": "#7a1f2b"},
        "floor_style": "tile",
        "lighting": "romantic",
        "furniture": [
            {"id": "f1", "kind": "sofa", "room_id": "living", "x": 2, "z": 1, "rotation": 90, "color": "#8d3f3a", "scale": 9},
            {"id": "f2", "kind": "lamp", "room_id": "living", "x": 3, "z": 1, "rotation": 0, "color": "#d8b98a", "scale": 0.1},
            {"id": "bad", "kind": "castle", "x": 1, "z": 1},
        ],
    }, headers=headers(user))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["floorStyle"] == "tile"
    assert body["lighting"] == "romantic"
    assert len(body["furniture"]) == 2  # unknown kind filtered out
    # Furniture scale persists, clamped to the sane 0.5–2 band.
    assert body["furniture"][0]["scale"] == 2
    assert body["furniture"][1]["scale"] == 0.5
    again = client.get("/api/game/home/build", headers=headers(user)).json()
    assert again["furniture"][0]["kind"] == "sofa"
    assert again["furniture"][0]["scale"] == 2


def test_harmony_is_deterministic_and_suggests():
    state = {
        "rooms": [{"id": "living", "wallColor": "#5b4c63"}, {"id": "bed", "wallColor": "#5b4c63"}],
        "wall_colors": {},
        "furniture": [],
    }
    first = harmony_score(state)
    assert first == harmony_score(state)
    assert first["suggestions"]


def test_moodboard_proposal_uses_colours():
    proposal = moodboard_proposal(["#7A1F2B", "not-a-colour", "#d8b98a", "#7a1f2b"])
    assert proposal["palette"] == ["#7a1f2b", "#d8b98a"]
    assert len(proposal["layout"]) == 4
    assert proposal["layout"][0]["wallColor"] == "#7a1f2b"


def test_housewarming_xp_once_per_day_and_friendship_grows(client: TestClient):
    user = "pack6-party"
    client.put("/api/game/home/build", json={
        "furniture": [
            {"id": f"f{i}", "kind": "lamp", "room_id": "living", "x": 1 + i, "z": 1, "color": "#d8b98a"}
            for i in range(6)
        ],
    }, headers=headers(user))
    first = client.post("/api/game/home/housewarming", json={"day_index": 4}, headers=headers(user))
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["xp_awarded"] == 15
    # Priority 5: the whole Lane cast (incl. Petra/Omar/Bea/Otto/Rhea) is invited.
    assert {"ines", "mara", "theo", "jun", "suki"} <= {g["npc_id"] for g in body["guests"]}
    assert all(g["line"] for g in body["guests"])

    replay = client.post("/api/game/home/housewarming", json={"day_index": 4}, headers=headers(user))
    assert replay.json()["xp_awarded"] == 0
    assert replay.json()["replayed"] is True

    state = client.get("/api/game/state", headers=headers(user)).json()
    ines = next(n for n in state["npcs"] if n["npc_id"] == "ines")
    assert ines["points"] >= 2


def test_room_lighting_round_trips_and_validates(client: TestClient):
    user = "pack6-room-light"
    res = client.put("/api/game/home/build", json={
        "roomLighting": {"living": "romantic", "bedroom": "off", "kitchen": "disco"},
    }, headers=headers(user))
    assert res.status_code == 200, res.text
    lighting = res.json()["roomLighting"]
    assert lighting["living"] == "romantic"
    assert lighting["bedroom"] == "off"
    assert lighting["kitchen"] == "warm"  # unknown preset falls back
    again = client.get("/api/game/home/build", headers=headers(user)).json()
    assert again["roomLighting"] == lighting


def test_stale_revision_save_is_refused(client: TestClient):
    user = "pack6-conflict"
    first = client.get("/api/game/home/build", headers=headers(user)).json()
    base = first["revision"]
    assert base >= 1
    saved = client.put("/api/game/home/build", json={
        "floor_style": "tile", "base_revision": base,
    }, headers=headers(user))
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == base + 1
    # A second editor still holding the old revision must not clobber the save.
    stale = client.put("/api/game/home/build", json={
        "floor_style": "carpet", "base_revision": base,
    }, headers=headers(user))
    assert stale.status_code == 409
    current = client.get("/api/game/home/build", headers=headers(user)).json()
    assert current["floorStyle"] == "tile"
    # Without base_revision the legacy last-writer-wins path still works.
    legacy = client.put("/api/game/home/build", json={"floor_style": "carpet"}, headers=headers(user))
    assert legacy.status_code == 200
    assert legacy.json()["floorStyle"] == "carpet"
