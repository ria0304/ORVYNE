"""Tests for persistent home construction history and reusable templates (Phase F)."""

from __future__ import annotations

from auth_support import make_authed_client


def test_build_history_records_and_restores_revisions(tmp_path, monkeypatch):
    client, _ = make_authed_client(tmp_path, monkeypatch, username="builder_a")

    initial = client.get("/api/game/home/build").json()
    rev1 = initial["revision"]

    updated = client.put(
        "/api/game/home/build",
        json={"base_revision": rev1, "floor_style": "tile", "lighting": "romantic"},
    )
    assert updated.status_code == 200
    rev2 = updated.json()["revision"]
    assert rev2 > rev1

    hist = client.get("/api/game/home/build/history").json()
    assert hist["history"]
    assert hist["history"][0]["revision"] == rev2
    assert "tile floor" in hist["history"][0]["summary"]

    # Change again so we can restore rev2
    updated2 = client.put(
        "/api/game/home/build",
        json={"base_revision": rev2, "floor_style": "carpet"},
    )
    assert updated2.status_code == 200
    assert updated2.json()["floorStyle"] == "carpet"

    restored = client.post(f"/api/game/home/build/restore/{rev2}")
    assert restored.status_code == 200
    assert restored.json()["floorStyle"] == "tile"
    assert restored.json()["lighting"] == "romantic"


def test_home_templates_list_save_and_apply(tmp_path, monkeypatch):
    client, _ = make_authed_client(tmp_path, monkeypatch, username="tpl_user")

    listed = client.get("/api/game/home/templates").json()
    assert any(t["template_id"] == "tpl-studio-loft" for t in listed["templates"])

    applied = client.post("/api/game/home/templates/tpl-two-story-atelier/apply")
    assert applied.status_code == 200
    assert len(applied.json()["floors"]) == 2
    assert len(applied.json()["verticalLinks"]) == 1

    saved = client.post(
        "/api/game/home/templates",
        json={"name": "My Loft Copy", "description": "Saved from atelier", "is_public": True},
    )
    assert saved.status_code == 201
    tpl_id = saved.json()["template"]["template_id"]

    listed2 = client.get("/api/game/home/templates").json()
    assert any(t["template_id"] == tpl_id for t in listed2["templates"])
