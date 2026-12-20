"""Pack 3 backend contract: mission engine, friendship, achievements.

Covers: 10 missions / 4 seasons as data, prerequisite + rank gates,
history-aware originality, reward keys staying `game:<mission>:<kind>`
(never stars) for new missions too, NPC outfit memory changing the reply
for a second outfit on the same day, and idempotent achievement unlocks.
"""

from __future__ import annotations

import pytest
from app import auth, config, database
from app.services import progression_service
from app.game.engine.achievements import ACHIEVEMENTS
from app.game.engine.missions import MISSIONS
from app.game.engine.scoring import score_outfit
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'pack3.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


WARM_LOOK = [
    {"slot": "top", "category": "top", "name": "Camel knit", "color": "#C68B59"},
    {"slot": "bottom", "category": "bottom", "name": "Espresso trousers", "color": "#5A3E2B"},
    {"slot": "shoes", "category": "shoes", "name": "Tan loafers", "color": "#8B5E3C"},
    {"slot": "outer", "category": "outer", "name": "Cream coat", "color": "#D9B99B"},
]
JEWEL_LOOK = [
    {"slot": "dress", "category": "dress", "name": "Emerald dress", "color": "#1F6B4A"},
    {"slot": "shoes", "category": "shoes", "name": "Gold heels", "color": "#C9A24A"},
    {"slot": "earrings", "category": "earrings", "name": "Ruby drops", "color": "#9E1B32"},
]
PALE_LOOK = [
    {"slot": "top", "category": "top", "name": "Ivory shirt", "color": "#F1E6D4"},
    {"slot": "bottom", "category": "bottom", "name": "Cream trousers", "color": "#EFE6D8"},
    {"slot": "shoes", "category": "shoes", "name": "Pale flats", "color": "#E8DCC8"},
]


def state(client: TestClient, user: str) -> dict:
    response = client.get("/api/game/state", headers=headers(user))
    assert response.status_code == 200
    return response.json()


def complete(client: TestClient, user: str, mission_id: str, items, **context) -> dict:
    accepted = client.post(f"/api/game/missions/{mission_id}/accept", headers=headers(user))
    assert accepted.status_code == 200, accepted.text
    body = {"location_id": MISSIONS[mission_id]["location_id"], "items": items, **context}
    done = client.post(f"/api/game/missions/{mission_id}/complete", json=body, headers=headers(user))
    assert done.status_code == 200, done.text
    return done.json()


def test_ten_missions_four_seasons_data_only():
    # 12-mission main chain (Priority 5 cast) + 24 Pack 3.2 side-chain missions + 6 career missions.
    assert len(MISSIONS) == 42
    assert list(MISSIONS)[:12] == [
        "lane-welcome", "cafe-colours", "mirror-memory", "market-bright",
        "boutique-brave", "studio-portrait", "market-morning", "harvest-layers",
        "gallery-evening", "winter-whites", "gala-rehearsal", "lane-icon",
    ]
    assert list(MISSIONS)[0] == "lane-welcome"
    assert {m["season"] for m in MISSIONS.values()} == {"Spring", "Summer", "Autumn", "Winter"}
    for mission_id, mission in MISSIONS.items():
        assert mission["id"] == mission_id
        assert mission["theme_tags"] and mission["location_id"] and mission["unlock_key"]
        if mission["requires"]:
            assert mission["requires"] in MISSIONS
            assert MISSIONS[mission["requires"]]  # chain target exists


def test_prerequisite_gate_then_second_mission_reward_keys(client: TestClient):
    user = "pack3-gate-1"
    blocked = client.post("/api/game/missions/cafe-colours/accept", headers=headers(user))
    assert blocked.status_code == 409
    assert "First Impression" in blocked.json()["detail"]

    first = complete(client, user, "lane-welcome", WARM_LOOK, hour=10, weather="clear", day_index=0)
    assert first["rating"]["source"] == "local-deterministic"
    second = complete(client, user, "cafe-colours", JEWEL_LOOK, hour=11, weather="clear", day_index=0)
    assert second["rewards"]["coins"] == 30 + second["rating"]["stars"] * 30

    replay = client.post(
        "/api/game/missions/cafe-colours/complete",
        json={"location_id": "lane-cafe", "items": JEWEL_LOOK},
        headers=headers(user),
    )
    assert replay.json()["replayed"] is True
    assert replay.json()["rewards"]["coins"] == second["rewards"]["coins"]

    db = database.get_db_session()
    try:
        grants = db.query(database.GameRewardGrant).filter_by(user_id=user, mission_id="cafe-colours").all()
        keys = {g.grant_key for g in grants}
        assert keys == {
            "game:cafe-colours:coins", "game:cafe-colours:xp", "game:cafe-colours:unlock",
        }
        assert all("stars" not in k for k in keys)
    finally:
        db.close()


