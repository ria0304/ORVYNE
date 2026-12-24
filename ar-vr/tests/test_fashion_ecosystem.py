"""Priority 3 fashion ecosystem: VELARIS authored catalogue + ownership,
WYA wardrobe management passthroughs, reliable scan-add, TryOn fit report."""

from __future__ import annotations

import pytest
from app import auth, config, database, mall
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/fashion.db", future=True,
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


def hdrs(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


# ── VELARIS catalogue ─────────────────────────────────────────────────────────

def test_catalogue_is_authored_priced_and_owned_aware(client: TestClient):
    user = "velaris-cat-1"
    res = client.get("/api/velaris/catalogue", headers=hdrs(user))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "velaris-authored-catalogue"
    pieces = body["pieces"]
    assert len(pieces) >= 12
    by_id = {p["id"]: p for p in pieces}
    sol = by_id["velaris-solitaire-ring"]
    assert sol["price"] == 340 and sol["slot"] == "ring"
    assert sol["metal"] == "white gold" and sol["gemstone"] == "diamond"
    assert sol["carat"] == 1.0 and sol["shape"] == "round"
    assert sol["owned"] is False and sol["owned_qty"] == 0
    assert sol["available_stock"] == sol["stock"] == 3
    # Slot filter works and every row is a jewellery slot.
    rings = client.get("/api/velaris/catalogue?slot=ring", headers=hdrs(user)).json()["pieces"]
    assert rings and all(p["slot"] == "ring" for p in rings)


def test_catalogue_lists_watches_in_the_watch_slot(client: TestClient):
    user = "velaris-cat-watch"
    res = client.get("/api/velaris/catalogue?slot=watch", headers=hdrs(user))
    assert res.status_code == 200, res.text
    watches = res.json()["pieces"]
    assert len(watches) >= 2
    assert all(piece["slot"] == "watch" and piece["destination"] == "velaris" for piece in watches)
    by_id = {piece["id"]: piece for piece in watches}
    assert by_id["velaris-gold-watch"]["price"] == 380
    assert by_id["velaris-diamond-watch"]["gemstone"] == "diamond"
    # A watch is not miscategorised under another slot filter.
    rings = client.get("/api/velaris/catalogue?slot=ring", headers=hdrs(user)).json()["pieces"]
    assert all(piece["slot"] == "ring" for piece in rings)


def _fund_wallet(client: TestClient, user_id: str, credits: int) -> None:
    session = database.SessionLocal()
    try:
        row = session.query(database.MallWallets).filter_by(user_id=user_id).first()
        if row is None:
            row = database.MallWallets(user_id=user_id, credits=credits, currency="ORV", stock=dict(mall.INITIAL_STOCK), owned={}, version=0)
            session.add(row)
            session.flush()
            session.add(database.MallTransactions(
                user_id=user_id, wallet_id=row.id, type="initial_allocation",
                amount=credits, balance_after=credits, currency="ORV",
                description="Test seed", created_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            ))
        else:
            row.credits = credits
            row.version = int(row.version or 0) + 1
        session.commit()
    finally:
        session.close()


def test_catalogue_purchase_charges_once_and_grants_ownership(client: TestClient):
    user = "velaris-buy-1"
    _fund_wallet(client, user, 2000)
    headers = {**hdrs(user), "Idempotency-Key": "buy-sol-1"}
    before = client.get("/api/mall/wallet", headers=hdrs(user)).json()["wallet"]["credits"]
    res = client.post("/api/velaris/catalogue/velaris-solitaire-ring/purchase", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["replayed"] is False
    assert body["total"] == 340
    assert body["piece"]["name"] == "Solitaire diamond ring"
    wallet = client.get("/api/mall/wallet", headers=hdrs(user)).json()["wallet"]
    assert wallet["credits"] == before - 340
    # Replay with the same key: no second charge, same order.
    again = client.post("/api/velaris/catalogue/velaris-solitaire-ring/purchase", headers=headers)
    assert again.status_code == 200
    assert again.json()["replayed"] is True
    assert client.get("/api/mall/wallet", headers=hdrs(user)).json()["wallet"]["credits"] == before - 340
    # Catalogue now reports ownership + reduced stock.
    pieces = {p["id"]: p for p in client.get("/api/velaris/catalogue", headers=hdrs(user)).json()["pieces"]}
    assert pieces["velaris-solitaire-ring"]["owned"] is True
    assert pieces["velaris-solitaire-ring"]["owned_qty"] == 1
    assert pieces["velaris-solitaire-ring"]["available_stock"] == 2


def test_catalogue_purchase_rejects_unknown_and_missing_key(client: TestClient):
    user = "velaris-buy-2"
    ghost = client.post("/api/velaris/catalogue/nope-not-real/purchase",
                        headers={**hdrs(user), "Idempotency-Key": "k1"})
    assert ghost.status_code == 422
    nokey = client.post("/api/velaris/catalogue/velaris-gold-band/purchase", headers=hdrs(user))
    assert nokey.status_code == 422
    # A clothing product is not sellable as jewellery.
    wrong = client.post("/api/velaris/catalogue/mall-denim-0/purchase",
                        headers={**hdrs(user), "Idempotency-Key": "k2"})
    assert wrong.status_code == 422


def test_outfit_ownership_enforced_for_catalogue_pieces(client: TestClient):
    user = "velaris-wear-1"
    _fund_wallet(client, user, 2000)
    piece = {"slot": "ring", "source": "velaris", "item_id": "velaris-solitaire-ring",
             "name": "Solitaire diamond ring", "category": "ring"}
    blocked = client.put("/api/identity/outfit", headers=hdrs(user), json={"items": [piece]})
    assert blocked.status_code == 409, blocked.text
    # Nothing was saved.
    assert client.get("/api/identity/outfit", headers=hdrs(user)).json()["items"] == []
    # Buy it, then wearing works.
    buy = client.post("/api/velaris/catalogue/velaris-solitaire-ring/purchase",
                      headers={**hdrs(user), "Idempotency-Key": "wear-buy-1"})
    assert buy.status_code == 200, buy.text
    ok = client.put("/api/identity/outfit", headers=hdrs(user), json={"items": [piece]})
    assert ok.status_code == 200, ok.text
    # Custom (non-catalogue) ids stay wearable without a purchase.
    custom = client.put("/api/identity/outfit", headers=hdrs(user), json={"items": [
        {"slot": "necklace", "source": "velaris", "item_id": "velaris:ring:yellow gold:diamond:round",
         "name": "diamond ring"}]})
    assert custom.status_code == 200, custom.text


def test_purchased_piece_appears_in_wardrobe_projection(client: TestClient, monkeypatch):
    user = "velaris-ward-1"
    buy = client.post("/api/velaris/catalogue/velaris-ruby-necklace/purchase",
                      headers={**hdrs(user), "Idempotency-Key": "ward-buy-1"})
    assert buy.status_code == 200, buy.text

    class FakeWya:
        async def get_wardrobe(self, token):
            return []

    monkeypatch.setattr("app.routes.wardrobe.get_wya_service", lambda: FakeWya())
    monkeypatch.setattr("app.routes.wardrobe.get_wya_token", lambda uid: "tok", raising=True)
    res = client.get("/api/wardrobe", headers=hdrs(user))
    assert res.status_code == 200, res.text
    items = {i["item_id"]: i for i in res.json()["items"]}
    row = items["mall:velaris-ruby-necklace"]
    assert row["category"] == "necklace"
    assert row["metal"] == "rose gold" and row["gemstone"] == "ruby"
    assert row["slot"] == "necklace"


# ── WYA wardrobe management ───────────────────────────────────────────────────

class FakeWardrobeWya:
    def __init__(self):
        self.updated = []
        self.deleted = []
        self.worn = []

    async def update_wardrobe_item(self, token, item_id, fields):
        self.updated.append((item_id, fields))
        return {"success": True}

    async def delete_wardrobe_item(self, token, item_id):
        self.deleted.append(item_id)
        return {"success": True}

    async def record_wear(self, token, item_id, payload=None):
        self.worn.append((item_id, payload))
        return {"success": True}


def _patch_wya(monkeypatch, fake):
    monkeypatch.setattr("app.routes.wardrobe.get_wya_service", lambda: fake)
    monkeypatch.setattr("app.routes.wardrobe.get_wya_token", lambda uid: "tok", raising=True)


def test_wardrobe_item_update_delete_wear_passthrough(client: TestClient, monkeypatch):
    fake = FakeWardrobeWya()
    _patch_wya(monkeypatch, fake)
    user = "wya-mgmt-1"
    upd = client.put("/api/wardrobe/items/g-42", headers=hdrs(user),
                     json={"category": "dress", "fabric": "silk"})
    assert upd.status_code == 200, upd.text
    assert fake.updated == [("g-42", {"category": "dress", "fabric": "silk"})]
    wear = client.post("/api/wardrobe/items/g-42/wear", headers=hdrs(user), json={"occasion": "evening"})
    assert wear.status_code == 200
    assert fake.worn == [("g-42", {"occasion": "evening"})]
    dele = client.delete("/api/wardrobe/items/g-42", headers=hdrs(user))
    assert dele.status_code == 200
    assert fake.deleted == ["g-42"]


def test_wardrobe_item_mutations_reject_projection_ids_and_empty(client: TestClient, monkeypatch):
    fake = FakeWardrobeWya()
    _patch_wya(monkeypatch, fake)
    user = "wya-mgmt-2"
    assert client.delete("/api/wardrobe/items/mall:velaris-gold-band", headers=hdrs(user)).status_code == 422
    assert client.put("/api/wardrobe/items/g-1", headers=hdrs(user), json={}).status_code == 422
    assert fake.deleted == [] and fake.updated == []


# ── Reliable scan-add ─────────────────────────────────────────────────────────

class FakeScanWya:
    def __init__(self, classification):
        self.classification = classification
        self.added = []

    async def scan_fabric(self, token, image):
        return self.classification

    async def add_wardrobe_item(self, token, fields):
        self.added.append(fields)
        return {"item_id": "wya-new", **fields}


def _patch_scan(monkeypatch, fake):
    monkeypatch.setattr("app.services.wya_service.get_wya_service", lambda: fake)
    monkeypatch.setattr("app.game.engine.get_wya_token", lambda uid: "tok", raising=True)


def test_scan_add_normalises_category_and_passes_photo(client: TestClient, monkeypatch):
    fake = FakeScanWya({"category": "Blouse", "color": "#E9DCC6", "fabric": "linen"})
    _patch_scan(monkeypatch, fake)
    user = "scan-rel-1"
    ensure_account(user)
    res = client.post("/api/game/wardrobe/scan-add",
                      json={"image": "data:image/png;base64,iVBORw0KGgo="}, headers=hdrs(user))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["normalised_category"] == "top"
    assert body["needs_review"] is False
    assert fake.added[0]["category"] == "top"
    assert fake.added[0]["image_url"].startswith("data:image/png;base64,")


def test_scan_add_unknown_category_flags_needs_review(client: TestClient, monkeypatch):
    fake = FakeScanWya({"category": "hoverboard", "color": "", "fabric": ""})
    _patch_scan(monkeypatch, fake)
    user = "scan-rel-2"
    ensure_account(user)
    res = client.post("/api/game/wardrobe/scan-add",
                      json={"image": "data:image/jpeg;base64,AAAA"}, headers=hdrs(user))
    assert res.status_code == 200, res.text
    assert res.json()["needs_review"] is True


def test_scan_add_rejects_non_photo_and_oversized(client: TestClient, monkeypatch):
    fake = FakeScanWya({"category": "top"})
    _patch_scan(monkeypatch, fake)
    user = "scan-rel-3"
    ensure_account(user)
    html = client.post("/api/game/wardrobe/scan-add",
                       json={"image": "data:text/html;base64,PHNjcmlwdD4="}, headers=hdrs(user))
    assert html.status_code == 422
    junk = client.post("/api/game/wardrobe/scan-add",
                       json={"image": "not-a-data-url"}, headers=hdrs(user))
    assert junk.status_code == 422
    assert fake.added == []


# ── TryOn fit report ──────────────────────────────────────────────────────────

def test_fit_report_sizes_ease_and_fabric(client: TestClient):
    user = "fit-1"
    res = client.post("/api/tryon/fit", headers=hdrs(user), json={
        "garment": {"category": "dress", "fabric": "silk", "size": "M"},
        "avatar": {"build": 1.0},
        "ease_preference": "regular",
    })
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "local-deterministic"
    assert body["physically_accurate_fit"] is False
    assert body["garment_cm"]["bust"] == 96.0
    assert body["body_cm"]["bust"] == 88.0
    assert body["ease_cm"]["bust"] == 8.0
    assert body["verdict"] == "regular"
    assert body["fabric"]["fabric"] == "silk"
    assert body["cloth"]["bendingStiffness"] == 0.08


def test_fit_report_tight_size_warns_and_suggests(client: TestClient):
    user = "fit-2"
    res = client.post("/api/tryon/fit", headers=hdrs(user), json={
        "garment": {"category": "top", "fabric": "denim", "size": "XS"},
        "avatar": {"build": 1.2},
        "ease_preference": "relaxed",
    })
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["verdict"] == "tight"
    assert body["ease_cm"]["bust"] < 2.0
    assert body["warnings"]
    assert body["suggested_size"] in ("L", "XL")
    assert body["fabric"]["fabric"] == "denim"
    assert body["cloth"]["bendingStiffness"] == 0.5


def test_fit_report_uses_garment_measurements_and_labels_estimate(client: TestClient):
    user = "fit-meas"
    res = client.post("/api/tryon/fit", headers=hdrs(user), json={
        "garment": {"category": "bottom", "fabric": "denim", "size": "M",
                    "measurements_cm": {"bust": 200, "waist": 76, "hip": 98}},
        "avatar": {"measurements_cm": {"bust": 90, "waist": 74, "hip": 96}},
    })
    assert res.status_code == 200, res.text
    body = res.json()
    # Explicit measurements on both sides beat chart/build estimates.
    assert body["measurements"] == {"body_source": "avatar-measurements", "garment_source": "garment-measurements"}
    assert body["garment_cm"]["waist"] == 76.0
    assert body["ease_cm"]["waist"] == 2.0
    assert body["primary_zones"] == ["waist", "hip"]
    assert body["estimate"] is True
    assert "Estimate" in body["note"]


def test_fit_report_uses_saved_body_profile_unless_request_overrides(client: TestClient):
    user = "fit-saved-body"
    saved = client.put("/api/fashion/body", headers=hdrs(user), json={
        "measurements_cm": {"bust": 91.5, "waist": 73.5, "hip": 99.5},
    })
    assert saved.status_code == 200, saved.text
    res = client.post("/api/tryon/fit", headers=hdrs(user), json={
        "garment": {"category": "top", "fabric": "linen", "size": "M"},
        "avatar": {"build": 1.0},
    })
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["measurements"]["body_source"] == "avatar-measurements"
    assert body["body_cm"]["bust"] == 91.5
    assert body["body_cm"]["waist"] == 73.5
    assert body["body_cm"]["hip"] == 99.5

    explicit = client.post("/api/tryon/fit", headers=hdrs(user), json={
        "garment": {"category": "top", "fabric": "linen", "size": "M"},
        "avatar": {"measurements_cm": {"bust": 85, "waist": 68, "hip": 90}},
    }).json()
    assert explicit["body_cm"]["bust"] == 85.0


def test_fit_report_bottom_size_depends_on_waist_not_bust(client: TestClient):
    user = "fit-bottom"
    res = client.post("/api/tryon/fit", headers=hdrs(user), json={
        "garment": {"category": "bottom", "fabric": "cotton", "size": "XS"},
        "avatar": {"build": 1.0},
        "ease_preference": "regular",
    })
    assert res.status_code == 200, res.text
    body = res.json()
    # XS waist 66 vs body 74 → negative ease → tight, suggested upsized on waist.
    assert body["verdict"] == "tight"
    assert body["zone_verdicts"]["waist"] == "tight"
    assert body["suggested_size"] in ("S", "M")


def test_fit_report_defaults_unknown_fabric_and_size(client: TestClient):
    user = "fit-3"
    res = client.post("/api/tryon/fit", headers=hdrs(user), json={
        "garment": {"category": "top", "fabric": "mystery-fibre", "size": "XXL"},
    })
    assert res.status_code == 200
    body = res.json()
    assert body["size"] == "M"
    assert body["fabric"]["fabric"] == "cotton"


def test_mall_loader_preserves_velaris_fields():
    product = mall.PRODUCTS["velaris-emerald-bracelet"]
    assert product["slot"] == "bracelet"
    assert product["metal"] == "yellow gold"
    assert product["carat"] == 1.5
    assert mall.PRODUCTS["mall-denim-0"].get("slot") is None


def test_gateway_owned_item_requires_purchase_and_appearance_reports_it(client: TestClient):
    user = "mall-wear-guard-1"
    item = {"slot": "bag", "source": "custom", "item_id": "mall:mall-bags-0",
            "name": "Canvas Tote", "category": "bag"}
    blocked = client.put("/api/identity/outfit", headers=hdrs(user), json={"items": [item]})
    assert blocked.status_code == 409, blocked.text
    assert "item-not-owned" in blocked.text

    buy = client.post(
        "/api/mall/purchase", headers=hdrs(user),
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]},
    )
    assert buy.status_code == 200, buy.text

    ok = client.put("/api/identity/outfit", headers=hdrs(user), json={"items": [item]})
    assert ok.status_code == 200, ok.text

    spec = client.get("/api/identity/appearance", headers=hdrs(user)).json()
    assert spec["saved"] is True
    bag = spec["slots"]["bag"]
    assert bag["attachment"] == "hand"
    assert bag["ownership"] == "gateway"
    assert bag["owned"] is True


