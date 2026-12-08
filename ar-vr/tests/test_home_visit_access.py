from __future__ import annotations

from fastapi.testclient import TestClient

from app import auth, config, database
from app.main import app
from auth_support import ensure_account


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _client():
    return TestClient(app)


def test_host_starter_home_requires_permission(isolated_client=None):
    # use shared app/client; auth_support creates accounts in configured DB
    client = _client()
    alice = "alice-home-access"
    bob = "bob-home-access"
    stranger = "stranger-home-access"
    for uid in (alice, bob, stranger):
        r = client.get('/api/social/me/profile', headers=_headers(uid))
        assert r.status_code == 200, r.text

    # stranger denied by default (friends-only default)
    denied = client.get(f'/api/home/starter/for/{alice}', headers=_headers(stranger))
    assert denied.status_code == 403

    # friend request + accept
    req = client.post('/api/social/friend-requests', headers=_headers(bob), json={'user_id': alice})
    assert req.status_code == 200, req.text
    rid = req.json().get('request_id')
    assert rid
    acc = client.post('/api/social/friend-requests/accept', headers=_headers(alice), json={'request_id': rid})
    assert acc.status_code == 200, acc.text

    ok = client.get(f'/api/home/starter/for/{alice}', headers=_headers(bob))
    assert ok.status_code == 200, ok.text
    data = ok.json()
    assert data.get('ready_for_3d') is True
    assert data.get('visiting_host_id') == alice
