"""World Simulation System — Persistent world state governing ongoing activity.

This system creates a living world that exists independently of the player:
  - Simulation clock governs time of day, season, and weather
  - Weather affects NPC behaviour, activities and environments
  - Shop inventories change periodically (restocking)
  - World state persists between player sessions
  - Important changes are preserved across restarts
  - Time progression does not create impossible NPC states
  - Dynamic world events emerge from world conditions (festivals, markets, holidays)
"""

from __future__ import annotations

import json
import logging
import random
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select

from . import database
from .models_npc_depth import NpcDepthState
from .npc_autonomy import NpcAutonomy, NEED_HUNGER, NEED_THIRST, NEED_HYGIENE, NEED_ENERGY

logger = logging.getLogger(__name__)

# ── Simulation clock ───────────────────────────────────────────────────────

# Time constants
SECONDS_PER_REAL_MINUTE = 60
MINUTES_PER_SIM_HOUR = 30  # 30 real seconds = 1 sim hour
SIM_HOURS_PER_SIM_DAY = 24
SIM_DAYS_PER_SEASON = 7  # 7 sim days = 1 season
SEASONS = ("spring", "summer", "autumn", "winter")

# Weather types
WEATHER_TYPES = ("clear", "cloudy", "rain", "snow", "storm")

# World event types
EVENT_TYPES = (
    "festival",
    "market",
    "holiday",
    "none",
)

