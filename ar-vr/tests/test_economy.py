"""Economy tests for gifts, trades, daily/weekly claims, and admin adjustments."""

from fastapi.testclient import TestClient
from app import auth, database
from app.main import app
from auth_support import ensure_account
import jwt as _jwt
import time as _time


def _make_token(sub: str, ttl: int = 3600) -> str:
    """Create a fresh JWT at test time."""
    ensure_account(sub)
    from app import config as _config
    return _jwt.encode({"sub": sub, "exp": int(_time.time()) + ttl}, _config.INTEGRATION_JWT_SECRET, algorithm="HS256")


# Test client (no default auth)
client = TestClient(app)

# Auth client with JWT token
auth_token = _make_token("user-123")
auth_client = TestClient(app, headers={"Authorization": f"Bearer {auth_token}"})

# Second user token
user_token_2 = _make_token("user-456")
two_user_client = TestClient(app, headers={"Authorization": f"Bearer {user_token_2}"})


# ── Helper: set users as friends ───────────────────────────────────────────
def set_friends(db, a: str, b: str) -> None:
    """Mark two users as friends by adding a Friendship record."""
    from app import database as db_module
    # Ensure friendship is bidirectional-free (store with sorted IDs)
    ua, ub = (a, b) if a < b else (b, a)
    existing = db_module.Friendship.user_a_id == ua and db_module.Friendship.user_b_id == ub
    if not existing:
        db.add(db_module.Friendship(user_a_id=ua, user_b_id=ub))


# ── Gift/Trade Tests ──────────────────────────────────────────────────────

def test_gift_idempotency_key():
    """Sending the same idempotency key twice must not double-charge."""
    c = auth_client
    a = "user-alpha"
    b = "user-beta"
    ensure_account(a)
    ensure_account(b)

    # Set up friendship
    from app import database
    db = database.get_db_session()
    try:
        set_friends(db, a, b)
        db.commit()
    finally:
        db.close()

    # First gift of 5 credits
    resp = c.post(
        "/api/economy/gift",
        json={"receiver_user_id": b, "kind": "credits", "amount": 5, "idempotency_key": "key-1"},
    )
    assert resp.status_code == 200, f"First gift failed: {resp.status_code} {resp.text}"
    gift_id_1 = resp.json()["gift_id"]

    # Second gift with same idempotency key must be idempotent (same gift_id)
    resp2 = c.post(
        "/api/economy/gift",
        json={"receiver_user_id": b, "kind": "credits", "amount": 5, "idempotency_key": "key-1"},
    )
    assert resp2.status_code == 200, f"Second gift failed: {resp2.status_code} {resp2.text}"
    gift_id_2 = resp2.json()["gift_id"]
    assert gift_id_1 == gift_id_2, "Idempotency key did not return same gift_id"


def test_gift_insufficient_balance():
    """Gifting more credits than the sender has must fail."""
    c = auth_client
    a = "user-insufficient"
    b = "user-receiver"
    ensure_account(a)
    ensure_account(b)
    # Set up friendship
    from app import database
    db = database.get_db_session()
    try:
        set_friends(db, a, b)
        db.commit()
    finally:
        db.close()
    token_a = _make_token(a)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})

    # Set sender balance to 3
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(id=a).first()
        acct.balance = 3
        db.commit()
    finally:
        db.close()

    resp = client_a.post(
        "/api/economy/gift",
        json={"receiver_user_id": b, "kind": "credits", "amount": 10},
    )
    assert resp.status_code == 422, f"Expected 422 for insufficient balance, got {resp.status_code}"


def test_gift_to_self():
    """Gifting to oneself must be rejected."""
    c = auth_client
    a = "user-self"
    ensure_account(a)
    token_a = _make_token(a)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})

    resp = client_a.post(
        "/api/economy/gift",
        json={"receiver_user_id": a, "kind": "credits", "amount": 1},
    )
    assert resp.status_code == 403, f"Expected 403 for gift to self, got {resp.status_code}"


