"""Server-authoritative mall wallet: persistence, isolation and atomic checkout."""
from __future__ import annotations

import pytest
from app import auth, database, mall
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'mall.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def wallet(client: TestClient, user_id: str) -> dict:
    response = client.get("/api/mall/wallet", headers=headers(user_id))
    assert response.status_code == 200, response.text
    return response.json()["wallet"]


def test_wallet_starts_at_300_and_purchase_persists(isolated_client):
    client = isolated_client
    before = wallet(client, "mall-buyer")
    assert before["credits"] == 300
    assert before["stock"]["mall-bags-0"] == 4
    assert before["owned"] == {}

    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-buyer"),
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 2}]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["total"] == 280
    assert body["wallet"]["credits"] == 20
    assert body["wallet"]["stock"]["mall-bags-0"] == 2
    assert body["wallet"]["owned"]["mall-bags-0"] == 2

    after = wallet(client, "mall-buyer")
    assert after == body["wallet"]


def test_wallet_is_isolated_per_user(isolated_client):
    client = isolated_client
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-alice"),
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]},
    )
    assert response.status_code == 200, response.text

    alice = wallet(client, "mall-alice")
    bob = wallet(client, "mall-bob")
    assert alice["credits"] == 160
    assert alice["stock"]["mall-bags-0"] == 3
    assert bob["credits"] == 300
    assert bob["stock"]["mall-bags-0"] == 4
    assert bob["owned"] == {}


@pytest.mark.parametrize(
    "items, status, reason",
    [
        ([{"product_id": "mall-couture-0", "qty": 2}], 409, "insufficient-credits"),
        ([{"product_id": "mall-couture-1", "qty": 4}], 409, "out-of-stock"),
        ([{"product_id": "mall-sneak-0", "qty": 1}], 422, "unknown-product"),
        ([{"product_id": "no-such-item", "qty": 1}], 422, "unknown-product"),
        ([], 422, "empty"),
    ],
)
def test_failed_purchases_are_atomic(isolated_client, items, status, reason):
    client = isolated_client
    before = wallet(client, "mall-atomic")
    if reason == "insufficient-credits":
        # A fresh 300-credit wallet cannot afford every single-store cart;
        # drain it directly so the credit check itself is exercised.
        session = database.SessionLocal()
        try:
            row = session.query(database.MallWallets).filter_by(user_id="mall-atomic").one()
            row.credits = 100
            session.commit()
        finally:
            session.close()
        before = wallet(client, "mall-atomic")
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-atomic"),
        json={"store_id": "mall-bags" if items and items[0]["product_id"] == "mall-sneak-0" else "mall-couture", "items": items},
    )
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["reason"] == reason
    assert wallet(client, "mall-atomic") == before


def test_server_computes_prices_and_ignores_client_fields(isolated_client):
    client = isolated_client
    session = database.SessionLocal()
    try:
        row = session.query(database.MallWallets).filter_by(user_id="mall-price").first()
        if row is None:
            row = database.MallWallets(user_id="mall-price", credits=10000, currency="ORV", stock=dict(mall.INITIAL_STOCK), owned={}, version=0)
            session.add(row)
            session.flush()
            session.add(database.MallTransactions(
                user_id="mall-price", wallet_id=row.id, type="initial_allocation",
                amount=10000, balance_after=10000, currency="ORV",
                description="Test seed",
                created_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            ))
        else:
            row.credits = 10000
            row.version = int(row.version or 0) + 1
        session.commit()
    finally:
        session.close()
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-price"),
        json={
            "store_id": "mall-books",
            "items": [{"product_id": "mall-books-0", "qty": 2, "price": 0, "credits": 999999}],
            "credits": 999999,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 64
    assert body["wallet"]["credits"] == 9936


def test_purchase_requires_authentication(isolated_client):
    response = isolated_client.post(
        "/api/mall/purchase",
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]},
    )
    assert response.status_code in (401, 403)


