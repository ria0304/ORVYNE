"""Gateway routes for the world-scoped NPC 2.0 life simulation."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database, mall
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'npc-life.db'}",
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


def auth_headers(user_id: str = "npc-life-visitor") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_state_requires_authentication(isolated_client):
    assert isolated_client.get("/api/npc-life/lumi").status_code == 401


def test_state_is_world_scoped_and_inspectable(isolated_client):
    headers = auth_headers()
    response = isolated_client.get("/api/npc-life/lumi", headers=headers)
    assert response.status_code == 200, response.text
    npc = response.json()["npc"]
    assert npc["npc_id"] == "lumi"
    assert npc["personality"]
    assert npc["identity"]
    # A second player sees the same NPC row, not a copy of their own.
    other = isolated_client.get("/api/npc-life/lumi", headers=auth_headers("other-player"))
    assert other.json()["npc"]["version"] == npc["version"]


def test_simulate_advances_and_persists(isolated_client):
    headers = auth_headers()
    response = isolated_client.post(
        "/api/npc-life/mara/simulate", json={"day": 2, "hour": 9, "weather": "clear"}, headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["outcome"]["hours"] == pytest.approx(57.0, abs=0.01)
    assert body["version"] >= 1
    reloaded = isolated_client.get("/api/npc-life/mara", headers=headers).json()["npc"]
    assert reloaded["simulated_until"] == pytest.approx(2.375)
    # The integrated daily hook advanced society and story alongside life.
    society = isolated_client.get("/api/npc-life/mara/society", headers=headers).json()["society"]
    assert society["finances"]["last_settled_day"] >= 1
    story = isolated_client.get("/api/npc-life/mara/story", headers=headers).json()["story"]
    assert story["arcs"]


def test_decide_returns_an_explained_choice(isolated_client):
    headers = auth_headers()
    response = isolated_client.post(
        "/api/npc-life/theo/decide", json={"day": 1, "hour": 10, "weather": "clear"}, headers=headers,
    )
    assert response.status_code == 200, response.text
    decision = response.json()["decision"]
    assert decision["activity"]
    assert decision["reason"]
    assert decision["candidates"][0]["activity"] == decision["activity"]


def test_player_interaction_updates_relationship(isolated_client):
    headers = auth_headers("player-one")
    response = isolated_client.post(
        "/api/npc-life/suki/interact",
        json={"kind": "gift", "gift": "a ribbon", "day": 3, "hour": 12},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    npc = response.json()["npc"]
    record = npc["network"]["people"]
    assert any(person["id"] == "player-one" for person in record)


def test_memory_privacy_is_enforced_over_the_api(isolated_client):
    headers = auth_headers()
    interaction = isolated_client.post(
        "/api/npc-life/noor/interact", json={"kind": "chat", "note": "a private chat", "day": 1, "hour": 9},
        headers=headers,
    )
    assert interaction.status_code == 200, interaction.text
    memories = isolated_client.get(
        "/api/npc-life/noor/memories", params={"context": "private chat"}, headers=headers,
    ).json()["memories"]
    assert memories
    private_id = memories[0]["id"]
    denied = isolated_client.post(
        "/api/npc-life/noor/share-memory",
        json={"target_npc_id": "orin", "memory_id": private_id},
        headers=headers,
    )
    assert denied.status_code == 403


def test_npc_to_npc_interaction_updates_both_records(isolated_client):
    headers = auth_headers()
    response = isolated_client.post(
        "/api/npc-life/lumi/interact-npc",
        json={"other_npc_id": "orin", "kind": "help", "day": 2, "hour": 15},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["first"]["other_id"] == "orin"
    assert body["second"]["other_id"] == "lumi"
    network = isolated_client.get("/api/npc-life/orin/relationships", headers=headers).json()["network"]
    assert any(person["id"] == "lumi" for person in network["people"])


def test_two_npcs_converse_and_both_persist(isolated_client):
    headers = auth_headers()
    first = isolated_client.post(
        "/api/npc-life/lumi/converse",
        json={"other_npc_id": "orin", "day": 2, "hour": 14, "place": "cafe"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    conversation = first.json()["conversation"]
    assert conversation["started"] is True
    assert conversation["turns"]
    second = isolated_client.post(
        "/api/npc-life/lumi/converse",
        json={"other_npc_id": "orin", "day": 2, "hour": 14},
        headers=headers,
    )
    assert second.json()["conversation"]["started"] is False


def test_group_conversation_endpoint(isolated_client):
    headers = auth_headers()
    response = isolated_client.post(
        "/api/npc-life/group-converse",
        json={"npc_ids": ["lumi", "orin", "mia"], "day": 4, "hour": 18},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    outcome = response.json()["conversation"]
    assert outcome["started"] is True
    assert outcome["host"] in {"lumi", "orin", "mia"}
    assert outcome["included"]


def test_society_payload_and_idempotent_day(isolated_client):
    headers = auth_headers()
    society = isolated_client.get("/api/npc-life/lumi/society", headers=headers)
    assert society.status_code == 200, society.text
    payload = society.json()["society"]
    assert payload["career"]["occupation"]
    assert payload["family"]["birth_day"] < 0
    first = isolated_client.post("/api/npc-life/lumi/society/day", json={"day": 3, "hour": 9}, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["outcome"].get("skipped") is not True
    repeat = isolated_client.post("/api/npc-life/lumi/society/day", json={"day": 3, "hour": 9}, headers=headers)
    assert repeat.json()["outcome"]["skipped"] is True


def test_money_transfer_between_npcs_over_the_api(isolated_client):
    headers = auth_headers()
    response = isolated_client.post(
        "/api/npc-life/lumi/society/money",
        json={"action": "transfer", "amount": 5.0, "other_npc_id": "orin", "day": 2, "hour": 12},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["outcome"]["transferred"] is True


def test_family_seed_is_idempotent_over_the_api(isolated_client):
    headers = auth_headers()
    first = isolated_client.post("/api/npc-life/mia/society/family/seed", headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["outcome"]["created"]
    second = isolated_client.post("/api/npc-life/mia/society/family/seed", headers=headers)
    assert second.json()["outcome"]["created"] == []


def test_business_actions_over_the_api(isolated_client):
    headers = auth_headers()
    opened = isolated_client.post(
        "/api/npc-life/juno/society/business",
        json={"action": "open", "name": "Juno's Window", "kind": "boutique", "capital": 10.0, "day": 2, "hour": 10},
        headers=headers,
    )
    assert opened.status_code == 200, opened.text
    assert opened.json()["outcome"]["opened"] is True
    hired = isolated_client.post(
        "/api/npc-life/juno/society/business",
        json={"action": "hire", "employee_npc_id": "sora", "day": 2, "hour": 11},
        headers=headers,
    )
    assert hired.json()["outcome"]["hired"] is True
    closed = isolated_client.post(
        "/api/npc-life/juno/society/business",
        json={"action": "close", "day": 3, "hour": 10},
        headers=headers,
    )
    assert closed.json()["outcome"]["closed"] is True


def test_story_advance_and_debug_endpoints(isolated_client):
    headers = auth_headers()
    advanced = isolated_client.post(
        "/api/npc-life/lumi/story/advance", json={"day": 6, "hour": 12}, headers=headers,
    )
    assert advanced.status_code == 200, advanced.text
    assert advanced.json()["payload"]["arcs"]
    debug = isolated_client.get("/api/npc-life/lumi/debug", headers=headers)
    assert debug.status_code == 200, debug.text
    assert set(debug.json()["inspection"]) >= {"life", "society", "story", "world", "stuck", "importance"}


def test_witness_action_changes_reputation(isolated_client):
    headers = auth_headers()
    before = isolated_client.get("/api/npc-life/orin/story", headers=headers).json()["story"]["reputation"]["self"]["standing"]
    witnessed = isolated_client.post(
        "/api/npc-life/lumi/story/witness",
        json={"actor_npc_id": "orin", "action": "heroic", "day": 2, "hour": 10},
        headers=headers,
    )
    assert witnessed.status_code == 200, witnessed.text
    after = isolated_client.get("/api/npc-life/orin/story", headers=headers).json()["story"]["reputation"]["self"]["standing"]
    assert after > before


def test_journey_endpoint_moves_the_npc(isolated_client):
    headers = auth_headers()
    response = isolated_client.post(
        "/api/npc-life/lumi/journey",
        json={"destination": "cafe", "advance_hours": 2.0, "day": 2, "hour": 9},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["journey"]["started"] is True
    assert body["world"]["place"] == "cafe"


def test_tick_endpoint_submits_one_background_job_per_day(isolated_client):
    headers = auth_headers()
    response = isolated_client.post("/api/npc-life/lumi/tick", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["job_id"]

    again = isolated_client.post("/api/npc-life/lumi/tick", headers=headers)
    assert again.json()["job_id"] == body["job_id"], "same-day submissions are idempotent"


def test_business_patronage_moves_orv_and_replays(isolated_client):
    headers = auth_headers("patron-player")
    db = database.get_db_session()
    try:
        mall.apply_credit_delta(
            db, "patron-player", amount=1000, kind="test_seed", description="patronage test",
            idempotency_key="seed:patron-player",
        )
    finally:
        db.close()

    opened = isolated_client.post(
        "/api/npc-life/juno/society/business",
        json={"action": "open", "name": "Juno's Window", "kind": "boutique", "capital": 10.0, "day": 2, "hour": 10},
        headers=headers,
    )
    assert opened.status_code == 200, opened.text
    first = isolated_client.post(
        "/api/npc-life/juno/business/patronize",
        json={"amount": 100, "idempotency_key": "patronage-1", "day": 2, "hour": 11},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    outcome = first.json()["outcome"]
    assert outcome["patronized"] is True
    assert outcome["replayed"] is False
    assert outcome["npc_wallet_credits"] == 100
    assert outcome["business"]["patronage_total"] == 100.0

    replay = isolated_client.post(
        "/api/npc-life/juno/business/patronize",
        json={"amount": 100, "idempotency_key": "patronage-1", "day": 2, "hour": 12},
        headers=headers,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["outcome"]["replayed"] is True
    assert replay.json()["outcome"]["npc_wallet_credits"] == 100

    db = database.get_db_session()
    try:
        assert mall.get_wallet(db, "patron-player")["credits"] == 1200
        assert mall.get_wallet(db, "juno")["credits"] == 100
    finally:
        db.close()

    assert isolated_client.get("/api/npc-life/lumi", headers=headers).status_code == 200
    no_business = isolated_client.post(
        "/api/npc-life/lumi/business/patronize",
        json={"amount": 10, "idempotency_key": "patronage-none"},
        headers=headers,
    )
    assert no_business.status_code == 409
    invalid = isolated_client.post(
        "/api/npc-life/juno/business/patronize",
        json={"amount": 0},
        headers=headers,
    )
    assert invalid.status_code == 422


def test_business_directory_lists_and_filters(isolated_client):
    headers = auth_headers("directory-player")
    opened = isolated_client.post(
        "/api/npc-life/juno/society/business",
        json={"action": "open", "name": "Juno's Window", "kind": "boutique", "capital": 10.0, "day": 2, "hour": 10},
        headers=headers,
    )
    assert opened.status_code == 200, opened.text
    listed = isolated_client.get("/api/npc-life/businesses", headers=headers)
    assert listed.status_code == 200, listed.text
    rows = listed.json()["businesses"]
    assert any(row["npc_id"] == "juno" and row["business_name"] == "Juno's Window" for row in rows)
    filtered = isolated_client.get("/api/npc-life/businesses?query=window", headers=headers).json()["businesses"]
    assert [row["npc_id"] for row in filtered] == ["juno"]
    assert isolated_client.get("/api/npc-life/businesses?query=nothing-matches", headers=headers).json()["businesses"] == []


def test_social_bonds_summarizes_player_relationships(isolated_client):
    headers = auth_headers("bond-player")
    interacted = isolated_client.post(
        "/api/npc-life/lumi/interact",
        json={"kind": "help", "note": "Helped with the market stall"},
        headers=headers,
    )
    assert interacted.status_code == 200, interacted.text
    response = isolated_client.get("/api/npc-life/social-bonds?npc_ids=lumi,orin,lumi", headers=headers)
    assert response.status_code == 200, response.text
    bonds = {row["npc_id"]: row for row in response.json()["bonds"]}
    assert set(bonds) == {"lumi", "orin"}
    assert bonds["lumi"]["interactions"] == 1
    assert bonds["lumi"]["kind"] != "stranger"
    assert bonds["orin"]["kind"] == "stranger"
    assert isolated_client.get("/api/npc-life/social-bonds?npc_ids=lumi").status_code == 401


def test_social_bonds_include_unified_deep_state(isolated_client):
    headers = auth_headers("bond-deep-player")
    interacted = isolated_client.post(
        "/api/npc-life/lumi/interact",
        json={"kind": "help", "note": "Shared a recipe"},
        headers=headers,
    )
    assert interacted.status_code == 200, interacted.text
    bonds = {
        row["npc_id"]: row
        for row in isolated_client.get(
            "/api/npc-life/social-bonds?npc_ids=lumi", headers=headers
        ).json()["bonds"]
    }
    deep = bonds["lumi"]["deep_state"]
    assert deep["source"] == "npc_life"
    assert deep["activity"]
    assert deep["interactions"] == 1
    assert deep["friendship_points"] == 0
    assert deep["place"]


def test_social_bonds_deep_state_handles_unknown_npc(isolated_client):
    headers = auth_headers("bond-unknown-player")
    bonds = {
        row["npc_id"]: row
        for row in isolated_client.get(
            "/api/npc-life/social-bonds?npc_ids=nobody-here", headers=headers
        ).json()["bonds"]
    }
    deep = bonds["nobody-here"]["deep_state"]
    assert deep["source"] == "npc_depth"
    assert deep["activity"] == "idle"
