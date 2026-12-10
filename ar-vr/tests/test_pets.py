"""Virtual pet ecosystem tests.

Covers adoption limits, server-computed needs decay, care effects and
cooldowns, persistence, validation and cross-user isolation over the real
FastAPI app with an isolated SQLite database.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'pets.db'}",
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


def auth_headers(user_id: str = "pet-owner") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def adopt(client, headers, species="dog", name="Biscuit"):
    response = client.post("/api/pets/adopt", headers=headers, json={"species": species, "name": name})
    assert response.status_code == 201, response.text
    return response.json()


def pet_row(pet_id: str):
    db = database.get_db_session()
    try:
        return db.query(database.Pets).filter_by(pet_id=pet_id).first()
    finally:
        db.close()


def mutate_pet(pet_id: str, **fields):
    db = database.get_db_session()
    try:
        row = db.query(database.Pets).filter_by(pet_id=pet_id).one()
        for key, value in fields.items():
            setattr(row, key, value)
        db.commit()
    finally:
        db.close()


def test_pet_endpoints_require_auth(isolated_client):
    assert isolated_client.get("/api/pets").status_code == 401
    assert isolated_client.post("/api/pets/adopt", json={"species": "dog", "name": "Rex"}).status_code == 401
    assert isolated_client.post("/api/pets/nope/care", json={"action": "feed"}).status_code == 401


def test_adopting_a_pet_persists_it(isolated_client):
    headers = auth_headers()
    pet = adopt(isolated_client, headers, "dog", "Biscuit")
    assert pet["species"] == "dog"
    assert pet["name"] == "Biscuit"
    assert pet["pet_id"].startswith("pet_")
    assert pet["mood"] in {"happy", "content", "sleepy", "hungry", "sad"}
    assert set(pet["needs"]) == {"fullness", "happiness", "energy", "hygiene", "bond"}

    listed = isolated_client.get("/api/pets", headers=headers).json()
    assert listed["max_pets"] == 2
    assert [p["pet_id"] for p in listed["pets"]] == [pet["pet_id"]]


def test_at_most_two_pets_per_user(isolated_client):
    headers = auth_headers()
    adopt(isolated_client, headers, "dog", "One")
    adopt(isolated_client, headers, "cat", "Two")
    third = isolated_client.post("/api/pets/adopt", headers=headers, json={"species": "bird", "name": "Three"})
    assert third.status_code == 409
    assert len(isolated_client.get("/api/pets", headers=headers).json()["pets"]) == 2


@pytest.mark.parametrize("payload", [
    {"species": "dragon", "name": "Nope"},
    {"species": "dog", "name": "   "},
    {"species": "dog", "name": "x" * 41},
    {"species": "dog", "name": "Ok", "coat_color": "brown"},
    {"species": "dog", "name": "Ok", "user_id": "someone-else"},
])
def test_invalid_adoption_is_rejected(isolated_client, payload):
    assert isolated_client.post("/api/pets/adopt", headers=auth_headers(), json=payload).status_code == 422


def test_pets_are_isolated_between_users(isolated_client):
    alice = auth_headers("alice-pets")
    bob = auth_headers("bob-pets")
    pet = adopt(isolated_client, alice, "cat", "Mochi")

    assert isolated_client.get("/api/pets", headers=bob).json()["pets"] == []
    assert isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=bob, json={"action": "feed"}).status_code == 404
    assert isolated_client.put(f"/api/pets/{pet['pet_id']}", headers=bob, json={"name": "Stolen"}).status_code == 404
    assert isolated_client.get("/api/pets", headers=alice).json()["pets"][0]["name"] == "Mochi"


def test_feeding_restores_needs_and_starts_a_cooldown(isolated_client):
    headers = auth_headers()
    pet = adopt(isolated_client, headers)
    assert pet["cooldowns"]["feed"] == 0

    fed = isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=headers, json={"action": "feed"})
    assert fed.status_code == 200, fed.text
    body = fed.json()
    assert body["needs"]["fullness"] >= pet["needs"]["fullness"]
    assert body["cooldowns"]["feed"] > 0

    again = isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=headers, json={"action": "feed"})
    assert again.status_code == 429

    db = database.get_db_session()
    try:
        actions = [e.action for e in db.query(database.PetEvents).filter_by(pet_id=pet["pet_id"]).all()]
        assert actions.count("feed") == 1
        assert "adopt" in actions
    finally:
        db.close()


def test_care_works_again_after_the_cooldown(isolated_client):
    headers = auth_headers()
    pet = adopt(isolated_client, headers)
    isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=headers, json={"action": "play"})
    mutate_pet(pet["pet_id"], cooldowns={"play": time.time() - 1000})
    again = isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=headers, json={"action": "play"})
    assert again.status_code == 200, again.text


def test_invalid_care_actions_are_rejected(isolated_client):
    headers = auth_headers()
    pet = adopt(isolated_client, headers)
    assert isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=headers, json={"action": "fly"}).status_code == 422
    assert isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=headers, json={"action": "feed", "amount": 999}).status_code == 422
    assert isolated_client.post("/api/pets/pet_missing/care", headers=headers, json={"action": "feed"}).status_code == 404


def test_needs_decay_with_real_elapsed_time(isolated_client):
    headers = auth_headers()
    pet = adopt(isolated_client, headers)
    ten_hours_ago = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=10)
    mutate_pet(
        pet["pet_id"],
        needs={"fullness": 100, "happiness": 100, "energy": 100, "hygiene": 100, "bond": 100},
        last_cared_at=ten_hours_ago,
    )
    restored = isolated_client.get("/api/pets", headers=headers).json()["pets"][0]
    assert restored["needs"]["fullness"] == 50   # -5/hour
    assert restored["needs"]["happiness"] == 70  # -3/hour
    assert restored["needs"]["energy"] == 60     # -4/hour
    assert restored["needs"]["hygiene"] == 80    # -2/hour
    assert restored["needs"]["bond"] == 95       # -0.5/hour

    # Keeping the pet cared for refreshes the decay clock.
    isolated_client.post(f"/api/pets/{pet['pet_id']}/care", headers=headers, json={"action": "rest"})
    after = isolated_client.get("/api/pets", headers=headers).json()["pets"][0]
    assert after["needs"]["energy"] >= restored["needs"]["energy"]


def test_decay_is_capped_so_a_long_absence_does_not_zero_everything(isolated_client):
    headers = auth_headers()
    pet = adopt(isolated_client, headers)
    mutate_pet(
        pet["pet_id"],
        needs={"fullness": 100, "happiness": 100, "energy": 100, "hygiene": 100, "bond": 100},
        last_cared_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=365),
    )
    restored = isolated_client.get("/api/pets", headers=headers).json()["pets"][0]
    # 72h cap: bond only loses 36 points rather than disappearing entirely.
    assert restored["needs"]["bond"] == 64


def test_renaming_and_accessories_persist(isolated_client):
    headers = auth_headers()
    pet = adopt(isolated_client, headers)
    updated = isolated_client.put(
        f"/api/pets/{pet['pet_id']}", headers=headers,
        json={"name": "  Sir   Waggington ", "accessory": "bandana", "coat_color": "#AABBCC"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["name"] == "Sir Waggington"
    assert body["accessory"] == "bandana"
    assert body["coat_color"] == "#aabbcc"
    assert isolated_client.get("/api/pets", headers=headers).json()["pets"][0]["name"] == "Sir Waggington"

    assert isolated_client.put(f"/api/pets/{pet['pet_id']}", headers=headers, json={"accessory": "jetpack"}).status_code == 422
    assert isolated_client.put(f"/api/pets/{pet['pet_id']}", headers=headers, json={"name": "  "}).status_code == 422
