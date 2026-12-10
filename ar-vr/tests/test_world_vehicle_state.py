from fastapi.testclient import TestClient

from app import auth, database
from app.main import app
from auth_support import ensure_account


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
