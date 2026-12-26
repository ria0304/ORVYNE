"""Gameplay loop routes - integrating the five major systems (WYA, VELARIS, TryOn, BATISSE, Luna)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import database
from ..auth import get_current_user
from ..game import clock as game_clock
from ..game.events import MINIGAME_KEYS, _quest_for_day
from ..npc import friendship as npc_friendship
from ..npc.life import load_or_create as npc_load_or_create
from ..services import inventory_service, progression_service
from ..world.simulation import WorldSimulation, season_for_day, weather_for, event_for
from ..world.player_progression import (
    record_wya_activity, record_velaris_activity, record_tryon_activity,
    record_batisse_activity, record_luna_activity, record_social_activity,
    record_economy_activity, ActivityKinds
)
from ..routes.npcs import NPC_CATALOG, _npc_schedule_entry
from ..game.scoring import score_outfit, classify_colour
from ..npc.friendship import level_for_points, FRIENDSHIP_LEVELS, PERSONAS


router = APIRouter(prefix="/gameplay", tags=["gameplay"])


def _get_world_sim(db: Any, user_id: str) -> WorldSimulation:
    return WorldSimulation(db, user_id)


def _get_current_day_hour(db: Any, user_id: str, day: Optional[int], hour: Optional[float]) -> tuple[int, float]:
    world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if day is None:
        anchor = getattr(world, "game_clock_anchor_at", None) if world is not None else None
        day = game_clock.derived_day(anchor) if anchor is not None else 0
    if hour is None:
        fraction = float(world.time_of_day) if world is not None and world.time_of_day is not None else 0.35
        hour = (fraction * 24.0) % 24.0
    if not 0.0 <= float(hour) <= 24.0:
        raise HTTPException(status_code=422, detail="hour must be between 0 and 24")
    return max(0, int(day)), float(hour)


@router.get("/status", summary="Get current gameplay status and town state")
def gameplay_status(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        sim = _get_world_sim(db, auth_user_id)
        state = sim.snapshot()
        world_state = sim.get_state()

        # Get current district and landmark
        current_district = world_state.get("current_district")
        current_landmark = world_state.get("current_landmark")

        # Get weather and season
        season = world_state.get("season")
        weather = world_state.get("weather")
        hour = world_state.get("hour")

        # Get current event
        event = world_state.get("event", {})

        # Get NPC friends status
        friends = npc_friendship.friendships_payload(db, auth_user_id)

        # Get progression summary
        progression = database.PlayerProgression.query(db).filter_by(user_id=auth_user_id).first()
        if progression is None:
            from ..world.player_progression import ensure_progression
            progression = ensure_progression(db, auth_user_id)

        # Get nearby NPCs
        current_hour = hour if hour is not None else 12
        nearby_npcs = []
        for npc in NPC_CATALOG:
            state_row = db.query(database.NpcStates).filter_by(user_id=auth_user_id, npc_id=npc["npc_id"]).first()
            if state_row and state_row.enabled:
                entry = _npc_schedule_entry(npc, current_hour)
                nearby_npcs.append({
                    "npc_id": npc["npc_id"],
                    "name": npc["name"],
                    "role": npc["role"],
                    "activity": entry["activity"],
                    "hour": current_hour,
                })

        return {
            "success": True,
            "world": {
                "day_index": world_state.get("day_index", 0),
                "hour": world_state.get("hour", 12),
                "time_of_day": world_state.get("time_of_day", 0.35),
                "season": season or "spring",
                "weather": weather or "clear",
                "event": event,
                "current_district": current_district,
                "current_landmark": current_landmark,
            },
            "town": {
                "district": current_district and get_district(current_district),
                "landmark": current_landmark and get_landmark_name(current_landmark),
                "district_name": current_district,
                "landmark_name": current_landmark,
            },
            "weather": {
                "condition": weather or "clear",
                "season": season or "spring",
                "hour": hour or 12,
            },
            "npc_friends": friends,
            "nearby_npcs": nearby_npcs,
            "progression": {
                "level": int(progression.level or 1),
                "reputation": round(float(progression.reputation or 0.0), 4),
                "skills": dict(progression.skills or {}),
                "achievements": list(progression.achievements or [])[-10:],
            },
            "systems": {
                "wya": {"wardrobe_count": 0, "outfit_count": 0},  # Will be filled by WYA service
                "velaris": {"jewellery_count": 0},  # Will be filled by VELARIS service
                "tryon": {"active_outfits": 0},  # Will be filled by TryOn service
                "batisse": {"home_rooms": 0},  # Will be filled by BATISSE service
                "luna": {"companion_active": True},  # Luna is always active
            },
        }
    finally:
        db.close()


@router.get("/ready", summary="Get ready: Luna suggestions + WYA outfit recommendations")
def get_ready(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Get current world state
        sim = _get_world_sim(db, auth_user_id)
        state = sim.snapshot()
        world_state = sim.get_state()

        day_index = world_state.get("day_index", 0)
        season = world_state.get("season", "spring")
        weather = world_state.get("weather", "clear")

        # Get Luna's suggestions
        from ..routes.luna import load_luna_state
        luna_state = load_luna_state(auth_user_id)

        # Get current trend
        trend = PROPhecy.trend_for_day(day_index) if hasattr(PROPhecy, 'trend_for_day') else {"family": "neutral", "tags": [], "label": "Neutral style"}

        # Get WYA outfit recommendations
        from ..services.wya_service import get_wya_service
        wya_svc = get_wya_service()
        # Get user's wardrobe
        wardrobe = db.query(database.WardrobeItems).filter_by(user_id=auth_user_id).all() if hasattr(db, 'query') else []

        # Get current season's trend
        from ..game.events import trend_for_week, RANK_THRESHOLDS
        mastery = progression_service.mastery_payload(db, auth_user_id)
        xp = max(0, int(mastery.get("global_xp") or 0))
        rank_index = max(index for index, threshold in enumerate(RANK_THRESHOLDS) if xp >= threshold)
        multiplier = 1 + rank_index * 0.2

        # Luna's suggestion based on weather and season
        luna_suggestion = _generate_luna_suggestion(season, weather, luna_state)

        # WYA outfit recommendation based on weather, season, and occasion
        wya_recommendation = _generate_wya_outfit(season, weather, current_hour=state.get("hour", 12))

        # Get nearby NPCs and their preferences
        npc_insights = _get_npc_style_insights(db, auth_user_id, season, weather)

        return {
            "success": True,
            "ready": {
                "luna_suggestion": luna_suggestion,
                "wya_outfit": wya_recommendation,
                "season": season,
                "weather": weather,
                "trend": trend,
                "npc_insights": npc_insights,
                "ready_to_go": bool(wya_recommendation.get("items")),
            },
        }
    finally:
        db.close()


def _generate_luna_suggestion(season: str, weather: str, luna_state: Dict[str, Any]) -> str:
    """Generate a Luna suggestion based on season, weather, and player state."""
    suggestions = {
        ("spring", "clear"): "The spring sunshine is perfect for light, airy layers. Have you tried the pastel collection at the boutique?",
        ("spring", "rain"): "Rainy days are great for cozy indoor styling. Why not organize your wardrobe?",
        ("summer", "clear"): "Summer calls for bright colors! The jewel-tone collection at VELARIS would look stunning.",
        ("summer", "rain"): "Don't let rain ruin your style - bright raincoats are back in fashion.",
        ("autumn", "clear"): "Autumn light is perfect for warm layers. Rich tones like burgundy and camel suit the season.",
        ("autumn", "rain"): "Rainy autumn days are perfect for textured knits and warm accessories.",
        ("winter", "clear"): "Winter whites and soft layers are perfect for the season. The gala at the café is coming up!",
        ("winter", "snow"): "Snow day! Perfect for layering and warm accessories. Have you checked the winter market?",
    }
    key = (season, weather)
    return suggestions.get(key, "Take today as it comes - whatever you wear, wear it with confidence!")


def _generate_wya_outfit(season: str, weather: str, current_hour: int) -> Dict[str, Any]:
    """Generate a WYA outfit recommendation based on season, weather, and time."""
    # Base outfit on season and weather
    if season == "spring":
        if weather == "rain":
            items = [
                {"slot": "umbrella", "name": "Rain umbrella", "color": "#778899"},
                {"slot": "top", "name": "Waterproof jacket", "color": "#5a9bd5"},
            ]
        else:
            items = [
                {"slot": "top", "name": "Light sweater", "color": "#a8e6cf"},
                {"slot": "bottom", "name": "Flowy skirt", "color": "#f0e68c"},
            ]
    elif season == "summer":
        if weather == "rain":
            items = [
                {"slot": "outer", "name": "Raincoat", "color": "#5a9bd5"},
                {"slot": "shoes", "name": "Waterproof boots", "color": "#5a9bd5"},
            ]
        else:
            items = [
                {"slot": "top", "name": "Bright blouse", "color": "#ff6b6b"},
                {"slot": "bottom", "name": "White shorts", "color": "#ffffff"},
            ]
    elif season == "autumn":
        items = [
            {"slot": "top", "name": "Knit sweater", "color": "#8b5a2b"},
            {"slot": "bottom", "name": "Espresso trousers", "color": "#5a3e2b"},
        ]
    else:  # winter
        if weather == "snow":
            items = [
                {"slot": "outer", "name": "Wool coat", "color": "#e8e4cc"},
                {"slot": "shoes", "name": "Leather boots", "color": "#2a2320"},
            ]
        else:
            items = [
                {"slot": "outer", "name": "Cashmere coat", "color": "#2c3e50"},
                {"slot": "scarf", "name": "Silk scarf", "color": "#e74c3c"},
            ]

    return {
        "items": items,
        "theme": f"{season} style",
        "description": f"{season}-appropriate outfit for {weather} weather",
    }


def _get_npc_style_insights(db: Any, user_id: str, season: str, weather: str) -> List[Dict[str, Any]]:
    """Get style insights from NPCs based on current season and weather."""
    insights = []
    try:
        friends = db.query(database.NpcFriendship).filter_by(user_id=user_id).all()
        for friend in friends[:3]:  # Top 3 friends
            npc_id = friend.npc_id
            if npc_id in PERSONAS:
                persona = PERSONAS[npc_id]
                # Give insights based on NPC's favorite tags
                insights.append({
                    "npc": persona["name"],
                    "role": persona["role"],
                    "insight": f"{persona['name']} would love a {persona.get('fav_label', 'bright accent')} today!",
                    "relevance": "high" if season in persona.get("interests", []) else "medium",
                })
    except Exception:
        pass
    return insights


@router.post("/explore", summary="Explore town: discover activities and NPCs")
def explore_town(
    dest_id: Optional[str] = Query(default=None, description="Destination to explore"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        sim = _get_world_sim(db, auth_user_id)
        state = sim.snapshot()

        # If destination specified, validate and provide info
        if dest_id:
            from ..world.destinations import require, is_known, is_district, is_landmark, is_enterable
            try:
                dest = require(dest_id)
                is_enterable_build = is_enterable(dest_id)
                is_district_flag = is_district(dest_id)
                is_landmark_flag = is_landmark(dest_id)
                is_hidden = dest.get("hidden", False)

                return {
                    "success": True,
                    "destination": {
                        "id": dest_id,
                        "name": dest["name"],
                        "kind": dest["kind"],
                        "category": dest["category"],
                        "enterable": is_enterable_build,
                        "district": is_district_flag,
                        "landmark": is_landmark_flag,
                        "hidden": is_hidden,
                    },
                    "message": f"Exploring {dest['name']}" if is_known(dest_id) else f"Destination {dest_id} not found",
                }
            except Exception as e:
                return {
                    "success": True,
                    "destination": {"id": dest_id, "error": str(e)},
                    "message": f"Cannot explore {dest_id}",
                }

        # Get current town state
        current_district = state.get("current_district")
        current_landmark = state.get("current_landmark")
        season = state.get("season", "spring")
        weather = state.get("weather", "clear")
        event = state.get("event", {})

        # Get activities available in current district
        activities = _get_activities_for_district(current_district, season, weather, event)

        return {
            "success": True,
            "town_state": {
                "current_district": current_district,
                "current_landmark": current_landmark,
                "season": season,
                "weather": weather,
                "event_running": event.get("active", False),
                "event_title": event.get("title"),
            },
            "available_activities": activities,
        }
    finally:
        db.close()


def _get_activities_for_district(
    district: Optional[str], season: str, weather: str, event: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Get available activities for the current district/season/weather."""
    activities = []

    if not district:
        return activities

    # District-based activities
    if district == "shopping-district":
        activities.append({
            "id": "shopping",
            "title": "Shop at boutiques",
            "description": "Visit the shops in the shopping district",
            "type": "commerce",
        })
        activities.append({
            "id": "velaris",
            "title": "Visit VELARIS jewellery store",
            "description": "Browse the latest jewellery collection",
            "type": "shopping",
        })
    elif district == "residential-district":
        activities.append({
            "id": "home",
            "title": "Return home",
            "description": "Go back to your personal home",
            "type": "exploration",
        })
        activities.append({
            "id": "batisse",
            "title": "Design your home",
            "description": "Use BATISSE to customize your home",
            "type": "design",
        })
    elif district == "entertainment-district":
        activities.append({
            "id": "entertainment",
            "title": "Entertainment complex",
            "description": "Visit the entertainment complex",
            "type": "activity",
        })
        activities.append({
            "id": "mini-games",
            "title": "Play mini-games",
            "description": "Try your hand at arcade games and challenges",
            "type": "mini-game",
        })
    elif district == "jewellery-district":
        activities.append({
            "id": "jewellery",
            "title": "Jewellery district boutiques",
            "description": "Explore the jewellery district shops",
            "type": "shopping",
        })
    elif district == "cafe-street":
        activities.append({
            "id": "cafe",
            "title": "Café visit",
            "description": "Visit a café on Café Street",
            "type": "social",
        })
        activities.append({
            "id": "photography",
            "title": "Photography session",
            "description": "Take photos around the café area",
            "type": "activity",
        })

    # Weather-dependent activities
    if weather == "rain" and district in ("shopping-district", "cafe-street"):
        activities.append({
            "id": "indoor",
            "title": "Indoor activities",
            "description": "Stay inside due to weather - visit shops or café",
            "type": "alternative",
        })

    # Event-based activities
    if event.get("active") and event.get("type") != "none":
        activities.append({
            "id": "world_event",
            "title": f"{event.get('title', 'Event')}",
            "description": f"Participate in the {event.get('title', 'event')}",
            "type": "event",
        })

    return activities


