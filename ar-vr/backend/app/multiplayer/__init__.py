"""Multiplayer and social activities for ORVYNE life-simulation.

Provides functions for multiplayer activities:
1. Home visits and social calls
2. Shared cooking and dining experiences
3. Group shopping and fashion exploration
4. Party organization and attendance
5. Fashion competitions
6. Group photography
7. Neighborhood communities
8. Gift exchanges
9. Joint adventures
10. Collaborative home design
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from datetime import datetime, timezone

from .. import database
from ..auth import get_current_user
from ..npc import friendship as npc_friendship
from ..world.destinations import DESTINATIONS, is_district, list_destinations
from ..world.player_progression import (
    record_social_activity, record_wya_activity, record_tryon_activity,
    record_velaris_activity, record_achievement
)
from backend.app.home.build import apply_room_function


# ============================================================
# Session tracking for multiplayer activities
# ============================================================

ACTIVE_SESSIONS: Dict[str, Dict[str, Any]] = {}


# ============================================================
# Home Visit System
# ============================================================

def _create_visit_session(
    session_id: str,
    host_user_id: str,
    visitor_user_id: str,
    status: str = "pending",
    role: str = "visitor",
) -> Dict[str, Any]:
    """Create a new home visit session."""
    session = {
        "session_id": session_id,
        "host_user_id": host_user_id,
        "visitor_user_id": visitor_user_id,
        "status": status,
        "role": role,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "visited_at": None,
        "ended_at": None,
    }
    ACTIVE_SESSIONS[session_id] = session
    return session


def _get_visit_session(session_id: str) -> Dict[str, Any] | None:
    """Get a visit session by ID."""
    return ACTIVE_SESSIONS.get(session_id)


def _update_visit_session(
    session_id: str,
    status: str = None,
    visited_at: str = None,
    ended_at: str = None,
) -> Dict[str, Any] | None:
    """Update a visit session's status."""
    session = _get_visit_session(session_id)
    if session:
        if status:
            session["status"] = status
        if visited_at:
            session["visited_at"] = visited_at
        if ended_at:
            session["ended_at"] = ended_at
    return session


def multiplayer_visit_request(
    host_user_id: str,
    auth_user_id: str,
) -> Dict[str, Any]:
    """Request to visit another player's home."""
    # Check if already have active visit
    for session_id, session in ACTIVE_SESSIONS.items():
        if (session["host_user_id"] == host_user_id and 
            session["visitor_user_id"] == auth_user_id and
            session["status"] == "active"):
            return {
                "success": True,
                "already_visiting": True,
                "session_id": session_id,
                "message": "You are already visiting this home.",
            }
    
    # Check if host has a home (simplified check)
    # In full implementation, check database
    has_home = True  # Placeholder
    
    if not has_home:
        return {
            "success": False,
            "error": "Host does not have a home assignment.",
        }
    
    # Check if visitor is blocked (simplified)
    is_blocked = False  # Placeholder
    
    if is_blocked:
        return {
            "success": False,
            "error": "You are blocked from visiting this home.",
        }
    
    # Create visit session
    session_id = f"visit_{host_user_id}_{auth_user_id}_{datetime.now(timezone.utc).timestamp()}"
    session = _create_visit_session(session_id, host_user_id, auth_user_id, status="pending")
    
    # Record the social activity
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            "sent home visit request", 
            npc_id=host_user_id, 
            relationship_gain=1
        )
    finally:
        db.close()
    
    return {
        "success": True,
        "session_id": session_id,
        "status": "pending",
        "message": "Visit request sent to host. Awaiting acceptance.",
    }


