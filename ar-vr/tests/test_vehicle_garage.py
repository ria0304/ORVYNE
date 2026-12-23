"""Tests for player vehicle garage and customisation (Phase H)."""

from __future__ import annotations

from auth_support import ensure_account
from fastapi.testclient import TestClient

from app import auth
from app.main import app


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_vehicle_garage_default_acquire_and_customise():
    client = TestClient(app)
    hdrs = _headers("garage_user_a")

    garage = client.get("/api/vehicles/garage", headers=hdrs)
    assert garage.status_code == 200
    items = garage.json()["vehicles"]
    assert len(items) == 1
    assert items[0]["vehicle_id"] == "personal-cruiser"
    assert items[0]["is_active"] is True

    acquired = client.post(
        "/api/vehicles/garage",
        headers=hdrs,
        json={"vehicle_id": "sunset-coupe", "nickname": "Sunset Coupe", "model_type": "coupe", "primary_color": "#f97316"},
    )
    assert acquired.status_code == 201
    assert acquired.json()["vehicle"]["model_type"] == "coupe"

    customised = client.put(
        "/api/vehicles/sunset-coupe/customise",
        headers=hdrs,
        json={"nickname": "Midnight Coupe", "primary_color": "#6366f1", "is_active": True},
    )
    assert customised.status_code == 200
    assert customised.json()["vehicle"]["nickname"] == "Midnight Coupe"
    assert customised.json()["vehicle"]["primary_color"] == "#6366f1"
    assert customised.json()["vehicle"]["is_active"] is True

    garage2 = client.get("/api/vehicles/garage", headers=hdrs).json()["vehicles"]
    active_ids = [v["vehicle_id"] for v in garage2 if v["is_active"]]
    assert active_ids == ["sunset-coupe"]