def test_rank_gate_on_finale(client: TestClient):
    user = "pack3-rank-1"
    headers(user)  # ensure the account exists before DB writes
    # Mark the finale's whole prerequisite chain complete in the DB (no XP
    # earned), so only the rank gate can block the finale. (Chain ancestors
    # only: since Pack 3.2 the finale is no longer the last catalogue entry.)
    chain = []
    current = MISSIONS["lane-icon"]["requires"]
    while current is not None:
        chain.append(current)
        current = MISSIONS[current]["requires"]
    db = database.get_db_session()
    try:
        for mission_id in chain:
            db.add(database.GameMissionProgress(
                user_id=user, mission_id=mission_id, status="completed", step=3, score={},
            ))
        db.commit()
    finally:
        db.close()

    finale = client.post("/api/game/missions/lane-icon/accept", headers=headers(user))
    assert finale.status_code == 409
    assert "Regular" in finale.json()["detail"]

    db = database.get_db_session()
    try:
        progression_service.award_xp(
            db, user, pillar="stylist", xp=400, source_kind="test_grant",
            detail={}, dedupe_key="pack3-test-rank-xp",
        )
        db.commit()
    finally:
        db.close()
    opened = client.post("/api/game/missions/lane-icon/accept", headers=headers(user))
    assert opened.status_code == 200
    assert opened.json()["mission"]["status"] == "accepted"


def test_scoring_originality_and_theme_tags():
    warm = score_outfit(WARM_LOOK, "warm neutrals")
    assert warm["stars"] in (2, 3)
    assert warm["breakdown"]["theme"] == 100
    repeat = score_outfit(WARM_LOOK, "warm neutrals", previous_signatures=[warm["signature"]])
    assert repeat["breakdown"]["originality"] <= 35
    assert repeat["breakdown"]["originality"] < warm["breakdown"]["originality"]

    jewel_on_winter = score_outfit(JEWEL_LOOK, "winter whites", theme_tags=["pale", "neutral"])
    jewel_on_jewel = score_outfit(JEWEL_LOOK, "jewel tone", theme_tags=["bright", "cool"])
    assert jewel_on_jewel["breakdown"]["theme"] > jewel_on_winter["breakdown"]["theme"]


def _talk(client: TestClient, user: str, npc_id: str, items, **overrides):
    body = {
        "items": items,
        "hour": 10,
        "weather": "clear",
        "day_index": 5,
        "location_id": "lane-cafe",
        "location_label": "The Lane café",
        "scheduled_line": "Studio 12 opens at nine.",
        "activity": "at the café",
    }
    body.update(overrides)
    response = client.post(f"/api/game/npcs/{npc_id}/talk", json=body, headers=headers(user))
    assert response.status_code == 200, response.text
    return response.json()


def test_npc_remembers_outfits_and_replies_differ(client: TestClient):
    user = "pack3-friend-1"
    first = _talk(client, user, "ines", WARM_LOOK)
    second = _talk(client, user, "ines", JEWEL_LOOK)  # same day, new outfit
    assert first["reply"] != second["reply"]
    assert second["kind"] in ("new", "favourite")

    repeat = _talk(client, user, "ines", WARM_LOOK)
    assert repeat["kind"] == "repeat"
    assert "again" in repeat["reply"]
    assert repeat["bonus_points"] == 0

    payload = state(client, user)
    ines = next(n for n in payload["npcs"] if n["npc_id"] == "ines")
    assert ines["talks"] == 3
    assert ines["level"] >= 1
    assert len(ines["seen_looks"]) == 2  # repeat did not add a third signature

    unknown = client.post("/api/game/npcs/nobody/talk", json={}, headers=headers(user))
    assert unknown.status_code == 404


def test_achievements_unlock_idempotently(client: TestClient):
    assert len(ACHIEVEMENTS) >= 40
    user = "pack3-ach-1"
    complete(client, user, "lane-welcome", WARM_LOOK, hour=21, weather="rain", day_index=7)

    payload = state(client, user)
    assert len(payload["achievements"]) == len(ACHIEVEMENTS)
    unlocked = {a["id"] for a in payload["achievements"] if a["unlocked"]}
    assert "first-impression" in unlocked
    assert "rain-ready" in unlocked
    assert "night-owl" in unlocked
    assert "studio-visit" in unlocked
    assert "snap-one" not in unlocked

    db = database.get_db_session()
    try:
        before = db.query(database.GameAchievementUnlock).filter_by(user_id=user).count()
    finally:
        db.close()
    again = state(client, user)
    db = database.get_db_session()
    try:
        after = db.query(database.GameAchievementUnlock).filter_by(user_id=user).count()
    finally:
        db.close()
    assert after == before
    assert {a["id"] for a in again["achievements"] if a["unlocked"]} == unlocked