def test_gift_other_user_item():
    """Gifting an item that the sender does not own must fail."""
    c = auth_client
    a = "user-item-gifter"
    b = "user-item-receiver"
    ensure_account(a)
    ensure_account(b)
    # Do NOT set up friendship - sender doesn't own item
    token_a = _make_token(a)
    token_b = _make_token(b)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})

    resp = client_a.post(
        "/api/economy/gift",
        json={"receiver_user_id": b, "kind": "item", "product_id": "some-expensive-id"},
    )
    # Should fail - sender doesn't own the item (404) or gifts limited to friends (403)
    assert resp.status_code in (404, 422), f"Expected 404/422 for other user's item, got {resp.status_code}"


def test_trade_expired():
    """Accepting an expired trade must fail."""
    c = auth_client
    a = "user-trade-a"
    b = "user-trade-b"
    ensure_account(a)
    ensure_account(b)
    # Set up friendship for trade
    from app import database
    db = database.get_db_session()
    try:
        set_friends(db, a, b)
        db.commit()
    finally:
        db.close()
    token_a = _make_token(a)
    token_b = _make_token(b)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})
    client_b = TestClient(app, headers={"Authorization": f"Bearer {token_b}"})

    # Create a trade offer
    resp = client_a.post(
        "/api/economy/trades",
        json={"receiver_user_id": b, "offer_credits": 5, "request_credits": 0, "offer_items": [], "request_items": []},
    )
    assert resp.status_code == 200, f"Trade creation failed: {resp.status_code} {resp.text}"
    trade_id = resp.json()["trade_id"]

    # Cancel the trade
    resp = client_a.post(
        "/api/economy/trades/cancel",
        json={"trade_id": trade_id},
    )
    assert resp.status_code == 200, f"Trade cancel failed: {resp.status_code} {resp.text}"

    # Try to accept a cancelled trade
    resp = client_b.post(
        "/api/economy/trades/accept",
        json={"trade_id": trade_id},
    )
    assert resp.status_code == 404, f"Expected 404 for cancelled trade, got {resp.status_code}"


def test_trade_double_claim_denied():
    """Accepting a trade twice must be denied."""
    c = auth_client
    a = "user-trade-c"
    b = "user-trade-d"
    ensure_account(a)
    ensure_account(b)
    # Set up friendship for trade
    from app import database
    db = database.get_db_session()
    try:
        set_friends(db, a, b)
        db.commit()
    finally:
        db.close()
    token_a = _make_token(a)
    token_b = _make_token(b)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})
    client_b = TestClient(app, headers={"Authorization": f"Bearer {token_b}"})

    # Create a trade offer
    resp = client_a.post(
        "/api/economy/trades",
        json={"receiver_user_id": b, "offer_credits": 5, "request_credits": 0, "offer_items": [], "request_items": []},
    )
    assert resp.status_code == 200, f"Trade creation failed: {resp.status_code} {resp.text}"
    trade_id = resp.json()["trade_id"]

    # Accept the trade
    resp = client_b.post(
        "/api/economy/trades/accept",
        json={"trade_id": trade_id},
    )
    assert resp.status_code == 200, f"First accept failed: {resp.status_code} {resp.text}"

    # Try to accept again
    resp = client_b.post(
        "/api/economy/trades/accept",
        json={"trade_id": trade_id},
    )
    assert resp.status_code == 404, f"Expected 404 for already-accepted trade, got {resp.status_code}"


# ── Daily/Weekly Claim Tests ──────────────────────────────────────────────

def test_daily_double_claim():
    """Double daily claim must be prevented via idempotency key."""
    c = auth_client
    a = "user-daily"
    ensure_account(a)
    # Set up any needed relationships
    from app import database
    db = database.get_db_session()
    # Set up any needed relationships
    from app import database
    db = database.get_db_session()
        db.close()
    token_a = _make_token(a)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})

    # First daily claim
    resp = client_a.post(
        "/api/economy/daily-claim",
        json={"idempotency_key": "daily-key-1"},
    )
    assert resp.status_code == 200, f"First daily claim failed: {resp.status_code} {resp.text}"

    # Second daily claim with same key must be idempotent
    resp2 = client_a.post(
        "/api/economy/daily-claim",
        json={"idempotency_key": "daily-key-1"},
    )
    assert resp2.status_code == 200, f"Second daily claim failed: {resp2.status_code} {resp2.text}"
    # Check ledger only has one row
    from app import database
    from app.mall import MallTransactions
    db = database.get_db_session()
    try:
        rows = db.query(MallTransactions).filter(
            MallTransactions.user_id == a,
            MallTransactions.kind == "earn_daily"
        ).all()
        assert len(rows) == 1, f"Expected 1 daily ledger row, got {len(rows)}"