def test_purchase_writes_an_append_only_ledger_and_order_snapshot(isolated_client):
    client = isolated_client
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-ledger"),
        json={
            "store_id": "mall-bags",
            "items": [{"product_id": "mall-bags-0", "qty": 2}],
            "idempotency_key": "ledger-key-1",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()

    ledger = client.get("/api/mall/transactions", headers=headers("mall-ledger"))
    assert ledger.status_code == 200, ledger.text
    ledger_body = ledger.json()
    assert ledger_body["pagination"]["total"] == 2
    purchase_entry, opening_entry = ledger_body["transactions"]
    assert purchase_entry["type"] == "purchase"
    assert purchase_entry["amount"] == -280
    assert purchase_entry["balance_after"] == 20
    assert purchase_entry["order_id"] == body["order_id"]
    assert opening_entry["type"] == "initial_allocation"
    assert opening_entry["amount"] == 300
    assert opening_entry["balance_after"] == 300

    purchases = client.get("/api/mall/purchases", headers=headers("mall-ledger"))
    assert purchases.status_code == 200, purchases.text
    purchase_body = purchases.json()
    assert purchase_body["pagination"]["total"] == 1
    order = purchase_body["purchases"][0]
    assert order["order_id"] == body["order_id"]
    assert order["store_id"] == "mall-bags"
    assert order["total"] == 280
    assert order["status"] == "completed"
    assert order["created_at"]
    assert order["lines"] == [{
        "product_id": "mall-bags-0",
        "name": "Leather tote",  # catalogue name snapshot, not a client label
        "unit_price": 140,
        "qty": 2,
        "line_total": 280,
    }]


def test_purchase_is_idempotent_per_user_and_key(isolated_client):
    client = isolated_client
    payload = {
        "store_id": "mall-bags",
        "items": [{"product_id": "mall-bags-0", "qty": 2}],
        "idempotency_key": "checkout-replay-1",
    }
    first = client.post("/api/mall/purchase", headers=headers("mall-replay"), json=payload)
    second = client.post("/api/mall/purchase", headers=headers("mall-replay"), json=payload)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    first_body, second_body = first.json(), second.json()
    assert first_body["replayed"] is False
    assert second_body["replayed"] is True
    assert second_body["order_id"] == first_body["order_id"]
    assert second_body["wallet"] == first_body["wallet"]

    changed = {**payload, "items": [{"product_id": "mall-bags-1", "qty": 1}]}
    replay = client.post("/api/mall/purchase", headers=headers("mall-replay"), json=changed)
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    assert replay.json()["order_id"] == first_body["order_id"]

    assert wallet(client, "mall-replay")["credits"] == 20
    ledger = client.get("/api/mall/transactions", headers=headers("mall-replay")).json()
    assert ledger["pagination"]["total"] == 2
    purchases = client.get("/api/mall/purchases", headers=headers("mall-replay")).json()
    assert purchases["pagination"]["total"] == 1

    # Idempotency keys are scoped to one user, never shared across accounts.
    other = client.post("/api/mall/purchase", headers=headers("mall-replay-other"), json=payload)
    assert other.status_code == 200, other.text
    assert other.json()["replayed"] is False
    assert other.json()["order_id"] != first_body["order_id"]
    assert wallet(client, "mall-replay-other")["credits"] == 20


def test_purchase_history_and_ledger_are_isolated_per_user(isolated_client):
    client = isolated_client
    for user_id, product_id in (("history-alice", "mall-bags-0"), ("history-bob", "mall-books-0")):
        response = client.post(
            "/api/mall/purchase",
            headers=headers(user_id),
            json={"store_id": product_id.rsplit("-", 1)[0], "items": [{"product_id": product_id, "qty": 1}]},
        )
        assert response.status_code == 200, response.text

    alice_orders = client.get("/api/mall/purchases", headers=headers("history-alice")).json()
    bob_orders = client.get("/api/mall/purchases", headers=headers("history-bob")).json()
    assert [line["product_id"] for order in alice_orders["purchases"] for line in order["lines"]] == ["mall-bags-0"]
    assert [line["product_id"] for order in bob_orders["purchases"] for line in order["lines"]] == ["mall-books-0"]

    alice_ledger = client.get("/api/mall/transactions", headers=headers("history-alice")).json()
    bob_ledger = client.get("/api/mall/transactions", headers=headers("history-bob")).json()
    assert all(entry["type"] != "purchase" or entry["amount"] < 0 for entry in alice_ledger["transactions"])
    assert alice_ledger["pagination"]["total"] == bob_ledger["pagination"]["total"] == 2


def test_history_requires_authentication(isolated_client):
    assert isolated_client.get("/api/mall/transactions").status_code in (401, 403)
    assert isolated_client.get("/api/mall/purchases").status_code in (401, 403)


def test_concurrent_purchases_cannot_oversell_or_overdraw(isolated_client):
    from concurrent.futures import ThreadPoolExecutor

    client = isolated_client
    assert wallet(client, "mall-race")["stock"]["mall-bags-0"] == 4
    db = database.SessionLocal()
    try:
        row = db.query(database.MallWallets).filter_by(user_id="mall-race").one()
        row.credits = 600
        db.commit()
    finally:
        db.close()

    def buy():
        db = database.SessionLocal()
        try:
            return mall.purchase(
                db,
                "mall-race",
                "mall-bags",
                [{"product_id": "mall-bags-0", "qty": 3}],
            )
        except mall.MallError as error:
            return error
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result() for future in [pool.submit(buy), pool.submit(buy)]]

    successes = [result for result in results if isinstance(result, dict)]
    failures = [result for result in results if isinstance(result, mall.MallError)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0].status_code == 409
    after = wallet(client, "mall-race")
    assert after["credits"] == 180
    assert after["stock"]["mall-bags-0"] == 1
    assert after["owned"]["mall-bags-0"] == 3
    assert client.get("/api/mall/purchases", headers=headers("mall-race")).json()["pagination"]["total"] == 1


