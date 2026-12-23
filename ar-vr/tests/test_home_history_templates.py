"""Tests for persistent home construction history and reusable templates (Phase F)."""

from __future__ import annotations

from auth_support import ensure_account
from fastapi.testclient import TestClient

from app import auth
from app.main import app


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_build_history_records_and_restores_revisions():
    client = TestClient(app)
    hdrs = _headers("builder_hist_a")

    initial = client.get("/api/game/home/build", headers=hdrs).json()
    rev1 = initial["revision"]

    updated = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": rev1, "floor_style": "tile", "lighting": "romantic"},
    )
    assert updated.status_code == 200
    rev2 = updated.json()["revision"]
    assert rev2 > rev1

    hist = client.get("/api/game/home/build/history", headers=hdrs).json()
    assert hist["history"]
    assert hist["history"][0]["revision"] == rev2
    assert "tile floor" in hist["history"][0]["summary"]

    # Change again so we can restore rev2
    updated2 = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": rev2, "floor_style": "carpet"},
    )
    assert updated2.status_code == 200
    assert updated2.json()["floorStyle"] == "carpet"

    restored = client.post(f"/api/game/home/build/restore/{rev2}", headers=hdrs)
    assert restored.status_code == 200
    assert restored.json()["floorStyle"] == "tile"
    assert restored.json()["lighting"] == "romantic"


def test_home_templates_list_save_and_apply():
    client = TestClient(app)
    hdrs = _headers("tpl_user_a")

    listed = client.get("/api/game/home/templates", headers=hdrs).json()
    assert any(t["template_id"] == "tpl-studio-loft" for t in listed["templates"])

    applied = client.post("/api/game/home/templates/tpl-two-story-atelier/apply", headers=hdrs)
    assert applied.status_code == 200
    assert len(applied.json()["floors"]) == 2
    assert len(applied.json()["verticalLinks"]) == 1

    saved = client.post(
        "/api/game/home/templates",
        headers=hdrs,
        json={"name": "My Loft Copy", "description": "Saved from atelier", "is_public": True},
    )
    assert saved.status_code == 201
    tpl_id = saved.json()["template"]["template_id"]

    listed2 = client.get("/api/game/home/templates", headers=hdrs).json()
    assert any(t["template_id"] == tpl_id for t in listed2["templates"])
