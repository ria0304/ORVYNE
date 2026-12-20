"""Pack 7 backend contracts: trend, invitations, runway, battles."""

from __future__ import annotations

import pytest
from app import auth, config, database
from app.game.engine.events import season_for_day, trend_for_day, trend_match_percent
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/pack7.db", future=True,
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


PALE = [
    {"slot": "top", "category": "top", "name": "Ivory shirt", "color": "#F1E6D4"},
    {"slot": "bottom", "category": "bottom", "name": "Cream trousers", "color": "#EFE6D8"},
    {"slot": "shoes", "category": "shoes", "name": "Pale flats", "color": "#E8DCC8"},
]
JEWEL = [
    {"slot": "dress", "category": "dress", "name": "Emerald dress", "color": "#1F6B4A"},
    {"slot": "shoes", "category": "shoes", "name": "Gold heels", "color": "#C9A24A"},
]


def test_trend_and_season_cycles():
    assert season_for_day(0) == "spring"
    assert season_for_day(27) == "spring"
    assert season_for_day(28) == "summer"
    assert season_for_day(56) == "autumn"
    assert season_for_day(84) == "winter"
    assert season_for_day(112) == "spring"
    assert trend_for_day(0)["week_index"] == 0
    assert trend_for_day(13)["week_index"] == 1
    assert trend_for_day(0)["family"] != trend_for_day(7)["family"] or trend_for_day(0) != trend_for_day(7)
    jewel_week = trend_for_day(0)
    assert trend_match_percent(JEWEL, jewel_week) > trend_match_percent(PALE, jewel_week)


def test_invitation_window_and_once_only_rewards(client: TestClient):
    user = "pack7-inv"
    # Winter gala in spring (day 3): honest window error.
    client.post("/api/game/events/invitations/winter-gala/respond", json={}, headers=headers(user))
    early = client.post("/api/game/events/invitations/winter-gala/attend",
                        json={"items": JEWEL, "day_index": 3}, headers=headers(user))
    assert early.status_code == 409
    assert "Winter" in early.json()["detail"]

    # Spring brunch in spring (day 3): attend once, replay pays nothing.
    client.post("/api/game/events/invitations/blossom-brunch/respond", json={}, headers=headers(user))
    first = client.post("/api/game/events/invitations/blossom-brunch/attend",
                        json={"items": PALE, "day_index": 3}, headers=headers(user))
    assert first.status_code == 200, first.text
    assert first.json()["rewards"]["xp"] > 0
    replay = client.post("/api/game/events/invitations/blossom-brunch/attend",
                         json={"items": PALE, "day_index": 4}, headers=headers(user))
    assert replay.json()["replayed"] is True
    assert replay.json()["rewards"]["xp"] == 0

    listing = client.get("/api/game/events/invitations?day_index=3", headers=headers(user)).json()
    brunch = next(i for i in listing["invitations"] if i["id"] == "blossom-brunch")
    assert brunch["status"] == "attended"
    assert brunch["window_open"] is True


def test_finale_grants_title_once(client: TestClient):
    user = "pack7-finale"
    client.post("/api/game/events/invitations/winter-gala/respond", json={}, headers=headers(user))
    res = client.post("/api/game/events/invitations/winter-gala/attend",
                      json={"items": JEWEL, "day_index": 90}, headers=headers(user))
    assert res.status_code == 200, res.text
    assert res.json()["rewards"]["unlock"] == "title:winter-gala-guest"
    again = client.post("/api/game/events/invitations/winter-gala/attend",
                        json={"items": JEWEL, "day_index": 91}, headers=headers(user))
    assert again.json()["rewards"]["xp"] == 0
    state = client.get("/api/game/state", headers=headers(user)).json()
    assert any(u["key"] == "title:winter-gala-guest" for u in state["unlocks"])