def multiplayer_visit_accept(
    session_id: str,
    auth_user_id: str,
) -> Dict[str, Any]:
    """Accept a home visit request."""
    session = _get_visit_session(session_id)
    if not session:
        return {
            "success": False,
            "error": "Visit session not found.",
        }
    
    # Check if visitor or host
    if session["visitor_user_id"] != auth_user_id and session["host_user_id"] != auth_user_id:
        return {
            "success": False,
            "error": "Not a participant in this visit.",
        }
    
    # Update session status
    _update_visit_session(session_id, status="active", visited_at=datetime.now(timezone.utc).isoformat())
    
    # Record social activity
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            "accepted home visit", 
            npc_id=session["host_user_id"], 
            relationship_gain=2
        )
    finally:
        db.close()
    
    return {
        "success": True,
        "session_id": session_id,
        "status": "active",
        "message": "Visit accepted! You can now explore the host's home.",
    }


def multiplayer_visit_end(
    session_id: str,
    auth_user_id: str,
) -> Dict[str, Any]:
    """End a home visit."""
    session = _get_visit_session(session_id)
    if not session:
        return {
            "success": False,
            "error": "Visit session not found.",
        }
    
    # Check if participant
    if session["visitor_user_id"] != auth_user_id and session["host_user_id"] != auth_user_id:
        return {
            "success": False,
            "error": "Not a participant in this visit.",
        }
    
    # Update session status
    _update_visit_session(session_id, status="ended", ended_at=datetime.now(timezone.utc).isoformat())
    
    # Record social activity
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            "ended home visit", 
            npc_id=session["host_user_id"], 
            relationship_gain=1
        )
    finally:
        db.close()
    
    return {
        "success": True,
        "session_id": session_id,
        "status": "ended",
        "message": "Home visit ended.",
    }


def list_visit_sessions(
    auth_user_id: str,
) -> Dict[str, Any]:
    """List your visit sessions."""
    sessions = []
    for session_id, session in ACTIVE_SESSIONS.items():
        if session["host_user_id"] == auth_user_id or session["visitor_user_id"] == auth_user_id:
            sessions.append({
                "session_id": session_id,
                "host_user_id": session["host_user_id"],
                "visitor_user_id": session["visitor_user_id"],
                "status": session["status"],
                "role": session["role"],
                "created_at": session.get("created_at"),
                "visited_at": session.get("visited_at"),
                "ended_at": session.get("ended_at"),
            })
    
    return {
        "success": True,
        "sessions": sessions,
    }


# ============================================================
# Multiplayer Activity: Shared Cooking
# ============================================================

def collaborative_cooking(
    host_user_id: str,
    dishes: List[str],
    auth_user_id: str,
) -> Dict[str, Any]:
    """Collaborative cooking session with another player."""
    from ..world.player_progression import record_social_activity
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            f"collaborative cooking with {host_user_id}", 
            npc_id=host_user_id, 
            relationship_gain=2
        )
        
        xp_awarded = 10
        coins = 15
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "collaborative_cooking",
        "dishes": dishes,
        "host_user_id": host_user_id,
        "participant": auth_user_id,
        "xp_awarded": xp_awarded,
        "coins_awarded": coins,
        "message": f"You and {host_user_id} cooked {', '.join(dishes)} together!",
    }


# ============================================================
# Multiplayer Activity: Shared Shopping
# ============================================================

def shared_shopping(
    host_user_id: str,
    districts: List[str],
    auth_user_id: str,
) -> Dict[str, Any]:
    """Shared shopping expedition with another player."""
    from ..world.player_progression import record_social_activity
    
    # Validate districts
    valid_districts = []
    for district_id in districts:
        if is_district(district_id):
            valid_districts.append(district_id)
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            f"shared shopping in {', '.join(valid_districts)}", 
            npc_id=host_user_id, 
            relationship_gain=1
        )
        
        xp_awarded = 8
        coins = 12
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "shared_shopping",
        "districts": valid_districts,
        "host_user_id": host_user_id,
        "participant": auth_user_id,
        "xp_awarded": xp_awarded,
        "coins_awarded": coins,
        "message": f"You and {host_user_id} explored {', '.join(valid_districts)} together!",
    }


# ============================================================
# Multiplayer Activity: Fashion Competition
# ============================================================

