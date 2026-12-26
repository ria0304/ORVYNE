from __future__ import annotations

import pytest
from orvyne_common.service_tokens import (
    TokenError,
    decode_token,
    sign_service_token,
    verify_service_token,
)

SECRET = "unit-test-secret-that-is-long-enough"


def test_round_trip_names_the_user():
    token = sign_service_token("user-1", "tryon", SECRET, now=1000)
    assert verify_service_token(token, SECRET, "tryon", now=1001) == "user-1"


def test_audience_is_enforced():
    token = sign_service_token("user-1", "tryon", SECRET, now=1000)
    with pytest.raises(TokenError):
        verify_service_token(token, SECRET, "batisse", now=1001)


def test_expiry_is_enforced():
    token = sign_service_token("user-1", "tryon", SECRET, ttl_seconds=60, now=1000)
    with pytest.raises(TokenError):
        verify_service_token(token, SECRET, "tryon", now=1061)


def test_tampering_and_wrong_secret_fail():
    token = sign_service_token("user-1", "tryon", SECRET, now=1000)
    with pytest.raises(TokenError):
        verify_service_token(token, "another-secret-that-is-long-enough", "tryon", now=1001)
    header, payload, signature = token.split(".")
    forged = f"{header}.{payload[:-2]}AA.{signature}"
    with pytest.raises(TokenError):
        decode_token(forged, SECRET, now=1001)


def test_malformed_input_is_a_token_error():
    with pytest.raises(TokenError):
        decode_token("not-a-token", SECRET)
    with pytest.raises(TokenError):
        sign_service_token("", "tryon", SECRET)