def test_runway_once_per_day(client: TestClient):
    user = "pack7-runway"
    first = client.post("/api/game/events/runway/submit",
                        json={"items": JEWEL, "rhythm_score": 90, "day_index": 2}, headers=headers(user))
    assert first.status_code == 200, first.text
    assert first.json()["rating"]["rhythm"] == 90
    assert first.json()["rewards"]["xp"] > 0
    replay = client.post("/api/game/events/runway/submit",
                         json={"items": JEWEL, "rhythm_score": 90, "day_index": 2}, headers=headers(user))
    assert replay.json()["replayed"] is True
    assert replay.json()["rewards"]["xp"] == 0
    next_day = client.post("/api/game/events/runway/submit",
                           json={"items": JEWEL, "rhythm_score": 10, "day_index": 3}, headers=headers(user))
    assert next_day.json()["rewards"]["xp"] > 0


def test_battle_submit_vote_and_winner(client: TestClient):
    user = "pack7-battle"
    submitted = client.post("/api/game/events/battles/submit",
                            json={"items": JEWEL, "week_index": 2}, headers=headers(user))
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["xp_awarded"] == 5
    again = client.post("/api/game/events/battles/submit",
                        json={"items": PALE, "week_index": 2}, headers=headers(user))
    assert again.json()["replayed"] is True

    current = client.get("/api/game/events/battles/current?week_index=2", headers=headers(user)).json()
    assert current["rival"]["name"] in {"Ines", "Mara", "Theo", "Jun", "Suki"}
    assert current["you"]["score"] is not None

    voted = client.post("/api/game/events/battles/vote",
                        json={"week_index": 2, "choice": "you"}, headers=headers(user))
    assert voted.status_code == 200
    revote = client.post("/api/game/events/battles/vote",
                         json={"week_index": 2, "choice": "rival"}, headers=headers(user))
    assert revote.json()["replayed"] is True
    assert revote.json()["your_vote"] == "you"

    bad = client.post("/api/game/events/battles/vote",
                      json={"week_index": 9, "choice": "nobody"}, headers=headers(user))
    assert bad.status_code == 422


def test_minigame_quest_travel_secret_once_only(client: TestClient):
    user = "pack7-pack10"
    # Mini-game below 60 scores nothing; 60+ pays once per day.
    low = client.post("/api/game/events/minigame", json={"game": "colour-match", "score": 30, "day_index": 1},
                      headers=headers(user))
    assert low.json()["scored"] is False
    good = client.post("/api/game/events/minigame", json={"game": "colour-match", "score": 90, "day_index": 1},
                       headers=headers(user))
    assert good.json()["xp_awarded"] == 8
    again = client.post("/api/game/events/minigame", json={"game": "colour-match", "score": 95, "day_index": 1},
                        headers=headers(user))
    assert again.json()["xp_awarded"] == 0

    # Quest roll is deterministic per user+day; completion pays once.
    roll1 = client.post("/api/game/events/quests/roll", json={"day_index": 5}, headers=headers(user)).json()
    roll2 = client.post("/api/game/events/quests/roll", json={"day_index": 5}, headers=headers(user)).json()
    assert roll1["quest"]["quest_id"] == roll2["quest"]["quest_id"]
    done = client.post("/api/game/events/quests/complete", json={"items": PALE, "day_index": 5}, headers=headers(user))
    assert done.status_code == 200, done.text
    assert done.json()["rewards"]["xp"] > 0
    replay = client.post("/api/game/events/quests/complete", json={"items": PALE, "day_index": 5}, headers=headers(user))
    assert replay.json()["replayed"] is True

    # Travel: rainy packing without outer/shoes scores low practicality.
    packed = client.post("/api/game/events/travel/pack",
                         json={"climate": "rainy", "items": PALE, "day_index": 5}, headers=headers(user))
    assert packed.status_code == 200
    assert packed.json()["practicality"] < 100

    # Secret garden claim is once-ever.
    first = client.post("/api/game/events/secrets/garden/claim", json={"day_index": 5}, headers=headers(user))
    assert first.json()["unlock"] == "cosmetic:garden-scarf"
    second = client.post("/api/game/events/secrets/garden/claim", json={"day_index": 6}, headers=headers(user))
    assert second.json()["xp_awarded"] == 0


