"""WebSocket message security: sliding-window rate limiting and replay defence.

Designed for the presence socket but usable by any scoped WS endpoint.

Security properties:
  - True sliding-window rate limit (per user + scope), not a fixed counter.
  - Replay protection based on message identity (explicit id when present),
    scoped to (scope, user) so a message cannot be replayed into another scope.
  - Content-hash fallback for messages without an explicit id, with a short
    window so legitimate repeated actions (ping/movement) are not rejected.
  - Bounded memory: replay and rate state are capped and pruned.
  - Client timestamps cannot extend replay validity: identities including a
    client timestamp are only accepted within a bounded skew of server time.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from collections import deque
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

# Default policy
DEFAULT_MAX_PER_SECOND = 10
RATE_WINDOW_SECONDS = 1.0
REPLAY_WINDOW_SECONDS = 5.0
CONTENT_REPLAY_WINDOW_SECONDS = 0.5
MAX_TRACKED_IDENTITIES = 2048
MAX_CLIENT_TIME_SKEW_SECONDS = 30
ID_FIELDS = ("mid", "msg_id", "id", "nonce", "request_id")
# Message types whose repeats are legitimate at high frequency; these rely on
# rate limiting and their own flood guards rather than content-hash replay.
IDEMPONTENT_TYPES = frozenset({"ping", "pong", "update", "companion", "chat", "emote"})


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))


class SlidingWindowRateLimiter:
    """Per-key sliding-window rate limiter with bounded state."""

    def __init__(self, max_per_second: int = DEFAULT_MAX_PER_SECOND,
                 window_seconds: float = RATE_WINDOW_SECONDS):
        self.max_per_second = max_per_second
        self.window_seconds = window_seconds
        self._events: Dict[Tuple[str, str], deque] = {}

    def allow(self, scope: str, user_id: str, *, now: Optional[float] = None) -> bool:
        now = time.time() if now is None else now
        key = (scope, user_id)
        events = self._events.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while events and events[0] <= cutoff:
            events.popleft()
        if len(events) >= self.max_per_second:
            return False
        events.append(now)
        return True

    def drop(self, scope: str, user_id: str) -> None:
        self._events.pop((scope, user_id), None)

    @property
    def tracked_keys(self) -> int:
        return len(self._events)


class ReplayGuard:
    """Scoped replay detection using message identity, with bounded memory."""

    def __init__(self, replay_window: float = REPLAY_WINDOW_SECONDS,
                 content_window: float = CONTENT_REPLAY_WINDOW_SECONDS):
        self.replay_window = replay_window
        self.content_window = content_window
        # identity -> last accepted timestamp
        self._seen: Dict[str, float] = {}
        # identity -> (scope, user) so disconnected scopes can be cleaned up
        self._scope_of: Dict[str, Tuple[str, str]] = {}
        self._order: deque = deque()

    @staticmethod
    def message_identity(message: Dict[str, Any], scope: str, user_id: str) -> Tuple[str, bool]:
        """Return (identity, had_explicit_id).

        Explicit ids are preferred and are combined with scope + user so a
        captured message cannot be replayed in a different scope or by a
        different user. For messages without an id we fall back to a content
        hash, flagged so the caller can apply a shorter window.
        """
        for field in ID_FIELDS:
            value = message.get(field)
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                ident = f"{scope}|{user_id}|{field}={value}"
                return hashlib.sha256(ident.encode("utf-8")).hexdigest(), True
        # Content-hash fallback (exclude volatile fields that change naturally)
        payload = {k: v for k, v in message.items() if k not in ("at", "timestamp", "ts", "time")}
        return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest(), False

    def check(self, message: Dict[str, Any], scope: str, user_id: str,
              *, now: Optional[float] = None) -> Tuple[bool, str]:
        """Return (is_acceptable, reason). False means a replay was detected."""
        now = time.time() if now is None else now
        # Reject manipulated client timestamps: if present, they must be close
        # to server time. This prevents extending replay validity artificially.
        client_ts = None
        for key in ("ts", "timestamp", "at", "time"):
            v = message.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                client_ts = float(v)
                break
        if client_ts is not None and abs(client_ts - now) > MAX_CLIENT_TIME_SKEW_SECONDS:
            return False, "timestamp_skew"

        identity, explicit = self.message_identity(message, scope, user_id)
        window = self.replay_window if explicit else self.content_window
        # Idempotent, high-frequency message types with no explicit id are not
        # replay-checked by content (they rely on rate limiting + flood guards).
        if not explicit and str(message.get("type")) in IDEMPONTENT_TYPES:
            return True, "ok"

        last = self._seen.get(identity)
        if last is not None and (now - last) < window:
            return False, "replay"

        self._seen[identity] = now
        self._scope_of[identity] = (scope, user_id)
        self._order.append(identity)
        self._prune(now)
        return True, "ok"

    def _prune(self, now: float) -> None:
        while len(self._order) > MAX_TRACKED_IDENTITIES:
            old = self._order.popleft()
            self._seen.pop(old, None)
            self._scope_of.pop(old, None)
        for ident, ts in list(self._seen.items()):
            if now - ts > self.replay_window:
                self._seen.pop(ident, None)
                self._scope_of.pop(ident, None)

    def drop_scope(self, scope: str, user_id: str) -> None:
        """Remove all replay identities for a scope/user on disconnect."""
        for ident, owner in list(self._scope_of.items()):
            if owner == (scope, user_id):
                self._scope_of.pop(ident, None)
                self._seen.pop(ident, None)

    @property
    def tracked(self) -> int:
        return len(self._seen)
