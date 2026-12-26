"""Pack 5 backend contracts: score preview (no grants) + scan-add via WYA."""

from __future__ import annotations

import pytest
from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/pack5.db", future=True,
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


LOOK = [
    {"slot": "top", "category": "top", "name": "Camel knit", "color": "#C68B59"},
    {"slot": "bottom", "category": "bottom", "name": "Espresso trousers", "color": "#5A3E2B"},
    {"slot": "shoes", "category": "shoes", "name": "Tan loafers", "color": "#8B5E3C"},
]


def test_score_preview_grants_nothing(client: TestClient):
    user = "pack5-preview"
    before = client.get("/api/game/state", headers=headers(user)).json()
    preview = client.post("/api/game/score-preview", json={"items": LOOK, "theme": "warm neutrals"},
                          headers=headers(user))
    assert preview.status_code == 200
    rating = preview.json()["rating"]
    assert rating["source"] == "local-deterministic"
    assert rating["body_neutral"] is True
    # Breakdown now includes theme, harmony, fabric, silhouette, weather, taste, occasion and originality
    expected_keys = {"theme", "harmony", "fabric", "silhouette", "weather", "taste", "occasion", "originality"}
    assert set(rating["breakdown"]) == expected_keys
    after = client.get("/api/game/state", headers=headers(user)).json()
    assert after["wallet"]["credits"] == before["wallet"]["credits"]
    assert after["player"]["style_xp"] == before["player"]["style_xp"]
    assert all(m["status"] != "completed" for m in after["missions"])


class FakeWya:
    def __init__(self, fail_scan=False):
        self.fail_scan = fail_scan
        self.added = []

    async def scan_fabric(self, token, image):
        if self.fail_scan:
            raise RuntimeError("wya down")
        return {"category": "dress", "color": "#7A1F2B", "fabric": "velvet", "name": "Ruby slip dress"}

    async def add_wardrobe_item(self, token, fields):
        self.added.append(fields)
        return {"item_id": "wya-123", **fields}


def test_scan_add_uses_wya_and_reports_fields(client: TestClient, monkeypatch):
    fake = FakeWya()
    monkeypatch.setattr("app.services.wya_service.get_wya_service", lambda: fake)
    monkeypatch.setattr("app.game.engine.get_wya_token", lambda uid: "tok", raising=True)
    user = "pack5-scan"
    ensure_account(user)
    res = client.post("/api/game/wardrobe/scan-add",
                      json={"image": "data:image/jpeg;base64,AAAA"}, headers=headers(user))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "wya"
    assert body["item"]["item_id"] == "wya-123"
    assert fake.added == [{"name": "Ruby slip dress", "category": "dress",
                            "color": "#7A1F2B", "fabric": "velvet",
                            "image_url": "data:image/jpeg;base64,AAAA"}]


def test_scan_add_service_down_is_honest_and_adds_nothing(client: TestClient, monkeypatch):
    fake = FakeWya(fail_scan=True)
    monkeypatch.setattr("app.services.wya_service.get_wya_service", lambda: fake)
    monkeypatch.setattr("app.game.engine.get_wya_token", lambda uid: "tok", raising=True)
    user = "pack5-scan-down"
    ensure_account(user)
    res = client.post("/api/game/wardrobe/scan-add",
                      json={"image": "data:image/jpeg;base64,AAAA"}, headers=headers(user))
    assert res.status_code == 503
    assert "not added" in res.json()["detail"]
    assert fake.added == []
    empty = client.post("/api/game/wardrobe/scan-add", json={"image": ""}, headers=headers(user))
    assert empty.status_code == 422


def test_scan_add_mirror_failure_removes_garment_and_fails(client: TestClient, monkeypatch):
    """If the unified-inventory mirror fails, the WYA garment is removed and
    the scan reports failure — never a success WYA-only ownership hides."""
    fake = FakeWya()
    deleted = []

    async def delete_wardrobe_item(token, item_id):
        deleted.append(item_id)
        return {"success": True}

    fake.delete_wardrobe_item = delete_wardrobe_item
    monkeypatch.setattr("app.services.wya_service.get_wya_service", lambda: fake)
    monkeypatch.setattr("app.game.engine.get_wya_token", lambda uid: "tok", raising=True)

    def boom(*args, **kwargs):
        raise RuntimeError("inventory db down")

    monkeypatch.setattr("app.game.engine.inventory_service.record_wya_garment", boom)
    user = "pack5-scan-mirror-fail"
    ensure_account(user)
    res = client.post("/api/game/wardrobe/scan-add",
                      json={"image": "data:image/jpeg;base64,AAAA"}, headers=headers(user))
    assert res.status_code == 503, res.text
    assert "removed again" in res.json()["detail"]
    assert deleted == ["wya-123"]
