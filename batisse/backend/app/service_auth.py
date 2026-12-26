"""Shared-secret authentication for service-to-service calls.

The ORVYNE gateway is the only intended API client for this service. When
``SERVICE_AUTH_TOKEN`` is configured, every API request must present it in the
``X-Service-Token`` header. The standalone BATISSE frontend does not hold the
token, so local frontend development runs the service without it; outside
development the token is mandatory.
"""
from __future__ import annotations

import hmac

from fastapi import Header, HTTPException

from . import config


def require_service_token(x_service_token: str = Header(default="")) -> None:
    expected = config.SERVICE_AUTH_TOKEN
    if not expected:
        if config.ENVIRONMENT in {"production", "staging"}:
            raise HTTPException(status_code=503, detail="Service authentication is not configured")
        return
    if not hmac.compare_digest(x_service_token, expected):
        raise HTTPException(status_code=401, detail="Invalid service token")
