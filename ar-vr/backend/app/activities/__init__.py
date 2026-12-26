"""Core gameplay activities for ORVYNE life-simulation.

Provides 3 substantial activities with decisions, challenges and rewards:
1. Café order challenge - manage café orders, earn tips and reputation
2. Fashion styling challenge - style NPCs or friends using WYA/TryOn/VELARIS
3. Jewellery design challenge - design and craft jewellery using VELARIS system
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import database
from ..auth import get_current_user
from ..npc import friendship as npc_friendship
from ..npc.life import load_or_create as npc_load_or_create
from ..world.player_progression import (
    ActivityKinds, record_wya_activity, record_velaris_activity,
    record_tryon_activity, record_social_activity, record_achievement
)
from ..game.events import MINIGAME_KEYS, _grant_xp, _grant_coins, season_for_day, RANK_THRESHOLDS
from backend.app.npc.friendship import level_for_points, FRIENDSHIP_LEVELS


router = APIRouter(prefix="/activities", tags=["life-activities"])

# Activity completion tracking (dedupe per user per day)
_COMPLETED_ACTIVITIES: Dict[str, set] = {}


def _is_completed(user_id: str, activity_key: str, day_index: int) -> bool:
    """Check if activity was already completed today (deduplication)."""
    key = f"{user_id}:{activity_key}:{day_index}"
    if key not in _COMPLETED_ACTIVITIES:
        _COMPLETED_ACTIVITIES[key] = set()
    return key in _COMPLETED_ACTIVITIES


def _mark_completed(user_id: str, activity_key: str, day_index: int) -> None:
    """Mark activity as completed for today."""
    key = f"{user_id}:{activity_key}:{day_index}"
    if key not in _COMPLETED_ACTIVITIES:
        _COMPLETED_ACTIVITIES[key] = set()
    _COMPLETED_ACTIVITIES[key].add(activity_key)


# ============================================================
# Activity 1: Café Order Challenge
# ============================================================

CAFE_ORDER_TEMPLATES = [
    {
        "id": "coffee-basic",
        "npc": "mara",
        "prompt": "Mara needs a regular coffee order taken. Remember her favourite: {fav_label}.",
        "required_items": ["drink", "pastry"],
        "success_message": "Thanks! Mara smiles — that's her favourite {fav_label} combo.",
        "fail_message": "Mara nods politely. Perhaps next time?",
        "reputation_gain": 1,
        "xp_award": 10,
        "coins_award": 15,
        "minimum_score": 60,
    },
    {
        "id": "cake-special",
        "npc": "ines",
        "prompt": "Ines needs help with the seasonal cake display. Choose the right flavours and decoration.",
        "required_items": ["ingredients", "decoration"],
        "success_message": "Ines beams — your display is gorgeous! The Lane will love it.",
        "fail_message": "Ines looks thoughtful. Perhaps a different approach?",
        "reputation_gain": 2,
        "xp_award": 15,
        "coins_award": 25,
        "minimum_score": 65,
    },
    {
        "id": "tea-recommendation",
        "npc": "mara",
        "prompt": "It's a rainy day — recommend a tea and pastery combo to a customer.",
        "required_items": ["drink", "snack"],
        "success_message": "The customer loved your recommendation! Mara approves.",
        "fail_message": "The customer was noncommittal. Perhaps try another combo?",
        "reputation_gain": 1,
        "xp_award": 8,
        "coins_award": 12,
        "minimum_score": 55,
    },
]


def _calculate_cafe_score(items: List[Dict[str, Any]], npc_id: str) -> int:
    """Calculate a score for a café order based on items matching NPC preferences."""
    from ..game.scoring import score_outfit
    from ..npc.friendship import classify_colour, PERSONAS
    
    persona = PERSONAS.get(npc_id, {})
    fav_tags = set(persona.get("fav_tags", []))
    
    if not items:
        return 0
    
    # Score based on favourite tag matching
    colour_scores = []
    for item in items:
        if isinstance(item, dict) and item.get("color"):
            colour_match = classify_colour(item["color"]) & fav_tags
            colour_scores.append(colour_match)
    
    # Base score from item count + colour matching
    base_score = min(100, len(items) * 25 + sum(colour_scores) * 10)
    return base_score


@router.post("/cafe/order", summary="Café order challenge")
def cafe_order_challenge(
    npc_id: str = Query(..., description="NPC who placed the order"),
    items: List[Dict[str, Any]] = Query(..., description="Items being ordered"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Café order challenge — serve NPCs their preferred orders.
    
    Players choose items to fulfill NPC café orders. Success depends on
    matching the NPC's favourite colours and meeting their standards.
    """
    from .. import game as game_module
    from ..game import clock as game_clock
    
    # Validate NPC exists
    if npc_id not in npc_friendship.PERSONAS:
        raise HTTPException(status_code=404, detail="NPC not found")
    
    # Check daily completion limit
    from .. import clock as main_clock
    day_index = game_clock.resolve_day(db=None, user_id=auth_user_id, day_index=0)
    
    activity_key = f"cafe_order_{npc_id}"
    if _is_completed(auth_user_id, activity_key, day_index):
        # Load the NPC's template
        template = next((t for t in CAFE_ORDER_TEMPLATES if t["npc"] == npc_id), None)
        if not template:
            raise HTTPException(status_code=404, detail="No café template for this NPC")
        
        # Calculate score based on items
        score = _calculate_cafe_score(items, npc_id)
        
        # Determine success
        success = score >= template["minimum_score"]
        
        # Grant rewards
        xp_awarded = _grant_xp(
            database.get_db_session(), auth_user_id,
            template["xp_award"] if success else 0,
            f"activity:cafe-order:{npc_id}:day{day_index}"
        )
        coins = _grant_coins(
            database.get_db_session(), auth_user_id,
            template["coins_award"] if success else 0,
            f"activity:cafe-order:{npc_id}:day{day_index}"
        )
        
        # Record activity
        from ..world.player_progression import record_social_activity
        record_social_activity(
            database.get_db_session(), auth_user_id, day_index,
            f"cafe order with {npc_id}", npc_id=npc_id, relationship_gain=template["reputation_gain"]
        )
        
        # Mark completed
        _mark_completed(auth_user_id, activity_key, day_index)
        
        # Update NPC friendship
        db = database.get_db_session()
        try:
            from ..npc.friendship import process_talk
            # Simulate a talk about the cafe order
            body = {
                "hour": 14,
                "weather": "clear",
                "activity": "cafe_order",
                "items": items,
                "day_index": day_index,
                "npc_id": npc_id,
                "location_label": f"Lane café",
            }
            # Process gives relationship points
            result = process_talk(db, auth_user_id, npc_id, body)
        finally:
            db.close()
        
        return {
            "success": True,
            "activity": "cafe_order",
            "template_id": template["id"],
            "npc_id": npc_id,
            "npc_name": npc_friendship.PERSONAS[npc_id]["name"],
            "prompt": template["prompt"].format(fav_label=npc_friendship.PERSONAS[npc_id].get("fav_label", "")),
            "score": _calculate_cafe_score(items, npc_id),
            "maximum_score": template["minimum_score"],
            "success": success,
            "message": template["success_message"] if success else template["fail_message"],
            "rewards": {
                "xp": template["xp_award"] if success else 0,
                "coins": template["coins_award"] if success else 0,
            },
            "reputation_gain": template["reputation_gain"] if success else 0,
        }
    
    raise HTTPException(status_code=409, detail="This activity has already been completed today")


