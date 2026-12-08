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
