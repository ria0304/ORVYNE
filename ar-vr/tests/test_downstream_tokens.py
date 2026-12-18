"""Downstream signed identity tokens (gateway side)."""

from __future__ import annotations

import jwt
import pytest
from app import config, downstream_tokens


def test_signed_token_carries_identity_and_audience():
    token = downstream_tokens.sign_downstream_token("user-1", "tryon")
    claims = jwt.decode(
        token,
        downstream_tokens.downstream_secret(),
        algorithms=["HS256"],
        audience="tryon",
        issuer=downstream_tokens.TOKEN_ISSUER,
    )
    assert claims["sub"] == "user-1"
    assert claims["aud"] == "tryon"
    assert claims["exp"] > claims["iat"]


def test_token_is_audience_scoped():
    token = downstream_tokens.sign_downstream_token("user-2", "batisse")
    with pytest.raises(jwt.InvalidAudienceError):
        jwt.decode(
            token,
            downstream_tokens.downstream_secret(),
            algorithms=["HS256"],
            audience="tryon",
        )


def test_headers_and_empty_subject():
    headers = downstream_tokens.downstream_headers("user-3", "velaris")
    assert downstream_tokens.HEADER_NAME in headers
    with pytest.raises(ValueError):
        downstream_tokens.sign_downstream_token("", "tryon")


def test_dedicated_secret_wins(monkeypatch):
    monkeypatch.setenv("DOWNSTREAM_AUTH_SECRET", "dedicated-secret")
    assert downstream_tokens.downstream_secret() == "dedicated-secret"
    monkeypatch.delenv("DOWNSTREAM_AUTH_SECRET")
    assert downstream_tokens.downstream_secret() == config.INTEGRATION_JWT_SECRET