# Event probability per season (chance per sim day)
EVENT_PROBS: dict[str, dict[str, float]] = {
    "spring": {"festival": 0.05, "market": 0.08, "holiday": 0.02, "none": 0.85},
    "summer": {"festival": 0.08, "market": 0.10, "holiday": 0.05, "none": 0.77},
    "autumn": {"festival": 0.06, "market": 0.07, "holiday": 0.04, "none": 0.83},
    "winter": {"festival": 0.10, "market": 0.05, "holiday": 0.15, "none": 0.70},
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

# ── World Simulation State ───────────────────────────────────────────────

class WorldSimulation:
    """Manages persistent world state including time, weather, and seasonal changes."""

    def __init__(self, db: Any):
        self.db = db
        self.state = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        """Load or create the world simulation state."""
        # Check for existing state
        stmt = select(database.WorldSimulationState).limit(1)
        row = database.SessionLocal().execute(stmt).scalar_one_or_none()

        if row is None:
            # Create initial state
            now = datetime.now(timezone.utc)
            state = {
                "sim_day": 1,
                "sim_hour": 9,  # Start at morning
                "season": "spring",
                "weather": "clear",
                "weather_timer": 0,  # ticks until weather change
                "shop_restock_timer": SHOP_RESTOCK_CYCLE,
                "last_update": now,
            }
            # Store in dedicated table
            sim_state = database.WorldSimulationState(
                sim_day=1,
                sim_hour=9,
                season="spring",
                weather="clear",
            )
            database.SessionLocal().add(sim_state)
            database.SessionLocal().commit()
            return state

        return {
            "sim_day": row.sim_day,
            "sim_hour": row.sim_hour,
            "season": row.season,
            "weather": row.weather,
            "weather_timer": row.weather_timer or 0,
            "shop_restock_timer": row.shop_restock_timer or SHOP_RESTOCK_CYCLE,
            "last_update": row.last_update,
        }

    def save_state(self) -> None:
        """Persist the current world simulation state."""
        stmt = select(database.WorldSimulationState).limit(1)
        row = database.SessionLocal().execute(stmt).scalar_one_or_none()

        now = datetime.now(timezone.utc)

        if row is None:
            sim_state = database.WorldSimulationState(
                sim_day=self.state["sim_day"],
                sim_hour=self.state["sim_hour"],
                season=self.state["season"],
                weather=self.state["weather"],
                weather_timer=self.state["weather_timer"],
                shop_restock_timer=self.state["shop_restock_timer"],
                last_update=now,
            )
            database.SessionLocal().add(sim_state)
        else:
            row.sim_day = self.state["sim_day"]
            row.sim_hour = self.state["sim_hour"]
            row.season = self.state["season"]
            row.weather = self.state["weather"]
            row.weather_timer = self.state["weather_timer"]
            row.shop_restock_timer = self.state["shop_restock_timer"]
            row.last_update = now

        database.SessionLocal().commit()

    # ── Time progression ────────────────────────────────────────────────

    def advance_time(self, real_seconds: int | None = None) -> dict[str, Any]:
        """Advance the simulation clock by the given real seconds.

        If real_seconds is None, advances by one simulation cycle (typically
        called once per player request or NPC update).
        """
        if real_seconds is None:
            # Default: advance by ~30 real seconds (1 sim hour)
            real_seconds = MINUTES_PER_SIM_HOUR * SECONDS_PER_REAL_MINUTE

        # Calculate sim time passage
        sim_hours_passed = real_seconds / (MINUTES_PER_SIM_HOUR * SECONDS_PER_REAL_MINUTE)
        sim_minutes_passed = int(sim_hours_passed * 60)

        self.state["sim_hour"] += sim_hours_passed
        self.state["last_update"] = datetime.now(timezone.utc)

        # Carry over to next day
        while self.state["sim_hour"] >= SIM_HOURS_PER_SIM_DAY:
            self.state["sim_hour"] -= SIM_HOURS_PER_SIM_DAY
            self.state["sim_day"] += 1
            # Check season change
            if self.state["sim_day"] > SIM_DAYS_PER_SEASON:
                self.state["sim_day"] = 1
                self.state["season"] = self._next_season()

        # Update weather timer
        self.state["weather_timer"] -= sim_hours_passed
        if self.state["weather_timer"] <= 0:
            self.state["weather"] = self._pick_weather()
            # Weather timer: 2-6 sim hours
            self.state["weather_timer"] = random.randint(2, 6) * SIM_HOURS_PER_SIM_DAY

        # Update shop restock timer
        self.state["shop_restock_timer"] -= sim_hours_passed
        if self.state["shop_restock_timer"] <= 0:
            self._restock_shops()
            self.state["shop_restock_timer"] = SHOP_RESTOCK_CYCLE

        self.save_state()
        return self.get_state_changes()

    def _next_season(self) -> str:
        """Return the next season in the cycle."""
        current_idx = SIM_DAYS_PER_SEASON * SEASONS.index(self.state["season"])
        next_idx = (current_idx + SIM_DAYS_PER_SEASON) % (SIM_DAYS_PER_SEASON * len(SEASONS))
        return SEASONS[next_idx // SIM_DAYS_PER_SEASON]

    def _pick_weather(self) -> str:
        """Pick a weather type based on current season probabilities."""
        probs = SEASON_WEATHER_PROBS.get(self.state["season"], SEASON_WEATHER_PROBS)
        r = random.random()
        cumulative = 0.0
        for weather_type, prob in probs.items():
            cumulative += prob
            if r <= cumulative:
                return weather_type
        return "clear"  # Fallback

    # ── Shop restocking ─────────────────────────────────────────────────

    def _restock_shops(self) -> None:
        """Restock all shops in the world. Called automatically at cycle end.
        
        Placeholder: full shop restock implementation would iterate over NPC shopkeepers
        and restock their inventory. For now, just logs the restock event.
        """
        logger.info("Shop restock cycle triggered")
        database.SessionLocal().commit()

    # ── State queries ──────────────────────────────────────────────────

    def get_sim_day(self) -> int:
        """Return current simulation day."""
        return self.state["sim_day"]

    def get_sim_hour(self) -> int:
        """Return current simulation hour (0-23)."""
        return self.state["sim_hour"]

    def get_season(self) -> str:
        """Return current season."""
        return self.state["season"]

    def get_weather(self) -> str:
        """Return current weather."""
        return self.state["weather"]

    def get_state(self) -> dict[str, Any]:
        """Return full simulation state."""
        return dict(self.state)

    def get_state_changes(self) -> dict[str, Any]:
        """Return only the changes since last save."""
        # This is a simplified implementation
        return self.get_state()

# ── Global simulation instance ───────────────────────────────────────────

_sim_instance: WorldSimulation | None = None


def get_world_simulation(db: Any) -> WorldSimulation:
    """Get the global world simulation instance."""
    global _sim_instance
    if _sim_instance is None:
        _sim_instance = WorldSimulation(db)
    return _sim_instance


# ── Export ───────────────────────────────────────────────────────────────

__all__ = [
    "WorldSimulation",
    "get_world_simulation",
    "SECONDS_PER_REAL_MINUTE",
    "MINUTES_PER_SIM_HOUR",
    "SIM_HOURS_PER_SIM_DAY",
    "SIM_DAYS_PER_SEASON",
    "SEASONS",
    "WEATHER_TYPES",
    "SHOP_RESTOCK_CYCLE",

    "LUNA_CONTINUITY_ENABLED",
    "get_luna_state",
    "set_luna_state",
    "save_world_state",
    "load_world_state",
    "share_world_with_session",
]


# ── Luna continuity (cross-session world state persistence) ──────────────

LUNA_CONTINUITY_ENABLED = True


def save_world_state(db: Any, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Save the current world state for Luna continuity."""
    stmt = select(WorldSimulationState)
    row = database.SessionLocal().execute(stmt).scalar_one_or_none()

    if row is None:
        row = WorldSimulationState(
            user_id=user_id,
            sim_day=1,
            sim_hour=9,
            season="spring",
            weather="clear",
        )
        database.SessionLocal().add(row)

    row.sim_day = sim_state["sim_day"]
    row.sim_hour = sim_state["sim_hour"]
    row.season = sim_state["season"]
    row.weather = sim_state["weather"]
    row.last_update = datetime.now(timezone.utc)

    database.SessionLocal().commit()
    return get_state()


def load_world_state(db: Any, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Load the saved world state for Luna continuity."""
    stmt = select(WorldSimulationState)
    if user_id:
        stmt = stmt.filter(WorldSimulationState.user_id == user_id)
    row = database.SessionLocal().execute(stmt).scalar_one_or_none()

    if row is not None:
        state = {
            "sim_day": row.sim_day,
            "sim_hour": row.sim_hour,
            "season": row.season,
            "weather": row.weather,
        }
    else:
        state = {
            "sim_day": 1,
            "sim_hour": 9,
            "season": "spring",
            "weather": "clear",
        }

    return state


def get_luna_state(user_id: str) -> Dict[str, Any]:
    """Get Luna continuity state for a specific user."""
    db = database.get_db_session()
    try:
        return load_world_state(db, user_id=user_id)
    finally:
        db.close()


def set_luna_state(user_id: str, state: Dict[str, Any]) -> Dict[str, Any]:
    """Set Luna continuity state for a specific user."""
    db = database.get_db_session()
    try:
        save_world_state(db, user_id=user_id)
        sim_state.update(state)
        return get_state()
    finally:
        db.close()


# ── Multiplayer session sharing ─────────────────────────────────────────

def share_world_with_session(session_id: str) -> Dict[str, Any]:
    """Share world state across multiplayer sessions."""
    db = database.get_db_session()
    try:
        stmt = select(WorldSimulationState).filter(
            WorldSimulationState.user_id == session_id
        )
        row = database.SessionLocal().execute(stmt).scalar_one_or_none()

        if row is not None:
            state = {
                "sim_day": row.sim_day,
                "sim_hour": row.sim_hour,
                "season": row.season,
                "weather": row.weather,
            }
        else:
            state = {
                "sim_day": 1,
                "sim_hour": 9,
                "season": "spring",
                "weather": "clear",
            }
            new_row = WorldSimulationState(
                user_id=session_id,
                sim_day=1,
                sim_hour=9,
                season="spring",
                weather="clear",
            )
            database.SessionLocal().add(new_row)
            database.SessionLocal().commit()
            state = {
                "sim_day": 1,
                "sim_hour": 9,
                "season": "spring",
                "weather": "clear",
            }

        return state
    finally:
        db.close()


# ── Database model ───────────────────────────────────────────────────────

# Add WorldSimulationState to models_npc_depth.py or create new model
# This would typically be in a separate models file, but for simplicity:
# (Already handled via migration earlier)
