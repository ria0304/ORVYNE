"""Daily destination commissions: server-owned puzzles, state and rewards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from app import auth, database, destination_commissions
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'commissions.db'}",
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


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def enter_destination(client: TestClient, headers: dict[str, str], destination_id: str) -> None:
    response = client.post(
        "/api/world/sessions/enter",
        headers=headers,
        json={"destination_id": destination_id, "destination_kind": "interior"},
    )
    assert response.status_code == 200, response.text


def answer(client: TestClient, headers: dict[str, str], destination_id: str, commission: dict, choice_id: str):
    return client.post(
        f"/api/world/destinations/{destination_id}/commission/answer",
        headers=headers,
        json={
            "commission_id": commission["commission_id"],
            "round_index": commission["round_index"],
            "choice_id": choice_id,
        },
    )


def correct_choice_for(user_id: str, destination_id: str, day_index: int, round_id: str) -> str:
    mechanic = destination_commissions.DESTINATION_MECHANICS[destination_id]
    generated = destination_commissions._generate_rounds(user_id, destination_id, day_index, mechanic)
    return next(item["correct"] for item in generated if item["id"] == round_id)


def wrong_choice_for(commission: dict) -> str:
    current = commission["current_round"]
    correct = correct_choice_for(
        commission["_user_id"], commission["destination_id"], commission["day_index"], current["id"],
    )
    return next(option["id"] for option in current["options"] if option["id"] != correct)


def test_every_catalogue_mechanic_is_complete_and_has_one_answer():
    assert set(destination_commissions.DESTINATION_MECHANICS.values()) == set(destination_commissions.MECHANICS)
    for mechanic, spec in destination_commissions.MECHANICS.items():
        assert spec["pillar"] in ("architect", "stylist", "jeweller", "artisan", "companion"), mechanic
        assert len({item["id"] for item in spec["rounds"]}) == len(spec["rounds"]) >= destination_commissions.ROUNDS_PER_COMMISSION
        for item in spec["rounds"]:
            assert len(item["options"]) == 3, item["id"]
            assert sum(1 for option in item["options"] if option["correct"]) == 1, item["id"]
            assert len({option["label"] for option in item["options"]}) == 3, item["id"]


def test_generation_is_deterministic_private_and_varies_by_day_and_user():
    first = destination_commissions._generate_rounds("u1", "jewellery-district", 0, "atelier")
    again = destination_commissions._generate_rounds("u1", "jewellery-district", 0, "atelier")
    other_day = destination_commissions._generate_rounds("u1", "jewellery-district", 1, "atelier")
    assert first == again
    assert len(first) == destination_commissions.ROUNDS_PER_COMMISSION
    assert len({item["id"] for item in first}) == destination_commissions.ROUNDS_PER_COMMISSION
    assert first != other_day
    for item in first:
        assert set(item) == {"id", "title", "prompt", "brief", "options", "correct"}
        assert {option["id"] for option in item["options"]} == {"a", "b", "c"}
        assert item["correct"] in {"a", "b", "c"}


def test_commission_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/world/destinations/orvyne-museum/commission").status_code in (401, 403)
    assert isolated_client.post("/api/world/destinations/orvyne-museum/commission/start").status_code in (401, 403)
    assert isolated_client.post(
        "/api/world/destinations/orvyne-museum/commission/answer",
        json={"commission_id": "x", "round_index": 0, "choice_id": "a"},
    ).status_code in (401, 403)


def test_preview_is_public_state_free_and_unknown_destination_is_404(isolated_client):
    headers = auth_headers("commission-preview-user")
    preview = isolated_client.get("/api/world/destinations/orvyne-museum/commission", headers=headers)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["status"] == "available"
    assert data["started"] is False
    assert data["focus"] == destination_commissions.STARTING_FOCUS
    assert data["rounds_total"] == destination_commissions.ROUNDS_PER_COMMISSION
    assert data["current_round"]["id"]
    assert set(data["current_round"]) == {"id", "title", "prompt", "brief", "options"}
    for option in data["current_round"]["options"]:
        assert set(option) == {"id", "label"}
    assert "correct" not in preview.text

    missing = isolated_client.get("/api/world/destinations/atlantis/commission", headers=headers)
    assert missing.status_code == 404


def test_start_requires_presence_then_is_idempotent(isolated_client):
    headers = auth_headers("commission-presence-user")
    destination = "luxury-residences"
    absent = isolated_client.post(f"/api/world/destinations/{destination}/commission/start", headers=headers)
    assert absent.status_code == 409, absent.text

    enter_destination(isolated_client, headers, destination)
    started = isolated_client.post(f"/api/world/destinations/{destination}/commission/start", headers=headers)
    assert started.status_code == 200, started.text
    data = started.json()
    assert data["status"] == "active"
    assert data["started"] is True
    assert data["destination_id"] == destination
    assert data["day_index"] == 0
    assert data["mechanic"] == "interiors"
    assert data["reward_credits"] == destination_commissions.CREDIT_REWARD
    assert "correct" not in started.text

    replay = isolated_client.post(f"/api/world/destinations/{destination}/commission/start", headers=headers)
    assert replay.status_code == 200, replay.text
    assert replay.json()["commission_id"] == data["commission_id"]
    assert replay.json()["round_index"] == 0

    detail = isolated_client.get(f"/api/world/destinations/{destination}/commission", headers=headers)
    assert detail.json()["started"] is True
    assert detail.json()["commission_id"] == data["commission_id"]


def test_wrong_answer_costs_focus_and_keeps_the_same_round(isolated_client):
    user_id = "commission-wrong-user"
    headers = auth_headers(user_id)
    destination = "orvyne-museum"
    enter_destination(isolated_client, headers, destination)
    commission = isolated_client.post(
        f"/api/world/destinations/{destination}/commission/start", headers=headers,
    ).json()
    commission["_user_id"] = user_id
    before = commission["current_round"]["id"]

    response = answer(isolated_client, headers, destination, commission, wrong_choice_for(commission))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["outcome"] == "wrong"
    assert data["focus_delta"] == -1
    assert data["commission"]["focus"] == destination_commissions.STARTING_FOCUS - 1
    assert data["commission"]["round_index"] == 0
    assert data["commission"]["current_round"]["id"] == before
    assert data["commission"]["status"] == "active"

    stale = isolated_client.post(
        f"/api/world/destinations/{destination}/commission/answer",
        headers=headers,
        json={"commission_id": commission["commission_id"], "round_index": 1, "choice_id": "a"},
    )
    assert stale.status_code == 409

    invalid = isolated_client.post(
        f"/api/world/destinations/{destination}/commission/answer",
        headers=headers,
        json={"commission_id": commission["commission_id"], "round_index": 0, "choice_id": "z"},
    )
    assert invalid.status_code == 422


def test_four_wrong_answers_fail_the_commission_without_rewards(isolated_client):
    user_id = "commission-fail-user"
    headers = auth_headers(user_id)
    destination = "jewellery-district"
    enter_destination(isolated_client, headers, destination)
    commission = isolated_client.post(
        f"/api/world/destinations/{destination}/commission/start", headers=headers,
    ).json()
    commission["_user_id"] = user_id
    choice = wrong_choice_for(commission)
    for expected_focus in range(destination_commissions.STARTING_FOCUS - 1, -1, -1):
        response = answer(isolated_client, headers, destination, commission, choice)
        assert response.status_code == 200, response.text
        body = response.json()
        commission = body["commission"]
        assert commission["focus"] == expected_focus
    assert body["outcome"] == "failed"
    assert commission["status"] == "failed"
    assert commission["reward_credits"] == 0
    assert commission["reward_paid"] is False

    replayed = answer(isolated_client, headers, destination, commission, choice)
    assert replayed.status_code == 200
    assert replayed.json()["replayed"] is True
    assert replayed.json()["outcome"] == "failed"

    wallet = isolated_client.get("/api/mall/wallet", headers=headers)
    assert wallet.status_code == 200, wallet.text
    assert wallet.json()["wallet"]["credits"] == 300


def test_solving_awards_credits_and_mastery_xp_once(isolated_client):
    user_id = "commission-solve-user"
    headers = auth_headers(user_id)
    destination = "luxury-residences"
    enter_destination(isolated_client, headers, destination)
    started = isolated_client.post(f"/api/world/destinations/{destination}/commission/start", headers=headers)
    commission = started.json()
    commission["_user_id"] = user_id

    wallet_before = isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]

    for expected_round in range(destination_commissions.ROUNDS_PER_COMMISSION):
        round_data = commission["current_round"]
        choice = correct_choice_for(user_id, destination, commission["day_index"], round_data["id"])
        response = answer(isolated_client, headers, destination, commission, choice)
        assert response.status_code == 200, response.text
        body = response.json()
        commission = body["commission"]
        if expected_round + 1 < destination_commissions.ROUNDS_PER_COMMISSION:
            assert body["outcome"] == "correct"
            assert commission["status"] == "active"
            assert commission["round_index"] == expected_round + 1
        else:
            assert body["outcome"] == "solved"
            assert commission["status"] == "solved"
            assert commission["reward_credits"] == destination_commissions.CREDIT_REWARD
            assert commission["reward_paid"] is True
            assert commission["xp_awarded"] == destination_commissions.XP_REWARD
            assert commission["current_round"] is None

    wallet_after = isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]
    assert wallet_after == wallet_before + destination_commissions.CREDIT_REWARD
    progress = isolated_client.get("/api/identity/progress", headers=headers).json()
    assert progress["mastery"]["pillars"]["architect"]["xp"] == destination_commissions.XP_REWARD

    replayed = answer(isolated_client, headers, destination, commission, "a")
    assert replayed.status_code == 200, replayed.text
    assert replayed.json()["replayed"] is True
    assert replayed.json()["outcome"] == "solved"
    assert replayed.json()["commission"]["reward_credits"] == destination_commissions.CREDIT_REWARD

    reread = isolated_client.get(f"/api/world/destinations/{destination}/commission", headers=headers).json()
    assert reread["status"] == "solved"
    assert reread["reward_paid"] is True
    wallet_final = isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]
    assert wallet_final == wallet_after
    progress_final = isolated_client.get("/api/identity/progress", headers=headers).json()
    assert progress_final["mastery"]["pillars"]["architect"]["xp"] == destination_commissions.XP_REWARD


def test_a_new_game_day_offers_a_fresh_commission(isolated_client):
    user_id = "commission-next-day-user"
    headers = auth_headers(user_id)
    destination = "food-markets"
    enter_destination(isolated_client, headers, destination)

    first_preview = isolated_client.get(f"/api/world/destinations/{destination}/commission", headers=headers).json()
    assert first_preview["day_index"] == 0
    assert first_preview["clock_anchored"] is False

    db = database.get_db_session()
    try:
        now = datetime.now(timezone.utc)
        row = database.WorldStates(user_id=user_id, game_clock_anchor_at=now - timedelta(seconds=240))
        db.add(row)
        db.commit()
    finally:
        db.close()

    later_preview = isolated_client.get(f"/api/world/destinations/{destination}/commission", headers=headers).json()
    assert later_preview["clock_anchored"] is True
    assert later_preview["day_index"] == 1
    assert later_preview["commission_id"] != first_preview["commission_id"]
    assert later_preview["status"] == "available"
    assert later_preview["mechanic"] == "kitchen"


def set_game_day(isolated_client, user_id: str, day_index: int):
    db = database.get_db_session()
    try:
        now = datetime.now(timezone.utc)
        anchor = now - timedelta(seconds=240 * day_index)
        row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        if row is None:
            db.add(database.WorldStates(user_id=user_id, game_clock_anchor_at=anchor))
        else:
            row.game_clock_anchor_at = anchor
        db.commit()
    finally:
        db.close()


def solve_current_day(isolated_client, headers, user_id: str, destination: str):
    enter_destination(isolated_client, headers, destination)
    commission = isolated_client.post(
        f"/api/world/destinations/{destination}/commission/start", headers=headers,
    ).json()
    for _ in range(destination_commissions.ROUNDS_PER_COMMISSION):
        choice = correct_choice_for(user_id, destination, commission["day_index"], commission["current_round"]["id"])
        response = answer(isolated_client, headers, destination, commission, choice)
        assert response.status_code == 200, response.text
        commission = response.json()["commission"]
    assert commission["status"] == "solved"
    return commission


def test_commission_streak_pays_milestone_bonus_once_and_tracks_active_run(isolated_client):
    user_id = "commission-streak-user"
    headers = auth_headers(user_id)
    destination = "orvyne-museum"
    wallet_before = isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]

    for day in range(3):
        set_game_day(isolated_client, user_id, day)
        solve_current_day(isolated_client, headers, user_id, destination)

    streak = isolated_client.get("/api/world/commissions/streak", headers=headers)
    assert streak.status_code == 200, streak.text
    data = streak.json()
    assert data["current_streak"] == 3
    assert data["best_streak"] == 3
    assert data["solved_days"] == 3
    assert data["solved_commissions"] == 3
    assert data["day_index"] == 2
    assert data["milestones"][0] == {"streak": 3, "bonus_credits": 6, "reached": True}
    assert data["next_milestone"]["streak"] == 7

    wallet_after = isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]
    assert wallet_after == wallet_before + 3 * destination_commissions.CREDIT_REWARD + 6

    claim = isolated_client.post("/api/world/commissions/streak/claim", headers=headers)
    assert claim.status_code == 200, claim.text
    assert claim.json()["awarded_bonuses"] == []
    assert claim.json()["already_claimed_bonuses"] == [{"streak": 3, "bonus_credits": 6}]
    assert isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"] == wallet_after

    set_game_day(isolated_client, user_id, 5)
    broken = isolated_client.get("/api/world/commissions/streak", headers=headers).json()
    assert broken["current_streak"] == 0
    assert broken["best_streak"] == 3


def test_commission_streak_is_user_scoped_and_requires_authentication(isolated_client):
    assert isolated_client.get("/api/world/commissions/streak").status_code in (401, 403)
    assert isolated_client.post("/api/world/commissions/streak/claim").status_code in (401, 403)

    first_headers = auth_headers("commission-streak-first")
    auth_headers("commission-streak-second")
    set_game_day(isolated_client, "commission-streak-first", 0)
    solve_current_day(isolated_client, first_headers, "commission-streak-first", "food-markets")

    assert isolated_client.get("/api/world/commissions/streak", headers=first_headers).json()["best_streak"] == 1
    second_headers = auth_headers("commission-streak-second")
    assert isolated_client.get("/api/world/commissions/streak", headers=second_headers).json()["best_streak"] == 0


def test_explorer_route_tracks_distinct_destinations_and_pays_once(isolated_client):
    user_id = "explorer-route-user"
    headers = auth_headers(user_id)
    assert isolated_client.get("/api/world/explorer-route").status_code in (401, 403)
    assert isolated_client.post("/api/world/explorer-route/claim").status_code in (401, 403)

    empty = isolated_client.get("/api/world/explorer-route", headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["visited_count"] == 0
    assert empty.json()["completed"] is False
    assert empty.json()["reward_paid"] is False
    assert isolated_client.post("/api/world/explorer-route/claim", headers=headers).json()["awarded"] is False

    for destination in ("orvyne-museum", "luxury-residences", "food-markets", "orvyne-museum"):
        enter_destination(isolated_client, headers, destination)

    progress = isolated_client.get("/api/world/explorer-route", headers=headers).json()
    assert progress["visited"] == ["food-markets", "luxury-residences", "orvyne-museum"]
    assert progress["visited_count"] == 3
    assert progress["completed"] is True
    assert progress["reward_paid"] is False

    wallet_before = isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]
    claim = isolated_client.post("/api/world/explorer-route/claim", headers=headers)
    assert claim.status_code == 200, claim.text
    assert claim.json()["awarded"] is True
    assert claim.json()["replayed"] is False
    wallet_after = isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]
    assert wallet_after == wallet_before + destination_commissions.EXPLORER_ROUTE_BONUS

    replay = isolated_client.post("/api/world/explorer-route/claim", headers=headers).json()
    assert replay["awarded"] is False
    assert replay["replayed"] is True
    assert isolated_client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"] == wallet_after

    db = database.get_db_session()
    try:
        now = datetime.now(timezone.utc)
        anchor = now - timedelta(seconds=324)
        state = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        if state is None:
            db.add(database.WorldStates(user_id=user_id, game_clock_anchor_at=anchor))
        else:
            state.game_clock_anchor_at = anchor
        db.query(database.WorldDestinationSessions).filter_by(user_id=user_id).update({
            "updated_at": now - timedelta(seconds=250),
            "entered_at": now - timedelta(seconds=250),
        })
        db.commit()
    finally:
        db.close()
    next_day = isolated_client.get("/api/world/explorer-route", headers=headers).json()
    assert next_day["day_index"] == 1
    assert next_day["visited_count"] == 0
    assert next_day["reward_paid"] is False


def test_commission_leaderboard_reports_solvers(isolated_client):
    user_id = "commission-leaderboard-user"
    headers = auth_headers(user_id)
    destination = "orvyne-museum"
    enter_destination(isolated_client, headers, destination)
    commission = isolated_client.post(
        f"/api/world/destinations/{destination}/commission/start", headers=headers,
    ).json()

    for _ in range(destination_commissions.ROUNDS_PER_COMMISSION):
        choice = correct_choice_for(user_id, destination, commission["day_index"], commission["current_round"]["id"])
        response = answer(isolated_client, headers, destination, commission, choice)
        assert response.status_code == 200, response.text
        commission = response.json()["commission"]

    assert commission["status"] == "solved"
    leaderboard = isolated_client.get(
        f"/api/world/destinations/{destination}/commission/leaderboard", headers=headers,
    )
    assert leaderboard.status_code == 200, leaderboard.text
    entries = leaderboard.json()["leaderboard"]
    assert {"user_id": user_id, "solved_commissions": 1} in entries

    other = isolated_client.get(
        "/api/world/destinations/food-markets/commission/leaderboard", headers=headers,
    )
    assert other.status_code == 200, other.text
    assert other.json()["leaderboard"] == []
