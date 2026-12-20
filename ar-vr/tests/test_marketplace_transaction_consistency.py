"""Regression tests for marketplace purchase/refund transactional consistency.

Covers:
- a failure in the ownership step (inventory mirror) rolls back the whole
  purchase (no wallet transfer, no purchase row, no ownership, no count bump);
- an approved refund restores buyer credits and revokes ownership exactly once;
- replaying a purchase (or a crash where the transfer exists but the purchase
  row does not) never double-charges or double-records.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy
from app import auth, creation_studio, database, mall
from app.services import inventory_service
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

SCENE = {
    "theme": "coastal",
    "lighting": {"preset": "evening", "intensity": 1.2},
    "objects": [
        {
            "asset_id": "sofa-modern",
            "position": {"x": 1, "y": 0, "z": 2},
            "rotation": {"x": 0, "y": 90, "z": 0},
            "scale": {"x": 1, "y": 1, "z": 1},
            "color": "#aabbcc",
        }
    ],
}


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'txn.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    # Keep raise_server_exceptions off so injected failures surface as 500s.
    client = TestClient(app, raise_server_exceptions=False)
    yield client
    client.close()
    engine.dispose()


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def credits(client, headers) -> int:
    return client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]


def _listed_creation(client, seller_headers, price: int = 25) -> tuple[str, str, str]:
    creation = client.post(
        "/api/creations",
        headers=seller_headers,
        json={
            "kind": "environment",
            "title": "Harbour studio",
            "description": "A calm studio",
            "data": SCENE,
            "visibility": "private",
        },
    ).json()
    creation_id = creation["creation_id"]
    listing = client.post(
        "/api/marketplace/listings",
        headers=seller_headers,
        json={"creation_id": creation_id, "category": "home-designs", "price_credits": price},
    )
    assert listing.status_code == 201, listing.text
    listing_id = listing.json()["listing_id"]
    approved = client.post(
        f"/api/marketplace/listings/{listing_id}/moderate",
        headers=auth_headers("txn-admin"),
        json={"decision": "approve", "reason": "Looks good"},
    )
    assert approved.status_code == 200, approved.text
    return creation_id, listing_id, creation_id


def _purchase(client, buyer_headers, listing_id: str) -> dict:
    res = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer_headers)
    assert res.status_code == 200, res.text
    return res.json()


def _fresh_session():
    return database.SessionLocal()


def test_purchase_ownership_failure_rolls_back_everything(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller_headers = auth_headers("txn-seller")
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    before_buyer = credits(isolated_client, buyer_headers)
    before_seller = credits(isolated_client, seller_headers)

    def boom(db, user_id, purchase, listing):
        raise RuntimeError("ownership boom")

    monkeypatch.setattr(inventory_service, "record_marketplace_purchase", boom)

    res = isolated_client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer_headers)
    assert res.status_code == 500, res.text

    # The transfer was rolled back: balances are unchanged.
    assert credits(isolated_client, buyer_headers) == before_buyer
    assert credits(isolated_client, seller_headers) == before_seller

    session = _fresh_session()
    try:
        assert session.query(database.MarketplacePurchases).filter_by(listing_id=listing_id).count() == 0
        assert session.query(database.OwnedItems).filter_by(
            user_id=buyer, item_id=f"creation:{creation_id}"
        ).count() == 0
        listing = session.query(database.MarketplaceListings).filter_by(listing_id=listing_id).one()
        assert int(listing.purchase_count or 0) == 0
        assert session.query(database.MallTransactions).filter_by(
            user_id=buyer, type="marketplace_purchase"
        ).count() == 0
    finally:
        session.close()


def test_refund_restores_credits_and_revokes_ownership_once(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller_headers = auth_headers("txn-seller")
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    buyer_before = credits(isolated_client, buyer_headers)
    seller_before = credits(isolated_client, seller_headers)
    purchase = _purchase(isolated_client, buyer_headers, listing_id)
    purchase_id = purchase["purchase_id"]
    assert credits(isolated_client, buyer_headers) == buyer_before - 25

    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund",
        headers=buyer_headers,
        json={"reason": "Not what I expected"},
    )
    assert requested.status_code == 200, requested.text
    refund_id = requested.json()["refund_id"]

    revokes: list[tuple[str, str]] = []
    original_revoke = inventory_service.revoke_marketplace_purchase

    def spy_revoke(db, user_id, creation_id):
        revokes.append((user_id, creation_id))
        return original_revoke(db, user_id, creation_id)

    monkeypatch.setattr(inventory_service, "revoke_marketplace_purchase", spy_revoke)

    resolved = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("txn-admin"),
        json={"decision": "approve", "reason": "Approved"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "approved"

    # Credits are back where they started.
    assert credits(isolated_client, buyer_headers) == buyer_before
    assert credits(isolated_client, seller_headers) == seller_before

    # Ownership was revoked exactly once, and the records were settled.
    assert revokes == [(buyer, creation_id)]
    assert isolated_client.get("/api/marketplace/owned", headers=buyer_headers).json()["owned"] == []
    inventory = isolated_client.get("/api/inventory", headers=buyer_headers).json()["items"]
    assert not any(item["item_id"] == f"creation:{creation_id}" for item in inventory)
    assert isolated_client.get(f"/api/creations/{creation_id}", headers=buyer_headers).status_code == 403

    session = _fresh_session()
    try:
        assert session.query(database.MarketplacePurchases).filter_by(purchase_id=purchase_id).count() == 0
        refund_row = session.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).one()
        assert refund_row.status == "approved"
        assert refund_row.refund_transaction_id is not None
        listing = session.query(database.MarketplaceListings).filter_by(listing_id=listing_id).one()
        assert int(listing.purchase_count or 0) == 0
    finally:
        session.close()


def test_replay_purchase_does_not_double_charge(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller_headers = auth_headers("txn-seller")
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    buyer_before = credits(isolated_client, buyer_headers)
    seller_before = credits(isolated_client, seller_headers)

    _purchase(isolated_client, buyer_headers, listing_id)
    assert credits(isolated_client, buyer_headers) == buyer_before - 25
    assert credits(isolated_client, seller_headers) == seller_before + 25

    # Retrying the same purchase is rejected and changes nothing.
    retry = isolated_client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer_headers)
    assert retry.status_code == 409, retry.text
    assert credits(isolated_client, buyer_headers) == buyer_before - 25
    assert credits(isolated_client, seller_headers) == seller_before + 25

    session = _fresh_session()
    try:
        assert session.query(database.MarketplacePurchases).filter_by(
            listing_id=listing_id, buyer_id=buyer
        ).count() == 1
        assert session.query(database.OwnedItems).filter_by(
            user_id=buyer, item_id=f"creation:{creation_id}"
        ).count() == 1
        listing = session.query(database.MarketplaceListings).filter_by(listing_id=listing_id).one()
        assert int(listing.purchase_count or 0) == 1
        idem = f"marketplace:{listing_id}:{buyer}:0"
        assert session.query(database.MallTransactions).filter_by(
            user_id=buyer, idempotency_key=idem
        ).count() == 1
        assert session.query(database.MallTransactions).filter_by(
            user_id="txn-seller", idempotency_key=f"{idem}:recv"
        ).count() == 1
    finally:
        session.close()


def test_purchase_recovery_after_transfer_crash(isolated_client, monkeypatch):
    """A committed transfer without the purchase row is completed, not re-charged."""
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller = "txn-seller"
    seller_headers = auth_headers(seller)
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    buyer_before = credits(isolated_client, buyer_headers)
    seller_before = credits(isolated_client, seller_headers)

    idem = f"marketplace:{listing_id}:{buyer}:0"
    session = _fresh_session()
    try:
        mall.get_wallet(session, buyer)
        mall.get_wallet(session, "txn-seller")
        transfer = mall.transfer_credits(
            session,
            sender_id=buyer,
            receiver_id="txn-seller",
            amount=25,
            kind="marketplace_purchase",
            description=f"ORVYNE marketplace purchase {listing_id}",
            idempotency_key=idem,
            details={"listing_id": listing_id, "creation_id": creation_id},
            commit=True,
        )
        tx_id = transfer["transaction_id"]
    finally:
        session.close()

    purchase = _purchase(isolated_client, buyer_headers, listing_id)
    assert purchase["purchase_id"]

    # Still only one charge: the crashed attempt's transfer is reused.
    assert credits(isolated_client, buyer_headers) == buyer_before - 25
    assert credits(isolated_client, seller_headers) == seller_before + 25

    session = _fresh_session()
    try:
        rows = session.query(database.MarketplacePurchases).filter_by(
            listing_id=listing_id, buyer_id=buyer
        ).all()
        assert len(rows) == 1
        assert rows[0].transaction_id == tx_id
        assert session.query(database.OwnedItems).filter_by(
            user_id=buyer, item_id=f"creation:{creation_id}"
        ).count() == 1
        listing = session.query(database.MarketplaceListings).filter_by(listing_id=listing_id).one()
        assert int(listing.purchase_count or 0) == 1
        assert session.query(database.MallTransactions).filter_by(
            user_id=buyer, idempotency_key=idem
        ).count() == 1
    finally:
        session.close()


def test_refund_recovery_when_purchase_record_missing(isolated_client, monkeypatch):
    """Crash recovery: the refund transfer exists but the purchase row is gone."""
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller = "txn-seller"
    seller_headers = auth_headers(seller)
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    buyer_before = credits(isolated_client, buyer_headers)
    seller_before = credits(isolated_client, seller_headers)
    purchase = _purchase(isolated_client, buyer_headers, listing_id)
    purchase_id = purchase["purchase_id"]

    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund",
        headers=buyer_headers,
        json={"reason": "crash"},
    )
    assert requested.status_code == 200, requested.text
    refund_id = requested.json()["refund_id"]

    # Simulate the crash: purchase row lost, refund transfer already committed.
    session = _fresh_session()
    try:
        session.query(database.MarketplacePurchases).filter_by(purchase_id=purchase_id).delete()
        session.commit()
        mall.get_wallet(session, buyer)
        mall.get_wallet(session, "txn-seller")
        refund_key = f"marketplace-refund:{purchase_id}"
        mall.transfer_credits(
            session,
            sender_id=seller,
            receiver_id=buyer,
            amount=25,
            kind="marketplace_refund",
            description=f"ORVYNE marketplace refund {listing_id}",
            idempotency_key=refund_key,
            details={"listing_id": listing_id, "creation_id": creation_id, "refund_id": refund_id},
            commit=True,
        )
    finally:
        session.close()

    revokes: list[tuple[str, str]] = []
    original_revoke = inventory_service.revoke_marketplace_purchase

    def spy_revoke(db, user_id, creation_id):
        revokes.append((user_id, creation_id))
        return original_revoke(db, user_id, creation_id)

    monkeypatch.setattr(inventory_service, "revoke_marketplace_purchase", spy_revoke)

    resolved = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("txn-admin"),
        json={"decision": "approve"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "approved"

    assert credits(isolated_client, buyer_headers) == buyer_before
    assert credits(isolated_client, seller_headers) == seller_before
    assert revokes == [(buyer, creation_id)]

    inventory = isolated_client.get("/api/inventory", headers=buyer_headers).json()["items"]
    assert not any(item["item_id"] == f"creation:{creation_id}" for item in inventory)

    session = _fresh_session()
    try:
        refund_row = session.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).one()
        assert refund_row.status == "approved"
        assert refund_row.refund_transaction_id is not None
    finally:
        session.close()


def test_refund_of_already_refunded_purchase_is_rejected(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller_headers = auth_headers("txn-seller")
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    purchase = _purchase(isolated_client, buyer_headers, listing_id)
    purchase_id = purchase["purchase_id"]

    # Open and approve a refund for this purchase.
    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund",
        headers=buyer_headers,
        json={"reason": "not happy"},
    )
    assert requested.status_code == 200, requested.text
    refund_id = requested.json()["refund_id"]
    resolved = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("txn-admin"),
        json={"decision": "approve"},
    )
    assert resolved.status_code == 200, resolved.text

    # The purchase no longer exists, so a new refund request is rejected.
    second = isolated_client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund",
        headers=buyer_headers,
        json={"reason": "again"},
    )
    assert second.status_code == 404
    # Resolving the same refund again is refused.
    again = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("txn-admin"),
        json={"decision": "approve"},
    )
    assert again.status_code == 409


def test_purchase_transfer_failure_rolls_back_everything(isolated_client, monkeypatch):
    """A failure in the credit transfer also rolls back the whole purchase."""
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller_headers = auth_headers("txn-seller")
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    before_buyer = credits(isolated_client, buyer_headers)
    before_seller = credits(isolated_client, seller_headers)

    def boom(*args, **kwargs):
        raise RuntimeError("transfer boom")

    monkeypatch.setattr(mall, "transfer_credits", boom)

    res = isolated_client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer_headers)
    assert res.status_code == 500, res.text

    assert credits(isolated_client, buyer_headers) == before_buyer
    assert credits(isolated_client, seller_headers) == before_seller

    session = _fresh_session()
    try:
        assert session.query(database.MarketplacePurchases).filter_by(listing_id=listing_id).count() == 0
        assert session.query(database.OwnedItems).filter_by(
            user_id=buyer, item_id=f"creation:{creation_id}"
        ).count() == 0
        listing = session.query(database.MarketplaceListings).filter_by(listing_id=listing_id).one()
        assert int(listing.purchase_count or 0) == 0
        assert session.query(database.MallTransactions).filter_by(
            user_id=buyer, type="marketplace_purchase"
        ).count() == 0
    finally:
        session.close()


def test_refund_revoke_failure_leaves_refund_pending(isolated_client, monkeypatch):
    """A failure while revoking ownership rolls back the whole refund."""
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller_headers = auth_headers("txn-seller")
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    buyer_before = credits(isolated_client, buyer_headers)
    seller_before = credits(isolated_client, seller_headers)
    purchase = _purchase(isolated_client, buyer_headers, listing_id)
    purchase_id = purchase["purchase_id"]
    assert credits(isolated_client, buyer_headers) == buyer_before - 25

    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund",
        headers=buyer_headers,
        json={"reason": "Not what I expected"},
    )
    assert requested.status_code == 200, requested.text
    refund_id = requested.json()["refund_id"]

    original_revoke = inventory_service.revoke_marketplace_purchase

    def boom(*args, **kwargs):
        raise RuntimeError("revoke boom")

    monkeypatch.setattr(inventory_service, "revoke_marketplace_purchase", boom)

    resolved = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("txn-admin"),
        json={"decision": "approve"},
    )
    assert resolved.status_code == 500, resolved.text

    # Nothing moved: the buyer keeps the purchase credits and ownership remains.
    assert credits(isolated_client, buyer_headers) == buyer_before - 25
    assert credits(isolated_client, seller_headers) == seller_before + 25
    inventory = isolated_client.get("/api/inventory", headers=buyer_headers).json()["items"]
    assert any(item["item_id"] == f"creation:{creation_id}" for item in inventory)
    session = _fresh_session()
    try:
        refund_row = session.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).one()
        assert refund_row.status == "pending"
        assert session.query(database.MarketplacePurchases).filter_by(purchase_id=purchase_id).count() == 1
    finally:
        session.close()

    # After removing the fault the same refund resolves cleanly.
    monkeypatch.setattr(inventory_service, "revoke_marketplace_purchase", original_revoke)
    resolved = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("txn-admin"),
        json={"decision": "approve"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "approved"
    assert credits(isolated_client, buyer_headers) == buyer_before
    assert credits(isolated_client, seller_headers) == seller_before
    inventory = isolated_client.get("/api/inventory", headers=buyer_headers).json()["items"]
    assert not any(item["item_id"] == f"creation:{creation_id}" for item in inventory)


@pytest.mark.parametrize(
    ("under_test", "winner"),
    [("approve", "rejected"), ("reject", "approved")],
)
def test_concurrent_refund_resolution_settles_exactly_once(isolated_client, monkeypatch, under_test, winner):
    """A resolution that loses the race must not overwrite the winner.

    The competing admin resolves the same request right before the request
    under test takes the write lock; the loser must re-check the status under
    the lock and return 409 instead of applying a stale decision.
    """
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin,race-admin")
    seller_headers = auth_headers("race-seller")
    buyer = "race-buyer"
    buyer_headers = auth_headers(buyer)
    _, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    purchase = _purchase(isolated_client, buyer_headers, listing_id)
    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase['purchase_id']}/refund",
        headers=buyer_headers,
        json={"reason": "race"},
    )
    assert requested.status_code == 200, requested.text
    refund_id = requested.json()["refund_id"]

    real_begin = mall._begin_write_transaction
    fired = {"done": False}

    def racing_begin(db):
        if not fired["done"]:
            fired["done"] = True
            # Release the request's read snapshot, then let the other admin win.
            db.rollback()
            other = _fresh_session()
            try:
                row = other.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).one()
                row.status = winner
                row.resolved_by = "other-admin"
                other.commit()
            finally:
                other.close()
        real_begin(db)

    monkeypatch.setattr(mall, "_begin_write_transaction", racing_begin)

    resolved = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("race-admin"),
        json={"decision": under_test, "reason": "late"},
    )
    assert resolved.status_code == 409, resolved.text

    session = _fresh_session()
    try:
        row = session.query(database.MarketplaceRefunds).filter_by(refund_id=refund_id).one()
        assert row.status == winner, "the losing resolver must not overwrite the winner"
        assert row.resolved_by == "other-admin"
    finally:
        session.close()


def test_concurrent_purchases_of_the_same_listing_charge_and_own_once(isolated_client, monkeypatch):
    """Two purchases racing for the same buyer must settle as one purchase.

    The write transaction serializes the buyers, the idempotency key makes a
    replayed transfer resolve to the same ledger entry, and the ownership
    re-check after the transfer means exactly one debit, one purchase row and
    one ownership record survive the race.
    """
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "txn-admin")
    seller_headers = auth_headers("txn-seller")
    buyer = "txn-buyer"
    buyer_headers = auth_headers(buyer)
    _, listing_id, _ = _listed_creation(isolated_client, seller_headers, price=25)
    buyer_before = credits(isolated_client, buyer_headers)
    seller_before = credits(isolated_client, seller_headers)

    barrier = threading.Barrier(2)

    def buy() -> tuple:
        db = database.SessionLocal()
        try:
            barrier.wait(timeout=10)
            result = creation_studio.purchase_listing(db, buyer, listing_id)
            return ("ok", result["purchase_id"])
        except creation_studio.StudioError as error:
            return ("error", error.status_code)
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: buy(), range(2)))

    successes = [outcome for outcome in outcomes if outcome[0] == "ok"]
    errors = [outcome for outcome in outcomes if outcome[0] == "error"]
    assert successes, outcomes
    assert len({outcome[1] for outcome in successes}) == 1, "a replay resolves to the same purchase"
    assert all(outcome[1] == 409 for outcome in errors), errors

    assert credits(isolated_client, buyer_headers) == buyer_before - 25
    assert credits(isolated_client, seller_headers) == seller_before + 25
    session = _fresh_session()
    try:
        purchases = (
            session.query(database.MarketplacePurchases)
            .filter_by(listing_id=listing_id, buyer_id=buyer)
            .all()
        )
        assert len(purchases) == 1
        listing = session.query(database.MarketplaceListings).filter_by(listing_id=listing_id).one()
        assert int(listing.purchase_count or 0) == 1
    finally:
        session.close()
