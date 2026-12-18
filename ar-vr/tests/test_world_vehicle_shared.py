"""Authoritative shared-vehicle occupancy: one driver, server-decided seats.

Two clients entering the same shared vehicle must never both become driver.
The first entrant drives, later entrants become passengers, only the driver may
move the vehicle, the next occupant is promoted when the driver leaves, and a
full vehicle rejects further entrants. ``personal-cruiser`` keeps its distinct
per-user behaviour (covered by ``test_world_vehicle_state.py``).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, config, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path}/shared_vehicles.db", future=True,
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def act(client: TestClient, user: str, vehicle: str, action: str, **body) -> dict:
    response = client.post(
        f"/api/vehicles/{vehicle}/session", headers=headers(user),
        json={"action": action, **body},
    )
    assert response.status_code == 200, response.text
    return response.json()["session"]


def test_first_entrant_drives_and_later_entrants_ride(client: TestClient):
    a, b = "shuttle-a", "shuttle-b"
    first = act(client, a, "cafe-shuttle", "enter", position=[1, 0, 2], yaw=0.3)
    assert first["role"] == "driver"
    assert first["driver_user_id"] == a
    assert first["parked"] is False
    assert first["occupants"] == [a]
    assert first["position"] == [1.0, 0.0, 2.0]

    second = act(client, b, "cafe-shuttle", "enter")
    assert second["role"] == "passenger"
    assert second["driver_user_id"] == a
    assert second["occupants"] == [a, b]
    assert second["status"] == "driving"

    # A passenger cannot move the vehicle.
    forbidden = client.post(
        "/api/vehicles/cafe-shuttle/session", headers=headers(b),
        json={"action": "heartbeat", "position": [9, 0, 9]},
    )
    assert forbidden.status_code == 403, forbidden.text

    moved = act(client, a, "cafe-shuttle", "heartbeat", position=[4, 0, 5], yaw=1.1)
    assert moved["position"] == [4.0, 0.0, 5.0]
    assert moved["yaw"] == 1.1


def test_capacity_driver_handover_and_parking(client: TestClient):
    users = [f"cap-{index}" for index in range(6)]
    act(client, users[0], "fleet-van", "enter", position=[0, 0, 0])
    for user in users[1:4]:
        session = act(client, user, "fleet-van", "enter")
        assert session["role"] == "passenger"
    full = act(client, users[0], "fleet-van", "heartbeat")
    assert full["occupant_count"] == 4
    assert full["status"] == "full"

    rejected = client.post(
        "/api/vehicles/fleet-van/session", headers=headers(users[4]),
        json={"action": "enter"},
    )
    assert rejected.status_code == 409, rejected.text

    # Driver leaves: next occupant inherits the wheel, not a desync.
    handover = act(client, users[0], "fleet-van", "exit", position=[7, 0, -2], yaw=0.2)
    assert handover["driver_user_id"] == users[1]
    assert handover["parked"] is False
    assert handover["position"] == [7.0, 0.0, -2.0]
    assert users[0] not in handover["occupants"]

    act(client, users[1], "fleet-van", "exit")
    act(client, users[2], "fleet-van", "exit")
    parked = act(client, users[3], "fleet-van", "exit")
    assert parked["parked"] is True
    assert parked["driver_user_id"] is None
    assert parked["occupants"] == []
    assert parked["status"] == "parked"


def test_shared_vehicle_is_visible_to_others_but_role_is_personal(client: TestClient):
    a, b = "view-a", "view-b"
    act(client, a, "plaza-bus", "enter", position=[2, 0, 3])
    listed = client.get("/api/vehicles", headers=headers(b), params={"active_only": "true"})
    assert listed.status_code == 200, listed.text
    row = next(item for item in listed.json()["vehicles"] if item["vehicle_id"] == "plaza-bus")
    assert row["driver_user_id"] == a
    assert row["role"] is None

    seen = client.get("/api/vehicles/plaza-bus/session", headers=headers(b)).json()["session"]
    assert seen["role"] is None
    assert seen["driver_user_id"] == a
    assert seen["occupants"] == [a]


def test_stale_driver_is_repaired_on_read(client: TestClient):
    act(client, "stale-a", "rusty-car", "enter")
    db = database.get_db_session()
    try:
        row = db.query(database.VehicleSessions).filter_by(vehicle_id="rusty-car").one()
        row.driver_user_id = "ghost-driver"
        row.occupants = ["stale-a"]
        db.commit()
    finally:
        db.close()
    repaired = client.get("/api/vehicles/rusty-car/session", headers=headers("stale-a")).json()["session"]
    assert repaired["driver_user_id"] is None
    assert repaired["parked"] is True
    assert repaired["role"] == "passenger"


def test_personal_cruiser_remains_per_user(client: TestClient):
    a, b = "personal-a", "personal-b"
    act(client, a, "personal-cruiser", "enter")
    b_session = act(client, b, "personal-cruiser", "enter")
    a_session = client.get("/api/vehicles/personal-cruiser/session", headers=headers(a)).json()["session"]
    assert a_session["driver_user_id"] == a
    assert b_session["driver_user_id"] == b


def test_passenger_exit_keeps_driver_and_non_occupant_cannot_exit(client: TestClient):
    a, b = "seat-a", "seat-b"
    act(client, a, "seat-van", "enter", position=[2, 0, 4])
    act(client, b, "seat-van", "enter")

    left = act(client, b, "seat-van", "exit")
    assert left["driver_user_id"] == a
    assert left["occupants"] == [a]
    assert left["status"] == "driving"

    outsider = client.post(
        "/api/vehicles/seat-van/session", headers=headers("seat-outsider"),
        json={"action": "exit"},
    )
    assert outsider.status_code == 403, outsider.text

    # A non-occupant disconnect is idempotent: it reads the session instead.
    db = database.get_db_session()
    try:
        from app import vehicle_sessions
        state = vehicle_sessions.disconnect(db, "seat-van", "seat-outsider")
        assert state["session"]["driver_user_id"] == a
    finally:
        db.close()


def test_driver_exit_without_transform_keeps_last_position(client: TestClient):
    a, b = "handover-a", "handover-b"
    act(client, a, "handover-car", "enter", position=[6, 0, -3], yaw=0.5)
    act(client, b, "handover-car", "enter")

    handed = act(client, a, "handover-car", "exit")
    assert handed["driver_user_id"] == b
    assert handed["position"] == [6.0, 0.0, -3.0]
    assert handed["yaw"] == 0.5


def test_reconnect_keeps_the_same_seat(client: TestClient):
    driver = "recon-a"
    first = act(client, driver, "recon-van", "enter", position=[1, 0, 1])
    assert first["role"] == "driver"
    # A reconnect is an idempotent enter: the seat is not duplicated or lost.
    again = act(client, driver, "recon-van", "enter")
    assert again["role"] == "driver"
    assert again["occupants"] == [driver]
    assert again["driver_user_id"] == driver
