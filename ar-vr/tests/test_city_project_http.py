"""HTTP persistence for city project funding.

Regression: ``POST /api/world/city/projects/{id}/contribute`` used to return the
service payload without committing (the request session was closed in
``finally``), so a player's funding and any completed building were rolled back.
The route now commits, refreshes the navigation graph in the same transaction
and reports the new graph revision. These tests drive the real FastAPI router
against an isolated file-backed database and re-query through a fresh session.
"""

from __future__ import annotations

import sqlalchemy
from app import auth, database, mall
from app.main import app
from app.world import city_development
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import pytest


USER_ID = "city-http-planner"


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'city-http.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()

    # Seed the city + a funded account through the same patched factory.
    ensure_account(USER_ID)
    setup = database.get_db_session()
    try:
        city_development.ensure_city(setup)
        mall.apply_credit_delta(
            setup,
            USER_ID,
            amount=500,
            kind="test_seed",
            description="city http test seed",
            idempotency_key="seed:city-http-planner",
        )
    finally:
        setup.close()

    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {auth.create_access_token(USER_ID)}"}


def _create_project(client: TestClient) -> str:
    response = client.post(
        "/api/world/city/projects",
        headers=_headers(),
        json={
            "district_id": "district:orvyne-lane",
            "name": "HTTP Workshop",
            "project_type": "commercial",
            "required_progress": 20,
            "required_credits": 20,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "active"
    assert isinstance(body.get("navigation_revision"), int)
    return body["project_id"]


def test_contribute_requires_authentication(isolated_client):
    project_id = _create_project(isolated_client)
    response = isolated_client.post(
        f"/api/world/city/projects/{project_id}/contribute", json={"amount": 20},
    )
    assert response.status_code == 401


def test_completion_is_committed_and_visible_in_fresh_session(isolated_client):
    project_id = _create_project(isolated_client)

    response = isolated_client.post(
        f"/api/world/city/projects/{project_id}/contribute",
        headers=_headers(),
        json={"amount": 20},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed"
    building_id = body["completed_building_id"]
    assert building_id == f"city-building:{project_id}"
    assert isinstance(body.get("navigation_revision"), int)

    # A brand-new session (same file DB) must see the committed building.
    db = database.get_db_session()
    try:
        building = db.query(database.CityBuilding).filter_by(building_id=building_id).one()
        assert building.status == "operational"
        metadata = building.building_metadata or {}
        assert isinstance(metadata.get("x"), float)
        assert isinstance(metadata.get("z"), float)
        assert metadata["footprint"]["width"] > 0

        event = db.query(database.WorldDomainEvent).filter_by(
            event_id=f"city:{building_id}:completed",
        ).one()
        assert event.event_type == "city.building_completed"

        door = db.query(database.NavigationNode).filter_by(
            node_id=f"door:{building_id}",
        ).one()
        assert abs(door.x - metadata["x"]) < 0.01
    finally:
        db.close()

    # The read API returns the geometry too.
    listed = isolated_client.get("/api/world/city/buildings").json()["buildings"]
    match = next(row for row in listed if row["building_id"] == building_id)
    assert match["metadata"]["x"] == metadata["x"]


def test_contribution_persists_even_when_not_completing(isolated_client):
    project_id = _create_project(isolated_client)

    response = isolated_client.post(
        f"/api/world/city/projects/{project_id}/contribute",
        headers=_headers(),
        json={"amount": 5},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "active"

    db = database.get_db_session()
    try:
        project = db.query(database.CityDevelopmentProject).filter_by(project_id=project_id).one()
        assert int(project.funded_credits or 0) == 5
        assert int(project.current_progress or 0) == 5
    finally:
        db.close()
