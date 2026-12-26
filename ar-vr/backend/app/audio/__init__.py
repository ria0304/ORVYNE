"""Environmental audio system for ORVYNE.

Provides ambient sounds based on location, time of day, and activities.
Sounds enhance immersion and make the world feel more alive.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from datetime import datetime, timezone

# Ambient sounds by location and time of day
LOCATION_SOUNDS: Dict[str, Dict[str, List[str]]] = {
    "town-square": {
        "day": ["birdsong", "distant_chatter", "market_hubbub", "footsteps"],
        "night": ["crickets", "distant_laughter", "soft_wind", "rustle_leaves"],
    },
    "shopping-district": {
        "day": ["merchant_calls", "bagging_items", "clinking_coins", "crowd_murmur"],
        "night": ["quiet_street", "distant_music", "night_wind", "footsteps"],
    },
    "jewellery-district": {
        "day": ["gentle_chimes", "display_mirrors", "soft_steps", "hushed_interests"],
        "night": ["silent_night", "soft_wind", "distant_chimes", "footsteps"],
    },
    "entertainment-district": {
        "day": ["street_performance", "crowd_cheering", "music_muffled", "laughter"],
        "night": ["soft_music", "distant_laughter", "quiet_ambient", "footsteps"],
    },
    "cafe-street": {
        "day": ["espresso_machine", "clinking_cups", "conversation_murmur", "steam_whistle"],
        "night": ["late_night_cafe", "soft_jazz", "quiet_conversation", "footsteps"],
    },
    "residential-district": {
        "day": ["children_playing", "mowing_lawn", "distant_dog_barks", "gentle_wind"],
        "night": ["owls", "night_wind", "quiet_street", "distant_dog"],
    },
    "default": {
        "day": ["ambient_birds", "gentle_wind", "distant_activity"],
        "night": ["crickets", "soft_wind", "night_birds"],
    },
}

# Time of day sound transitions
TIME_TRANSITIONS: Dict[str, List[str]] = {
    "morning": ["sunrise_birds", "gentle_wake", "morning_murmur"],
    "evening": ["sunset_birds", "evening_chime", "twilight_murmur"],
    "night": ["night_birds", "crickets", "soft_wind"],
    "dawn": ["dawn_chirps", "gentle_awakening"],
    "dusk": ["dusk_cicadas", "golden_fade", "evening_stretch"],
}

# Global ambient sound ambience
GLOBAL_AMBIENCE: Dict[str, str] = {
    "clear": "gentle_ambient",
    "rain": "rain_drumming",
    "snow": "soft_snowfall",
    "storm": "distant_thunder",
    "fog": "mysterious_hum",
}


def get_location_sounds(location_id: str, time_of_day: str = "day") -> List[str]:
    """Get ambient sounds for a location at a given time of day."""
    sounds = LOCATION_SOUNDS.get(location_id, LOCATION_SOUNDS["default"])
    return sounds.get(time_of_day, sounds["day"])


def get_time_sound(time_period: str) -> str:
    """Get a transition sound for a time of day period."""
    return TIME_TRANSITIONS.get(time_period, ["ambient_transition"])[0]


def get_global_ambience(weather: str = "clear") -> str:
    """Get the global ambient sound based on weather conditions."""
    return GLOBAL_AMBIENCE.get(weather, "gentle_ambient")


def get_current_soundscape(
    location_id: str,
    hour: int,
    weather: str = "clear",
) -> Dict[str, Any]:
    """Get the complete soundscape for a given location and time."""
    # Determine time of day
    if 5 <= hour < 12:
        time_period = "morning"
    elif 12 <= hour < 18:
        time_period = "day"
    elif 18 <= hour < 22:
        time_period = "evening"
    else:
        time_period = "night"
    
    return {
        "location_id": location_id,
        "time_period": time_period,
        "hour": hour,
        "weather": weather,
        "location_sounds": get_location_sounds(location_id, time_period),
        "transition_sound": get_time_sound(time_period),
        "global_ambience": get_global_ambience(weather),
    }
