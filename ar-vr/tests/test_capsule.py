"""Capsule Wardrobe Challenge (R2 D5): 10 pieces, outfit enumeration,
versatility/climate/re-wear scoring, once-per-capsule XP + Green gain."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, config, database
from app.capsule import score_capsule
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'capsule.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def piece(slot, name, color):
    return {"slot": slot, "category": slot, "item_id": f"cap-{name.lower().replace(' ', '-')}", "name": name, "color": color}


CAPSULE = [
    piece("top", "Camel knit", "#C68B59"),
    piece("top", "White shirt", "#F4EFE7"),
    piece("top", "Striped tee", "#A7C4E2"),
    piece("bottom", "Espresso trousers", "#5A3E2B"),
    piece("bottom", "Navy trousers", "#1B2A4A"),
    piece("shoes", "Tan loafers", "#8B5E3C"),
    piece("shoes", "White sneakers", "#F4EFE7"),
    piece("outer", "Cream coat", "#D9B99B"),
    piece("dress", "Rust dress", "#A9522F"),
    piece("bag", "Tan bag", "#8B5E3C"),
]


def test_score_capsule_pure_counts_outfits_and_climates():
    result = score_capsule([{**p} for p in CAPSULE])
    # dress outfits: 1 dress x 2 shoes x (none+coat) = 4
    # sep outfits: 3 tops x 2 bottoms x 2 shoes x (none+coat) = 24
    assert result["outfits"] == 28
    assert result["climates"] == {"warm": True, "cold": True, "rain": True}
    assert result["total"] > 0
    assert result["breakdown"]["versatility"] >= 30
    assert result["green_gain"] > 0
    assert len(result["outfit_examples"]) == 3


def test_capsule_without_outer_covers_only_warm():
    items = [p for p in CAPSULE if p["slot"] != "outer"]
    items.append(piece("top", "Olive knit", "#6B7048"))
    result = score_capsule(items)
    assert result["climates"] == {"warm": True, "cold": False, "rain": False}


def test_capsule_endpoint_pays_xp_and_green_once(client: TestClient):
    user = "capsule-user"
    first = client.post("/api/style/capsule/score", headers=headers(user), json={"items": CAPSULE})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["outfits"] == 28
    assert body["xp_awarded"] == 15
    assert body["green_awarded"] == body["green_gain"] > 0
    assert body["replayed"] is False

    second = client.post("/api/style/capsule/score", headers=headers(user), json={"items": CAPSULE})
    assert second.status_code == 200, second.text
    replay = second.json()
    assert replay["xp_awarded"] == 0
    assert replay["green_awarded"] == 0
    assert replay["replayed"] is True
    assert replay["green_score"] == body["green_score"]


def test_capsule_endpoint_rejects_wrong_count_and_bad_colours(client: TestClient):
    user = "capsule-user-2"
    nine = client.post("/api/style/capsule/score", headers=headers(user), json={"items": CAPSULE[:9]})
    assert nine.status_code == 422
    broken = [dict(p) for p in CAPSULE]
    broken[0] = {**broken[0], "color": "banana"}
    assert client.post("/api/style/capsule/score", headers=headers(user), json={"items": broken}).status_code == 422
    # Auth required.
    assert client.post("/api/style/capsule/score", json={"items": CAPSULE}).status_code == 401
