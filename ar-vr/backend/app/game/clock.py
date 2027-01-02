"""Server-anchored game clock with dynamic time system.

The Lane clock runs 240 real seconds per game day, starting at 08:24 on
day 0 (mirrors frontend ``laneClock.ts``). Anchoring the clock server-side
at first contact (registration, or ``POST /api/game/clock``) makes the
authoritative day derivable: ``floor(((now - anchor) + START_ELAPSED) / DAY_SECONDS)``.

Key design principles:
- Time advances even while the player is offline; a returning player sees
  the world as it should be, not where they left it.
- Offline catch-up is O(1): the state is derived from elapsed time, not
  replayed tick by tick, so weeks away cost the same as minutes.
- Each destination can have its own local time offset relative to the global clock.
- Business opening/closing schedules are time-dependent.
- Time acceleration applies to offline periods so the world progresses naturally.
- All consumers read one shared clock/weather/season instead of keeping their own.
- Calendar and holiday integration is supported via season-aware functions.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from .. import database

# ─── Core clock constants ──────────────────────────────────────────────
DAY_SECONDS = 240
START_ELAPSED_SECONDS = 84
SIM_HOURS_PER_SIM_DAY = 24
SIM_DAYS_PER_SEASON = 7
SEASONS = ("spring", "summer", "autumn", "winter")

# 6-hour weather segments within a game day
WEATHER_SEGMENT_HOURS = 6

# Time acceleration factor: real seconds per sim second while offline
# 1 real minute = 2 sim hours during acceleration
OFFLINE_ACCELERATION_RATIO = 2  # 1 real min = 2 sim hours

# Season length in game days (used by events system)
SEASON_DAYS = 28

# ─── Business hour schedules per season ─────────────────────────────────
# Maps season name -> {"open": hour_0_23, "close": hour_0_23}
BUSINESS_HOURS: Dict[str, Dict[str, int]] = {
    "spring": {"open": 9, "close": 21},
    "summer": {"open": 8, "close": 22},
    "autumn": {"open": 10, "close": 20},
    "winter": {"open": 10, "close": 19},
}


# ─── Holiday calendar ───────────────────────────────────────────────────
# Maps season name -> {day_index_within_season: holiday_name}
HOLIDAY_CALENDAR: Dict[str, Dict[int, str]] = {
    "spring": {7: "Spring Festival", 21: "Garden Blessing"},
    "summer": {14: "Sun Celebration", 28: "Beach Festival"},
    "autumn": {7: "Harvest Festival", 21: "Equinox Celebration"},
    "winter": {7: "Winter Solstice", 21: "Yule Festival"},
}


# ──────────────────────────────────────────────────────────────────────
# UTC helpers
# ──────────────────────────────────────────────────────────────────────

def _as_utc(value: Any) -> Optional[datetime]:
    """Normalize a value to a timezone-aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return None


# ─── Day derivation ─────────────────────────────────────────────────────

