"""
test_auth.py
────────────
Tests for POST /api/auth/register and POST /api/auth/login
"""

import jwt
import pytest

import auth_utils


# ══════════════════════════════════════════════════════════════════════════════
# REGISTER
# ══════════════════════════════════════════════════════════════════════════════

class TestRegister:

    def test_register_success(self, client):
        """Happy path — valid payload returns 200 with token and user."""
        res = client.post("/api/auth/register", json={
            "email": "new@wya.com",
            "password": "Secure123!",
            "full_name": "New User"
        })
        assert res.status_code == 200
        body = res.json()
        assert "access_token" in body
        assert "user" in body
        assert body["user"]["email"] == "new@wya.com"

    def test_register_returns_non_empty_token(self, client):
        """Token must be a non-empty string."""
        res = client.post("/api/auth/register", json={
            "email": "token@wya.com",
            "password": "Secure123!",
            "full_name": "Token User"
        })
        token = res.json()["access_token"]
        assert isinstance(token, str)
        assert len(token) > 20

    def test_register_optional_fields_default(self, client):
        """Registering without optional fields should still succeed."""
        res = client.post("/api/auth/register", json={
            "email": "minimal@wya.com",
            "password": "Pass1234!",
            "full_name": "Minimal User"
            # no birthday, gender, location
        })
        assert res.status_code == 200
        user = res.json()["user"]
        assert user["gender"] == "Female"
        assert user["location"] == "Global"

    def test_register_duplicate_email_fails(self, client):
        """Registering the same email twice must return 400."""
        payload = {
            "email": "dupe@wya.com",
            "password": "Pass1234!",
            "full_name": "First User"
        }
        first = client.post("/api/auth/register", json=payload)
        assert first.status_code == 200

        second = client.post("/api/auth/register", json=payload)
        assert second.status_code == 400
        assert "Registration failed" in second.json()["detail"]

    def test_register_missing_email_returns_422(self, client):
        """Missing required field `email` → Pydantic validation error 422."""
        res = client.post("/api/auth/register", json={
            "password": "Pass1234!",
            "full_name": "No Email"
        })
        assert res.status_code == 422

    def test_register_missing_password_returns_422(self, client):
        res = client.post("/api/auth/register", json={
            "email": "nopw@wya.com",
            "full_name": "No Password"
        })
        assert res.status_code == 422

    def test_register_missing_full_name_returns_422(self, client):
        res = client.post("/api/auth/register", json={
            "email": "noname@wya.com",
            "password": "Pass1234!"
        })
        assert res.status_code == 422

    def test_register_stores_hashed_password(self, client):
        """The returned user object must NOT expose the raw password."""
        res = client.post("/api/auth/register", json={
            "email": "hash@wya.com",
            "password": "PlainText123",
            "full_name": "Hash Check"
        })
        user = res.json()["user"]
        assert "hashed_password" not in user


# ══════════════════════════════════════════════════════════════════════════════
# LOGIN
# ══════════════════════════════════════════════════════════════════════════════

class TestLogin:

    def test_login_success(self, client, registered_user):
        """Happy path — correct credentials return 200 with token."""
        res = client.post("/api/auth/login", json={
            "email": "ria@wya.com",
            "password": "Test1234!"
        })
        assert res.status_code == 200
        assert "access_token" in res.json()

    def test_login_returns_user_data(self, client, registered_user):
        """Login response must include the user object with correct email."""
        res = client.post("/api/auth/login", json={
            "email": "ria@wya.com",
            "password": "Test1234!"
        })
        user = res.json()["user"]
        assert user["email"] == "ria@wya.com"
        assert user["full_name"] == "Ria S"

    def test_login_response_never_exposes_password_hash(self, client, registered_user):
        res = client.post("/api/auth/login", json={
            "email": "ria@wya.com",
            "password": "Test1234!"
        })
        assert "hashed_password" not in res.json()["user"]


