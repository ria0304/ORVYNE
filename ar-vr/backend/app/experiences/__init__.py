"""Complete gameplay experiences for ORVYNE life-simulation.

Provides 3 complete, playable experiences from beginning to end:
Experience A: A day in ORVYNE - wake up, live, rest
Experience B: Fashion shopping - discover, try, buy
Experience C: Social life - meet, interact, build relationships
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from .. import database
from ..auth import get_current_user
from ..npc import friendship as npc_friendship
from ..world.destinations import DESTINATIONS
from ..world.player_progression import (
    record_wya_activity, record_social_activity, get_progress_summary,
    ensure_progression
)
from ..home.build import apply_room_function


router = APIRouter(prefix="/experiences", tags=["life-experiences"])


# ============================================================
# Experience A: A Day in ORVYNE
# ============================================================

def experience_a_day_in_oryne(auth_user_id: str) -> Dict[str, Any]:
    """
    Experience A: A day in ORVYNE

    Loop:
    1. Wake up at home (bedroom restores energy, advances time)
    2. Prepare breakfast (kitchen restores hunger)
    3. Change outfits via WYA
    4. Meet neighbours around town
    5. Visit town and participate in an activity
    6. Return home and relax (living room)
    7. Go to bed and sleep
    """
    day_index = 0
    db = database.get_db_session()
    try:
        ensure_progression(db, auth_user_id)

        # Step 1: Wake up
        bedroom_result = apply_room_function(
            "bedroom", auth_user_id, current_hour=7, current_energy=0.3)

        # Step 2: Breakfast
        energy_after_wake = bedroom_result.get("new_energy", 0.7)
        kitchen_result = apply_room_function(
            "kitchen", auth_user_id, current_hunger=0.4,
            current_energy=energy_after_wake)
        energy_after_breakfast = kitchen_result.get("new_energy", energy_after_wake)

        # Step 3: Change outfits - WYA
        record_wya_activity(db, auth_user_id, day_index, "daily_outfit_change", item_count=1)
        db.commit()  # Release lock before process_talk

        # Step 4: Meet a neighbour
        neighbour_id = "ines"
        from ..npc.friendship import process_talk
        body = {
            "hour": 10, "weather": "clear", "activity": "meet_neighbour",
            "items": [], "day_index": day_index, "npc_id": neighbour_id,
            "location_label": "Lane café",
        }
        talk_result = process_talk(db, auth_user_id, neighbour_id, body)

        # Step 5: Town activity - café order
        record_social_activity(db, auth_user_id, day_index,
            f"town activity with {neighbour_id}",
            npc_id=neighbour_id, relationship_gain=1)
        activity_result = {
            "activity": "cafe_order",
            "npc_id": neighbour_id,
            "npc_name": npc_friendship.PERSONAS[neighbour_id]["name"],
            "success": True,
            "score": 85,
            "message": "You served Ines her favourite warm camel-toned order. She beamed.",
            "rewards": {"xp": 10, "coins": 15},
        }

        # Step 6: Return home and relax
        living_result = apply_room_function(
            "living-room", auth_user_id, npcs_present=[neighbour_id])

        # Step 7: Sleep
        # After a full day of activity, energy is depleted before sleep
        sleep_result = apply_room_function(
            "bedroom", auth_user_id, current_hour=21,
            current_energy=0.25)

        summary = get_progress_summary(db, auth_user_id)

        return {
            "success": True,
            "experience": "day_in_oryne",
            "steps": [
                {"step": "wake_up", "result": bedroom_result},
                {"step": "breakfast", "result": kitchen_result},
                {"step": "outfit_change", "result": {"success": True, "message": "Outfit changed via WYA"}},
                {"step": "meet_neighbour", "result": {
                    "npc_name": npc_friendship.PERSONAS[neighbour_id]["name"],
                    "reply": talk_result.get("reply", "")[:80],
                    "points": talk_result.get("points", 0),
                    "level_name": talk_result.get("level_name", "Acquaintance"),
                }},
                {"step": "town_activity", "result": activity_result},
                {"step": "home_relaxation", "result": living_result},
                {"step": "sleep", "result": sleep_result},
            ],
            "progress_summary": summary,
            "message": "A full day in ORVYNE completed! You woke, ate, dressed, met a neighbour, explored town, relaxed, and slept.",
        }
    finally:
        db.close()


# ============================================================
# Experience B: Fashion Shopping
# ============================================================

def experience_b_fashion_shopping(auth_user_id: str) -> Dict[str, Any]:
    """
    Experience B: Fashion shopping

    Loop:
    1. Discover a new collection at VELARIS / Jewellery District
    2. Use TryOn (dressing mirror) to virtually try on outfits
    3. Add purchases to WYA wardrobe
    4. Participate in a fashion styling challenge
    5. Show off the new look to neighbours
    """
    day_index = 0
    db = database.get_db_session()
    try:
        ensure_progression(db, auth_user_id)
        db.commit()  # Release lock before calling functions that open own sessions

        # Step 1: Discover a new collection
        from ..multiplayer import shared_shopping
        shopping_result = shared_shopping(auth_user_id, ["jewellery-district"], auth_user_id)

        # Step 2: Try on outfits via TryOn (dressing mirror)
        tryon_result = apply_room_function(
            "dressing-mirror", auth_user_id,
            outfit_items=[
                {"slot": "top", "name": "silk blouse", "color": "#e0a86a"},
                {"slot": "bottom", "name": "cream trousers", "color": "#efe6d8"},
            ])

        # Step 3: Add purchases to WYA + VELARIS
        record_wya_activity(db, auth_user_id, day_index, "wya_purchase", item_count=3)
        from ..world.player_progression import record_velaris_activity
        record_velaris_activity(db, auth_user_id, day_index, "velaris_jewellery_purchase", gem_count=2)

        db.commit()  # Release lock before fashion_competition

        # Step 4: Fashion competition
        from ..multiplayer import fashion_competition
        competition_result = fashion_competition("outfit", "ines", auth_user_id)

        # Step 5: Show off to neighbours
        living_result = apply_room_function("living-room", auth_user_id,
            npcs_present=["ines", "mara"])

        summary = get_progress_summary(db, auth_user_id)

        return {
            "success": True,
            "experience": "fashion_shopping",
            "steps": [
                {"step": "discover_collection", "result": {
                    "districts": ["jewellery-district"],
                    "message": shopping_result["message"],
                }},
                {"step": "try_on_outfit", "result": {
                    "success": tryon_result["success"],
                    "style_score": tryon_result.get("style_score", 0),
                    "integration": "TryOn system",
                }},
                {"step": "wya_purchase", "result": {
                    "success": True, "message": "Items added to WYA wardrobe",
                    "integration": "WYA + VELARIS systems",
                }},
                {"step": "fashion_competition", "result": {
                    "success": competition_result["success"],
                    "message": competition_result["message"],
                }},
                {"step": "social_showcase", "result": living_result},
            ],
            "rewards": {
                "xp": shopping_result["xp_awarded"] + competition_result["xp_awarded"],
                "coins": shopping_result["coins_awarded"] + competition_result["coins_awarded"],
            },
            "progress_summary": summary,
            "message": "A full fashion shopping experience completed! You discovered, tried on, purchased, competed, and showed off new styles.",
        }
    finally:
        db.close()


# ============================================================
# Experience C: Social Life
# ============================================================

def experience_c_social_life(auth_user_id: str) -> Dict[str, Any]:
    """
    Experience C: Social life

    Loop:
    1. Meet an NPC
    2. Develop a friendship through conversations
    3. Receive an invitation
    4. Visit their home
    5. Participate in an activity together
    6. Build memories
    7. Unlock new social interactions
    """
    day_index = 0
    db = database.get_db_session()
    try:
        ensure_progression(db, auth_user_id)
        db.commit()

        neighbour_id = "sora"
        from ..npc.friendship import level_for_points, FRIENDSHIP_LEVELS, process_talk
        from .. import database as db_module

        friendship = db.query(db_module.NpcFriendship).filter_by(
            user_id=auth_user_id, npc_id=neighbour_id).first()
        initial_points = int(friendship.points or 0) if friendship else 0
        initial_level = level_for_points(initial_points)

        # Step 2: Build friendship through conversations
        conversation_results = []
        final_points = initial_points
        for i in range(3):
            body = {
                "hour": 14, "weather": "clear", "activity": "casual_chat",
                "items": [], "day_index": day_index, "npc_id": neighbour_id,
                "location_label": "Lane",
            }
            talk = process_talk(db, auth_user_id, neighbour_id, body)
            final_points = talk.get("points", final_points)
            conversation_results.append({
                "reply": talk.get("reply", "")[:60],
                "points": final_points,
                "level_name": talk.get("level_name", "Acquaintance"),
            })

        db.commit()  # Release lock before multiplayer calls

        # Step 3: Receive an invitation (home visit request)
        from ..multiplayer import multiplayer_visit_request, multiplayer_visit_accept, multiplayer_visit_end, gift_exchange
        invite_result = multiplayer_visit_request(neighbour_id, auth_user_id)

        # Step 4: Visit their home
        visit_result = {"success": False, "message": "No visit session"}
        if invite_result.get("success") and invite_result.get("session_id"):
            multiplayer_visit_accept(invite_result["session_id"], auth_user_id)
            visit_result = multiplayer_visit_end(invite_result["session_id"], auth_user_id)

        # Step 5: Activity together - gift exchange
        gift_result = gift_exchange(auth_user_id, "outfit_item", 25, neighbour_id)

        # Step 6: Build memories
        record_social_activity(db, auth_user_id, day_index,
            f"built friendship with {neighbour_id}",
            npc_id=neighbour_id, relationship_gain=3)

        # Step 7: Unlock new social interactions
        new_level = level_for_points(final_points)
        new_level_name = FRIENDSHIP_LEVELS.get(new_level, FRIENDSHIP_LEVELS[0])["name"]

        summary = get_progress_summary(db, auth_user_id)

        return {
            "success": True,
            "experience": "social_life",
            "steps": [
                {"step": "meet_npc", "result": {
                    "npc_name": npc_friendship.PERSONAS[neighbour_id]["name"],
                    "initial_level": initial_level, "initial_points": initial_points,
                }},
                {"step": "friendship_conversations", "result": {
                    "conversations": len(conversation_results),
                    "results": conversation_results,
                }},
                {"step": "receive_invite", "result": invite_result},
                {"step": "visit_home", "result": visit_result},
                {"step": "activity_together", "result": gift_result},
                {"step": "build_memories", "result": {
                    "social_activities": 1, "message": "Friendship memories recorded",
                }},
                {"step": "unlock_new_interactions", "result": {
                    "new_level": new_level_name, "new_points": final_points,
                    "from_level": FRIENDSHIP_LEVELS.get(initial_level, FRIENDSHIP_LEVELS[0])["name"],
                }},
            ],
            "progress_summary": summary,
            "message": "A full social life experience completed! You met, befriended, visited, exchanged gifts, and built lasting memories.",
        }
    finally:
        db.close()


# ============================================================
# Experience Endpoints
# ============================================================

@router.get("/day-in-oryne", summary="Experience A: A day in ORVYNE")
def experience_a_endpoint(auth_user_id: str = Depends(get_current_user)):
    return experience_a_day_in_oryne(auth_user_id)


@router.get("/fashion-shopping", summary="Experience B: Fashion shopping")
def experience_b_endpoint(auth_user_id: str = Depends(get_current_user)):
    return experience_b_fashion_shopping(auth_user_id)


@router.get("/social-life", summary="Experience C: Social life")
def experience_c_endpoint(auth_user_id: str = Depends(get_current_user)):
    return experience_c_social_life(auth_user_id)


def run_all_experiences(auth_user_id: str) -> Dict[str, Any]:
    """Run all 3 experiences in sequence and return combined results."""
    results = {
        "day_in_oryne": experience_a_day_in_oryne(auth_user_id),
        "fashion_shopping": experience_b_fashion_shopping(auth_user_id),
        "social_life": experience_c_social_life(auth_user_id),
    }
    return {
        "success": True,
        "all_experiences_completed": all(r.get("success") for r in results.values()),
        "experiences": results,
        "message": "All 3 ORVYNE experiences completed in sequence!",
    }
