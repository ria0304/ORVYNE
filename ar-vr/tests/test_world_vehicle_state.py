from app import auth
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient

client = TestClient(app)


def _auth(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_world_state_vehicle_is_user_scoped_and_sanitized():
    ha = _auth("vehicle-a")
    hb = _auth("vehicle-b")

    r = client.put("/api/world/state", headers=ha, json={
        "vehicle_state": {
            "vehicle_id": "someone-else",
            "position": [900, 0, -900],
            "yaw": 1.2,
            "speed": 9.0,
            "parked": False,
        }
    })
    assert r.status_code == 200
    body = r.json()["vehicle_state"]
    assert body["vehicle_id"] == "personal-cruiser"
    assert body["position"] == [0.0, 0.0, 0.0]
    assert body["parked"] is False
    assert body["owner_scope"] == "user"

    sa = client.get("/api/world/state", headers=ha).json()["vehicle_state"]
    sb = client.get("/api/world/state", headers=hb).json()
    assert sa["vehicle_id"] == "personal-cruiser"
    assert sb["saved"] is False or sb["vehicle_state"] is None

def test_vehicle_session_claim_and_release_is_user_scoped():
    ha = _auth('vehicle-session-a')
    hb = _auth('vehicle-session-b')
    enter = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'enter','position':[1,0,2],'yaw':0.1})
    assert enter.status_code == 200
    assert enter.json()['session']['driver_user_id'] is not None
    conflict = client.post('/api/vehicles/personal-cruiser/session', headers=hb, json={'action':'enter'})
    # personal cruiser is per-user owned; other user gets their own session, not A's
    assert conflict.status_code == 200
    assert conflict.json()['session']['driver_user_id'] != enter.json()['session']['driver_user_id']
    exit_a = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'exit','position':[3,0,4],'yaw':0.2})
    assert exit_a.status_code == 200
    assert exit_a.json()['session']['parked'] is True



def test_vehicle_sessions_are_isolated_between_users():
    ha = _auth('vehicle-iso-a')
    hb = _auth('vehicle-iso-b')
    assert client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action': 'enter', 'position': [1, 0, 2]}).status_code == 200
    assert client.post('/api/vehicles/personal-cruiser/session', headers=hb, json={'action': 'enter'}).status_code == 200
    a_state = client.get('/api/vehicles/personal-cruiser/session', headers=ha).json()['session']
    b_state = client.get('/api/vehicles/personal-cruiser/session', headers=hb).json()['session']
    assert a_state['driver_user_id'] == 'vehicle-iso-a'
    assert b_state['driver_user_id'] == 'vehicle-iso-b'
    assert client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action': 'exit'}).status_code == 200
    assert client.get('/api/vehicles/personal-cruiser/session', headers=hb).json()['session']['driver_user_id'] == 'vehicle-iso-b'


def test_personal_cruiser_heartbeat_rejects_impossible_jump():
    ha = _auth('vehicle-jump-a')
    enter = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'enter','position':[0,0,0],'yaw':0})
    assert enter.status_code == 200
    jump = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'heartbeat','position':[500,0,500],'yaw':0})
    assert jump.status_code == 422
    assert 'position jump implies impossible speed' in jump.json()['detail']
    ok = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'heartbeat','position':[1,0,1],'yaw':0.1})
    assert ok.status_code == 200, ok.text


def test_personal_cruiser_exit_accepts_final_position_without_teleport_check():
    ha = _auth('vehicle-exit-pos-a')
    enter = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'enter','position':[0,0,0],'yaw':0})
    assert enter.status_code == 200
    r = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'exit','position':[500,0,500],'yaw':0.5})
    assert r.status_code == 200, r.text
    assert r.json()['session']['position'] == [500.0, 0.0, 500.0]
    assert r.json()['session']['parked'] is True


def test_personal_cruiser_enter_from_parked_allows_initial_position():
    ha = _auth('vehicle-enter-parked-a')
    enter = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'enter','position':[0,0,0],'yaw':0})
    assert enter.status_code == 200
    exit_r = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'exit'})
    assert exit_r.status_code == 200
    r = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'enter','position':[500,0,500],'yaw':0})
    assert r.status_code == 200, r.text
    assert r.json()['session']['position'] == [500.0, 0.0, 500.0]
    assert r.json()['session']['parked'] is False


def test_personal_cruiser_heartbeat_while_parked_is_rejected():
    ha = _auth('vehicle-hb-parked-a')
    enter = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'enter','position':[0,0,0],'yaw':0})
    assert enter.status_code == 200
    exit_r = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'exit'})
    assert exit_r.status_code == 200
    r = client.post('/api/vehicles/personal-cruiser/session', headers=ha, json={'action':'heartbeat','position':[5,5,5],'yaw':0})
    assert r.status_code == 403
    assert r.json()['detail'] == 'Not the active driver'


def test_personal_vehicle_motion_rejects_invalid_position_and_yaw():
    import pytest
    from fastapi import HTTPException
    from app.routes_vehicles import _apply_personal_vehicle_motion

    class _Row:
        parked = False
        position = [0.0, 0.0, 0.0]
        yaw = 0.0
        updated_at = None

    for bad_position in ([1, 2], [float('nan'), 0, 0], ['a', 0, 0]):
        with pytest.raises(HTTPException) as exc:
            _apply_personal_vehicle_motion(_Row(), position=bad_position, yaw=None, allow_parked=False)
        assert exc.value.status_code == 422

    for bad_yaw in (float('nan'), float('inf'), 'abc'):
        with pytest.raises(HTTPException) as exc:
            _apply_personal_vehicle_motion(_Row(), position=None, yaw=bad_yaw, allow_parked=False)
        assert exc.value.status_code == 422
