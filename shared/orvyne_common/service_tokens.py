"""Minimal HS256 JWT primitives shared by every ORVYNE service.

Stdlib only (hmac/hashlib/base64/json), so a downstream service can verify a
gateway-signed identity token without adding PyJWT. The payload contract:
``iss`` (issuer), ``aud`` (service name), ``sub`` (user id), ``iat``/``exp``.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional

DEFAULT_ISSUER = "orvyne-gateway"
DEFAULT_TTL_SECONDS = 60


class TokenError(Exception):
    """Raised when a token is malformed, unsigned or expired."""


def _b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def encode_token(claims: Dict[str, Any], secret: str) -> str:
    if not secret:
        raise TokenError("a signing secret is required")
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url_encode(json.dumps(claims, separators=(",", ":")).encode())
    signature = hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(signature)}"


def decode_token(
    token: str,
    secret: str,
    *,
    audience: Optional[str] = None,
    issuer: Optional[str] = None,
    now: Optional[float] = None,
    leeway: int = 0,
) -> Dict[str, Any]:
    """Verify signature + time claims and return the payload.

    Raises TokenError for anything that is not a valid, unexpired HS256 token.
    """
    if not token or not secret:
        raise TokenError("token and secret are required")
    try:
        header_b64, payload_b64, signature_b64 = token.split(".")
        signing_input = f"{header_b64}.{payload_b64}".encode()
        expected = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64url_decode(signature_b64)):
            raise TokenError("bad signature")
        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            raise TokenError("unsupported algorithm")
        claims = json.loads(_b64url_decode(payload_b64))
    except TokenError:
        raise
    except Exception as exc:  # malformed input is an auth failure, not a crash
        raise TokenError("malformed token") from exc
    current = time.time() if now is None else now
    expires = claims.get("exp")
    if not isinstance(expires, (int, float)) or expires + leeway <= current:
        raise TokenError("token expired")
    not_before = claims.get("nbf")
    if isinstance(not_before, (int, float)) and not_before - leeway > current:
        raise TokenError("token not yet valid")
    if audience is not None and claims.get("aud") != audience:
        raise TokenError("wrong audience")
    if issuer is not None and claims.get("iss") != issuer:
        raise TokenError("wrong issuer")
    return claims


def sign_service_token(
    user_id: str,
    audience: str,
    secret: str,
    *,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    issuer: str = DEFAULT_ISSUER,
    now: Optional[float] = None,
) -> str:
    """Short-lived identity token for one downstream service call."""
    subject = str(user_id or "").strip()
    if not subject:
        raise TokenError("user_id is required")
    issued = int(time.time() if now is None else now)
    return encode_token(
        {
            "iss": issuer,
            "aud": str(audience),
            "sub": subject,
            "iat": issued,
            "exp": issued + max(1, int(ttl_seconds)),
        },
        secret,
    )


def verify_service_token(
    token: str,
    secret: str,
    audience: str,
    *,
    issuer: str = DEFAULT_ISSUER,
    now: Optional[float] = None,
) -> str:
    """Return the user id a valid token names, raising TokenError otherwise."""
    claims = decode_token(token, secret, audience=audience, issuer=issuer, now=now)
    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise TokenError("token names no user")
    return subject