def test_daily_commissions_rotate_pay_once_and_scale_with_rank(client: TestClient):
    user = "pack7-commissions"
    response = client.post(
        "/api/game/events/commissions/roll",
        json={"day_index": 5},
        headers=headers(user),
    )
    assert response.status_code == 200, response.text
    commissions = response.json()["commissions"]
    assert len(commissions) == 3
    assert len({commission["commission_id"] for commission in commissions}) == 3
    assert all(commission["completed"] is False for commission in commissions)
    repeat = client.post(
        "/api/game/events/commissions/roll",
        json={"day_index": 5},
        headers=headers(user),
    ).json()["commissions"]
    assert [row["commission_id"] for row in repeat] == [row["commission_id"] for row in commissions]

    db = database.get_db_session()
    try:
        db.add(database.MasteryProgress(user_id=user, pillar_xp={"stylist": 900}))
        db.commit()
    finally:
        db.close()

    commission_id = commissions[0]["commission_id"]
    payload = {"commission_id": commission_id, "items": PALE, "day_index": 5}
    submitted = client.post(
        "/api/game/events/commissions/complete",
        json=payload,
        headers=headers(user),
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["replayed"] is False
    assert result["rewards"]["multiplier"] == 1.4
    assert result["rewards"]["coins"] > 0
    assert result["rewards"]["xp"] > 0

    replay = client.post(
        "/api/game/events/commissions/complete",
        json=payload,
        headers=headers(user),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    assert replay.json()["rewards"]["coins"] == replay.json()["rewards"]["xp"] == 0
    refreshed = client.post(
        "/api/game/events/commissions/roll",
        json={"day_index": 5},
        headers=headers(user),
    ).json()["commissions"]
    assert next(row for row in refreshed if row["commission_id"] == commission_id)["completed"] is True


def test_rooftop_secret_claim_is_once_ever(client: TestClient):
    """R2 B1: rooftop chest pays once (own reward key), replay pays 0 XP and
    does not re-grant the unlock; garden secret stays independent."""
    user = "pack7-rooftop-secret"
    first = client.post("/api/game/events/secrets/rooftop/claim", json={"day_index": 5}, headers=headers(user))
    assert first.status_code == 200, first.text
    assert first.json()["unlock"] == "cosmetic:rooftop-shawl"
    assert first.json()["xp_awarded"] == 40
    assert first.json()["replayed"] is False
    second = client.post("/api/game/events/secrets/rooftop/claim", json={"day_index": 6}, headers=headers(user))
    assert second.status_code == 200, second.text
    assert second.json()["xp_awarded"] == 0
    assert second.json()["replayed"] is True
    # Independent from the garden secret: claiming rooftop does not consume it.
    garden = client.post("/api/game/events/secrets/garden/claim", json={"day_index": 5}, headers=headers(user))
    assert garden.json()["unlock"] == "cosmetic:garden-scarf"
    assert garden.json()["xp_awarded"] == 25
    # Both secret unlocks mirror into the unified inventory in-tx.
    owned = {row["item_id"]: row for row in client.get("/api/inventory", headers=headers(user)).json()["items"]}
    assert owned["cosmetic:rooftop-shawl"]["source"] == "reward"
    assert owned["cosmetic:garden-scarf"]["source"] == "reward"


def test_birthday_quest_replay_does_not_refarm_friendship(client: TestClient):
    """Completing the same birthday quest twice grants the +3 friendship
    bonus once (it rides on the once-per-day XP grant)."""
    user = "pack7-birthday-quest-replay"
    body = {"items": PALE, "day_index": 11}  # day 11 % 28 == Mara's birthday
    first = client.post("/api/game/events/quests/complete", json=body, headers=headers(user))
    assert first.status_code == 200, first.text
    assert first.json()["quest"]["kind"] == "birthday"
    second = client.post("/api/game/events/quests/complete", json=body, headers=headers(user))
    assert second.status_code == 200, second.text
    assert second.json()["replayed"] is True

    db = database.get_db_session()
    try:
        rel = db.query(database.NpcFriendship).filter_by(user_id=user, npc_id="mara").one()
        assert rel.points == 3
    finally:
        db.close()


def test_birthday_bonus_in_talk(client: TestClient):
    user = "pack7-birthday"
    # Mara's birthday is day-of-season 11 (educational: day 39 % 28 == 11).
    normal = client.post("/api/game/npcs/mara/talk", json={
        "items": [], "hour": 10, "weather": "clear", "day_index": 10,
        "scheduled_line": "Morning.", "activity": "at the café",
    }, headers=headers(user)).json()
    birthday = client.post("/api/game/npcs/mara/talk", json={
        "items": [], "hour": 10, "weather": "clear", "day_index": 39,
        "scheduled_line": "Morning.", "activity": "at the café",
    }, headers=headers(user)).json()
    assert normal["points"] == 1
    assert birthday["points"] > normal["points"]
    assert "birthday" in birthday["reply"].lower()


def test_icon_mode_ng_plus_after_finale(client: TestClient):
    user = "pack7-ngplus"
    # Without the full chain, ng_plus does nothing (honest, no bonus).
    client.post("/api/game/missions/lane-welcome/accept", headers=headers(user))
    plain = client.post("/api/game/missions/lane-welcome/complete",
                        json={"location_id": "neighbour-studio", "items": PALE, "ng_plus": True},
                        headers=headers(user))
    assert plain.json()["rating"].get("ng_plus") is None

    # Seed the other nine chapters complete, then replay lane-welcome? No —
    # replay pays nothing by design. Instead complete cafe-colours with NG+
    # now that the chain count (seeded) reaches 10 other completions.
    db = database.get_db_session()
    try:
        from app.game.engine.missions import MISSIONS as _M
        for mid in _M:
            if mid in ("lane-welcome", "cafe-colours"):
                continue
            exists = db.query(database.GameMissionProgress).filter_by(user_id=user, mission_id=mid).first()
            if exists is None:
                db.add(database.GameMissionProgress(
                    user_id=user, mission_id=mid, status="completed", step=3, score={},
                ))
        db.commit()
    finally:
        db.close()

    client.post("/api/game/missions/cafe-colours/accept", headers=headers(user))
    boosted = client.post("/api/game/missions/cafe-colours/complete",
                          json={"location_id": "lane-cafe", "items": PALE, "ng_plus": True},
                          headers=headers(user))
    assert boosted.status_code == 200, boosted.text
    rating = boosted.json()["rating"]
    assert rating.get("ng_plus") is True
    assert boosted.json()["rewards"]["xp"] == (10 + rating["stars"] * 15) * 2
    assert boosted.json()["rewards"]["coins"] == int((30 + rating["stars"] * 30) * 1.5)


def test_birthday_quest_on_npc_birthday(client: TestClient):
    user = "pack7-birthday-quest"
    # Mara's birthday is day-of-season 11 -> day 39.
    roll = client.post("/api/game/events/quests/roll", json={"day_index": 39}, headers=headers(user)).json()
    assert roll["quest"]["kind"] == "birthday"
    assert roll["quest"]["giver_id"] == "mara"
    done = client.post("/api/game/events/quests/complete",
                       json={"items": JEWEL, "day_index": 39}, headers=headers(user))
    assert done.status_code == 200, done.text
    state = client.get("/api/game/state", headers=headers(user)).json()
    mara = next(n for n in state["npcs"] if n["npc_id"] == "mara")
    assert mara["points"] >= 3