def test_wardrobe_serves_durable_ownership_when_wya_is_down(client: TestClient, monkeypatch):
    user = "mall-offline-1"
    buy = client.post(
        "/api/mall/purchase", headers=hdrs(user),
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]},
    )
    assert buy.status_code == 200, buy.text

    class DownWya:
        async def get_wardrobe(self, token):
            raise RuntimeError("wya offline")

    monkeypatch.setattr("app.routes.wardrobe.get_wya_service", lambda: DownWya())
    monkeypatch.setattr("app.routes.wardrobe.get_wya_token", lambda uid: "tok", raising=True)
    res = client.get("/api/wardrobe", headers=hdrs(user))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["wya_available"] is False
    assert any(item["item_id"] == "mall:mall-bags-0" for item in body["items"])


def test_wardrobe_still_requires_linking_when_wya_is_not_connected(client: TestClient, monkeypatch):
    from fastapi import HTTPException

    user = "mall-no-wya-1"

    async def unlinked(user_id, fn):
        raise HTTPException(status_code=424, detail="WYA account is not linked")

    monkeypatch.setattr("app.routes.wardrobe._wya_call", unlinked)
    res = client.get("/api/wardrobe", headers=hdrs(user))
    assert res.status_code == 424, res.text


def test_wardrobe_browse_syncs_wya_items_into_unified_inventory(client: TestClient, monkeypatch):
    user = "wya-sync-api-1"
    wardrobe = [{"item_id": "wya-live-1", "name": "Live Blouse", "category": "top", "color": "ivory"}]

    class FakeWya:
        async def get_wardrobe(self, token):
            return list(wardrobe)

    monkeypatch.setattr("app.routes.wardrobe.get_wya_service", lambda: FakeWya())
    monkeypatch.setattr("app.routes.wardrobe.get_wya_token", lambda uid: "tok", raising=True)

    res = client.get("/api/wardrobe", headers=hdrs(user))
    assert res.status_code == 200, res.text
    owned = {row["item_id"]: row for row in client.get("/api/inventory", headers=hdrs(user)).json()["items"]}
    assert owned["wya-live-1"]["source"] == "wya"
    assert owned["wya-live-1"]["name"] == "Live Blouse"

    wardrobe.clear()
    res = client.get("/api/wardrobe", headers=hdrs(user))
    assert res.status_code == 200, res.text
    owned = {row["item_id"]: row for row in client.get("/api/inventory", headers=hdrs(user)).json()["items"]}
    assert "wya-live-1" not in owned


def test_wya_wear_mirrors_into_gateway_wear_log(client: TestClient, monkeypatch):
    user = "wear-mirror-1"

    class FakeWya:
        async def record_wear(self, token, item_id, payload=None):
            return {"item_id": item_id, "wear_count": 7}

    monkeypatch.setattr("app.routes.wardrobe.get_wya_service", lambda: FakeWya())
    monkeypatch.setattr("app.routes.wardrobe.get_wya_token", lambda uid: "tok", raising=True)

    first = client.post("/api/wardrobe/items/wya-tee-1/wear", headers=hdrs(user), json={})
    assert first.status_code == 200, first.text
    second = client.post("/api/wardrobe/items/wya-tee-1/wear", headers=hdrs(user), json={"occasion": "evening"})
    assert second.status_code == 200, second.text

    log = client.get("/api/identity/wear", headers=hdrs(user)).json()
    assert log["items"]["wya-tee-1"]["count"] == 2
    assert log["items"]["wya-tee-1"]["lastWornAt"]

    # Purchased projections still cannot be worn through the WYA path.
    rejected = client.post("/api/wardrobe/items/mall:mall-bags-0/wear", headers=hdrs(user), json={})
    assert rejected.status_code == 422, rejected.text
