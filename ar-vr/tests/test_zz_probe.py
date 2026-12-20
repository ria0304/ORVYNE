"""Temporary probes."""
from __future__ import annotations
import pytest
import sqlalchemy
from app import auth, database, mall
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

SCENE = {"theme": "coastal", "lighting": {"preset": "evening", "intensity": 1.2},
         "objects": [{"asset_id": "sofa-modern", "position": {"x":1,"y":0,"z":2}, "rotation": {"x":0,"y":90,"z":0}, "scale": {"x":1,"y":1,"z":1}, "color": "#aabbcc"}]}

@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(f"sqlite:///{tmp_path / 'probe.db'}", future=True, connect_args={"check_same_thread": False})
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app, raise_server_exceptions=False)
    yield client
    client.close()
    engine.dispose()

def auth_headers(user_id):
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}

def credits(client, headers):
    return client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]

def listed(client, seller_headers, price=25):
    creation = client.post("/api/creations", headers=seller_headers, json={"kind":"environment","title":"T","description":"D","data":SCENE,"visibility":"private"}).json()
    cid = creation["creation_id"]
    listing = client.post("/api/marketplace/listings", headers=seller_headers, json={"creation_id":cid,"category":"home-designs","price_credits":price})
    lid = listing.json()["listing_id"]
    r = client.post(f"/api/marketplace/listings/{lid}/moderate", headers=auth_headers("adm"), json={"decision":"approve"})
    return cid, lid

def test_probe_insufficient_balance(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "adm")
    seller_headers = auth_headers("s1")
    buyer = "b1"
    buyer_headers = auth_headers(buyer)
    cid, lid = listed(isolated_client, seller_headers)
    credits(isolated_client, buyer_headers)
    session = database.SessionLocal()
    w = session.query(database.MallWallets).filter_by(user_id=buyer).one()
    w.credits = 0
    session.commit()
    session.close()
    res = isolated_client.post(f"/api/marketplace/listings/{lid}/purchase", headers=buyer_headers)
    print("INSUFF RESULT:", res.status_code, res.text[:200])
    s = database.SessionLocal()
    print("purchases:", s.query(database.MarketplacePurchases).count())
    print("owned:", s.query(database.OwnedItems).count())
    print("buyer credits:", s.query(database.MallWallets).filter_by(user_id=buyer).one().credits)
    s.close()

def test_probe_refund_transfer_already_exists(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "adm")
    seller_headers = auth_headers("s1")
    buyer = "b1"
    buyer_headers = auth_headers(buyer)
    cid, lid = listed(isolated_client, seller_headers)
    res = isolated_client.post(f"/api/marketplace/listings/{lid}/purchase", headers=buyer_headers)
    purchase = res.json()
    pid = purchase["purchase_id"]
    req = isolated_client.post(f"/api/marketplace/purchases/{pid}/refund", headers=buyer_headers, json={"reason":"x"})
    rid = req.json()["refund_id"]
    # manually create the refund transfer
    session = database.SessionLocal()
    mall.get_wallet(session, buyer)
    mall.get_wallet(session, "s1")
    t = mall.transfer_credits(session, sender_id="s1", receiver_id=buyer, amount=25, kind="marketplace_refund",
                               description="refund", idempotency_key=f"marketplace-refund:{pid}", commit=True)
    session.close()
    res = isolated_client.post(f"/api/marketplace/refunds/{rid}/resolve", headers=auth_headers("adm"), json={"decision":"approve"})
    print("RESOLVE:", res.status_code, res.text[:300])
    s = database.SessionLocal()
    print("refund row:", [(r.status, r.refund_transaction_id) for r in s.query(database.MarketplaceRefunds).all()])
    print("purchases:", s.query(database.MarketplacePurchases).count())
    print("owned:", [(o.user_id, o.item_id) for o in s.query(database.OwnedItems).all()])
    lidrow = s.query(database.MarketplaceListings).filter_by(listing_id=lid).one()
    print("purchase_count:", lidrow.purchase_count)
    s.close()

def test_probe_reject_then_new_refund(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "adm")
    seller_headers = auth_headers("s1")
    buyer = "b1"
    buyer_headers = auth_headers(buyer)
    cid, lid = listed(isolated_client, seller_headers)
    res = isolated_client.post(f"/api/marketplace/listings/{lid}/purchase", headers=buyer_headers)
    purchase = res.json()
    pid = purchase["purchase_id"]
    req = isolated_client.post(f"/api/marketplace/purchases/{pid}/refund", headers=buyer_headers, json={"reason":"x"})
    rid = req.json()["refund_id"]
    r = isolated_client.post(f"/api/marketplace/refunds/{rid}/resolve", headers=auth_headers("adm"), json={"decision":"reject"})
    print("REJECT:", r.status_code)
    req2 = isolated_client.post(f"/api/marketplace/purchases/{pid}/refund", headers=buyer_headers, json={"reason":"y"})
    print("SECOND REFUND:", req2.status_code, req2.text[:120])
