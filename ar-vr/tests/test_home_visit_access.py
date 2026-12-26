from __future__ import annotations

import httpx
import pytest
from app import auth, database
from app.main import app
from app.presence.core import core as presence
from auth_support import ensure_account
from ws_support import SocketRefused, live_server, open_socket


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
    # A real uvicorn server avoids the nested-portal WebSocket deadlock.
    with live_server(app) as base:
        with httpx.Client(base_url=base, timeout=30) as http_client:
            yield http_client


def _connect(client: httpx.Client, token: str, scope: str = "mall"):
    """Establish a real WebSocket connection and return the session object."""
    return open_socket(str(client.base_url), f"/api/world/presence?token={token}&scope={scope}")


def _close(ws) -> None:
    """Close a session opened by _connect (safe to call once)."""
    ws.close()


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
    with pytest.raises(SocketRefused):
        _connect(client, token_stranger, f"home:{host}")

    # revoke blocks access
    assert client.post('/api/social/home-visits/revoke', headers=_headers(host), json={'session_id': session_id}).status_code == 200
    with pytest.raises(SocketRefused):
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


def _invite_session(client, host, visitor, role="visitor"):
    for uid in (host, visitor):
        assert client.get('/api/social/me/profile', headers=_headers(uid)).status_code == 200
    req = client.post('/api/social/friend-requests', headers=_headers(visitor), json={'user_id': host})
    rid = req.json()['request_id']
    assert client.post('/api/social/friend-requests/accept', headers=_headers(host), json={'request_id': rid}).status_code == 200
    inv = client.post('/api/social/home-invites', headers=_headers(host),
                      json={'invitee_user_id': visitor, 'role': role})
    assert inv.status_code == 200, inv.text
    acc = client.post('/api/social/home-invites/accept', headers=_headers(visitor),
                      json={'invite_id': inv.json()['invite_id']})
    assert acc.status_code == 200, acc.text
    return acc.json()


def test_collaborator_can_edit_host_furniture_visitor_cannot(client):
    host, collab = "host-collab", "visitor-collab"
    accepted = _invite_session(client, host, collab, role="collaborator")
    assert accepted["role"] == "collaborator"
    assert accepted["expires_at"]
    vh = {**_headers(collab), 'X-Visit-Host-Id': host}
    placed = client.post('/api/furniture/save', headers=vh, json={
        'furniture_type': 'sofa', 'room_id': 'living', 'position_x': 1, 'position_y': 0,
        'position_z': 2, 'rotation_y': 0,
    })
    assert placed.status_code == 200, placed.text
    # The row landed in the HOST's home, not the collaborator's.
    host_view = client.get('/api/furniture/restore', headers=_headers(host))
    assert any(f['furniture_id'] == placed.json()['furniture_id'] for f in host_view.json()['furniture'])
    own_view = client.get('/api/furniture/restore', headers=_headers(collab))
    assert not any(f['furniture_id'] == placed.json()['furniture_id'] for f in own_view.json()['furniture'])

    removed = client.post('/api/furniture/delete', headers=vh,
                          json={'furniture_id': placed.json()['furniture_id']})
    assert removed.status_code == 200 and removed.json()['deleted'] is True


def test_moderator_kick_all_ends_other_visitors(client):
    host, mod, guest = "host-kickall", "mod-kickall", "guest-kickall"
    _invite_session(client, host, mod, role="moderator")
    _invite_session(client, host, guest, role="visitor")
    result = client.post('/api/social/home-visits/revoke-all', headers=_headers(mod),
                         json={'host_user_id': host})
    assert result.status_code == 200, result.text
    assert result.json()["revoked"] == 1  # guest only; moderator keeps own session
    db = database.get_db_session()
    try:
        guest_sess = db.query(database.HomeVisitSession).filter_by(visitor_user_id=guest, host_user_id=host).one()
        assert guest_sess.status == "revoked"
        mod_sess = db.query(database.HomeVisitSession).filter_by(visitor_user_id=mod, host_user_id=host).one()
        assert mod_sess.status == "active"
    finally:
        db.close()


