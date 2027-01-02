"""Destination depth system for ORVYNE.

Enriches the existing 24 core destinations with meaningful gameplay:
- Destination-specific activities and challenges
- Resident NPCs and regulars
- Collectibles and discoveries
- Discoverable secrets
- Rewards and progression
- Ambient details and atmosphere

Design principle (expert recommendation): Build depth into the existing
24 destinations BEFORE expanding the town further. Players should think
"I want to play ORVYNE today because I have things to do at each place."
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from datetime import datetime, timezone

from .. import database
from ..npc import friendship as npc_friendship
from ..world.player_progression import (
    record_social_activity, record_wya_activity, record_velaris_activity,
    record_achievement, ensure_progression
)


# The 24 core destination sites with streamed interiors (from worldDestinations.ts)
CORE_DESTINATIONS: Dict[str, Dict[str, Any]] = {
    "luxury-residences": {
        "label": "Luxury Residential District",
        "category": "residential",
        "regulars": ["juno", "ines"],
        "activities": ["home_tour", "garden_stroll"],
        "collectibles": ["architecture_postcard"],
        "challenge": "Design a window display that matches the district's elegance",
        "ambient": ["distant_piano", "quiet_garden_water", "soft_wind"],
        "rewards": {"xp": 12, "coins": 20},
    },
    "apartment-towers": {
        "label": "Modern Apartment Complex",
        "category": "residential",
        "regulars": ["sora", "noor"],
        "activities": ["rooftop_visit", "neighbour_chat"],
        "collectibles": ["skyline_postcard"],
        "challenge": "Find the hidden rooftop garden access",
        "ambient": ["elevator_chime", "city_hum", "distant_traffic"],
        "rewards": {"xp": 10, "coins": 15},
    },
    "waterfront-residences": {
        "label": "Waterfront Residences",
        "category": "residential",
        "regulars": ["lumi", "orin"],
        "activities": ["waterfront_walk", "boat_watch"],
        "collectibles": ["harbour_postcard", "sea_glass"],
        "challenge": "Collect three pieces of sea glass along the shoreline",
        "ambient": ["lapping_water", "seagulls", "gentle_breeze"],
        "rewards": {"xp": 12, "coins": 18},
    },
    "mountain-retreats": {
        "label": "Mountain Retreats",
        "category": "residential",
        "regulars": ["jun", "otto"],
        "activities": ["trail_walk", "stargazing"],
        "collectibles": ["mountain_postcard", "pinecone"],
        "challenge": "Find the quiet reading overlook",
        "ambient": ["pine_wind", "distant_birds", "crackling_fire"],
        "rewards": {"xp": 15, "coins": 22},
    },
    "countryside-villas": {
        "label": "Countryside Villas",
        "category": "residential",
        "regulars": ["theo", "lumi"],
        "activities": [" herb_gathering", "picnic"],
        "collectibles": ["meadow_postcard", "wildflower"],
        "challenge": "Prepare a picnic basket using fresh garden ingredients",
        "ambient": ["meadow_birds", "rustling_leaves", "distant_bells"],
        "rewards": {"xp": 12, "coins": 18},
    },
    "luxury-shopping-avenue": {
        "label": "Luxury Shopping Avenue",
        "category": "commercial",
        "regulars": ["petra", "juno"],
        "activities": ["window_shopping", "boutique_styling"],
        "collectibles": ["avenue_postcard", "designer_tag"],
        "challenge": "Style a brave silhouette for the avenue window",
        "ambient": ["soft_music", "boutique_chatter", "heels_on_marble"],
        "rewards": {"xp": 18, "coins": 35},
    },
    "jewellery-district": {
        "label": "Jewellery District",
        "category": "commercial",
        "regulars": ["bea", "juno"],
        "activities": ["jewellery_design", "gem_appraisal"],
        "collectibles": ["gem_catalogue", "silver_clasp"],
        "challenge": "Design a clasp using the perfect accent gem",
        "ambient": ["gentle_chimes", "soft_voices", "mirror_clink"],
        "rewards": {"xp": 20, "coins": 40},
    },
    "furniture-market": {
        "label": "Furniture Market",
        "category": "commercial",
        "regulars": ["otto", "mia"],
        "activities": ["furniture_browse", "home_planning"],
        "collectibles": ["craft_swatch", "wood_sample"],
        "challenge": "Find furniture that completes a room's harmony score",
        "ambient": ["wood_knock", "market_hubbub", "haggling"],
        "rewards": {"xp": 14, "coins": 25},
    },
    "technology-centre": {
        "label": "Technology Centre",
        "category": "commercial",
        "regulars": ["orin", "sora"],
        "activities": ["gadget_demo", "photo_editing"],
        "collectibles": ["tech_postcard", "vinyl_record"],
        "challenge": "Edit a photo to capture golden hour perfectly",
        "ambient": ["soft_beeps", "keyboard_tap", "quiet_hum"],
        "rewards": {"xp": 15, "coins": 28},
    },
    "libraries-bookstores": {
        "label": "Libraries & Bookstores",
        "category": "commercial",
        "regulars": ["jun", "orin"],
        "activities": ["reading_challenge", "book_recommendation"],
        "collectibles": ["rare_bookmark", "poetry_page"],
        "challenge": "Recommend the perfect book to a fellow reader",
        "ambient": ["page_turn", "quiet_shushing", "soft_steps"],
        "rewards": {"xp": 12, "coins": 15},
    },
    "food-markets": {
        "label": "Food Markets",
        "category": "commercial",
        "regulars": ["omar", "theo"],
        "activities": ["ingredient_hunt", "taste_test"],
        "collectibles": ["honey_jar_label", "recipe_card"],
        "challenge": "Source ingredients for a seasonalrecipe",
        "ambient": ["market_calls", "sizzling", "fresh_produce"],
        "rewards": {"xp": 12, "coins": 22},
    },
    "entertainment-complex": {
        "label": "Entertainment Complex",
        "category": "commercial",
        "regulars": ["suki", "sora"],
        "activities": ["dance_competition", "arcade_challenge"],
        "collectibles": ["arcade_token", "ticket_stub"],
        "challenge": "Win the dance-off with a high rhythm score",
        "ambient": ["arcade_beeps", "cheering", "upbeat_music"],
        "rewards": {"xp": 18, "coins": 30},
    },
    "orvyne-beach": {
        "label": "ORVYNE Beach",
        "category": "recreational",
        "regulars": ["suki", "mara"],
        "activities": ["shell_collecting", "photography_contest", "beach_volleyball"],
        "collectibles": ["shell", "starfish", "sunset_postcard"],
        "challenge": "Capture the perfect sunset photograph",
        "ambient": ["waves_crashing", "seagulls", "beach_laughter"],
        "rewards": {"xp": 16, "coins": 28},
    },
    "island-getaway": {
        "label": "Island Getaway",
        "category": "recreational",
        "regulars": ["theo", "ines"],
        "activities": ["island_exploration", "treasure_hunt"],
        "collectibles": ["island_map", "rare_shell"],
        "challenge": "Discover the hidden cove on the far side of the island",
        "ambient": ["tropical_birds", "gentle_surf", "palm_rustle"],
        "rewards": {"xp": 22, "coins": 40},
    },
    "botanical-gardens": {
        "label": "Botanical Gardens",
        "category": "recreational",
        "regulars": ["theo", "lumi", "rhea"],
        "activities": ["gardening", "flower_arranging", "colour_study"],
        "collectibles": ["pressed_flower", "seed_packet"],
        "challenge": "Arrange a colour palette inspired by the spring planters",
        "ambient": ["watering_can", "birdsong", "rustling_foliage"],
        "rewards": {"xp": 14, "coins": 20},
    },
    "theme-parks": {
        "label": "Theme & Amusement Parks",
        "category": "recreational",
        "regulars": ["sora", "mara"],
        "activities": ["ride_challenge", "festival_games"],
        "collectibles": ["park_ticket", "prize_plushie"],
        "challenge": "Complete three festival games in one visit",
        "ambient": ["carousel_music", "excited_screams", "popcorn_pop"],
        "rewards": {"xp": 18, "coins": 32},
    },
    "sports-complex": {
        "label": "Sports Complex",
        "category": "recreational",
        "regulars": ["omar", "otto"],
        "activities": ["basketball", "badminton", "fitness_challenge"],
        "collectibles": ["sports_badge", "trophy_ribbon"],
        "challenge": "Beat your personal best in the fitness challenge",
        "ambient": ["ball_bounce", "sneakers_squeak", "whistle"],
        "rewards": {"xp": 15, "coins": 25},
    },
    "wellness-centre": {
        "label": "Wellness Centre",
        "category": "recreational",
        "regulars": ["rhea", "noor"],
        "activities": ["relaxation", "spa_routine"],
        "collectibles": ["aromatherapy_card", "calm_stone"],
        "challenge": "Restore energy and hygiene to full",
        "ambient": ["soft_chimes", "calm_water", "gentle_music"],
        "rewards": {"xp": 10, "coins": 15},
    },
    "orvyne-museum": {
        "label": "ORVYNE Museum",
        "category": "cultural",
        "regulars": ["orin", "ines"],
        "activities": ["exhibition_tour", "history_quest"],
        "collectibles": ["museum_pamphlet", "ancient_coin"],
        "challenge": "Discover the story behind the town's founding",
        "ambient": ["quiet_steps", "echoing_voices", "soft_hum"],
        "rewards": {"xp": 16, "coins": 20},
    },
    "art-galleries": {
        "label": "Art Galleries",
        "category": "cultural",
        "regulars": ["suki", "mia"],
        "activities": ["painting", "exhibition_viewing"],
        "collectibles": ["gallery_catalogue", "mini_canvas"],
        "challenge": "Create a painting that captures the season's mood",
        "ambient": ["hushed_admiration", "soft_steps", "quiet_music"],
        "rewards": {"xp": 16, "coins": 25},
    },
    "historical-quarter": {
        "label": "Historical Quarter",
        "category": "cultural",
        "regulars": ["otto", "jun"],
        "activities": ["heritage_walk", "architecture_hunt"],
        "collectibles": ["heritage_postcard", "old_key"],
        "challenge": "Find three historical plaques in the quarter",
        "ambient": ["cobblestone_steps", "distant_bells", "old_door_creak"],
        "rewards": {"xp": 15, "coins": 22},
    },
    "concert-venues": {
        "label": "Concert Venues",
        "category": "cultural",
        "regulars": ["mara", "sora"],
        "activities": ["concert_attendance", "guitar_play"],
        "collectibles": ["concert_ticket", "setlist"],
        "challenge": "Attend a live performance in a look matching the theme",
        "ambient": ["orchestra_tuning", "applause", "live_music"],
        "rewards": {"xp": 18, "coins": 30},
    },
    "theatres": {
        "label": "Theatres",
        "category": "cultural",
        "regulars": ["ines", "rhea"],
        "activities": ["acting_activity", "costume_styling"],
        "collectibles": ["theatre_programme", "stage_pin"],
        "challenge": "Style a costume for the lead role",
        "ambient": ["curtain_rise", "soft_applause", "stage_whisper"],
        "rewards": {"xp": 18, "coins": 28},
    },
    "cultural-festivals": {
        "label": "Cultural Festivals",
        "category": "cultural",
        "regulars": ["ines", "suki", "petra"],
        "activities": ["festival_games", "parade_watch", "food_tasting"],
        "collectibles": ["festival_ribbon", "commemorative_pin"],
        "challenge": "Participate in all three festival activities",
        "ambient": ["festival_music", "crowd_cheering", "fireworks"],
        "rewards": {"xp": 22, "coins": 40},
    },
}

# Player destination discovery tracking
DISCOVERIES: Dict[str, Dict[str, Any]] = {}


def get_destination_depth(destination_id: str) -> Dict[str, Any] | None:
    """Get the enriched gameplay depth data for a core destination."""
    return CORE_DESTINATIONS.get(destination_id)


def list_core_destinations() -> List[Dict[str, Any]]:
    """List all 24 core destinations with their depth summaries."""
    return [
        {"id": dest_id, **data}
        for dest_id, data in CORE_DESTINATIONS.items()
    ]


def get_destination_info(destination_id: str, user_id: str = "") -> Dict[str, Any]:
    """Get full destination info including the player's discovery progress."""
    data = CORE_DESTINATIONS.get(destination_id)
    if data is None:
        return {"success": False, "error": "Unknown destination"}

    progress = DISCOVERIES.get(f"{user_id}:{destination_id}", {
        "visited": False,
        "collectibles_found": [],
        "challenges_completed": [],
        "activities_done": [],
    })

    return {
        "success": True,
        "id": destination_id,
        **data,
        "discovery_progress": progress,
        "total_collectibles": len(data["collectibles"]),
        "collectibles_found": len(progress["collectibles_found"]),
    }


