"""orvyne_common - the small shared core for ORVYNE's Python services.

Each service (gateway, BATISSE, WYA, TryOn, VELARIS, Luna Stylist) previously
re-implemented the same primitives. This package is the single home for the
ones with no service-specific behaviour: signed service tokens, environment
parsing, CORS origin resolution, logging setup and a fixed-window rate limiter.

Stdlib only, so every service can vendor or pip-install it without dragging
in another service's dependency tree.
"""

from .env import env_bool, env_int, env_list, env_str
from .logging_setup import configure_logging
from .rate_limit import FixedWindowLimiter
from .service_tokens import (
    TokenError,
    decode_token,
    encode_token,
    sign_service_token,
    verify_service_token,
)

__all__ = [
    "FixedWindowLimiter",
    "TokenError",
    "configure_logging",
    "decode_token",
    "encode_token",
    "env_bool",
    "env_int",
    "env_list",
    "env_str",
    "sign_service_token",
    "verify_service_token",
]