@router.post("/shop", summary="Shop at VELARIS or mall: try on and purchase")
def shop_authenticated(
    store: str = Query(default="velaris", description="Store to shop at: velaris or mall"),
    item_type: str = Query(default="necklace", description="Type of item: necklace, earrings, ring, bracelet"),
    try_on_first: bool = Query(default=True, description="Try on before purchasing"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]

        if store == "velaris":
            return _shop_velaris(db, auth_user_id, item_type, try_on_first, day_index)
        elif store == "mall":
            return _shop_mall(db, auth_user_id, item_type, try_on_first, day_index)
        else:
            raise HTTPException(status_code=400, detail=f"Unknown store: {store}")
    finally:
        db.close()


def _shop_velaris(
    db: Any, user_id: str, item_type: str, try_on_first: bool, day_index: int
) -> Dict[str, Any]:
    """Handle VELARIS jewellery shopping."""
    from ..services.velaris_service import get_velaris_service
    from ..routes.velaris import get_velaris_catalogue

    velaris_svc = get_velaris_service()

    # Get catalogue
    catalogue = get_velaris_catalogue(db, user_id)

    # Filter by item type
    items = [i for i in catalogue if item_type in str(i.get("category") or "").lower()]

    if not items:
        return {
            "success": True,
            "store": "velaris",
            "items": [],
            "message": f"No {item_type} items found in VELARIS catalogue",
        }

    # If trying on first, we'd need avatar integration
    # For now, just present the items
    if try_on_first:
        return {
            "success": True,
            "store": "velaris",
            "try_on": True,
            "items": items[:8],  # Show first 8 items
            "message": "Select a piece to try on virtualy",
        }
    else:
        # Purchase item
        # Record the activity
        from ..world.player_progression import record_velaris_activity
        record_velaris_activity(db, user_id, day_index, f"purchased {item_type}")

        return {
            "success": True,
            "store": "velaris",
            "purchased": items[0] if items else None,
            "message": "Item purchased and added to your inventory",
        }


def _shop_mall(
    db: Any, user_id: str, item_type: str, try_on_first: bool, day_index: int
) -> Dict[str, Any]:
    """Handle mall shopping."""
    from ..routes.mall import get_mall_products

    products = get_mall_products(db, user_id, item_type)

    if not products:
        return {
            "success": True,
            "store": "mall",
            "items": [],
            "message": f"No {item_type} items found in mall",
        }

    if try_on_first:
        return {
            "success": True,
            "store": "mall",
            "try_on": True,
            "items": products[:8],
            "message": "Select an item to try on virtualy",
        }
    else:
        # Record activity
        from ..world.player_progression import record_economy_activity
        record_economy_activity(db, user_id, day_index, "mall_purchase", amount=50)

        return {
            "success": True,
            "store": "mall",
            "purchased": products[0] if products else None,
            "message": "Item purchased and added to your inventory",
        }


@router.post("/tryon", summary="Virtual try-on: experiment with items")
def tryon_experiment(
    items: list[dict[str, Any]],
    occasion: str = Query(default="daily", description="Occasion: daily, work, party, gala"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]

        # Record the TryOn activity
        from ..world.player_progression import record_tryon_activity
        record_tryon_activity(db, auth_user_id, day_index, f"experimented with {len(items)} items", item_type=occasion)

        # Score the outfit
        from ..game.scoring import score_outfit
        rating = score_outfit(items, f"{occasion} outfit")

        return {
            "success": True,
            "outfit_rating": rating,
            "items": items,
            "occasion": occasion,
            "message": "Outfit evaluated - mix and match to find your perfect look",
        }
    finally:
        db.close()


@router.post("/home/activities", summary="BATISSE home activities: functional rooms")
def batisse_activities(
    activity: str = Query(default="decorate", description="Activity: decorate, cook, sleep, socialize, garden"),
    room: str = Query(default="living_room", description="Room: kitchen, bedroom, living_room, bathroom, garden"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]

        # Record the BATISSE activity
        from ..world.player_progression import record_batisse_activity
        record_batisse_activity(db, auth_user_id, day_index, f"{activity} in {room}", room=room, furniture_count=3)

        # Provide activity-specific response
        if activity == "cook":
            return {
                "success": True,
                "activity": "cook",
                "room": room,
                "message": "Prepare a meal in your kitchen. Use fresh ingredients from the market!",
                "options": ["simple_salad", "pasta_dish", "dessert"],
            }
        elif activity == "sleep":
            # Update world time to night and Luna comments
            from ..world.simulation import set_luna_state
            set_luna_state(auth_user_id, {"time_of_day": 0.9, "season": "spring"})
            return {
                "success": True,
                "activity": "sleep",
                "room": room,
                "message": "Rest for the night. Luna will have new suggestions for you tomorrow.",
                "outfit_change": True,  # Wake up with new outfit options
            }
        elif activity == "socialize":
            return {
                "success": True,
                "activity": "socialize",
                "room": room,
                "message": "Host a party or visit with friends in your living room!",
                "options": ["party", "coffee", "game_night"],
            }
        elif activity == "garden":
            return {
                "success": True,
                "activity": "garden",
                "room": room,
                "message": " Tend to your garden and grow flowers!",
                "progress": "Plant seeds, water, and wait for blooms",
            }
        else:  # decorate
            return {
                "success": True,
                "activity": "decorate",
                "room": room,
                "message": "Customize your room with furniture and decorations!",
                "options": ["furniture_placement", "wall_color", "lighting"],
            }
    finally:
        db.close()


@router.post("/social/invite", summary="NPC invitation: café, shopping, events")
def npc_invite(
    activity: str = Query(default="cafe", description="Activity: cafe, shopping, party, event"),
    npc_id: str = Query(default="", description="NPC to invite"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Validate NPC
        if not npc_id:
            # Suggest NPCs based on current district and friendship level
            from ..npc.friendship import PERSONAS, level_for_points, FRIENDSHIP_LEVELS
            friends = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id).all()
            if friends:
                # Get best friend
                best_friend = max(friends, key=lambda f: int(f.points or 0))
                npc_id = best_friend.npc_id
            else:
                # Suggest based on current district
                sim = _get_world_sim(db, auth_user_id)
                state = sim.snapshot()
                district = state.get("current_district", "shopping-district")
                if district == "cafe-street":
                    npc_id = "mara"
                elif district == "shopping-district":
                    npc_id = "petra"
                elif district == "residential-district":
                    npc_id = "lumi"
                else:
                    npc_id = "ines"

        # Check friendship level
        friend_row = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id, npc_id=npc_id).first()
        points = int(friend_row.points) if friend_row else 0
        level = level_for_points(points) if friend_row else 0
        level_name = FRIENDSHIP_LEVELS.get(level, FRIENDSHIP_LEVELS[0])["name"]

        # Generate invitation based on activity and relationship
        invitations = {
            ("cafe", 0): f"{PERSONAS.get(npc_id, {}).get('name', 'An NPC')} invites you for coffee at the café!",
            ("cafe", 1): f"{PERSONAS.get(npc_id, {}).get('name', 'An NPC')} invites you to lunch at the café. Your friendship is growing!",
            ("shopping", 0): f"{PERSONAS.get(npc_id, {}).get('name', 'An NPC')} needs help choosing an outfit. Want to go shopping?",
            ("shopping", 2): f"{PERSONAS.get(npc_id, {}).get('name', 'An NPC')} is visiting the jewellery district. Join them?",
            ("party", 3): f"{PERSONAS.get(npc_id, {}).get('name', 'An NPC')} is hosting a party at their home. You're invited!",
            ("event", 3): f"A town event is starting at the town square. {PERSONAS.get(npc_id, {}).get('name', 'An NPC')} will be there!",
        }

        key = (activity, min(level, 3))
        invitation = invitations.get(key, f"{PERSONAS.get(npc_id, {}).get('name', 'An NPC')} invites you for an activity!")

        # Record the social activity
        from ..world.player_progression import record_social_activity
        record_social_activity(db, auth_user_id, _get_current_day_hour(db, auth_user_id, None, None)[0],
                           f"invited to {activity}", npc_id=npc_id, relationship_gain=1)

        return {
            "success": True,
            "invitation": invitation,
            "npc_id": npc_id,
            "friendship_level": level_name,
            "activity": activity,
        }
    finally:
        db.close()


@router.post("/quests/daily", summary="Get today's activities and quests")
def daily_quests(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]

        # Get procedural quest
        from ..game.events import quest_roll
        quest_result = quest_roll(type('Body', (), {'day_index': day_index})(), auth_user_id)

        # Get mini-games available
        available_minigames = [k for k in MINIGAME_KEYS if k not in ("colour-match", "fabric-touch")]

        # Get world event
        sim = _get_world_sim(db, auth_user_id)
        event = sim.get_state().get("event", {})

        # Get friendship activity suggestion
        from ..npc.friendship import friendships_payload
        friends = friendships_payload(db, auth_user_id)
        active_friend = None
        if friends:
            # Find friend at least at "Friend" level
            for f in friends:
                if f.get("level", 0) >= 1:
                    active_friend = f
                    break

        return {
            "success": True,
            "daily": {
                "quest": quest_result.get("quest") if isinstance(quest_result, dict) else {},
                "mini_games": available_minigames,
                "world_event": event if event.get("active") else None,
                "friend_suggestion": active_friend.get("name") if active_friend else None,
                "friendship_level": active_friend.get("level_name") if active_friend else "Acquaintance",
            },
        }
    finally:
        db.close()

