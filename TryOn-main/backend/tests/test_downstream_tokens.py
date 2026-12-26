"""Downstream signed identity tokens: bare X-User-Id must stop being enough.

Mirrors the gateway's ar-vr/backend/app/downstream_tokens.py contract: HS256,
issuer "orvyne-gateway", audience "tryon", short expiry.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

PROTECTED = "/api/garments"


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def sign(secret: str, sub: str, *, aud: str = "tryon", iss: str = "orvyne-gateway", exp_offset: int = 60) -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    now = int(time.time())
    payload = _b64url(json.dumps({"iss": iss, "aud": aud, "sub": sub, "iat": now, "exp": now + exp_offset}).encode())
    signature = hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url(signature)}"


def _create_user(client) -> str:
    created = client.post("/api/users")
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_bare_user_header_is_refused_when_secret_configured(client, monkeypatch):
    import auth

    monkeypatch.setattr(auth, "DOWNSTREAM_AUTH_SECRET", "shared-secret", raising=True)
    user_id = _create_user(client)
    refused = client.get(PROTECTED, headers={"X-User-Id": user_id})
    assert refused.status_code == 401
    assert "token" in refused.json()["detail"].lower()


def test_signed_token_identifies_the_user(client, monkeypatch):
    import auth

    monkeypatch.setattr(auth, "DOWNSTREAM_AUTH_SECRET", "shared-secret", raising=True)
    user_id = _create_user(client)
    token = sign("shared-secret", user_id)
    ok = client.get(PROTECTED, headers={"X-User-Token": token})
    assert ok.status_code == 200, ok.text
    # Matching id header alongside the token is fine.
    both = client.get(PROTECTED, headers={"X-User-Token": token, "X-User-Id": user_id})
    assert both.status_code == 200, both.text


def test_token_rejections(client, monkeypatch):
    import auth

    monkeypatch.setattr(auth, "DOWNSTREAM_AUTH_SECRET", "shared-secret", raising=True)
    user_id = _create_user(client)
    cases = {
        "wrong secret": sign("other-secret", user_id),
        "wrong audience": sign("shared-secret", user_id, aud="batisse"),
        "wrong issuer": sign("shared-secret", user_id, iss="someone-else"),
        "expired": sign("shared-secret", user_id, exp_offset=-5),
    }
    for label, token in cases.items():
        response = client.get(PROTECTED, headers={"X-User-Token": token})
        assert response.status_code == 401, f"{label}: {response.text}"
    mismatch = client.get(
        PROTECTED,
        headers={"X-User-Token": sign("shared-secret", user_id), "X-User-Id": "someone-else"},
    )
    assert mismatch.status_code == 403


def test_legacy_header_still_works_without_secret(client, monkeypatch):
    import auth

    monkeypatch.setattr(auth, "DOWNSTREAM_AUTH_SECRET", "", raising=True)
    user_id = _create_user(client)
    ok = client.get(PROTECTED, headers={"X-User-Id": user_id})
    assert ok.status_code == 200, ok.text
