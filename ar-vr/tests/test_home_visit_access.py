from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import auth, config, database, presence
from app.main import app
from auth_support import ensure_account


@pytest.fixture(autouse=True)
def _reset_presence_hub():
    presence.reset_presence_hub()
    yield
    presence.reset_presence_hub()


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


@pytest.fixture
def client():
    # One TestClient context keeps every WebSocket on the same event loop, so
    # the shared in-process presence hub is never touched from two loops.
    _OPEN_SESSIONS.clear()
    with TestClient(app) as test_client:
        yield test_client
        # Close sessions a test left open before the portal shuts down;
        # otherwise teardown joins a handler that never exits.
        while _OPEN_SESSIONS:
            try:
                _OPEN_SESSIONS.pop().__exit__(None, None, None)
            except Exception:
                pass


_OPEN_SESSIONS = []


def _connect(client: TestClient, token: str, scope: str = "mall"):
    """Establish a WebSocket connection and return the session object."""
    ws = client.websocket_connect(f"/api/world/presence?token={token}&scope={scope}")
    ws.__enter__()
    _OPEN_SESSIONS.append(ws)
    return ws


def _close(ws) -> None:
    """Close a session opened by _connect (safe to call once)."""
    if ws in _OPEN_SESSIONS:
        _OPEN_SESSIONS.remove(ws)
    ws.__exit__(None, None, None)


def test_host_starter_home_requires_permission(client):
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
    assert acc.status_code == 200, req.text

    ok = client.get(f'/api/home/starter/for/{alice}', headers=_headers(bob))
    assert ok.status_code == 200, ok.text
    data = ok.json()
    assert data.get('ready_for_3d') is True
    assert data.get('visiting_host_id') == alice


def test_visitor_cannot_mutate_host_furniture_and_revocation_blocks_access(client):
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


def test_home_presence_requires_active_session_and_allows_authorized_visitor(client):
    host = "host-presence"
    visitor = "visitor-presence"
    stranger = "stranger-presence"
    for uid in (host, visitor, stranger):
        assert client.get('/api/social/me/profile', headers=_headers(uid)).status_code == 200

    # friend + invite policy
    req = client.post('/api/social/friend-requests', headers=_headers(visitor), json={'user_id': host})
    rid = req.json()['request_id']
    assert client.post('/api/social/friend-requests/accept', headers=_headers(host), json={'request_id': rid}).status_code == 200
    assert client.put('/api/social/me/profile', headers=_headers(host), json={'home_visit_policy': 'invite'}).status_code == 200

    inv = client.post('/api/social/home-invites', headers=_headers(host), json={'invitee_user_id': visitor})
    inv_id = inv.json()['invite_id']
    acc = client.post('/api/social/home-invites/accept', headers=_headers(visitor), json={'invite_id': inv_id})
    session_id = acc.json()['session_id']

    token_host = auth.create_access_token(host)
    token_visitor = auth.create_access_token(visitor)
    token_stranger = auth.create_access_token(stranger)

    # Establish both connections before exchanging messages
    ws_host = _connect(client, token_host, f"home:{host}")
    ws_visitor = _connect(client, token_visitor, f"home:{host}")

    welcome = ws_host.receive_json()
    assert welcome['type'] == 'welcome'
    welcome_v = ws_visitor.receive_json()
    assert welcome_v['type'] == 'welcome'
    joined = ws_host.receive_json()
    assert joined['type'] == 'join'
    ws_visitor.send_text('{"type":"update","position":{"x":1,"y":0,"z":2},"yaw":0.5,"room":"living"}')
    msg = ws_host.receive_json()
    assert msg['type'] == 'update'
    assert msg['player']['position']['x'] == 1.0

    _close(ws_visitor)
    left = ws_host.receive_json()
    assert left['type'] == 'leave'

    # stranger cannot join
    with pytest.raises(WebSocketDisconnect):
        _connect(client, token_stranger, f"home:{host}")

    # revoke blocks access
    assert client.post('/api/social/home-visits/revoke', headers=_headers(host), json={'session_id': session_id}).status_code == 200
    with pytest.raises(WebSocketDisconnect):
        _connect(client, token_visitor, f"home:{host}")


def test_public_home_presence_allows_friend_policy_without_active_session(client):
    # Friends/public policy allows home presence without an invite-session.
    host = "host-public-presence-ok"
    visitor = "visitor-public-presence-ok"
    for uid in (host, visitor):
        assert client.get('/api/social/me/profile', headers=_headers(uid)).status_code == 200
    req = client.post('/api/social/friend-requests', headers=_headers(visitor), json={'user_id': host})
    rid = req.json()['request_id']
    assert client.post('/api/social/friend-requests/accept', headers=_headers(host), json={'request_id': rid}).status_code == 200
    assert client.put('/api/social/me/profile', headers=_headers(host), json={'home_visit_policy': 'friends'}).status_code == 200

    token_host = auth.create_access_token(host)
    token_visitor = auth.create_access_token(visitor)

    ws_host = _connect(client, token_host, f"home:{host}")
    ws_visitor = _connect(client, token_visitor, f"home:{host}")

    assert ws_host.receive_json()['type'] == 'welcome'
    assert ws_visitor.receive_json()['type'] == 'welcome'
    assert ws_host.receive_json()['type'] == 'join'
    ws_visitor.send_text('{"type":"update","position":{"x":1,"y":0,"z":2},"yaw":0.5,"room":"living"}')
    msg = ws_host.receive_json()
    assert msg['type'] == 'update'
    assert msg['player']['position']['x'] == 1.0
    _close(ws_visitor)
    left = ws_host.receive_json()
    assert left['type'] == 'leave'


def test_visitor_mutation_guards_cover_sensitive_endpoints(client):
    host = "host-guard"
    visitor = "visitor-guard"
    for uid in (host, visitor):
        assert client.get('/api/social/me/profile', headers=_headers(uid)).status_code == 200
    req = client.post('/api/social/friend-requests', headers=_headers(visitor), json={'user_id': host})
    rid = req.json()['request_id']
    assert client.post('/api/social/friend-requests/accept', headers=_headers(host), json={'request_id': rid}).status_code == 200
    # public/friends access allowed
    assert client.put('/api/social/me/profile', headers=_headers(host), json={'home_visit_policy': 'friends'}).status_code == 200
    vh = {'X-Visit-Host-Id': host}
    # visitor must not mutate host state via visit header
    assert client.post('/api/batisse/scale-reference', headers={**_headers(visitor), **vh}, json={'p1':[0,0],'p2':[1,0],'length':3.0,'unit':'m'}).status_code == 403
    assert client.put('/api/identity/avatar', headers={**_headers(visitor), **vh}, json={'display_name':'x','avatar_type':'human','primary_color':'#6c5ce7','secondary_color':'#a29bfe'}).status_code == 403
    assert client.put('/api/identity/outfit', headers={**_headers(visitor), **vh}, json={'items':[]}).status_code == 403
    assert client.post('/api/collections', headers={**_headers(visitor), **vh}, json={'name':'x','kind':'room-layout','payload':{}}).status_code == 403
