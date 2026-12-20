"""Short-lived signed identity tokens for downstream services.

Downstream calls previously carried either a shared static service token
(BATISSE/VELARIS) or a bare ``X-User-Id`` header (TryOn) that anyone could
forge. The gateway now signs a 60-second HS256 token per call carrying the
user it acts for; services verify it with the shared downstream secret
(``DOWNSTREAM_AUTH_SECRET``) before trusting any identity.

The token is additive: existing headers stay for older downstream builds,
and a service only *enforces* the token once it has the secret configured
(see each service's auth module).
"""
from __future__ import annotations

import os
import time
import uuid

import jwt

from ..app import config

TOKEN_TTL_SECONDS = 60
TOKEN_ISSUER = "orvyne-gateway"  # noqa: S105  (JWT issuer, not a password)
HEADER_NAME = "X-User-Token"


def downstream_secret() -> str:
    """Shared signing secret: dedicated env first, gateway JWT secret as fallback."""
    return os.getenv("DOWNSTREAM_AUTH_SECRET", "").strip() or config.INTEGRATION_JWT_SECRET


def sign_downstream_token(user_id: str, audience: str, ttl_seconds: int = TOKEN_TTL_SECONDS) -> str:
    """Sign a short-lived token naming ``user_id`` for one downstream service.

    ``audience`` is the service name (``tryon``, ``batisse``, ``velaris``) so a
    token minted for one service cannot be replayed against another.
    """
    subject = str(user_id or "").strip()
    if not subject:
        raise ValueError("user_id is required to sign a downstream token")
    now = int(time.time())
    claims = {
        "iss": TOKEN_ISSUER,
        "aud": str(audience),
        "sub": subject,
        "iat": now,
        "exp": now + max(1, int(ttl_seconds)),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, downstream_secret(), algorithm="HS256")


def downstream_headers(user_id: str, audience: str) -> dict[str, str]:
    """Headers carrying the signed identity for one downstream call."""
    return {HEADER_NAME: sign_downstream_token(user_id, audience)}