def test_collaborator_home_build_put_writes_host_build(client):
    host, collab, plain = "host-buildcollab", "collab-build", "plain-build"
    _invite_session(client, host, collab, role="collaborator")
    _invite_session(client, host, plain, role="visitor")
    body = {"furniture": [{"id": "sofa-1", "kind": "sofa", "room_id": "living", "x": 1, "z": 1, "rotation": 0}]}
    blocked = client.put(f'/api/game/home/build?host_user_id={host}', headers=_headers(plain), json=body)
    assert blocked.status_code == 403
    saved = client.put(f'/api/game/home/build?host_user_id={host}', headers=_headers(collab), json=body)
    assert saved.status_code == 200, saved.text
    host_view = client.get('/api/game/home/build', headers=_headers(host))
    assert any(f.get("id") == "sofa-1" for f in host_view.json().get("furniture") or [])


def test_crafted_only_furniture_requires_ownership(client):
    from app.services import inventory_service

    user = "crafted-gate-user"
    assert client.get('/api/social/me/profile', headers=_headers(user)).status_code == 200
    body = {
        'furniture_type': 'outfit mannequin', 'room_id': 'living', 'position_x': 0,
        'position_y': 0, 'position_z': 0, 'rotation_y': 0,
    }
    blocked = client.post('/api/furniture/save', headers=_headers(user), json=body)
    assert blocked.status_code == 409, blocked.text
    assert 'item-not-owned' in blocked.text

    db = database.get_db_session()
    try:
        inventory_service.record_craft_item(
            db, user, "outfit mannequin", transaction_id="test-craft-gate", commit=True,
        )
    finally:
        db.close()
    allowed = client.post('/api/furniture/save', headers=_headers(user), json=body)
    assert allowed.status_code == 200, allowed.text


def test_home_build_put_gates_new_crafted_only_furniture(client):
    from app.services import inventory_service

    user = "crafted-build-gate-user"
    assert client.get('/api/social/me/profile', headers=_headers(user)).status_code == 200
    body = {
        'furniture': [
            {'id': 'bench-1', 'kind': 'workbench', 'room_id': 'living', 'x': 1, 'z': 1, 'rotation': 0},
        ],
    }
    blocked = client.put('/api/game/home/build', headers=_headers(user), json=body)
    assert blocked.status_code == 409, blocked.text
    assert 'Craft it first' in blocked.text

    db = database.get_db_session()
    try:
        inventory_service.record_craft_item(
            db, user, "workbench", transaction_id="test-build-craft-bench", commit=True,
        )
    finally:
        db.close()
    allowed = client.put('/api/game/home/build', headers=_headers(user), json=body)
    assert allowed.status_code == 200, allowed.text
    saved = client.get('/api/game/home/build', headers=_headers(user)).json()
    assert [item['kind'] for item in saved['furniture']] == ['workbench']

    # A starter station (decorative workshop) stays free alongside it.
    body['furniture'].append(
        {'id': 'workshop-1', 'kind': 'decorative workshop', 'room_id': 'living', 'x': 3, 'z': 1, 'rotation': 0}
    )
    free = client.put('/api/game/home/build', headers=_headers(user), json=body)
    assert free.status_code == 200, free.text


def test_furniture_save_reusing_id_cannot_bypass_ownership(client):
    from app import mall as mall_module

    user = "reuse-furniture-user"
    assert client.get('/api/social/me/profile', headers=_headers(user)).status_code == 200
    products = [p for p in mall_module.PRODUCTS.values() if p.get('category') == 'home_decor']
    owned_product, unowned_product = products[0], products[1]
    buy = client.post('/api/mall/purchase', headers=_headers(user), json={
        'store_id': owned_product['storeId'],
        'items': [{'product_id': owned_product['id'], 'qty': 1}],
    })
    assert buy.status_code == 200, buy.text

    # A mall reference does not replace crafted ownership of a crafted-only kind.
    reference = client.post('/api/furniture/save', headers=_headers(user), json={
        'furniture_id': 'reuse-mannequin', 'furniture_type': 'outfit mannequin',
        'room_id': 'living', 'position_x': 1, 'position_y': 0, 'position_z': 1,
        'rotation_y': 0, 'product_id': owned_product['id'],
    })
    assert reference.status_code == 409, reference.text
    assert 'item-not-owned' in reference.text

    starter = client.post('/api/furniture/save', headers=_headers(user), json={
        'furniture_id': 'reuse-1', 'furniture_type': 'sofa',
        'room_id': 'living', 'position_x': 1, 'position_y': 0, 'position_z': 1,
        'rotation_y': 0,
    })
    assert starter.status_code == 200, starter.text
    type_swap = client.post('/api/furniture/save', headers=_headers(user), json={
        'furniture_id': 'reuse-1', 'furniture_type': 'outfit mannequin',
        'room_id': 'living', 'position_x': 1, 'position_y': 0, 'position_z': 1,
        'rotation_y': 0,
    })
    assert type_swap.status_code == 409, type_swap.text
    ref_swap = client.post('/api/furniture/save', headers=_headers(user), json={
        'furniture_id': 'reuse-1', 'furniture_type': 'sofa',
        'room_id': 'living', 'position_x': 1, 'position_y': 0, 'position_z': 1,
        'rotation_y': 0, 'product_id': unowned_product['id'],
    })
    assert ref_swap.status_code == 409, ref_swap.text


