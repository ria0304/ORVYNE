"""Fixed-window in-memory rate limiter.

The gateway uses slowapi for HTTP limits; this is the dependency-free
primitive for services and workers that need the same "N per window per key"
rule without a framework: one dict of window counters, pruned on access.
"""
from __future__ import annotations

import time
from typing import Dict, Optional


class FixedWindowLimiter:
    def __init__(self, limit: int, window_seconds: float) -> None:
        if limit <= 0:
            raise ValueError("limit must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.limit = int(limit)
        self.window_seconds = float(window_seconds)
        self._windows: Dict[str, tuple[float, int]] = {}

    def allow(self, key: str, now: Optional[float] = None) -> bool:
        """Count one event for ``key``; False when the window is exhausted."""
        current = time.monotonic() if now is None else now
        window_start, count = self._windows.get(key, (current, 0))
        if current - window_start >= self.window_seconds:
            window_start, count = current, 0
        count += 1
        self._windows[key] = (window_start, count)
        return count <= self.limit

    def remaining(self, key: str, now: Optional[float] = None) -> int:
        current = time.monotonic() if now is None else now
        window_start, count = self._windows.get(key, (current, 0))
        if current - window_start >= self.window_seconds:
            return self.limit
        return max(0, self.limit - count)

    def prune(self, now: Optional[float] = None) -> int:
        """Drop expired windows; returns how many keys were removed."""
        current = time.monotonic() if now is None else now
        stale = [key for key, (start, _) in self._windows.items() if current - start >= self.window_seconds]
        for key in stale:
            del self._windows[key]
        return len(stale)