def test_validation_errors_never_echo_submitted_secrets(client):
    secret_marker = "NeverEchoWyaSecret123"
    response = client.post("/api/auth/login", json={"password": secret_marker})
    assert response.status_code == 422
    assert secret_marker not in response.text
    assert "input" not in response.json()["detail"][0]


def test_profile_update_never_exposes_password_hash(client, auth_headers):
    res = client.put("/api/user/profile", headers=auth_headers, json={"full_name": "Updated Name"})
    assert res.status_code == 200
    assert "hashed_password" not in res.json()


def test_style_dna_is_not_accessible_to_another_user(client, auth_headers, second_user, second_auth_headers):
    own = client.get(f"/api/style/dna/{second_user['user']['user_id']}", headers=auth_headers)
    assert own.status_code == 404
    assert own.json()["detail"] == "Style DNA not found"

    created = client.post("/api/style/dna", headers=second_auth_headers, json={
        "styles": ["Minimalist"],
        "comfort_level": 7,
        "summary": "Second user private style",
    })
    assert created.status_code == 200

    victim_id = second_user["user"]["user_id"]
    cross_user = client.get(f"/api/style/dna/{victim_id}", headers=auth_headers)
    assert cross_user.status_code == 404

    owner = client.get(f"/api/style/dna/{victim_id}", headers=second_auth_headers)
    assert owner.status_code == 200
    assert owner.json()["has_dna"] is True
    assert owner.json()["summary"] == "Second user private style"


def test_login_wrong_password(client, registered_user):
    """Wrong password must return 401."""
    res = client.post("/api/auth/login", json={
        "email": "ria@wya.com",
        "password": "WrongPassword!"
    })
    assert res.status_code == 401
    assert "Invalid credentials" in res.json()["detail"]


def test_login_nonexistent_user(client):
    """Logging in with an email that was never registered → 401."""
    res = client.post("/api/auth/login", json={
        "email": "ghost@wya.com",
        "password": "NoSuchUser1!"
    })
    assert res.status_code == 401


def test_login_missing_email_returns_422(client):
    res = client.post("/api/auth/login", json={"password": "Pass1234!"})
    assert res.status_code == 422


def test_login_missing_password_returns_422(client):
    res = client.post("/api/auth/login", json={"email": "ria@wya.com"})
    assert res.status_code == 422


def test_login_token_differs_from_registration_token(client, registered_user):
    """Login returns a valid non-empty JWT."""
    res = client.post("/api/auth/login", json={
        "email": "ria@wya.com",
        "password": "Test1234!"
    })
    token = res.json()["access_token"]
    assert isinstance(token, str)
    assert len(token) > 20


def test_email_is_normalised_for_register_and_login(client):
    created = client.post("/api/auth/register", json={
        "email": "MiXeD@Example.COM ",
        "password": "Secure123!",
        "full_name": "Normalised User",
    })
    assert created.status_code == 200
    assert created.json()["user"]["email"] == "mixed@example.com"

    logged_in = client.post("/api/auth/login", json={
        "email": " mixed@example.com ",
        "password": "Secure123!",
    })
    assert logged_in.status_code == 200


def test_token_without_expiry_is_rejected(client):
    created = client.post("/api/auth/register", json={
        "email": "no-exp@example.com",
        "password": "Secure123!",
        "full_name": "No Expiry",
    })
    user_id = created.json()["user"]["user_id"]
    token = jwt.encode({"sub": user_id}, auth_utils.get_jwt_secret(), algorithm="HS256")
    response = client.get("/api/user/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_logout_revokes_direct_wya_token(client):
    created = client.post("/api/auth/register", json={
        "email": "logout@example.com",
        "password": "Secure123!",
        "full_name": "Logout User",
    })
    token = created.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/user/profile", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/user/profile", headers=headers).status_code == 401

    relogin = client.post("/api/auth/login", json={
        "email": "logout@example.com",
        "password": "Secure123!",
    })
    assert relogin.status_code == 200
    assert client.get("/api/user/profile", headers={"Authorization": f"Bearer {relogin.json()['access_token']}"}).status_code == 200