def derived_day(anchor: Any, now: datetime | None = None) -> int:
    """Derive the game day from the anchored clock + elapsed time."""
    anchor_dt = _as_utc(anchor)
    if anchor_dt is None:
        return 0
    current = _as_utc(now) or datetime.now(timezone.utc)
    elapsed = (current - anchor_dt).total_seconds() + START_ELAPSED_SECONDS
    return max(0, int(elapsed // DAY_SECONDS))


def _world_row(db: Any, user_id: str, create: bool = False) -> Any:
    """Query or create the WorldStates row for a user."""
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if row is None and create:
        row = database.WorldStates(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def anchor_clock(db: Any, user_id: str) -> dict[str, Any]:
    """Anchor on first contact (idempotent); caller commits.

    Returns the anchor state including day_index and anchor timestamp.
    """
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


def current_hour(db: Any, user_id: str, *, real_now: Optional[datetime] = None) -> Optional[float]:
    """24-hour local time (0..24) for a user, or None when their clock is unanchored.

    Used by time-dependent gameplay (business opening hours) that must not
    invent a time when the world clock has not started.
    """
    row = _world_row(db, user_id, create=False)
    anchor = _as_utc(getattr(row, "game_clock_anchor_at", None)) if row is not None else None
    if anchor is None:
        return None
    local = compute_local_time(db, user_id, real_now=real_now)
    hour = int(local["hour"]) % 12
    if local["ampm"] == "pm":
        hour += 12
    return round(hour + float(local["minute"]) / 60.0, 4)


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


# ──────────────────────────────────────────────────────────────────────
# Destination-local time
# ──────────────────────────────────────────────────────────────────────

def compute_local_time(
    db: Any,
    user_id: str,
    *,
    destination_id: Optional[str] = None,
    real_now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compute the current local time for a user, optionally at a destination.

    If ``destination_id`` is given, the clock is offset by the destination's
    timezone offset.  If no offset is known, the global clock is returned
    unchanged.

    Returns a dict with: day_index, hour, minute, am_pm, period (am/pm/night),
    season, time_of_day_fraction.
    """
    now = real_now or datetime.now(timezone.utc)
    row = _world_row(db, user_id, create=False)
    anchor = _as_utc(getattr(row, "game_clock_anchor_at", None)) if row is not None else None

    if anchor is None:
        # Not yet anchored — return a neutral payload
        return {
            "day_index": 0,
            "hour": 8,
            "minute": 0,
            "ampm": "am",
            "period": "day",
            "season": "spring",
            "time_of_day_fraction": 0.35,
            "local": False,
        }

    # Global game day/hour from the anchored clock
    elapsed = (now - anchor).total_seconds() + START_ELAPSED_SECONDS
    global_day = int(elapsed // DAY_SECONDS)
    global_hour_fraction = (elapsed % DAY_SECONDS) / DAY_SECONDS * 24.0
    global_hour = int(global_hour_fraction)
    global_minute = int((global_hour_fraction % 1.0) * 60)

    # Destination-local time uses the authoritative destination registry.
    offset_minutes = 0
    if destination_id is not None:
        from ..world import destinations as world_destinations

        offset_minutes = world_destinations.timezone_offset_minutes(destination_id)

    # Apply offset to get local time. The offset is added to the absolute
    # minute-of-day once: adding the adjusted hours back onto global_hour
    # double-counted the hour (08:24 came back as 16:24).
    total_minutes = (global_hour * 60 + global_minute + offset_minutes) % (24 * 60)
    final_hour, final_minute = divmod(total_minutes, 60)

    # Compute season from global day
    season_index = (global_day // SIM_DAYS_PER_SEASON) % len(SEASONS)
    season = SEASONS[season_index]

    # Time-of-day fraction (0.0 .. 1.0)
    time_of_day_fraction = round((final_hour * 60 + final_minute) / (24 * 60), 6)

    # AM/PM and period (day/evening/night/morning)
    if final_hour < 12:
        ampm = "am"
        # morning: 6-12, day: 12-18, evening: 18-21, night: 21-24 -> but we use am/pm
        period = "morning" if 6 <= final_hour < 12 else "day"
    else:
        ampm = "pm"
        period = "evening" if 18 <= final_hour < 22 else "night"

    # Normalise hour for display (1-12)
    display_hour = final_hour % 12
    display_hour = 12 if display_hour == 0 else display_hour

    return {
        "day_index": global_day,
        "hour": display_hour,
        "minute": final_minute,
        "ampm": ampm,
        "period": period,
        "season": season,
        "time_of_day_fraction": time_of_day_fraction,
        "local": True,
        "offset_minutes": offset_minutes,
    }


# ──────────────────────────────────────────────────────────────────────
# Business hour scheduling
# ──────────────────────────────────────────────────────────────────────

def is_business_open(season: str, current_hour: int) -> bool:
    """Check if a generic business is open at the given hour for the given season."""
    hrs = BUSINESS_HOURS.get(season, BUSINESS_HOURS["spring"])
    return hrs["open"] <= current_hour < hrs["close"]


def next_business_open(season: str, current_hour: int) -> int:
    """Return the next hour (0-23) when a business opens, wrapping around the day."""
    hrs = BUSINESS_HOURS.get(season, BUSINESS_HOURS["spring"])
    if current_hour < hrs["open"]:
        return hrs["open"]
    # Wrap to next day
    return hrs["open"]


# ──────────────────────────────────────────────────────────────────────
# Calendar and holiday integration
# ──────────────────────────────────────────────────────────────────────

def is_holiday(season: str, day_index: int, holiday_calendar: Optional[Dict[str, Dict[int, str]]] = None) -> bool:
    """Check if a given day index falls on a holiday for the current season.

    ``day_index`` is the global game day.  The function computes the day's
    position within the current season and checks the holiday calendar.
    """
    if holiday_calendar is None:
        hc = dict(HOLIDAY_CALENDAR)
    else:
        hc = dict(holiday_calendar)

    # Compute season from day_index
    season_index = (max(0, int(day_index)) // SEASON_DAYS) % len(SEASONS)
    season = SEASONS[season_index]

    # Day index within the season (0..27)
    season_day_idx = (max(0, int(day_index)) % SEASON_DAYS)

    season_holidays = hc.get(season, {})
    return season_day_idx in season_holidays


def get_holiday_name(season: str, day_index: int, holiday_calendar: Optional[Dict[str, Dict[int, str]]] = None) -> Optional[str]:
    """Return the holiday name for a given day, or None if not a holiday."""
    if holiday_calendar is None:
        hc = dict(HOLIDAY_CALENDAR)
    else:
        hc = dict(holiday_calendar)

    season_index = (max(0, int(day_index)) // SEASON_DAYS) % len(SEASONS)
    season = SEASONS[season_index]
    season_day_idx = (max(0, int(day_index)) % SEASON_DAYS)

    season_holidays = hc.get(season, {})
    return season_holidays.get(season_day_idx)


# ──────────────────────────────────────────────────────────────────────
# Offline time advancement
# ──────────────────────────────────────────────────────────────────────

def advance_world_time(db: Any, user_id: str, real_seconds: int) -> Dict[str, Any]:
    """Advance the world clock by real seconds, accounting for offline acceleration.

    When a player is offline, the world still progresses. This function
    computes the effective sim seconds applied and returns the new state.

    ``real_seconds`` is the number of real seconds that passed (could be from
    an offline period).  The world accelerates so that 1 real minute ≈ 2 sim hours.
    """
    row = _world_row(db, user_id, create=True)

    # Apply acceleration: 1 real minute = OFFLINE_ACCELERATION_RATIO sim hours
    # So sim_seconds = real_seconds * (OFFLINE_ACCELERATION_RATIO / 60)
    effective_sim_seconds = real_seconds * OFFLINE_ACCELERATION_RATIO / 60.0

    # Update the anchor: advance it by the effective sim seconds
    existing_anchor = _as_utc(getattr(row, "game_clock_anchor_at", None))
    if existing_anchor is not None:
        new_anchor = existing_anchor + timedelta(seconds=effective_sim_seconds)
        row.game_clock_anchor_at = new_anchor
    else:
        # First contact: anchor at now, with the effective offset already considered
        # by the derived_day function when the player next reads the state.
        row.game_clock_anchor_at = datetime.now(timezone.utc)

    db.flush()

    # Return the new local time state
    return compute_local_time(db, user_id, real_now=datetime.now(timezone.utc))


# ──────────────────────────────────────────────────────────────────────
# Module exports
# ──────────────────────────────────────────────────────────────────────

__all__ = [
    "BUSINESS_HOURS",
    "DAY_SECONDS",
    "HOLIDAY_CALENDAR",
    "OFFLINE_ACCELERATION_RATIO",
    "SEASONS",
    "SEASON_DAYS",
    "SIM_DAYS_PER_SEASON",
    "SIM_HOURS_PER_SIM_DAY",
    "START_ELAPSED_SECONDS",
    "WEATHER_SEGMENT_HOURS",
    "_as_utc",
    "_world_row",
    "advance_world_time",
    "anchor_clock",
    "clock_payload",
    "compute_local_time",
    "current_hour",
    "derived_day",
    "get_holiday_name",
    "is_business_open",
    "is_holiday",
    "next_business_open",
    "resolve_day",
]