def test_home_build_reusing_id_cannot_bypass_ownership(client):
    from app import mall as mall_module

    user = "reuse-build-user"
    assert client.get('/api/social/me/profile', headers=_headers(user)).status_code == 200
    placed = client.put('/api/game/home/build', headers=_headers(user), json={
        'furniture': [
            {'id': 'reuse-kind', 'kind': 'sofa', 'room_id': 'living', 'x': 1, 'z': 1, 'rotation': 0},
            {'id': 'reuse-ref', 'kind': 'sofa', 'room_id': 'living', 'x': 2, 'z': 1, 'rotation': 0},
        ],
    })
    assert placed.status_code == 200, placed.text
    type_swap = client.put('/api/game/home/build', headers=_headers(user), json={
        'furniture': [
            {'id': 'reuse-kind', 'kind': 'workbench', 'room_id': 'living', 'x': 1, 'z': 1, 'rotation': 0},
        ],
    })
    assert type_swap.status_code == 409, type_swap.text
    assert 'Craft it first' in type_swap.text

    product = next(p for p in mall_module.PRODUCTS.values() if p.get('category') == 'home_decor')
    unowned = client.put('/api/game/home/build', headers=_headers(user), json={
        'furniture': [
            {'id': 'reuse-ref', 'kind': 'sofa', 'room_id': 'living', 'x': 2, 'z': 1,
             'rotation': 0, 'product_id': product['id']},
        ],
    })
    assert unowned.status_code == 409, unowned.text
    assert 'Buy it first' in unowned.text

    buy = client.post('/api/mall/purchase', headers=_headers(user), json={
        'store_id': product['storeId'],
        'items': [{'product_id': product['id'], 'qty': 1}],
    })
    assert buy.status_code == 200, buy.text
    crafted = client.put('/api/game/home/build', headers=_headers(user), json={
        'furniture': [
            {'id': 'reuse-crafted-ref', 'kind': 'workbench', 'room_id': 'living',
             'x': 3, 'z': 1, 'rotation': 0, 'product_id': product['id']},
        ],
    })
    assert crafted.status_code == 409, crafted.text
    assert 'Craft it first' in crafted.text


def test_collections_gate_crafted_only_furniture(client):
    from app.services import inventory_service

    user = "crafted-collection-gate-user"
    assert client.get('/api/social/me/profile', headers=_headers(user)).status_code == 200
    payload = {
        'name': 'Workshop corner',
        'payload': {
            'furniture': [{
                'furniture_id': 'bench-collection', 'furniture_type': 'workbench',
                'room_id': 'living', 'position_x': 1, 'position_y': 0, 'position_z': 1,
                'rotation_y': 0,
            }],
        },
    }
    blocked = client.post('/api/collections', headers=_headers(user), json=payload)
    assert blocked.status_code == 409, blocked.text
    assert 'Craft it first' in blocked.text

    db = database.get_db_session()
    try:
        inventory_service.record_craft_item(
            db, user, "workbench", transaction_id="test-collection-craft-bench", commit=True,
        )
    finally:
        db.close()
    saved = client.post('/api/collections', headers=_headers(user), json=payload)
    assert saved.status_code == 200, saved.text
    cid = saved.json()['collection_id']
    restored = client.post(f'/api/collections/{cid}/restore', headers=_headers(user))
    assert restored.status_code == 200, restored.text

    # Losing ownership also blocks restoring the saved snapshot.
    db = database.get_db_session()
    try:
        db.query(database.OwnedItems).filter_by(user_id=user, item_id="workbench").delete()
        db.commit()
    finally:
        db.close()
    restored_again = client.post(f'/api/collections/{cid}/restore', headers=_headers(user))
    assert restored_again.status_code == 409, restored_again.text