def fashion_competition(
    challenge_type: str,
    judge_npc: str,
    auth_user_id: str,
) -> Dict[str, Any]:
    """Fashion competition between players."""
    from ..world.player_progression import record_wya_activity, record_achievement
    
    # Find template
    template = next((t for t in STYLING_TEMPLATES if t["npc"] == judge_npc), None)
    if not template:
        template = STYLING_TEMPLATES[0] if STYLING_TEMPLATES else None
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_wya_activity(
            db, auth_user_id, day_index,
            f"fashion competition: {challenge_type}", 
            item_count=1, skill="styling"
        )
        
        xp_awarded = 20
        coins = 30
        
        if template:
            record_achievement(
                db, auth_user_id, day_index,
                "fashion_compete",
                f"Fashion Competition: {challenge_type}",
                reputation_delta=1,
                influence_delta=0.5,
                skill="fashion"
            )
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "fashion_competition",
        "challenge_type": challenge_type,
        "judge_npc": judge_npc,
        "participant": auth_user_id,
        "xp_awarded": xp_awarded,
        "coins_awarded": coins,
        "message": f"Fashion competition: {challenge_type} submitted for judging!",
    }


# ============================================================
# Multiplayer Activity: Group Photography
# ============================================================

def group_photography(
    auth_user_id: str,
    location: str = "town-square",
    npcs_included: List[str] = None,
) -> Dict[str, Any]:
    """Group photography session."""
    from ..world.player_progression import record_social_activity
    from ..npc.friendship import PERSONAS
    
    if npcs_included is None:
        npcs_included = []
    
    db = database.get_db_session()
    try:
        day_index = 0
        
        npc_list = ", ".join(npcs_included) if npcs_included else "none"
        
        record_social_activity(
            db, auth_user_id, day_index,
            f"group photography at {location} with [{npc_list}]", 
            npc_id=", ".join(npcs_included) if npcs_included else "none", 
            relationship_gain=1
        )
        
        xp_awarded = 12
        coins = 18
    finally:
        db.close()
    
    # Get location info
    location_info = None
    for dest_id, dest in DESTINATIONS.items():
        if dest_id == location:
            location_info = dest
            break
    
    return {
        "success": True,
        "activity": "group_photography",
        "location": location,
        "npcs_included": npcs_included,
        "participant": auth_user_id,
        "xp_awarded": xp_awarded,
        "coins_awarded": coins,
        "location_info": location_info,
        "message": f"Group photography session at {location}!)",
    }


# ============================================================
# Multiplayer Activity: Neighborhood Community
# ============================================================

def create_neighborhood_community(
    name: str,
    description: str,
    founding_members: List[str],
    auth_user_id: str,
) -> Dict[str, Any]:
    """Create a neighborhood community."""
    from ..world.player_progression import record_achievement
    
    community_id = f"community_{name.lower().replace(' ', '_')}_{auth_user_id}"
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_achievement(
            db, auth_user_id, day_index,
            "community_created",
            f"Neighborhood Community: {name}",
            reputation_delta=2,
            influence_delta=1,
            skill="social"
        )
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "community_create",
        "community_id": community_id,
        "name": name,
        "description": description,
        "founder": auth_user_id,
        "founding_members": founding_members + [auth_user_id],
        "message": f"Neighborhood community '{name}' created!",
    }


# ============================================================
# Multiplayer Activity: Gift Exchange
# ============================================================

def gift_exchange(
    recipient_user_id: str,
    gift_type: str,
    gift_value: int,
    auth_user_id: str,
) -> Dict[str, Any]:
    """Gift exchange with another player."""
    from ..world.player_progression import record_social_activity
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            f"gift exchange: {gift_type} worth {gift_value}", 
            npc_id=recipient_user_id, 
            relationship_gain=3
        )
        
        xp_awarded = 5
        coins_returned = gift_value
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "gift_exchange",
        "recipient_user_id": recipient_user_id,
        "gift_type": gift_type,
        "gift_value": gift_value,
        "gifter": auth_user_id,
        "xp_awarded": xp_awarded,
        "coins_returned": coins_returned,
        "message": f"You gave a {gift_type} worth {gift_value} to {recipient_user_id}!",
    }


