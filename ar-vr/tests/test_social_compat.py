from app import auth
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient


def h(uid):
    ensure_account(uid)
    return {"Authorization": f"Bearer {auth.create_access_token(uid)}"}

def test_social_profile_and_friend_request_compat():
    c = TestClient(app)
    a='compat-a'; b='compat-b'
    assert c.get('/api/social/profile/me', headers=h(a)).status_code == 200
    assert c.get('/api/social/profile/me', headers=h(b)).status_code == 200
    req = c.post('/api/social/friends/request', headers=h(a), json={'user_id': b, 'message':'hi'})
    assert req.status_code == 200
    rid = req.json()['request_id']
    ok = c.post(f'/api/social/friends/request/{rid}/accept', headers=h(b))
    assert ok.status_code == 200
    friends = c.get('/api/social/friends', headers=h(a)).json()['friends']
    assert any(f['user_id']==b for f in friends)
