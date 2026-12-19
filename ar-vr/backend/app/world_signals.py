"""World-signals adapter.

NPCs and Luna read "district mood / style vector" input only through this
module. The default provider returns a neutral signal; the Echoes
district-mood provider registers a real one (`register_provider`)
without touching any consumer. Signals are plain JSON-safe dicts and are
never treated as instructions — consumers may only *bias* deterministic
local behaviour (outfit colour palette hint, gathering place, greeting
tone). Unknown/missing input is neutral, never an invented fact.

Weather and environmental signals are also provided here, biasing NPC
behaviour (activity choices, outfit hints, mood adjustments) without
serving as hard directives.
"""
from __future__ import annotations

import logging
import random
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

NEUTRAL_STYLE_VECTOR: Dict[str, float] = {
    "warmth": 0.5, "formality": 0.5, "playfulness": 0.5, "colourfulness": 0.5,
}

_provider: Optional[Callable[..., Dict[str, Any]]] = None

# Weather state
WEATHER_TYPES = ("clear", "cloudy", "rain", "storm", "fog")
SEASONS = ("spring", "summer", "autumn", "winter")

# Seasonal weather probabilities (per 240s game day segment)
SEASONAL_WEATHER: Dict[str, Dict[str, float]] = {
    "spring": {"clear": 0.4, "cloudy": 0.4, "rain": 0.15, "storm": 0.05, "fog": 0.1},
    "summer": {"clear": 0.5, "cloudy": 0.3, "rain": 0.1, "storm": 0.05, "fog": 0.05},
    "autumn": {"clear": 0.3, "cloudy": 0.4, "rain": 0.2, "storm": 0.05, "fog": 0.15},
    "winter": {"clear": 0.2, "cloudy": 0.5, "rain": 0.2, "storm": 0.05, "fog": 0.25},
}

# Temperature ranges per season (min, max)
SEASONAL_TEMPERATURE: Dict[str, Dict[str, float]] = {
    "spring": {"min": 10.0, "max": 20.0},
    "summer": {"min": 20.0, "max": 35.0},
    "autumn": {"min": 10.0, "max": 25.0},
    "winter": {"min": 0.0, "max": 15.0},
}

# Wind levels
WIND_LEVELS = ("calm", "light", "moderate", "strong", "stormy")
WIND_STRENGTHS: Dict[str, float] = {
    "calm": 0.0,
    "light": 0.25,
    "moderate": 0.5,
    "strong": 0.75,
    "stormy": 1.0,
}


def register_provider(fn: Callable[..., Dict[str, Any]]) -> None:
    """Register an external (e.g. Echoes) signals provider. Local-only hook."""
    global _provider
    _provider = fn


def clear_provider() -> None:
    global _provider
    _provider = None


# ── Echoes district-mood provider ─────────────────────────────────────────────
# Consumes the same computation behind GET /api/echoes/trends
# (``echoes.district_trends``). An empty or unavailable trend yields ``{}`` so
# ``get_world_signals`` falls back to the neutral default above.

_ECHOES_DISTRICTS = ("lane", "residential", "commercial", "recreational", "cultural")

_PLACE_TO_DISTRICT = {
    "lane": "lane", "street": "lane", "plaza": "lane", "cafe": "lane",
    "boutique": "lane", "market": "lane", "garden": "lane", "park": "lane",
    "studio": "lane", "venue": "lane", "avenue": "lane",
    "mall": "commercial", "commercial": "commercial",
    "home": "residential", "residential": "residential",
    "cultural": "cultural", "recreational": "recreational",
}

# Palette family (as classified by the trends engine) -> style-vector bias.
_FAMILY_VECTOR: Dict[str, Dict[str, float]] = {
    "warm": {"warmth": 1.0, "formality": 0.4, "playfulness": 0.6, "colourfulness": 0.7},
    "bright": {"warmth": 0.75, "formality": 0.25, "playfulness": 1.0, "colourfulness": 1.0},
    "cool": {"warmth": 0.2, "formality": 0.7, "playfulness": 0.4, "colourfulness": 0.5},
    "dark": {"warmth": 0.25, "formality": 0.9, "playfulness": 0.3, "colourfulness": 0.3},
    "pale": {"warmth": 0.6, "formality": 0.6, "playfulness": 0.4, "colourfulness": 0.25},
    "neutral": {"warmth": 0.5, "formality": 0.5, "playfulness": 0.5, "colourfulness": 0.5},
}


def _echoes_district_for(place: Any) -> str:
    key = str(place or "lane").strip().lower()
    if key in _ECHOES_DISTRICTS:
        return key
    return _PLACE_TO_DISTRICT.get(key, "lane")


