"""Living-NPC tests: persona-driven dialogue, familiarity, memory and isolation."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from app.npc import dialogue as npc_dialogue
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'npc-intelligence.db'}",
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


def auth_headers(user_id: str = "npc-visitor") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def talk(client, headers, npc_id="lumi", hour=9, luna_present=False):
    query = f"?hour={hour}" + ("&luna_present=true" if luna_present else "")
    response = client.post(f"/api/npcs/{npc_id}/interact{query}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def npc_row(client, headers, npc_id="lumi"):
    listed = client.get("/api/npcs", headers=headers).json()["npcs"]
    return next(item for item in listed if item["npc_id"] == npc_id)


def test_shop_roles_and_hours_are_reported_for_shop_npcs(isolated_client):
    headers = auth_headers()
    by_id = {npc["npc_id"]: npc for npc in isolated_client.get("/api/npcs", headers=headers).json()["npcs"]}
    assert by_id["juno"]["shop_role"] == "shopkeeper"
    assert by_id["juno"]["shop_hours"] == {"opens": 9, "closes": 20}
    assert by_id["sora"]["shop_role"] == "shop_assistant"
    assert by_id["sora"]["shop_hours"]["opens"] == 9
    assert by_id["noor"]["shop_role"] == "barista"
    assert by_id["theo"]["shop_role"] == "shopper"
    # Residential inhabitants carry no shop posting.
    assert by_id["lumi"]["shop_role"] is None
    assert by_id["lumi"]["shop_hours"] is None


# ── Pure dialogue composition ─────────────────────────────────────────

def _npc():
    return {
        "npc_id": "lumi", "name": "Lumi", "role": "gardener",
        "interests": ["the garden", "the weather", "quiet mornings"],
        "relationships": {"orin": "Orin|an old friend"},
    }


def test_reply_is_deterministic_for_the_same_inputs():
    kwargs = dict(hour=9, weather="clear", activity="watering", interaction_count=3,
                  familiarity=5, affinity=2, topics=[])
    first = npc_dialogue.build_npc_reply(_npc(), **kwargs)
    second = npc_dialogue.build_npc_reply(_npc(), **kwargs)
    assert first == second


def test_reply_varies_with_interaction_count():
    replies = {
        npc_dialogue.build_npc_reply(
            _npc(), hour=9, weather="clear", activity="watering",
            interaction_count=count, familiarity=5, affinity=2, topics=[],
        )["reply"]
        for count in range(6)
    }
    assert len(replies) > 1


def test_tiers_progress_with_familiarity():
    assert npc_dialogue.familiarity_tier(0) == "stranger"
    assert npc_dialogue.familiarity_tier(2) == "acquaintance"
    assert npc_dialogue.familiarity_tier(8) == "familiar"
    assert npc_dialogue.familiarity_tier(25) == "friend"


def test_topic_rotates_and_relationship_grows():
    first = npc_dialogue.build_npc_reply(
        _npc(), hour=9, weather="clear", activity="watering",
        interaction_count=0, familiarity=0, affinity=0, topics=[],
    )
    second = npc_dialogue.build_npc_reply(
        _npc(), hour=9, weather="clear", activity="watering",
        interaction_count=1, familiarity=first["familiarity"], affinity=first["affinity"],
        topics=first["topics"],
    )
    assert second["topic"] != first["topic"]
    assert second["familiarity"] == first["familiarity"] + 1
    assert second["affinity"] >= first["affinity"] + 1


def test_reply_references_previous_conversation():
    kwargs = dict(hour=18, weather="rain", activity="reading", interaction_count=5, familiarity=4, affinity=3, topics=[])
    with_other_topic = npc_dialogue.build_npc_reply(
        _npc(), history=[{"activity": "closing the greenhouse", "topic": "knitting"}], **kwargs,
    )
    assert "Last time you stopped by" in with_other_topic["reply"]

    first = npc_dialogue.build_npc_reply(_npc(), history=None, **kwargs)
    with_same_topic = npc_dialogue.build_npc_reply(
        _npc(), history=[{"activity": "closing the greenhouse", "topic": first["topic"]}], **kwargs,
    )
    assert f"We talked about {first['topic']}" in with_same_topic["reply"]


def test_luna_and_avatar_are_acknowledged():
    with_luna = npc_dialogue.build_npc_reply(
        _npc(), hour=9, weather="clear", activity="watering", interaction_count=0,
        familiarity=0, affinity=0, luna_present=True, avatar={"type": "cat"},
    )
    assert "Luna" in with_luna["reply"]
    assert "cat avatar" in with_luna["reply"]


def test_values_are_bounded():
    result = npc_dialogue.build_npc_reply(
        _npc(), hour=9, weather="clear", activity="watering", interaction_count=0,
        familiarity=100, affinity=100, topics=["a", "b", "c", "d", "e", "f"],
    )
    assert result["familiarity"] == 100
    assert result["affinity"] == 100
    assert len(result["topics"]) <= npc_dialogue.MAX_TOPICS
    assert len(result["reply"]) <= npc_dialogue.MAX_REPLY


# ── Gateway behaviour ─────────────────────────────────────────────────

def test_talking_builds_familiarity_and_persists(isolated_client):
    headers = auth_headers()
    first = talk(isolated_client, headers)
    assert first["familiarity"] == 1
    assert first["tier"] == "stranger"

    second = talk(isolated_client, headers)
    assert second["familiarity"] == 2
    assert second["tier"] == "acquaintance"
    assert second["topic"] != first["topic"]

    row = npc_row(isolated_client, headers)
    assert row["familiarity"] == 2
    assert row["tier"] == "acquaintance"
    assert len(row["topics"]) == 2
    assert row["persona"]["interests"]


def test_npcs_remember_the_previous_visit(isolated_client):
    headers = auth_headers()
    talk(isolated_client, headers)
    talk(isolated_client, headers)
    third = talk(isolated_client, headers)
    assert "Last time you stopped by" in third["reply"]


def test_luna_presence_and_avatar_context(isolated_client):
    headers = auth_headers("npc-avatar-user")
    db = database.get_db_session()
    try:
        db.add(database.AvatarProfiles(user_id="npc-avatar-user", avatar_type="cat", primary_color="#112233", secondary_color="#445566"))
        db.commit()
    finally:
        db.close()
    reply = talk(isolated_client, headers, luna_present=True)["reply"]
    assert "Luna" in reply
    assert "cat avatar" in reply


def test_relationships_are_isolated_per_user(isolated_client):
    alice = auth_headers("alice-npc")
    bob = auth_headers("bob-npc")
    talk(isolated_client, alice)
    talk(isolated_client, alice)

    assert npc_row(isolated_client, bob)["familiarity"] == 0
    assert npc_row(isolated_client, bob)["tier"] == "stranger"
    assert npc_row(isolated_client, alice)["familiarity"] == 2


def test_forgetting_a_relationship_clears_personal_history(isolated_client):
    headers = auth_headers()
    talk(isolated_client, headers)
    talk(isolated_client, headers)
    assert npc_row(isolated_client, headers)["familiarity"] == 2

    forgotten = isolated_client.delete("/api/npcs/lumi/relationship", headers=headers)
    assert forgotten.status_code == 200
    assert forgotten.json()["forgotten"] is True

    row = npc_row(isolated_client, headers)
    assert row["familiarity"] == 0
    assert row["topics"] == []
    assert row["history"] == []
    assert row["interaction_count"] == 0


def test_unknown_disabled_and_invalid_requests(isolated_client):
    headers = auth_headers()
    assert isolated_client.post("/api/npcs/ghost/interact", headers=headers).status_code == 404
    assert isolated_client.post("/api/npcs/lumi/interact?hour=99", headers=headers).status_code == 422

    isolated_client.put("/api/npcs/lumi", headers=headers, json={"enabled": False})
    assert isolated_client.post("/api/npcs/lumi/interact", headers=headers).status_code == 409
    assert isolated_client.delete("/api/npcs/lumi/relationship", headers=headers).status_code == 200


def test_autonomous_tick_advances_goals_and_relationships(isolated_client):
    headers = auth_headers("npc-tick-user")
    # Tick twice; verify goal_progress changes and relationships persist.
    r1 = isolated_client.post("/api/npcs/autonomy/tick", headers=headers)
    assert r1.status_code == 200, r1.text
    assert r1.json()["advanced_count"] > 0
    r2 = isolated_client.post("/api/npcs/autonomy/tick", headers=headers)
    assert r2.status_code == 200, r2.text
    assert r2.json()["advanced_count"] > 0

    # Relationships should have been updated.
    # Check that npcs have last_seen_day set.
    listing = isolated_client.get("/api/npcs", headers=headers).json()
    for npc in listing["npcs"]:
        assert npc["last_seen_day"] is not None

    # Verify that at least some goal_progress was incremented.
    # Since we tick twice, at least one NPC should have progressed.
    advanced = r2.json().get("advanced", [])
    assert len(advanced) > 0
