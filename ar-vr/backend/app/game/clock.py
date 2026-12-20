"""Server-anchored game clock.

The Lane clock runs 240 real seconds per game day, starting at 08:24 on
day 0 (mirrors frontend ``laneClock.ts``). Reward endpoints historically
trusted the client-supplied ``day_index``, which lets a caller farm per-day
rewards by inventing days. Anchoring the clock server-side at first clock
contact (registration, or ``POST /api/game/clock``) makes the authoritative
day derivable: ``floor(((now - anchor) + START_ELAPSED) / DAY_SECONDS)``.

``resolve_day`` honours the derived day only once an anchor exists;
unanchored (legacy/pre-clock) users keep their body day so existing flows
and tests are unaffected. Reward endpoints must never auto-anchor — only
registration and the explicit clock POST do.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ...app import database

DAY_SECONDS = 240
START_ELAPSED_SECONDS = 84


def _as_utc(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return None


def derived_day(anchor: Any, now: datetime | None = None) -> int:
    anchor_dt = _as_utc(anchor)
    if anchor_dt is None:
        return 0
    current = now or datetime.now(timezone.utc)
    elapsed = (current - anchor_dt).total_seconds() + START_ELAPSED_SECONDS
    return max(0, int(elapsed // DAY_SECONDS))


def _world_row(db: Any, user_id: str, create: bool = False):
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if row is None and create:
        row = database.WorldStates(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def anchor_clock(db: Any, user_id: str) -> dict[str, Any]:
    """Anchor on first contact (idempotent); caller commits."""
    row = _world_row(db, user_id, create=True)
    anchor = _as_utc(getattr(row, "game_clock_anchor_at", None))
    if anchor is None:
        anchor = datetime.now(timezone.utc)
        row.game_clock_anchor_at = anchor
        db.flush()
    return {
        "anchored": True,
        "day_index": derived_day(anchor),
        "anchor_at": anchor.isoformat(),
        "day_seconds": DAY_SECONDS,
    }


def clock_payload(db: Any, user_id: str) -> dict[str, Any]:
    """Read-only clock state; never creates or anchors."""
    row = _world_row(db, user_id, create=False)
    anchor = _as_utc(getattr(row, "game_clock_anchor_at", None)) if row is not None else None
    if anchor is None:
        return {"anchored": False, "day_index": None, "anchor_at": None, "day_seconds": DAY_SECONDS}
    return {
        "anchored": True,
        "day_index": derived_day(anchor),
        "anchor_at": anchor.isoformat(),
        "day_seconds": DAY_SECONDS,
    }


def resolve_day(db: Any, user_id: str, body_day: Any) -> int:
    """Authoritative day for reward dedupe: derived when anchored, else body."""
    row = _world_row(db, user_id, create=False)
    anchor = _as_utc(getattr(row, "game_clock_anchor_at", None)) if row is not None else None
    if anchor is not None:
        return derived_day(anchor)
    try:
        return max(0, int(body_day or 0))
    except (TypeError, ValueError):
        return 0