def visit_destination(destination_id: str, user_id: str) -> Dict[str, Any]:
    """Record a visit to a destination and return its active opportunities."""
    data = CORE_DESTINATIONS.get(destination_id)
    if data is None:
        return {"success": False, "error": "Unknown destination"}

    key = f"{user_id}:{destination_id}"
    progress = DISCOVERIES.setdefault(key, {
        "visited": False,
        "collectibles_found": [],
        "challenges_completed": [],
        "activities_done": [],
    })

    first_visit = not progress["visited"]
    progress["visited"] = True

    # Rewards on first visit
    rewards = data["rewards"] if first_visit else {"xp": 2, "coins": 3}
    db = database.get_db_session()
    try:
        ensure_progression(db, user_id)
        from ..world.player_progression import record_economy_activity
        record_economy_activity(db, user_id, 0,
            f"visited {data['label']}", amount=rewards["coins"])
        db.commit()
    finally:
        db.close()

    return {
        "success": True,
        "destination_id": destination_id,
        "label": data["label"],
        "first_visit": first_visit,
        "available_activities": data["activities"],
        "regulars": data["regulars"],
        "challenge": data["challenge"],
        "collectibles": data["collectibles"],
        "ambient": data["ambient"],
        "rewards": rewards,
    }


def complete_destination_activity(
    destination_id: str,
    activity: str,
    user_id: str,
    score: int = 70,
) -> Dict[str, Any]:
    """Complete an activity at a destination, awarding XP and coins."""
    data = CORE_DESTINATIONS.get(destination_id)
    if data is None:
        return {"success": False, "error": "Unknown destination"}
    if activity not in data["activities"] and activity != data["challenge"]:
        return {"success": False, "error": "Activity not available at this destination"}

    key = f"{user_id}:{destination_id}"
    progress = DISCOVERIES.setdefault(key, {
        "visited": True, "collectibles_found": [],
        "challenges_completed": [], "activities_done": [],
    })

    is_first = activity not in progress["activities_done"]
    if is_first:
        progress["activities_done"].append(activity)

    success = score >= 60
    rewards = data["rewards"] if (success and is_first) else {"xp": 2, "coins": 3}

    # Record discovery of a collectible on successful completion
    collected = None
    if success and progress["collectibles_found"] and len(progress["collectibles_found"]) < len(data["collectibles"]):
        next_idx = len(progress["collectibles_found"])
        collected = data["collectibles"][next_idx]
        progress["collectibles_found"].append(collected)
    elif success and not progress["collectibles_found"]:
        collected = data["collectibles"][0]
        progress["collectibles_found"].append(collected)

    # Challenge completion
    challenge_done = False
    if activity == data["challenge"] and success and is_first:
        progress["challenges_completed"].append(activity)
        challenge_done = True

    db = database.get_db_session()
    try:
        ensure_progression(db, user_id)
        if challenge_done:
            record_achievement(db, user_id, 0,
                f"challenge_{destination_id}",
                f"{data['label']}: {data['challenge'][:60]}")
        db.commit()
    finally:
        db.close()

    return {
        "success": True,
        "destination_id": destination_id,
        "activity": activity,
        "score": score,
        "passed": success,
        "first_completion": is_first,
        "collectible_found": collected,
        "challenge_completed": challenge_done,
        "rewards": rewards,
        "progress": progress,
    }


def get_player_discovery_summary(user_id: str) -> Dict[str, Any]:
    """Get overall discovery progress across all 24 core destinations."""
    total = len(CORE_DESTINATIONS)
    visited = 0
    collectibles = 0
    total_collectibles = sum(len(d["collectibles"]) for d in CORE_DESTINATIONS.values())
    challenges = 0
    total_challenges = total

    for dest_id, data in CORE_DESTINATIONS.items():
        p = DISCOVERIES.get(f"{user_id}:{dest_id}")
        if p and p["visited"]:
            visited += 1
            collectibles += len(p["collectibles_found"])
            challenges += len(p["challenges_completed"])

    return {
        "success": True,
        "user_id": user_id,
        "destinations_visited": visited,
        "total_destinations": total,
        "collectibles_found": collectibles,
        "total_collectibles": total_collectibles,
        "challenges_completed": challenges,
        "total_challenges": total_challenges,
        "completion_percent": round(100 * visited / total, 1) if total else 0,
    }
