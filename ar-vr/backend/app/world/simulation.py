"""World Simulation System — the living world that exists without the player.

The simulation is driven by the server-anchored game clock stored on the
player's ``WorldStates`` row (240 real seconds per game day, starting 08:24).
That means:

  - Time advances even while the player is offline; a returning player sees
    the world as it should be *now*, not where they left it.
  - Every subsystem (NPC schedules, Luna, commissions, style advice) can read
    one shared clock/weather/season instead of keeping its own.
  - Offline catch-up is O(1): the state is *derived* from elapsed time rather
    than replayed tick by tick, so weeks away cost the same as minutes.

Weather and daily events are deterministic functions of (user, day, season),
so two requests in the same segment never disagree, and a restart reproduces
exactly the same world.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .. import database
from ..game.clock import DAY_SECONDS, START_ELAPSED_SECONDS

logger = logging.getLogger(__name__)

# ── Simulation clock ───────────────────────────────────────────────────────

SECONDS_PER_REAL_MINUTE = 60
MINUTES_PER_SIM_HOUR = 30  # legacy pacing constant (30 real seconds = 1 sim hour)
SIM_HOURS_PER_SIM_DAY = 24
SIM_DAYS_PER_SEASON = 7  # 7 sim days = 1 season
SEASONS = ("spring", "summer", "autumn", "winter")

# Weather types
WEATHER_TYPES = ("clear", "cloudy", "rain", "snow", "storm")

# World event types
EVENT_TYPES = ("festival", "market", "holiday", "concert", "exhibition", "none")

# Event probability per season (chance per sim day)
EVENT_PROBS: dict[str, dict[str, float]] = {
    "spring": {"festival": 0.05, "market": 0.08, "holiday": 0.02, "concert": 0.03, "exhibition": 0.04, "none": 0.76},
    "summer": {"festival": 0.08, "market": 0.10, "holiday": 0.05, "concert": 0.05, "exhibition": 0.03, "none": 0.74},
    "autumn": {"festival": 0.06, "market": 0.07, "holiday": 0.04, "concert": 0.03, "exhibition": 0.05, "none": 0.75},
    "winter": {"festival": 0.10, "market": 0.05, "holiday": 0.15, "concert": 0.05, "exhibition": 0.05, "none": 0.60},
}
# Season-to-weather probabilities (changes per season)
SEASON_WEATHER_PROBS: dict[str, dict[str, float]] = {
    "spring": {"clear": 0.4, "cloudy": 0.3, "rain": 0.2, "snow": 0.05, "storm": 0.05},
    "summer": {"clear": 0.5, "cloudy": 0.3, "rain": 0.15, "snow": 0.0, "storm": 0.05},
    "autumn": {"clear": 0.4, "cloudy": 0.35, "rain": 0.2, "snow": 0.02, "storm": 0.03},
    "winter": {"clear": 0.3, "cloudy": 0.4, "rain": 0.15, "snow": 0.1, "storm": 0.05},
}

# Shop restock cycle (in sim days)
SHOP_RESTOCK_CYCLE = 3

# Events last this many game hours inside their day.
EVENT_WINDOW_HOURS = 8
# One weather segment lasts this many game hours.
WEATHER_SEGMENT_HOURS = 6

_EVENT_TITLES = {
    "festival": "Lane Festival",
    "market": "Market Day",
    "holiday": "Neighbourhood Holiday",
    "concert": "Town Concert",
    "exhibition": "Gallery Exhibition",
}


def _get_district_event(district: str, season: str) -> Dict[str, Any]:
    """Get a town-appropriate event based on district and season.
    
    This is a standalone function (not a method) to avoid indentation issues
    with the WorldSimulation class."""
    event_map = {
        "shopping-district": {
            "spring": "Spring Market",
            "summer": "Summer Sale",
            "autumn": "Harvest Sale",
            "winter": "Winter Clearance",
        },
        "jewellery-district": {
            "spring": "Spring Blossom Exhibition",
            "summer": "Summer Sparkle",
            "autumn": "Autumn Gems",
            "winter": "Winter Diamonds",
        },
        "entertainment-district": {
            "spring": "Spring Performance",
            "summer": "Summer Concert Series",
            "autumn": "Autumn Theatre",
            "winter": "Winter Festival Stage",
        },
        "residential-district": {
            "spring": "Neighbourhood Clean-up",
            "summer": "Summer Block Party",
            "autumn": "Autumn Harvest Gathering",
            "winter": "Winter Warmth Drive",
        },
        "cafe-street": {
            "spring": "Café Spring Festival",
            "summer": "Summer BBQ Days",
            "autumn": "Autumn Coffee Festival",
            "winter": "Winter Warmth Café",
        },
    }
    district_events = event_map.get(district, event_map.get("shopping-district", {}))
    event_name = district_events.get(season, "Community Market")
    
    return {
        "id": f"district_{district}_{season}:0",
        "type": "festival",
        "title": event_name,
        "active": False,
    }


def _as_utc(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return None


def _fraction(*parts: Any) -> float:
    """Stable 0..1 hash of the given parts (no global RNG state)."""
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def _weighted(roll: float, weights: Dict[str, float]) -> str:
    cumulative = 0.0
    for name, weight in weights.items():
        cumulative += weight
        if roll <= cumulative:
            return name
    return next(iter(weights))


def season_for_day(day_index: int) -> str:
    return SEASONS[(max(0, int(day_index)) // SIM_DAYS_PER_SEASON) % len(SEASONS)]


def weather_for(user_id: str, day_index: int, hour: float, season: str) -> str:
    """Deterministic weather for one user, day and 6-hour segment."""
    segment = int(max(0.0, min(23.99, float(hour))) // WEATHER_SEGMENT_HOURS)
    weights = SEASON_WEATHER_PROBS.get(season, SEASON_WEATHER_PROBS["spring"])
    return _weighted(_fraction(user_id or "world", day_index, segment, "weather"), weights)


def event_for(user_id: str, day_index: int, season: str) -> Dict[str, Any]:
    """Deterministic daily world event with its active window."""
    weights = EVENT_PROBS.get(season, EVENT_PROBS["spring"])
    kind = _weighted(_fraction(user_id or "world", day_index, "event"), weights)
    if kind == "none":
        return {"id": f"none:{day_index}", "type": "none", "day": day_index, "active": False}
    # Events run in the middle of the day and move slightly per day.
    start = 8 + int(_fraction(user_id or "world", day_index, "event-start") * 6)
    return {
        "id": f"{kind}:{day_index}",
        "type": kind,
        "title": _EVENT_TITLES.get(kind, kind.title()),
        "day": day_index,
        "start_hour": start,
        "end_hour": start + EVENT_WINDOW_HOURS,
        "active": False,  # filled in by the simulation based on the current hour
    }


class WorldSimulation:
    """Per-user living-world simulation backed by the authoritative clock."""

    def __init__(self, db: Any, user_id: str = "", *, now: Optional[datetime] = None):
        self.db = db
        self.user_id = user_id or ""
        self._now_override = _as_utc(now)
        self.state: Dict[str, Any] = self._refresh()

    def _now(self) -> datetime:
        return self._now_override or datetime.now(timezone.utc)

    # ── Persistence ────────────────────────────────────────────────────

    def _row(self, create: bool = True):
        row = self.db.query(database.WorldStates).filter_by(user_id=self.user_id).first()
        if row is None and create:
            row = database.WorldStates(user_id=self.user_id)
            self.db.add(row)
            self.db.flush()
        return row

    @staticmethod
    def _day_hour(anchor: datetime, moment: datetime) -> tuple[int, float]:
        """(game day, game hour) for one moment relative to the clock anchor."""
        elapsed = max(0.0, (moment - anchor).total_seconds()) + START_ELAPSED_SECONDS
        return int(elapsed // DAY_SECONDS), ((elapsed % DAY_SECONDS) / DAY_SECONDS) * 24.0

    def _clock(self, row: Any, now: datetime) -> tuple[int, float]:
        """(game day, game hour) from the anchored clock, anchoring if needed."""
        anchor = _as_utc(getattr(row, "game_clock_anchor_at", None))
        if anchor is None:
            anchor = now
            row.game_clock_anchor_at = anchor
        return self._day_hour(anchor, now)

    def _refresh(self) -> Dict[str, Any]:
        now = self._now()
        row = self._row()
        anchor = _as_utc(getattr(row, "game_clock_anchor_at", None)) or now
        row.game_clock_anchor_at = anchor
        day_index, hour = self._day_hour(anchor, now)
        segment = int(hour // WEATHER_SEGMENT_HOURS)
        season = season_for_day(day_index)

        previous = _as_utc(getattr(row, "sim_last_at", None))
        current_key = (day_index, segment)
        before = {"weather": row.weather, "season": row.season, "time_of_day": row.time_of_day}
        segment_changed = False
        if previous is None:
            # First contact: adopt the world as the player left it, so a
            # manually chosen weather/time/season is not instantly overwritten.
            weather = row.weather or weather_for(self.user_id, day_index, hour, season)
            time_fraction = float(row.time_of_day) if row.time_of_day is not None else round(hour / 24.0, 6)
            season_value = row.season or season
        else:
            prev_day, prev_hour = self._day_hour(anchor, previous)
            prev_key = (prev_day, int(prev_hour // WEATHER_SEGMENT_HOURS))
            if prev_key == current_key:
                # Same weather segment: keep what the player sees (they may
                # have pinned weather/time/season in the UI).
                weather = row.weather or weather_for(self.user_id, day_index, hour, season)
                time_fraction = float(row.time_of_day) if row.time_of_day is not None else round(hour / 24.0, 6)
                season_value = row.season or season
            else:
                # A new segment (or a long absence): the world moved on.
                weather = weather_for(self.user_id, day_index, hour, season)
                time_fraction = round(hour / 24.0, 6)
                season_value = season
                segment_changed = True

        event = event_for(self.user_id, day_index, season)
        event["active"] = (
            event["type"] != "none"
            and float(event.get("start_hour", 0)) <= hour < float(event.get("end_hour", 0))
        )
        previous_event = getattr(row, "active_event", None)
        if (
            isinstance(previous_event, dict)
            and previous_event.get("id") == event["id"]
            and previous_event.get("joined")
        ):
            event["joined"] = True

        row.season = season_value
        row.weather = weather
        row.time_of_day = time_fraction
        row.active_event = event
        row.sim_last_at = now
        self.db.add(row)
        self.db.flush()
        # Durable world memory: record environment changes in the outbox so the
        # worker can persist them (idempotent, crash-safe). Identical content is
        # deduped by the outbox key, so frequent refreshes never spam history.
        try:
            from . import history

            # Offline progression: on first contact or a segment change, make
            # sure every day in the (bounded) absence window has a durable
            # day tick. Idempotent per user-day, so this is cheap on repeats.
            # Enqueues run in an isolated session so they can never commit or
            # poison this caller's transaction.
            if segment_changed or previous is None:
                from . import scheduler

                scheduler.run_due_ticks(self.db, self.user_id, day_index)
            if segment_changed or before["weather"] != weather or before["season"] != season_value:
                history.enqueue_world_change(
                    self.db, self.user_id, "environment",
                    {"weather": weather, "season": season_value, "time_of_day": time_fraction, "day_index": day_index},
                    before,
                    changed_by="simulation",
                    reason=f"segment {current_key[0]}:{current_key[1]}",
                )
            if isinstance(previous_event, dict) and previous_event.get("id") != event["id"]:
                history.enqueue_world_change(
                    self.db, self.user_id, "event",
                    {"event": event},
                    {"event": previous_event},
                    changed_by="simulation",
                    reason="active event changed",
                )
        except Exception:  # history must never break world refresh
            # Never roll back here: the flushed world row is the primary state.
            # submit_job handles its own integrity races; this is a safety net.
            logger.warning("world history enqueue skipped", exc_info=True)
        return {
            "day_index": day_index,
            "hour": round(hour, 3),
            "time_of_day": time_fraction,
            "season": season_value,
            "weather": weather,
            "event": event,
            "shop_restock_day": (day_index // SHOP_RESTOCK_CYCLE) * SHOP_RESTOCK_CYCLE,
            "offline_capable": True,
        }

    # ── Public API ────────────────────────────────────────────────────

    def advance_time(self, real_seconds: int | None = None) -> Dict[str, Any]:
        """Recompute the world for the current moment (time is anchored, not ticked).

        ``real_seconds`` is accepted for backwards compatibility; the anchored
        clock already accounts for real elapsed time, so it is not needed.
        """
        self.state = self._refresh()
        self.db.commit()
        return dict(self.state)

    def save_state(self) -> None:
        self.advance_time()

    def snapshot(self) -> Dict[str, Any]:
        return dict(self.state)

    def get_sim_day(self) -> int:
        return int(self.state["day_index"])

    def get_sim_hour(self) -> int:
        return int(self.state["hour"])

    def get_season(self) -> str:
        return str(self.state["season"])

    def get_weather(self) -> str:
        return str(self.state["weather"])

    def get_event(self) -> Dict[str, Any]:
        return dict(self.state["event"])

    def get_state(self) -> Dict[str, Any]:
        return dict(self.state)

    def get_state_changes(self) -> Dict[str, Any]:
        """Fields a client should react to (weather/season/event)."""
        return {
            "weather": self.state["weather"],
            "season": self.state["season"],
            "event": self.state["event"],
            "hour": self.state["hour"],
        }


# ── World events ─────────────────────────────────────────────────────────

def world_event_status(db: Any, user_id: str) -> Dict[str, Any]:
    """Current world event, whether it is running and whether the player joined."""
    sim = WorldSimulation(db, user_id)
    state = sim.snapshot()
    db.commit()
    event = dict(state["event"])
    return {
        "event": event,
        "active": bool(event.get("active")),
        "joined": bool(event.get("joined")),
    }


def join_world_event(db: Any, user_id: str) -> Dict[str, Any]:
    """Mark the player as participating in the running event (idempotent).

    Returns ``joined`` False when no event is running. ``replayed`` is True
    when the player had already joined, so callers award rewards only once.
    """
    sim = WorldSimulation(db, user_id)
    state = sim.snapshot()
    event = dict(state["event"])
    if event.get("type") == "none" or not event.get("active"):
        db.commit()
        return {"joined": False, "replayed": False, "reason": "no-active-event", "event": event}
    replayed = bool(event.get("joined"))
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    event["joined"] = True
    if row is not None:
        row.active_event = event
    if not replayed:
        from . import history

        # Enqueue in the same transaction as the state change: committing the
        # join first and the history second lost the record on a crash.
        history.enqueue_world_change(
            db, user_id, "event_join",
            {"event_id": event.get("id"), "type": event.get("type")},
            changed_by=user_id,
            reason="player joined world event",
        )
    db.commit()
    return {"joined": True, "replayed": replayed, "event": event}


# ── Module helpers ────────────────────────────────────────────────────────

_sim_instances: Dict[tuple[int, str], WorldSimulation] = {}


def get_world_simulation(db: Any, user_id: str = "") -> WorldSimulation:
    """Get a simulation bound to one session + user (never a stale global)."""
    return WorldSimulation(db, user_id)


def save_world_state(db: Any, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Persist and return the current world state for a user."""
    sim = WorldSimulation(db, user_id or "")
    sim.advance_time()
    return sim.snapshot()


