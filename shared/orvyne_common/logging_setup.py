"""One logging setup for every ORVYNE service: same format, service-tagged."""
from __future__ import annotations

import logging


def configure_logging(service: str, level: str = "INFO") -> logging.Logger:
    """Configure root logging once and return this service's logger.

    Idempotent: repeated calls (tests, reloads) do not stack handlers.
    """
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(
            f"%(asctime)s %(levelname)s [{service}] %(name)s: %(message)s",
        ))
        root.addHandler(handler)
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    return logging.getLogger(service)