# ============================================================
# Multiplayer Activity: Joint Adventure
# ============================================================

def joint_adventure(
    adventure_type: str,
    location: str,
    auth_user_id: str,
) -> Dict[str, Any]:
    """Joint adventure with another player."""
    from ..world.player_progression import record_social_activity
    from ..world.destinations import is_known
    
    location_known = is_known(location)
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            f"joint {adventure_type} at {location}", 
            npc_id="world", 
            relationship_gain=2
        )
        
        base_xp = 25
        base_coins = 40
        
        if location_known:
            base_xp += 10
            base_coins += 15
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "joint_adventure",
        "adventure_type": adventure_type,
        "location": location,
        "location_known": location_known,
        "participant": auth_user_id,
        "xp_awarded": base_xp,
        "coins_awarded": base_coins,
        "message": f"Joint {adventure_type} at {location}!)",
    }


# ============================================================
# Multiplayer Activity: Party Organization
# ============================================================

def multiplayer_party_create(
    theme: str,
    host_user_id: str,
    guest_list: List[str],
    auth_user_id: str,
) -> Dict[str, Any]:
    """Create a party."""
    from ..world.player_progression import record_social_activity
    
    party_id = f"party_{host_user_id}_{datetime.now(timezone.utc).timestamp()}"
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            f"party created: {theme}", 
            npc_id="world", 
            relationship_gain=1
        )
        
        xp_awarded = 15
        coins = 25
    finally:
        db.close()
    
    total_participants = len(guest_list) + 1
    
    return {
        "success": True,
        "activity": "party_create",
        "party_id": party_id,
        "theme": theme or "default",
        "host_user_id": auth_user_id,
        "guest_list": guest_list,
        "total_participants": total_participants,
        "xp_awarded": xp_awarded,
        "coins_awarded": coins,
        "message": f"Party created with theme '{theme}'! {total_participants} participants expected.",
    }


def multiplayer_party_join(
    party_id: str,
    auth_user_id: str,
) -> Dict[str, Any]:
    """Join a party."""
    from ..world.player_progression import record_social_activity
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            "joined a party", 
            npc_id="world", 
            relationship_gain=1
        )
        
        xp_awarded = 10
        coins = 15
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "party_join",
        "party_id": party_id,
        "participant": auth_user_id,
        "xp_awarded": xp_awarded,
        "coins_awarded": coins,
        "message": "You joined the party!",
    }


# ============================================================
# Multiplayer Activity: Collaborative Home Design
# ============================================================

def collaborative_home_design(
    host_user_id: str,
    design_changes: List[Dict[str, Any]],
    auth_user_id: str,
) -> Dict[str, Any]:
    """Collaborative home design with another player."""
    from ..world.player_progression import record_social_activity
    
    results = []
    for change in design_changes:
        room_type = change.get("room_type", "living-room")
        result = apply_room_function(room_type, auth_user_id, **change.get("params", {}))
        results.append({
            "room": room_type,
            "success": result.get("success", False),
            "details": result,
        })
    
    db = database.get_db_session()
    try:
        day_index = 0
        record_social_activity(
            db, auth_user_id, day_index,
            "collaborative home design", 
            npc_id=host_user_id, 
            relationship_gain=2
        )
        
        xp_awarded = 20
        coins = 35
    finally:
        db.close()
    
    return {
        "success": True,
        "activity": "collaborative_home_design",
        "host_user_id": host_user_id,
        "participant": auth_user_id,
        "design_changes_applied": len([r for r in results if r["success"]]),
        "total_design_changes": len(results),
        "results": results,
        "xp_awarded": xp_awarded,
        "coins_awarded": coins,
        "message": "Collaborative home design completed!",
    }


# Helper functions

def _can_host(user_id: str) -> bool:
    """Check if a user can host multiplayer activities."""
    return True  # Placeholder - full impl checks home assignment


def _can_visit(user_id: str, target_user_id: str) -> bool:
    """Check if a user can visit another user's home."""
    return True  # Placeholder - full impl checks relationships and blocks

# Styling templates for multiplayer use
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
