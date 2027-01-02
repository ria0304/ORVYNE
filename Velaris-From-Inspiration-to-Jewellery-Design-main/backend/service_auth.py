"""Shared-secret authentication for service-to-service calls.

The ORVYNE gateway is the only intended API client for this service. When
``SERVICE_AUTH_TOKEN`` is configured, every API request must present it in the
``X-Service-Token`` header. The standalone VELARIS frontend does not hold the
token, so local frontend development runs the service without it; outside
development the token is mandatory.
"""
from __future__ import annotations

import hmac
import os

from fastapi import Header, HTTPException


def _expected_token() -> str:
    return os.getenv("SERVICE_AUTH_TOKEN", "").strip()


def require_service_token(x_service_token: str = Header(default="")) -> None:
    expected = _expected_token()
    if not expected:
        environment = os.getenv("ORVYNE_ENV", "development").strip().lower()
        if environment in {"production", "staging"}:
            raise HTTPException(status_code=503, detail="Service authentication is not configured")
        return
    if not hmac.compare_digest(x_service_token, expected):
        raise HTTPException(status_code=401, detail="Invalid service token")