# ============================================================
# Activity 2: Fashion Styling Challenge
# ============================================================

STYLING_TEMPLATES = [
    {
        "id": "style-ines",
        "npc": "ines",
        "prompt": "Ines needs an outfit for tonight's event. Style her using WYA items — aim for {fav_label}.",
        "required_systems": ["wya", "tryon"],
        "success_message": "Ines looks magnificent! You have great styling intuition.",
        "fail_message": "Ines is hesitant. Perhaps try a different combination?",
        "reputation_gain": 2,
        "xp_award": 20,
        "coins_award": 30,
        "minimum_score": 70,
    },
    {
        "id": "style-theo",
        "npc": "theo",
        "prompt": "Theo needs outdoor gear for his gardening round. Blend practicality with style.",
        "required_systems": ["wya", "tryon", "velaris"],
        "success_message": "Theo loves it — you really understand the Lane lifestyle!",
        "fail_message": "Theo scratches his head. Perhaps more practical?",
        "reputation_gain": 1,
        "xp_award": 15,
        "coins_award": 20,
        "minimum_score": 65,
    },
    {
        "id": "style-bea",
        "npc": "bea",
        "prompt": "Bea needs a jewellery piece to complement her new clothing line. Show your best design.",
        "required_systems": ["velaris", "tryon"],
        "success_message": "Bea is inspired! Your design could be a Lane signature.",
        "fail_message": "Bea nods politely. Perhaps another approach?",
        "reputation_gain": 2,
        "xp_award": 18,
        "coins_award": 28,
        "minimum_score": 68,
    },
]


