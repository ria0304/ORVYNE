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


def test_host_starter_home_requires_permission():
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


def test_visitor_cannot_mutate_host_furniture_and_revocation_blocks_access():
    client = _client()
    host = "host-mutate"
    visitor = "visitor-mutate"
    for uid in (host, visitor):
        assert client.get('/api/social/me/profile', headers=_headers(uid)).status_code == 200

    # make friends and set invite-only policy so access depends on active session
    req = client.post('/api/social/friend-requests', headers=_headers(visitor), json={'user_id': host})
    rid = req.json()['request_id']
    assert client.post('/api/social/friend-requests/accept', headers=_headers(host), json={'request_id': rid}).status_code == 200
    prof = client.put('/api/social/me/profile', headers=_headers(host), json={'home_visit_policy': 'invite'})
    assert prof.status_code == 200, prof.text

    # invite + accept creates active session
    inv = client.post('/api/social/home-invites', headers=_headers(host), json={'invitee_user_id': visitor})
    assert inv.status_code == 200, inv.text
    inv_id = inv.json()['invite_id']
    acc = client.post('/api/social/home-invites/accept', headers=_headers(visitor), json={'invite_id': inv_id})
    assert acc.status_code == 200, acc.text
    session_id = acc.json()['session_id']

    # host places furniture
    placed = client.post('/api/furniture/save', headers=_headers(host), json={
        'furniture_type': 'lamp', 'room_id': 'living', 'position_x': 1, 'position_y': 0, 'position_z': 2, 'rotation_y': 0
    })
    assert placed.status_code == 200, placed.text
    fid = placed.json()['furniture_id']

    # visitor can view host furniture with visit header
    viewed = client.get('/api/furniture/restore', headers={**_headers(visitor), 'X-Visit-Host-Id': host})
    assert viewed.status_code == 200, viewed.text
    assert any(f['furniture_id'] == fid for f in viewed.json().get('furniture', []))
    assert viewed.json().get('visiting_host_id') == host

    # visitor cannot mutate host furniture
    blocked = client.post('/api/furniture/save', headers={**_headers(visitor), 'X-Visit-Host-Id': host}, json={
        'furniture_type': 'table', 'room_id': 'living', 'position_x': 0, 'position_y': 0, 'position_z': 0, 'rotation_y': 0
    })
    assert blocked.status_code == 403

    # revocation blocks further access
    rev = client.post('/api/social/home-visits/revoke', headers=_headers(host), json={'session_id': session_id})
    assert rev.status_code == 200, rev.text

    denied = client.get('/api/furniture/restore', headers={**_headers(visitor), 'X-Visit-Host-Id': host})
    assert denied.status_code == 403