def test_concurrent_replay_with_same_key_debits_once(isolated_client):
    from concurrent.futures import ThreadPoolExecutor

    client = isolated_client
    assert wallet(client, "mall-replay-race")["credits"] == 300

    def buy():
        db = database.SessionLocal()
        try:
            return mall.purchase(
                db,
                "mall-replay-race",
                "mall-bags",
                [{"product_id": "mall-bags-0", "qty": 1}],
                idempotency_key="same-concurrent-key",
            )
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result() for future in [pool.submit(buy), pool.submit(buy)]]

    assert {result["replayed"] for result in results} == {False, True}
    assert len({result["order_id"] for result in results}) == 1
    assert wallet(client, "mall-replay-race")["credits"] == 160
    purchases = client.get("/api/mall/purchases", headers=headers("mall-replay-race")).json()
    assert purchases["pagination"]["total"] == 1
    ledger = client.get("/api/mall/transactions", headers=headers("mall-replay-race")).json()
    assert [entry["type"] for entry in ledger["transactions"]].count("purchase") == 1


def test_existing_wallet_is_migrated_without_losing_balance(tmp_path, monkeypatch):
    import json

    from sqlalchemy import create_engine, inspect, text

    engine = create_engine(
        f"sqlite:///{tmp_path / 'legacy-mall.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE mall_wallets ("
            "id INTEGER PRIMARY KEY, user_id VARCHAR(255) NOT NULL UNIQUE, "
            "credits INTEGER NOT NULL, stock TEXT NOT NULL, owned TEXT NOT NULL, "
            "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL)"
        ))
        connection.execute(
            text("INSERT INTO mall_wallets (user_id, credits, stock, owned) VALUES (:u, :c, :s, :o)"),
            {
                "u": "legacy-mall-user",
                "c": 123,
                "s": json.dumps({"mall-bags-0": 2}),
                "o": json.dumps({"mall-bags-0": 1}),
            },
        )

    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True), raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()

    columns = {column["name"] for column in inspect(engine).get_columns("mall_wallets")}
    assert {"currency", "version"} <= columns
    session = database.SessionLocal()
    try:
        row = session.query(database.MallWallets).filter_by(user_id="legacy-mall-user").one()
        assert row.credits == 123
        assert row.stock == {"mall-bags-0": 2}
        assert row.owned == {"mall-bags-0": 1}
        assert row.currency == "ORV"
        assert row.version == 0
        opening = session.query(database.MallTransactions).filter_by(user_id="legacy-mall-user").one()
        assert opening.type == "migration_opening_balance"
        assert opening.amount == 123
        assert opening.balance_after == 123
        legacy_wallet = mall.get_wallet(session, "legacy-mall-user")
        assert legacy_wallet["credits"] == 123
        assert legacy_wallet["stock"]["mall-bags-0"] == 2
        assert legacy_wallet["owned"] == {"mall-bags-0": 1}
    finally:
        session.close()
        engine.dispose()


