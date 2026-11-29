"""
conftest.py
───────────
Shared fixtures for the WYA test suite.

How it works:
- Creates a real SQLite file (temp) that mirrors the production schema
- Patches get_db in every router + auth_utils to use that temp DB
- Wipes tables between each test so nothing bleeds across
- Provides `client`, `registered_user`, and `auth_headers` fixtures
"""

import os
import sqlite3
import tempfile
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("JWT_SECRET", "test-jwt-secret")

DB_FILE = tempfile.mktemp(suffix="_wya_test.db")
os.environ["DB_PATH"] = DB_FILE


def _create_schema() -> None:
    from database import init_db
    init_db()


_create_schema()


def get_test_db():
    """Drop-in replacement for database.get_db() pointing at the temp DB."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture(autouse=True)
def patch_db(monkeypatch):
    """
    Each router does `from database import get_db`, so the name `get_db`
    lives inside each router module. We must patch every one individually.
    """
    import routers.auth_router      as auth_r
    import routers.wardrobe_router  as wardrobe_r
    import routers.outfit_router    as outfit_r
    import routers.style_router     as style_r
    import routers.user_router      as user_r
    import routers.ai_router        as ai_r
    import routers.Recommend_router as recommend_r
    import routers.health_router    as health_r
    import routers.feedback_router  as feedback_r
    import routers.dashboard_router as dashboard_r
    import routers.luna_router      as luna_r
    import auth_utils               as au

    for mod in (auth_r, wardrobe_r, outfit_r, style_r, user_r, ai_r, recommend_r, health_r, feedback_r, dashboard_r, luna_r, au):
        if hasattr(mod, "get_db"):
            monkeypatch.setattr(mod, "get_db", get_test_db)


@pytest.fixture(autouse=True)
def reset_rate_limits():
    from rate_limiter import limiter
    limiter._storage.reset()
    yield
    limiter._storage.reset()


@pytest.fixture(autouse=True)
def clean_db():
    yield
    conn = get_test_db()
    tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()]
    for table in tables:
        if table != "sqlite_sequence":
            conn.execute(f'DELETE FROM "{table}"')
    conn.commit()
    conn.close()


@pytest.fixture(scope="session")
def client():
    from main import app
    return TestClient(app)


@pytest.fixture
def registered_user(client):
    """Register a fresh user and return the full response JSON."""
    res = client.post("/api/auth/register", json={
        "email": "ria@wya.com",
        "password": "Test1234!",
        "full_name": "Ria S"
    })
    assert res.status_code == 200, f"Registration failed: {res.text}"
    return res.json()


@pytest.fixture
def auth_headers(registered_user):
    """Return Bearer token headers for an authenticated user."""
    return {"Authorization": f"Bearer {registered_user['access_token']}"}


@pytest.fixture
def second_user(client):
    """A second registered user — used to test cross-user access."""
    res = client.post("/api/auth/register", json={
        "email": "other@wya.com",
        "password": "Other1234!",
        "full_name": "Other User"
    })
    assert res.status_code == 200
    return res.json()


@pytest.fixture
def second_auth_headers(second_user):
    return {"Authorization": f"Bearer {second_user['access_token']}"}