def load_world_state(db: Any, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Load (and refresh) the world state for a user."""
    return WorldSimulation(db, user_id or "").snapshot()


def get_luna_state(user_id: str) -> Dict[str, Any]:
    """Get Luna continuity state for a specific user."""
    db = database.get_db_session()
    try:
        return load_world_state(db, user_id=user_id)
    finally:
        db.close()


def set_luna_state(user_id: str, state: Dict[str, Any]) -> Dict[str, Any]:
    """Merge explicit overrides into the persisted world state for a user."""
    db = database.get_db_session()
    try:
        row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        if row is None:
            row = database.WorldStates(user_id=user_id)
            db.add(row)
        target: Any = row
        if isinstance(state, dict):
            if "weather" in state and state["weather"] in WEATHER_TYPES:
                target.weather = str(state["weather"])
            if "season" in state and state["season"] in SEASONS:
                target.season = str(state["season"])
            if "time_of_day" in state:
                try:
                    time_value = float(state["time_of_day"])
                    target.time_of_day = max(0.0, min(1.0, time_value))
                except (TypeError, ValueError):
                    pass
        db.commit()
        return load_world_state(db, user_id=user_id)
    finally:
        db.close()


def share_world_with_session(session_id: str) -> Dict[str, Any]:
    """Share world state for a multiplayer session id."""
    db = database.get_db_session()
    try:
        return load_world_state(db, user_id=session_id)
    finally:
        db.close()


__all__ = [
    "EVENT_TYPES",
    "LUNA_CONTINUITY_ENABLED",
    "MINUTES_PER_SIM_HOUR",
    "SEASONS",
    "SECONDS_PER_REAL_MINUTE",
    "SHOP_RESTOCK_CYCLE",
    "SIM_DAYS_PER_SEASON",
    "SIM_HOURS_PER_SIM_DAY",
    "WEATHER_TYPES",
    "WorldSimulation",
    "event_for",
    "get_luna_state",
    "get_world_simulation",
    "join_world_event",
    "load_world_state",
    "save_world_state",
    "season_for_day",
    "set_luna_state",
    "share_world_with_session",
    "weather_for",
    "world_event_status",
]


# ── Luna continuity (cross-session world state persistence) ──────────────

LUNA_CONTINUITY_ENABLED = True