@router.post("/styling/challenge", summary="Fashion styling challenge")
def fashion_styling_challenge(
    npc_id: str = Query(..., description="NPC who needs styling"),
    items: List[Dict[str, Any]] = Query(..., description="WYA/TryOn/VELARIS items to style with"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Fashion styling challenge — style NPCs using the integrated fashion systems.
    
    Players select items from their WARDROBE (WYA), try them on (TryOn), and
    consider VELARIS jewellery pieces to create complete looks for NPCs.
    Success depends on matching the NPC's preferences and creating harmonious looks.
    """
    from .. import game as game_module
    from ..game import clock as game_clock
    
    # Validate NPC exists
    if npc_id not in npc_friendship.PERSONAS:
        raise HTTPException(status_code=404, detail="NPC not found")
    
    # Check daily completion limit
    from .. import clock as main_clock
    day_index = game_clock.resolve_day(db=None, user_id=auth_user_id, day_index=0)
    
    activity_key = f"styling_{npc_id}"
    if _is_completed(auth_user_id, activity_key, day_index):
        # Load the NPC's template
        template = next((t for t in STYLING_TEMPLATES if t["npc"] == npc_id), None)
        if not template:
            raise HTTPException(status_code=404, detail="No styling template for this NPC")
        
        # Calculate score based on item matching
        from ..game.events import score_outfit
        from ..npc.friendship import PERSONAS
        
        persona = PERSONAS.get(npc_id, {})
        fav_tags = set(persona.get("fav_tags", []))
        fav_label = persona.get("fav_label", "")
        
        if not items:
            score = 0
        else:
            # Use the existing score_outfit function
            try:
                outfit_result = score_outfit(items, template["prompt"], theme_tags=fav_tags)
                score = int(outfit_result.get("total", 0))
            except Exception:
                # Fallback simple scoring
                colour_matches = sum(
                    1 for item in items if isinstance(item, dict) and item.get("color")
                    if classify_colour(item["color"]) & fav_tags
                )
                score = colour_matches * 15 + len(items) * 5
        
        # Determine success
        success = score >= template["minimum_score"]
        
        # Grant rewards
        xp_awarded = _grant_xp(
            database.get_db_session(), auth_user_id,
            template["xp_award"] if success else 0,
            f"activity:styling:{npc_id}:day{day_index}"
        )
        coins = _grant_coins(
            database.get_db_session(), auth_user_id,
            template["coins_award"] if success else 0,
            f"activity:styling:{npc_id}:day{day_index}"
        )
        
        # Record activity
        from ..world.player_progression import record_wya_activity, record_tryon_activity, record_velaris_activity
        
        # Track which systems were used
        systems_used = []
        if any("wya" in str(i).lower() or i.get("kind") == "wya_outfit" for i in items):
            record_wya_activity(db=None, user_id=auth_user_id, day=day_index, activity="styling_challenge", item_count=len(items))
            systems_used.append("wya")
        if any("tryon" in str(i).lower() or i.get("kind") == "tryon_fashion" for i in items):
            record_tryon_activity(db=None, user_id=auth_user_id, day=day_index, activity="styling_challenge", item_type="outfit", skill="styling")
            systems_used.append("tryon")
        if any("velaris" in str(i).lower() or i.get("kind") == "velaris_design" for i in items):
            record_velaris_activity(db=None, user_id=auth_user_id, day=day_index, activity="styling_challenge", gem_count=0, skill="jewellery")
            systems_used.append("velaris")
        
        # Record social activity
        record_social_activity(
            database.get_db_session(), auth_user_id, day_index,
            f"styling challenge with {npc_id}", npc_id=npc_id, relationship_gain=template["reputation_gain"]
        )
        
        # Mark completed
        _mark_completed(auth_user_id, activity_key, day_index)
        
        # Update NPC friendship
        db = database.get_db_session()
        try:
            from ..npc.friendship import process_talk
            body = {
                "hour": 18,
                "weather": "clear",
                "activity": "styling_challenge",
                "items": items,
                "day_index": day_index,
                "npc_id": npc_id,
                "location_label": f"{npc_friendship.PERSONAS[npc_id]['name']}'s fitting",
            }
            result = process_talk(db, auth_user_id, npc_id, body)
        finally:
            db.close()
        
        return {
            "success": True,
            "activity": "styling_challenge",
            "template_id": template["id"],
            "npc_id": npc_id,
            "npc_name": npc_friendship.PERSONAS[npc_id]["name"],
            "prompt": template["prompt"].format(fav_label=fav_label),
            "score": score,
            "maximum_score": 100,  # score_outfit returns total out of 100
            "success": success,
            "message": template["success_message"] if success else template["fail_message"],
            "rewards": {
                "xp": template["xp_award"] if success else 0,
                "coins": template["coins_award"] if success else 0,
            },
            "reputation_gain": template["reputation_gain"] if success else 0,
            "systems_used": systems_used,
        }
    
    raise HTTPException(status_code=409, detail="This activity has already been completed today")


# ============================================================
# Activity 3: Jewellery Design Challenge
# ============================================================

JEWELLERY_TEMPLATES = [
    {
        "id": "design-basic",
        "npc": "bea",
        "prompt": "Bea is launching a new clasp design. Submit your best sketch using VELARIS gems.",
        "required_items": ["gem", "clasp-design"],
        "success_message": "Bea is inspired! This could become a Lane signature design.",
        "fail_message": "Bea looks it over carefully. Perhaps refine the design?",
        "reputation_gain": 2,
        "xp_award": 25,
        "coins_award": 40,
        "minimum_score": 65,
    },
    {
        "id": "design-seasonal",
        "npc": "suki",
        "prompt": "Suki needs a seasonal jewellery piece for the upcoming festival. Use appropriate colours.",
        "required_items": ["gem", "design-sketch"],
        "success_message": "Suki loves it! Perfect for the festival season.",
        "fail_message": "Suki considers it. Perhaps different seasonal colours?",
        "reputation_gain": 1,
        "xp_award": 18,
        "coins_award": 25,
        "minimum_score": 60,
    },
    {
        "id": "design-gift",
        "npc": "omar",
        "prompt": "Omar wants a special gift piece for his market stall's anniversary. Show your craftsmanship.",
        "required_items": ["gem", "gift-design"],
        "success_message": "Omar is delighted! This will bring good market fortune.",
        "fail_message": "Omar nods. Perhaps more thoughtful design?",
        "reputation_gain": 2,
        "xp_award": 22,
        "coins_award": 35,
        "minimum_score": 70,
    },
]


@router.post("/jewellery/design", summary="Jewellery design challenge")
def jewellery_design_challenge(
    npc_id: str = Query(..., description="NPC requesting the design"),
    items: List[Dict[str, Any]] = Query(..., description="VELARIS gem and design items"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Jewellery design challenge — design and craft jewellery using the VELARIS system.
    
    Players select gemstones and design elements to create jewellery pieces for NPCs.
    Success depends on colour matching, design harmony, and the NPC's preferences.
    """
    from .. import game as game_module
    from ..game import clock as game_clock
    
    # Validate NPC exists
    if npc_id not in npc_friendship.PERSONAS:
        raise HTTPException(status_code=404, detail="NPC not found")
    
    # Check daily completion limit
    from .. import clock as main_clock
    day_index = game_clock.resolve_day(db=None, user_id=auth_user_id, day_index=0)
    
    activity_key = f"jewellery_{npc_id}"
    if _is_completed(auth_user_id, activity_key, day_index):
        # Load the NPC's template
        template = next((t for t in JEWELLERY_TEMPLATES if t["npc"] == npc_id), None)
        if not template:
            raise HTTPException(status_code=404, detail="No jewellery template for this NPC")
        
        # Calculate score based on gem and design matching
        from ..game.events import score_outfit
        from ..npc.friendship import PERSONAS
        
        persona = PERSONAS.get(npc_id, {})
        fav_tags = set(persona.get("fav_tags", []))
        
        if not items:
            score = 0
        else:
            # Use score_outfit with the NPC's prompt and favourite tags
            try:
                prompt = template["prompt"]
                outfit_result = score_outfit(items, prompt, theme_tags=fav_tags)
                score = int(outfit_result.get("total", 0))
            except Exception:
                # Fallback: count fav tag matches
                colour_matches = sum(
                    1 for item in items if isinstance(item, dict) and item.get("color")
                    if classify_colour(item["color"]) & fav_tags
                )
                design_score = sum(
                    1 for item in items if isinstance(item, dict) and item.get("kind") == "design"
                )
                score = colour_matches * 20 + design_score * 10 + len(items) * 5
        
        # Determine success
        success = score >= template["minimum_score"]
        
        # Grant rewards
        xp_awarded = _grant_xp(
            database.get_db_session(), auth_user_id,
            template["xp_award"] if success else 0,
            f"activity:jewellery:{npc_id}:day{day_index}"
        )
        coins = _grant_coins(
            database.get_db_session(), auth_user_id,
            template["coins_award"] if success else 0,
            f"activity:jewellery:{npc_id}:day{day_index}"
        )
        
        # Record activity
        from ..world.player_progression import record_velaris_activity
        record_velaris_activity(
            database.get_db_session(), auth_user_id, day_index,
            "jewellery design challenge", gem_count=len([i for i in items if isinstance(i, dict) and i.get("kind") == "gem"]),
            skill="jewellery"
        )
        
        # Record social activity
        from ..world.player_progression import record_social_activity
        record_social_activity(
            database.get_db_session(), auth_user_id, day_index,
            f"jewellery design with {npc_id}", npc_id=npc_id, relationship_gain=template["reputation_gain"]
        )
        
        # Mark completed
        _mark_completed(auth_user_id, activity_key, day_index)
        
        # Update NPC friendship
        db = database.get_db_session()
        try:
            from ..npc.friendship import process_talk
            body = {
                "hour": 16,
                "weather": "clear",
                "activity": "jewellery_design",
                "items": items,
                "day_index": day_index,
                "npc_id": npc_id,
                "location_label": f"Jewellery District",
            }
            result = process_talk(db, auth_user_id, npc_id, body)
        finally:
            db.close()
        
        return {
            "success": True,
            "activity": "jewellery_design",
            "template_id": template["id"],
            "npc_id": npc_id,
            "npc_name": npc_friendship.PERSONAS[npc_id]["name"],
            "prompt": template["prompt"],
            "score": score,
            "maximum_score": 100,
            "success": success,
            "message": template["success_message"] if success else template["fail_message"],
            "rewards": {
                "xp": template["xp_award"] if success else 0,
                "coins": template["coins_award"] if success else 0,
            },
            "reputation_gain": template["reputation_gain"] if success else 0,
        }
    
    raise HTTPException(status_code=409, detail="This activity has already been completed today")

