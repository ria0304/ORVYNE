import ipaddress
import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

logger = logging.getLogger(__name__)

_TRUSTED_PROXIES = {
    ip.strip() for ip in os.getenv("TRUSTED_PROXY_IPS", "").split(",") if ip.strip()
}


def _is_trusted_proxy(peer: str) -> bool:
    for trusted in _TRUSTED_PROXIES:
        if peer == trusted:
            return True
        try:
            if ipaddress.ip_address(peer) in ipaddress.ip_network(trusted, strict=False):
                return True
        except ValueError:
            continue
    return False


def client_key(request: Request) -> str:
    peer = request.client.host if request.client else get_remote_address(request)
    if not peer or not _is_trusted_proxy(peer):
        return peer

    forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()[:128]
    if not forwarded:
        return peer
    try:
        ipaddress.ip_address(forwarded)
    except ValueError:
        return peer
    return forwarded


_DEFAULT_LIMIT = os.getenv("RATE_LIMIT_DEFAULT", "300/minute").strip() or "300/minute"

limiter = Limiter(
    key_func=client_key,
    default_limits=[_DEFAULT_LIMIT],
    headers_enabled=True,
    enabled=os.getenv("RATE_LIMIT_ENABLED", "true").lower() != "false",
)


async def rate_limit_handler(_: Request, exc: RateLimitExceeded):
    try:
        wait = int(exc.limit.limit.get_expiry())
    except Exception:
        logger.warning("unexpected error in %s", "rate_limit_handler", exc_info=True)
        wait = 60
    return JSONResponse(
        status_code=429,
        content={
            "detail": f"Rate limit exceeded. Please try again in {wait} seconds.",
            "retry_after": wait,
        },
        headers={"Retry-After": str(wait)},
    )


def init_rate_limiter(app: FastAPI) -> None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)