def test_wallet_reads_do_not_duplicate_the_initial_ledger(isolated_client):
    client = isolated_client
    for _ in range(3):
        assert wallet(client, "mall-idempotent-read")["credits"] == 300
    ledger = client.get("/api/mall/transactions", headers=headers("mall-idempotent-read")).json()
    assert ledger["pagination"]["total"] == 1
    assert ledger["transactions"][0]["type"] == "initial_allocation"


def test_failed_purchase_does_not_write_an_order_or_ledger_entry(isolated_client):
    client = isolated_client
    wallet(client, "mall-audit-atomic")
    # Drain directly (no ledger/order writes) so the couture cart below
    # fails on credits, as it did when wallets opened at 500.
    session = database.SessionLocal()
    try:
        row = session.query(database.MallWallets).filter_by(user_id="mall-audit-atomic").one()
        row.credits = 100
        session.commit()
    finally:
        session.close()
    before_ledger = client.get("/api/mall/transactions", headers=headers("mall-audit-atomic")).json()
    before_orders = client.get("/api/mall/purchases", headers=headers("mall-audit-atomic")).json()
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-audit-atomic"),
        json={
            "store_id": "mall-couture",
            "items": [{"product_id": "mall-couture-0", "qty": 2}],
            "idempotency_key": "failed-audit-key",
        },
    )
    assert response.status_code == 409, response.text
    after_ledger = client.get("/api/mall/transactions", headers=headers("mall-audit-atomic")).json()
    after_orders = client.get("/api/mall/purchases", headers=headers("mall-audit-atomic")).json()
    assert after_ledger == before_ledger
    assert after_orders == before_orders


def test_history_pagination_reports_more_without_crossing_users(isolated_client):
    client = isolated_client
    purchases = [
        ("mall-bags", "mall-bags-0"),
        ("mall-books", "mall-books-0"),
        ("mall-sneak", "mall-sneak-0"),
    ]
    for index, (store_id, product_id) in enumerate(purchases):
        response = client.post(
            "/api/mall/purchase",
            headers=headers("mall-pages"),
            json={"store_id": store_id, "items": [{"product_id": product_id, "qty": 1}], "idempotency_key": f"page-{index}"},
        )
        assert response.status_code == 200, response.text

    first = client.get("/api/mall/purchases?limit=1&offset=0", headers=headers("mall-pages")).json()
    last = client.get("/api/mall/purchases?limit=1&offset=2", headers=headers("mall-pages")).json()
    assert first["pagination"] == {"limit": 1, "offset": 0, "total": 3, "has_more": True}
    assert last["pagination"] == {"limit": 1, "offset": 2, "total": 3, "has_more": False}
    assert first["purchases"][0]["order_id"] != last["purchases"][0]["order_id"]

    ledger = client.get("/api/mall/transactions?limit=2&offset=0", headers=headers("mall-pages")).json()
    assert ledger["pagination"] == {"limit": 2, "offset": 0, "total": 4, "has_more": True}


def test_idempotency_key_is_bounded_and_blank_keys_are_independent(isolated_client):
    client = isolated_client
    too_long = client.post(
        "/api/mall/purchase",
        headers=headers("mall-key-validation"),
        json={
            "store_id": "mall-bags",
            "items": [{"product_id": "mall-bags-0", "qty": 1}],
            "idempotency_key": "x" * 129,
        },
    )
    assert too_long.status_code == 422, too_long.text
    assert wallet(client, "mall-key-validation")["credits"] == 300

    for _ in range(2):
        response = client.post(
            "/api/mall/purchase",
            headers=headers("mall-key-validation"),
            json={
                "store_id": "mall-bags",
                "items": [{"product_id": "mall-bags-1", "qty": 1}],
                "idempotency_key": "   ",
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["replayed"] is False
    purchases = client.get("/api/mall/purchases", headers=headers("mall-key-validation")).json()
    assert purchases["pagination"]["total"] == 2


def test_idempotency_key_can_be_sent_as_a_header(isolated_client):
    client = isolated_client
    headers_for_user = {**headers("mall-header-key"), "Idempotency-Key": "header-replay-key"}
    payload = {"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]}
    first = client.post("/api/mall/purchase", headers=headers_for_user, json=payload)
    second = client.post("/api/mall/purchase", headers=headers_for_user, json=payload)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["replayed"] is False
    assert second.json()["replayed"] is True
    assert first.json()["order_id"] == second.json()["order_id"]
    assert wallet(client, "mall-header-key")["credits"] == 160
