"""Guest-library auth model.

A client calls POST /api/users once, gets back an opaque id, and sends it as
the X-User-Id header on every request after that.

Downstream trust: when the ORVYNE gateway calls this service it also presents
a short-lived signed identity token (X-User-Token, HS256, audience "tryon",
issuer "orvyne-gateway"). Once DOWNSTREAM_AUTH_SECRET is configured, a bare
X-User-Id header is refused - anyone who can reach this service could
otherwise impersonate any user id. Without the secret (local dev, tests) the
legacy guest header keeps working.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
from typing import Optional

from database import models
from database.database import get_db
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

DOWNSTREAM_AUTH_SECRET = os.getenv("DOWNSTREAM_AUTH_SECRET", "").strip()
_TOKEN_ISSUER = "orvyne-gateway"  # noqa: S105  (JWT issuer, not a password)
_TOKEN_AUDIENCE = "tryon"  # noqa: S105  (JWT audience, not a password)


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def verify_user_token(token: str) -> Optional[str]:
    """Return the user id a signed gateway token names, or None if invalid.

    Stdlib-only HS256 verification (no PyJWT dependency in this service):
    constant-time signature compare, then issuer/audience/expiry checks.
    """
    if not DOWNSTREAM_AUTH_SECRET or not token:
        return None
    try:
        header_b64, payload_b64, signature_b64 = token.split(".")
        signing_input = f"{header_b64}.{payload_b64}".encode()
        expected = hmac.new(DOWNSTREAM_AUTH_SECRET.encode(), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64url_decode(signature_b64)):
            return None
        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            return None
        claims = json.loads(_b64url_decode(payload_b64))
        if claims.get("iss") != _TOKEN_ISSUER or claims.get("aud") != _TOKEN_AUDIENCE:
            return None
        if int(claims.get("exp") or 0) <= time.time():
            return None
        subject = str(claims.get("sub") or "").strip()
        return subject or None
    except Exception:
        logger.warning("unexpected error in %s", "verify_user_token", exc_info=True)
        return None


def get_current_user(
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
    x_user_token: Optional[str] = Header(default=None, alias="X-User-Token"),
    db: Session = Depends(get_db),
) -> models.User:
    if x_user_token:
        verified_id = verify_user_token(x_user_token)
        if not verified_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="X-User-Token is invalid or expired",
            )
        if x_user_id and x_user_id != verified_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="X-User-Token does not match X-User-Id",
            )
        x_user_id = verified_id
    elif x_user_id and DOWNSTREAM_AUTH_SECRET:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-User-Id alone is not accepted: the gateway must sign a user token",
        )
    if not x_user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-User-Id header is required",
        )
    user = db.query(models.User).filter(models.User.id == x_user_id).first()
    if not user:
        # 401, not 404: a stale/unknown guest id is an auth problem, not a
        # missing-resource problem - and api.ts only auto-clears localStorage
        # and re-registers on 401. Returning 404 here left users permanently
        # stuck once their guest id fell out of the DB (e.g. fresh clone,
        # DB reset) since nothing ever cleared the stale id client-side.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user
