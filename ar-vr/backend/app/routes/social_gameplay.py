"""Multiplayer and social gameplay routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import database
from ..auth import get_current_user
from ..npc import friendship as npc_friendship
from ..npc.life import load_or_create as npc_load_or_create
from ..routes.home import _home_visit_allowed, _is_blocked
from ..world.simulation import WorldSimulation
from ..world.player_progression import (
    record_social_activity, record_wya_activity, record_velaris_activity,
    record_tryon_activity, record_batisse_activity, record_luna_activity,
    ActivityKinds
)
from ..npc.friendship import PERSONAS, level_for_points, FRIENDSHIP_LEVELS


router = APIRouter(prefix="/social", tags=["social-gameplay"])


def _get_world_sim(db: Any, user_id: str) -> WorldSimulation:
    return WorldSimulation(db, user_id)


@router.get("/friends", summary="List your friends and their status")
def list_friends(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        friends = npc_friendship.friendships_payload(db, auth_user_id)
        return {
            "success": True,
            "friends": friends,
        }
    finally:
        db.close()


@router.get("/friends/{npc_id}", summary="Get detailed friendship info with one NPC")
def friend_detail(npc_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id, npc_id=npc_id).first()
        if row is None:
            return {
                "success": True,
                "npc_id": npc_id,
                "name": PERSONAS.get(npc_id, {}).get("name", npc_id),
                "role": PERSONAS.get(npc_id, {}).get("role", "resident"),
                "points": 0,
                "level": 0,
                "level_name": FRIENDSHIP_LEVELS[0]["name"],
                "talks": 0,
                "seen_looks": [],
                "memories": [],
            }
        
        persona = PERSONAS[npc_id]
        return {
            "success": True,
            "npc_id": npc_id,
            "name": persona["name"],
            "role": persona["role"],
            "points": int(row.points),
            "level": level_for_points(int(row.points)),
            "level_name": FRIENDSHIP_LEVELS.get(level_for_points(int(row.points)), FRIENDSHIP_LEVELS[0])["name"],
            "talks": int(row.talks),
            "seen_looks": [
                {"label": e.get("label"), "day": e.get("day"), "location": e.get("location")}
                for e in (row.seen_looks or []) if isinstance(e, dict)
            ],
            "memories": [
                {"kind": e.get("kind"), "label": e.get("label"), "day": e.get("day"), "location": e.get("location")}
                for e in (row.memories or [])[-MAX_MEMORIES:] if isinstance(e, dict)
            ],
        }
    finally:
        db.close()


@router.post("/invite", summary="Invite an NPC or friend to an activity")
def npc_invite(
    activity: str = Query(default="cafe", description="Activity: cafe, shopping, party, event"),
    target_id: str = Query(default="", description="NPC or friend user_id to invite"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # If target_id is a known NPC
        if target_id and target_id in PERSONAS:
            npc_id = target_id
            persona = PERSONAS[npc_id]
            
            # Check friendship level
            friend_row = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id, npc_id=npc_id).first()
            points = int(friend_row.points) if friend_row else 0
            level = level_for_points(points) if friend_row else 0
            level_name = FRIENDSHIP_LEVELS.get(level, FRIENDSHIP_LEVELS[0])["name"]
            
            # Generate invitation based on activity and relationship
            invitations = {
                ("cafe", 0): f"{persona['name']} invites you for coffee at the café!",
                ("cafe", 1): f"{persona['name']} invites you to lunch at the café. Your friendship is growing!",
                ("shopping", 0): f"{persona['name']} needs help choosing an outfit. Want to go shopping?",
                ("shopping", 2): f"{persona['name']} is visiting the jewellery district. Join them?",
                ("party", 3): f"{persona['name']} is hosting a party at their home. You're invited!",
                ("event", 3): f"A town event is starting at the town square. {persona['name']} will be there!",
            }
            
            key = (activity, min(level, 3))
            invitation = invitations.get(key, f"{persona['name']} invites you for an activity!")
            
            # Record the social activity
            from ..world.player_progression import record_social_activity
            day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]
            record_social_activity(db, auth_user_id, day_index, f"invited to {activity}", npc_id=npc_id, relationship_gain=1)
            
            return {
                "success": True,
                "invitation": invitation,
                "npc_id": npc_id,
                "friendship_level": level_name,
                "activity": activity,
            }
        
        # If target_id is a user_id, create a friend request or visit invite
        # For now, return a generic response
        return {
            "success": True,
            "invitation": f"You can invite {target_id} to an activity!",
            "note": "User-to-user invitations coming soon",
        }
    finally:
        db.close()


@router.post("/visit/request", summary="Request to visit another player's home")
def home_visit_request(
    host_user_id: str = Query(...),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Check if blocked
        if _is_blocked(db, auth_user_id, host_user_id):
            raise HTTPException(status_code=403, detail="Cannot visit due to block")
        
        # Check if already have active visit
        active_visit = db.query(database.HomeVisitSession).filter(
            database.HomeVisitSession.host_user_id == host_user_id,
            database.HomeVisitSession.visitor_user_id == auth_user_id,
            database.HomeVisitSession.status == "active",
        ).first()
        
        if active_visit:
            return {
                "success": True,
                "already_visiting": True,
                "session_id": active_visit.session_id,
            }
        
        # Check visit permissions
        from .social import _home_visit_allowed
        if not _home_visit_allowed(db, host_user_id, auth_user_id):
            raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
        
        # Create visit session
        from .. import home as home_module
        session_id = f"visit_{host_user_id}_{auth_user_id}_{datetime.now(timezone.utc).timestamp()}"
        
        # Check if host has a home assignment
        host_assignment = db.query(database.HouseAssignments).filter_by(user_id=host_user_id).first()
        
        visit_session = database.HomeVisitSession(
            session_id=session_id,
            host_user_id=host_user_id,
            visitor_user_id=auth_user_id,
            status="pending",
            role="visitor",
        )
        db.add(visit_session)
        db.commit()
        
        return {
            "success": True,
            "session_id": session_id,
            "status": "pending",
            "message": "Visit request sent to host. Awaiting acceptance.",
        }
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/visit/accept", summary="Accept a home visit request")
def home_visit_accept(
    session_id: str = Query(...),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        session = db.query(database.HomeVisitSession).filter_by(session_id=session_id).first()
        if not session:
            raise HTTPException(status_code=404, detail="Visit session not found")
        
        if session.visitor_user_id != auth_user_id and session.host_user_id != auth_user_id:
            raise HTTPException(status_code=403, detail="Not a participant in this visit")
        
        if session.status == "active":
            return {
                "success": True,
                "already_active": True,
                "message": "Already visiting this home",
            }
        
        session.status = "active"
        session.visited_at = datetime.now(timezone.utc)
        db.commit()
        
        # Record the social activity
        from ..world.player_progression import record_social_activity
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]
        record_social_activity(db, auth_user_id, day_index, "visited friend's home", relationship_gain=2)
        
        return {
            "success": True,
            "status": "active",
            "message": "Visit accepted! You can now explore the host's home.",
        }
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/visit/end", summary="End a home visit")
def home_visit_end(
    session_id: str = Query(...),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        session = db.query(database.HomeVisitSession).filter_by(session_id=session_id).first()
        if not session:
            raise HTTPException(status_code=404, detail="Visit session not found")
        
        if session.visitor_user_id != auth_user_id and session.host_user_id != auth_user_id:
            raise HTTPException(status_code=403, detail="Not a participant in this visit")
        
        session.status = "ended"
        session.ended_at = datetime.now(timezone.utc)
        db.commit()
        
        return {
            "success": True,
            "status": "ended",
            "message": "Home visit ended.",
        }
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/visit/sessions", summary="List your active home visit sessions")
def list_visit_sessions(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        sessions = db.query(database.HomeVisitSession).filter(
            (database.HomeVisitSession.host_user_id == auth_user_id) | 
            (database.HomeVisitSession.visitor_user_id == auth_user_id)
        ).order_by(database.HomeVisitSession.created_at.desc()).limit(20).all()
        
        result = []
        for session in sessions:
            result.append({
                "session_id": session.session_id,
                "host_user_id": session.host_user_id,
                "visitor_user_id": session.visitor_user_id,
                "status": session.status,
                "role": session.role,
                "created_at": session.created_at.isoformat() if session.created_at else None,
                "visited_at": session.visited_at.isoformat() if session.visited_at else None,
                "ended_at": session.ended_at.isoformat() if session.ended_at else None,
            })
        
        return {
            "success": True,
            "sessions": result,
        }
    finally:
        db.close()


@router.post("/party/create", summary="Create a private party")
def party_create(
    theme: str = Query(default="", description="Party theme"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]
        
        # Record the activity
        from ..world.player_progression import record_social_activity
        record_social_activity(db, auth_user_id, day_index, "hosted a party", relationship_gain=1)
        
        # Create party record
        party_id = f"party_{auth_user_id}_{day_index}"
        
        return {
            "success": True,
            "party_id": party_id,
            "theme": theme or "default",
            "message": "Party created! Invite friends to join.",
        }
    finally:
        db.close()


@router.post("/party/join", summary="Join a party")
def party_join(
    party_id: str = Query(...),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Check if party exists and user can join
        # For now, just accept the join
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]
        
        # Record the activity
        from ..world.player_progression import record_social_activity
        record_social_activity(db, auth_user_id, day_index, "joined a party", relationship_gain=1)
        
        return {
            "success": True,
            "party_id": party_id,
            "message": "You've joined the party!",
        }
    finally:
        db.close()


@router.post("/showcase", summary="Submit home or outfit for showcase")
def showcase_submit(
    showcase_type: str = Query(default="home", description="Type: home, outfit, collection"),
    description: str = Query(default="", description="Description"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        day_index = _get_current_day_hour(db, auth_user_id, None, None)[0]
        
        # Record the activity
        from ..world.player_progression import record_social_activity
        record_social_activity(db, auth_user_id, day_index, f"submitted {showcase_type} for showcase", relationship_gain=1)
        
        # Create showcase entry
        showcase_id = f"showcase_{auth_user_id}_{day_index}"
        
        return {
            "success": True,
            "showcase_id": showcase_id,
            "type": showcase_type,
            "description": description,
            "message": "Submitted for showcase! Other players can view and rate.",
        }
    finally:
        db.close()


@router.get("/calendar", summary="Get town social calendar")
def town_calendar(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        sim = _get_world_sim(db, auth_user_id)
        state = sim.snapshot()
        event = state.get("event", {})
        season = state.get("season", "spring")
        
        # Generate calendar events based on season and current events
        calendar_events = []
        
        # Seasonal events
        season_events = {
            "spring": ["Spring Festival", "Market Day", "Neighbourhood Holiday"],
            "summer": ["Summer Festival", "Market Day", "Outdoor Concert"],
            "autumn": ["Harvest Festival", "Market Day", "Art Exhibition"],
            "winter": ["Winter Celebration", "Market Day", "Holiday Gala"],
        }
        
        for event_name in season_events.get(season, []):
            calendar_events.append({
                "id": f"seasonal_{event_name.lower()}",
                "title": event_name,
                "type": "seasonal",
                "active": False,
            })
        
        # Add current event if active
        if event.get("active") and event.get("type") != "none":
            calendar_events.append({
                "id": f"current_{event.get('id', 'event')}",
                "title": event.get("title", "Current Event"),
                "type": "current",
                "active": True,
            })
        
        return {
            "success": True,
            "calendar": calendar_events,
            "season": season,
        }
    finally:
        db.close()