def test_expired_home_session_blocks_access(client):
    from datetime import datetime, timedelta, timezone

    host, visitor = "host-expiry", "visitor-expiry"
    accepted = _invite_session(client, host, visitor)
    db = database.get_db_session()
    try:
        row = db.query(database.HomeVisitSession).filter_by(session_id=accepted['session_id']).one()
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    # Invite-only policy would fall back to session; use friends policy home
    # starter access via visit header on furniture restore: expired session
    # is ignored, but friends policy still admits. Force invite policy:
    assert client.put('/api/social/me/profile', headers=_headers(host),
                      json={'home_visit_policy': 'invite'}).status_code == 200
    viewed = client.get('/api/furniture/restore',
                        headers={**_headers(visitor), 'X-Visit-Host-Id': host})
    assert viewed.status_code == 403


def test_furniture_save_gates_unowned_mall_piece(client):
    from app import mall as mall_module

    product = next(p for p in mall_module.PRODUCTS.values() if p.get('category') == 'home_decor')
    owner, other = "furn-owner", "furn-other"
    for uid in (owner, other):
        assert client.get('/api/social/me/profile', headers=_headers(uid)).status_code == 200
    buy = client.post('/api/mall/purchase', headers=_headers(owner), json={
        'store_id': product['storeId'],
        'items': [{'product_id': product['id'], 'qty': 1}],
    })
    assert buy.status_code == 200, buy.text

    body = {
        'furniture_type': 'plant', 'room_id': 'living', 'position_x': 1, 'position_y': 0,
        'position_z': 1, 'rotation_y': 0, 'product_id': product['id'],
    }
    blocked = client.post('/api/furniture/save', headers=_headers(other), json=body)
    assert blocked.status_code == 409, blocked.text
    assert 'item-not-owned' in blocked.text
    allowed = client.post('/api/furniture/save', headers=_headers(owner), json=body)
    assert allowed.status_code == 200, allowed.text
    # Starter kinds without a product reference stay free.
    free = client.post('/api/furniture/save', headers=_headers(other), json={
        'furniture_type': 'sofa', 'room_id': 'living', 'position_x': 0, 'position_y': 0,
        'position_z': 0, 'rotation_y': 0,
    })
    assert free.status_code == 200, free.text


def test_standing_home_grant_allows_access_editing_and_collab(client):
    host = "host-standing-grant"
    guest = "guest-standing-grant"
    other = "other-standing-grant"
    for user_id in (host, guest, other):
        assert client.get('/api/social/me/profile', headers=_headers(user_id)).status_code == 200
    policy = client.put('/api/social/me/profile', headers=_headers(host), json={'home_visit_policy': 'invite'})
    assert policy.status_code == 200, policy.text
    assert client.get(f'/api/home/starter/for/{host}', headers=_headers(guest)).status_code == 403

    granted = client.post('/api/social/home-grants', headers=_headers(host), json={
        'user_id': guest, 'role': 'collaborator', 'note': 'trusted builder',
    })
    assert granted.status_code == 201, granted.text
    grant_id = granted.json()['grant']['grant_id']
    received = client.get('/api/social/home-grants', headers=_headers(guest)).json()
    assert received['received'][0]['grant_id'] == grant_id
    assert received['received'][0]['role'] == 'collaborator'
    given = client.get('/api/social/home-grants', headers=_headers(host)).json()
    assert given['given'][0]['guest_user_id'] == guest

    access = client.get(f'/api/social/home-access/{host}', headers=_headers(guest)).json()
    assert access['allowed'] is True
    assert access['has_access_grant'] is True
    assert access['grant_role'] == 'collaborator'
    assert client.get(f'/api/home/starter/for/{host}', headers=_headers(guest)).status_code == 200

    body = {"furniture": [{"id": "grant-sofa", "kind": "sofa", "room_id": "living", "x": 1, "z": 1, "rotation": 0}]}
    saved = client.put(f'/api/game/home/build?host_user_id={host}', headers=_headers(guest), json=body)
    assert saved.status_code == 200, saved.text
    host_view = client.get('/api/game/home/build', headers=_headers(host)).json()
    assert any(item.get('id') == 'grant-sofa' for item in host_view.get('furniture') or [])
    assert client.put(f'/api/game/home/build?host_user_id={host}', headers=_headers(other), json=body).status_code == 403
    joined = client.post('/api/game/home/build/collab/join', headers=_headers(guest), json={'host_user_id': host})
    assert joined.status_code == 200, joined.text

    revoked = client.delete(f'/api/social/home-grants/{grant_id}', headers=_headers(guest))
    assert revoked.status_code == 200, revoked.text
    assert client.get(f'/api/home/starter/for/{host}', headers=_headers(guest)).status_code == 403