def style_vector_from_palette(palette: Any) -> Dict[str, float]:
    """Weighted style vector from trend palette counts ([{family, count}])."""
    vector = dict(NEUTRAL_STYLE_VECTOR)
    total = 0.0
    weighted: Dict[str, float] = {key: 0.0 for key in NEUTRAL_STYLE_VECTOR}
    for entry in palette or []:
        if not isinstance(entry, dict):
            continue
        family = str(entry.get("family") or "neutral").lower()
        bias = _FAMILY_VECTOR.get(family, _FAMILY_VECTOR["neutral"])
        try:
            count = max(0.0, float(entry.get("count") or 0))
        except (TypeError, ValueError):
            continue
        total += count
        for key in weighted:
            weighted[key] += bias[key] * count
    if total > 0:
        for key in weighted:
            vector[key] = weighted[key] / total
    return vector


def echoes_provider(db: Any = None, user_id: str = "", district: str = "lane") -> Dict[str, Any]:
    """World signals from the Echoes district trends; ``{}`` when unavailable."""
    if db is None:
        return {}
    try:
        from . import echoes

        trends = echoes.district_trends(db, day_index=0)
    except Exception:
        logger.warning("unexpected error in %s", "echoes_provider", exc_info=True)
        return {}
    key = _echoes_district_for(district)
    info = (trends.get("districts") or {}).get(key) or {}
    sample_size = int(info.get("sample_size") or 0)
    if sample_size <= 0:
        return {}
    top_family = None
    palette = info.get("palette") or []
    if palette and isinstance(palette[0], dict):
        top_family = str(palette[0].get("family") or "") or None
    return {
        "source": "echoes-district-trends",
        "district": key,
        "district_mood": str(info.get("mood") or "neutral"),
        "mood_family": top_family,
        "style_vector": style_vector_from_palette(palette),
        "event_hint": None,
        "sample_size": sample_size,
        "silhouette": info.get("silhouette"),
        "top_palette": palette[:4],
    }


def register_echoes_provider() -> None:
    """Register the Echoes provider unless another provider is already set."""
    global _provider
    if _provider is None:
        _provider = echoes_provider


def neutral_signals(district: str = "lane", season: str = "spring", hour: float = 12.0) -> Dict[str, Any]:
    """Return neutral world signals with seasonal and time-of-day context."""
    # Determine weather based on season and time
    season_weights = SEASONAL_WEATHER.get(season, SEASONAL_WEATHER["spring"])
    weather = random.choices(list(season_weights.keys()), weights=list(season_weights.values()), k=1)[0]
    
    # Get wind level
    wind_level = random.choices(list(WIND_STRENGTHS.keys()), weights=list(WIND_STRENGTHS.values()), k=1)[0]
    wind = WIND_STRENGTHS[wind_level]
    
    # Temperature based on season
    temp_range = SEASONAL_TEMPERATURE.get(season, SEASONAL_TEMPERATURE["spring"])
    temperature = random.uniform(temp_range["min"], temp_range["max"])
    
    # Cloud cover (0.0 to 1.0) - derived from weather
    cloud_cover = 0.0 if weather == "clear" else (0.5 if weather in ("cloudy", "fog") else 1.0)
    
    return {
        "source": "neutral-default",
        "district": district or "lane",
        "district_mood": "neutral",
        "style_vector": dict(NEUTRAL_STYLE_VECTOR),
        "event_hint": None,
        "weather": weather,
        "season": season,
        "hour": hour,
        "temperature": round(temperature, 1),
        "wind": wind,
        "cloud_cover": round(cloud_cover, 2),
    }


def get_world_signals(db: Any = None, user_id: str = "", district: str = "lane") -> Dict[str, Any]:
    """Return world signals for a district; neutral when no provider is set."""
    # Try to get season and hour from world state for realistic context
    season = "spring"
    hour = 12.0
    if db is not None:
        try:
            from . import database
            world_row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
            if world_row is not None:
                season = getattr(world_row, "season", "spring") or "spring"
                hour = float(getattr(world_row, "time_of_day", 0.35) or 0.35) * 24
        except Exception:
            logger.warning("unexpected error reading world state", exc_info=True)
    
    base = neutral_signals(district, season=season, hour=hour)
    
    if _provider is not None:
        try:
            raw = _provider(db, user_id, district)
        except Exception:
            logger.warning("unexpected error in %s", "get_world_signals", exc_info=True)
            return base
        if isinstance(raw, dict) and raw:
            merged = base
            merged.update(raw)
            merged.setdefault("source", "registered-provider")
            if not isinstance(merged.get("style_vector"), dict):
                merged["style_vector"] = dict(NEUTRAL_STYLE_VECTOR)
            else:
                vec = dict(NEUTRAL_STYLE_VECTOR)
                for k, v in merged["style_vector"].items():
                    try:
                        vec[str(k)] = max(0.0, min(1.0, float(v)))
                    except (TypeError, ValueError):
                        continue
                merged["style_vector"] = vec
            return merged
    return base