def test_non_admin_gets_403():
    """Non-admin user getting 403 on admin adjustment."""
    c = auth_client
    a = "user-nonadmin"
    ensure_account(a)
    # Also set up admin account
    ensure_account("admin-user")
    # Set up friendship if needed
    from app import database
    db = database.get_db_session()
    try:
        # Admin adjustment doesn't require friendship
    finally:
        db.close()
    token_a = _make_token(a)
    token_admin = _make_token("admin-user")
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})
    client_admin = TestClient(app, headers={"Authorization": f"Bearer {token_admin}"})

    # Non-admin should get 403 on admin adjustment
    resp = client_a.post(
        "/api/economy/admin/adjust-credits",
        json={"user_id": a, "amount": 100, "kind": "admin_adjustment", "reason": "test"},
    )
    assert resp.status_code == 403, f"Expected 403 for non-admin, got {resp.status_code}"


def test_ledger_rows_only_append():
    """Ledger rows should only append, not overwrite."""
    c = auth_client
    a = "user-ledger"
    b = "user-receiver"
    ensure_account(a)
    ensure_account(b)
    # Also set up admin
    ensure_account("admin-user")
    from app import database
    db = database.get_db_session()
    try:
        # No friendship needed for admin adjustment
    finally:
        db.close()
    token_a = _make_token(a)
    token_admin = _make_token("admin-user")
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})
    client_admin = TestClient(app, headers={"Authorization": f"Bearer {token_admin}"})

    # Make two separate adjustments as admin
    resp1 = client_admin.post(
        "/api/economy/admin/adjust-credits",
        json={"user_id": b, "amount": 50, "kind": "admin_adjustment", "reason": "first"},
    )
    assert resp1.status_code == 200, f"First adjustment failed: {resp1.status_code} {resp1.text}"

    resp2 = client_admin.post(
        "/api/economy/admin/adjust-credits",
        json={"user_id": b, "amount": 25, "kind": "admin_adjustment", "reason": "second"},
    )
    assert resp2.status_code == 200, f"Second adjustment failed: {resp2.status_code} {resp2.text}"

    # Check ledger has both rows
    from app import database
    from app.mall import MallTransactions
    db = database.get_db_session()
    try:
        rows = db.query(MallTransactions).filter(
            MallTransactions.user_id == b,
            MallTransactions.kind == "admin_adjustment"
        ).order_by(MallTransactions.id).all()
        assert len(rows) == 2, f"Expected 2 ledger rows, got {len(rows)}"
        assert rows[0].amount == 50, f"First row should be 50, got {rows[0].amount}"
        assert rows[1].amount == 25, f"Second row should be 25, got {rows[1].amount}"
    finally:
        db.close()


# ── Social Moderation Tests ───────────────────────────────────────────────

def test_social_report_user_self():
    """Reporting yourself must be rejected."""
    c = auth_client
    a = "user-report-self"
    ensure_account(a)
    token_a = _make_token(a)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})

    resp = client_a.post(
        "/api/social/report",
        json={"target_user_id": a},
    )
    assert resp.status_code == 422, f"Expected 422 for reporting self, got {resp.status_code}"


def test_social_report_user_valid():
    """Valid report submission should work."""
    c = auth_client
    a = "user-report-valid-1"
    b = "user-report-valid-2"
    ensure_account(a)
    ensure_account(b)
    # Set up friendship if needed by the report route
    from app import database
    db = database.get_db_session()
    try:
        # Report doesn't require friendship, just accounts
    finally:
        db.close()
    token_a = _make_token(a)
    token_b = _make_token(b)
    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})
    client_b = TestClient(app, headers={"Authorization": f"Bearer {token_b}"})

    # User a makes a report about user b
    resp = client_a.post(
        "/api/social/report",
        json={"target_user_id": b},
    )
    # Should succeed (reporting another user)
    assert resp.status_code == 200, f"Expected 200 for valid report, got {resp.status_code} {resp.text}"