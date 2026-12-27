"""Every /gameplay route answers without a server error for a signed-in player."""
import pytest
from app import auth
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient

USER = "gameplay-smoke"

CALLS = [
    ("get", "/gameplay/status", {}),
    ("get", "/gameplay/ready", {}),
    ("post", "/gameplay/explore", {}),
    ("post", "/gameplay/explore?dest_id=town-square", {}),
    ("post", "/gameplay/shop?store=velaris&try_on_first=true", {}),
    ("post", "/gameplay/shop?store=mall&item_type=dress", {}),
    ("post", "/gameplay/tryon", {"json": [{"slot": "top", "name": "Shirt", "color": "#ffffff"}]}),
    ("post", "/gameplay/home/activities?activity=sleep", {}),
    ("post", "/gameplay/home/activities?activity=cook", {}),
    ("post", "/gameplay/social/invite", {}),
    ("post", "/gameplay/quests/daily", {}),
]


@pytest.fixture
def client(db_session):
    ensure_account(USER)
    app.dependency_overrides[auth.get_current_user] = lambda: USER
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    app.dependency_overrides.pop(auth.get_current_user, None)


def test_every_gameplay_route_is_listed():
    served = {path for path in app.openapi()["paths"] if path.startswith("/gameplay")}
    assert served <= {url.split("?")[0] for _, url, _ in CALLS}


@pytest.mark.parametrize(("method", "url", "kwargs"), CALLS)
def test_gameplay_route_does_not_crash(client, method, url, kwargs):
    response = getattr(client, method)(url, **kwargs)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("store", ["velaris", "mall"])
def test_shop_never_claims_a_purchase(client, store):
    response = client.post(f"/gameplay/shop?store={store}&try_on_first=false")
    assert response.status_code == 409, response.text


def test_activity_progress_is_saved(client, db_session):
    from app import database

    assert client.post("/gameplay/home/activities?activity=cook").status_code == 200
    db = database.get_db_session()
    try:
        row = db.query(database.PlayerProgression).filter_by(user_id=USER).first()
        assert row is not None
    finally:
        db.close()


def test_explore_describes_the_destination(client):
    body = client.post("/gameplay/explore?dest_id=town-square").json()
    assert body["destination"]["name"], body
    assert client.post("/gameplay/explore?dest_id=nowhere").status_code == 404
