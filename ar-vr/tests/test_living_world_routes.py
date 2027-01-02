"""Player-facing living world API endpoints."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'living-world-routes.db'}",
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


def auth_headers(user_id: str = "living-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_living_world_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/world/living/events").status_code == 401


def test_living_world_event_flow_over_api(isolated_client):
    headers = auth_headers()
    create = isolated_client.post(
        "/api/world/living/events",
        json={"event_type": "popup", "title": "Opening Day"},
        headers=headers,
    )
    assert create.status_code == 200, create.text
    event_id = create.json()["event"]["event_id"]

    listing = isolated_client.get("/api/world/living/events", headers=headers)
    assert listing.status_code == 200
    assert len(listing.json()["events"]) == 1

    register = isolated_client.post(f"/api/world/living/events/{event_id}/register", headers=headers)
    assert register.status_code == 200
    assert register.json()["registered"] is True

    claim = isolated_client.post(f"/api/world/living/events/{event_id}/claim-reward", headers=headers)
    assert claim.status_code == 200
    assert claim.json()["claimed"] is True


def test_living_world_transit_endpoints_over_api(isolated_client):
    from app import mall
    headers = auth_headers()
    listing = isolated_client.get("/api/world/living/transit", headers=headers)
    assert listing.status_code == 200
    assert len(listing.json()["lines"]) == 3

    ride = isolated_client.post(
        "/api/world/living/transit/rides",
        json={"line_id": "bus-loop", "from_station": "harbor-square", "to_station": "market-square"},
        headers=headers,
    )
    assert ride.status_code == 200, ride.text
    assert ride.json()["fare"] == 2
    replay = isolated_client.post(
        "/api/world/living/transit/rides",
        json={"line_id": "bus-loop", "from_station": "harbor-square", "to_station": "market-square"},
        headers=headers,
    )
    assert replay.json()["replayed"] is True
    # Fare charged once.
    db = database.get_db_session()
    try:
        wallet = mall.get_wallet(db, "living-user")
    finally:
        db.close()
    assert int(wallet["credits"]) == 298


@pytest.mark.parametrize(
    ("path", "kwargs"),
    [
        ("/api/world/living/environment/cleanup", {"json": {"destination_id": "orvyne-beach", "cost": -500}}),
        ("/api/world/living/buildings", {"json": {"building_id": "b", "destination_id": "orvyne-beach", "cost": -500}}),
        ("/api/world/living/utilities/water/install", {"params": {"cost": -500}}),
        ("/api/world/living/healthcare/provide", {"params": {"cost": -500}}),
        ("/api/world/living/education/enrol", {"params": {"program": "literacy", "cost": -500}}),
    ],
)
def test_client_cannot_set_a_price_that_mints_credits(isolated_client, path, kwargs):
    response = isolated_client.post(path, headers=auth_headers(), **kwargs)
    assert response.status_code == 422, response.text
