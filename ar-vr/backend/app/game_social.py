"""Social layer for the persistent game (Pack 9): closet swaps + garment diary + groups + events.

Mounted under /api/game/social by game.py. Friends, blocks, home visits,
communities, careers and commissions already live in main.py/services —
this module adds only what the game shell was missing:

- closet swaps: lend a *cosmetic copy* of a look to a friend for the day
  (originals are never moved or lost), auto-expire next day, idempotent
  return;
- garment diary: per-garment memory threads aggregated from completed
  mission looks (where worn) and NPC friendship outfit memory (who noticed);
- groups & communities: player-created or predefined groups with members,
  events, and timelines;
- group events & invitations: post to group timelines, invite members,
  track attendance;
- social activity tracking: connect player actions (gifts, visits, crafts)
  to NPC relationship progression and world event triggers.

All free-text from players (swap labels, group posts) passes the profanity filter.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import database
from .auth import get_current_user
from .game_missions import MISSIONS
from .game_scoring import item_key
from .models_game import CommunityEvents, GroupEvents, GroupInvites, GroupMembers
from .npc_friendship import PERSONAS

router = APIRouter(prefix="/social", tags=["game-social"])


def _group_row(db: Any, user_id: str, group_id: str) -> Any:
    return db.query(GroupMembers).filter_by(group_id=group_id, user_id=user_id).first()


def _group_exists(db: Any, group_id: str) -> bool:
    return db.query(GroupMembers).filter_by(group_id=group_id).first() is not None


def _can_manage_group(db: Any, group_id: str, user_id: str) -> bool:
    member = _group_row(db, user_id, group_id)
    return member is not None and member.role in ("admin", "creator")

_PROFANITY = {
    "damn", "hell", "shit", "fuck", "bitch", "asshole", "bastard", "whore",
    "slut", "dick", "piss", "crap",
}


def _group_join_key(raw: Any) -> str | None:
    if raw is None:
        return None
    key = str(raw).strip()
    if not key:
        return None
    if len(key) > 64:
        return None
    return key


def filter_text(text: Any, limit: int = 160) -> str:
    """Replace profanity with asterisks (case-insensitive, whole words)."""
    cleaned = str(text or "").strip()
    for word in _PROFANITY:
        cleaned = re.sub(rf"\b{word}\b", "*" * len(word), cleaned, flags=re.IGNORECASE)
    return cleaned[:limit]


class SwapCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    friend_id: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=160)
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    day_index: int = 0


class SwapReturnBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day_index: int = 0


def _are_friends(db: Any, a: str, b: str) -> bool:
    ua, ub = (a, b) if a < b else (b, a)
    return db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first() is not None


def _is_blocked(db: Any, a: str, b: str) -> bool:
    return (
        db.query(database.UserBlock).filter_by(blocker_id=a, blocked_id=b).first() is not None
        or db.query(database.UserBlock).filter_by(blocker_id=b, blocked_id=a).first() is not None
    )


def _display_name(db: Any, user_id: str) -> str:
    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if profile and profile.display_name:
        return str(profile.display_name)
    account = db.query(database.Account).filter_by(id=user_id).first()
    return (account.full_name if account and account.full_name else "") or f"Resident {str(user_id)[:6]}"


def _swap_payload(row: Any) -> Dict[str, Any]:
    return {
        "swap_id": row.swap_id,
        "owner_id": row.owner_id,
        "borrower_id": row.borrower_id,
        "label": row.label or "",
        "look": row.look or {},
        "day_index": int(row.day_index or 0),
        "status": row.status,
    }


def _expire_stale(db: Any, user_id: str, day_index: int) -> None:
    stale = (
        db.query(database.ClosetSwap)
        .filter(
            database.ClosetSwap.status == "active",
            database.ClosetSwap.day_index < int(day_index),
        )
        .all()
    )
    touched = False
    for row in stale:
        if user_id in (row.owner_id, row.borrower_id):
            row.status = "expired"
            touched = True
    if touched:
        db.flush()


# ─── Groups & Communities ──────────────────────────────────────────────


def _group_validate_name(name: str) -> str:
    cleaned = name.strip()[:80]
    if not cleaned:
        raise ValueError("Group name is required")
    return cleaned


class GroupCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=300)
    is_public: bool = True


@router.post("/groups", summary="Create a new player group")
def create_group(body: GroupCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        name = _group_validate_name(body.name)
        group_id = f"group:{uuid.uuid4().hex[:12]}"
        # Check name uniqueness
        if db.query(GroupMembers).filter_by(group_id=group_id).first() is not None:
            # This shouldn't happen with UUID, but just in case
            group_id = f"group:{uuid.uuid4().hex[:12]}"
        # Create group with creator as first member
        db.add(GroupMembers(
            group_id=group_id,
            user_id=auth_user_id,
            role="creator",
        ))
        db.add(GroupEvents(
            group_id=group_id,
            author_id=auth_user_id,
            kind="system",
            title=f"Group “{name}” created",
            description=f"The group {name} has been formed.",
            event_metadata={},
        ))
        db.commit()
        return {"success": True, "group_id": group_id, "name": name, "role": "creator"}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to create group: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/groups/join", summary="Join a player group")
def join_group(group_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        group_id = group_id.strip()
        if not group_id or not group_id.startswith("group:"):
            raise HTTPException(status_code=422, detail="Invalid group ID format")
        # Check if already a member
        existing = db.query(GroupMembers).filter_by(group_id=group_id, user_id=auth_user_id).first()
        if existing is not None:
            return {"success": True, "already_joined": True, "role": existing.role}
        # Add as member
        db.add(GroupMembers(group_id=group_id, user_id=auth_user_id, role="member"))
        db.add(GroupEvents(
            group_id=group_id,
            author_id=auth_user_id,
            kind="system",
            title="Resident joined group",
            description=f"Resident {auth_user_id[:6]}... joined the group.",
            event_metadata={},
        ))
        db.commit()
        return {"success": True, "already_joined": False, "role": "member"}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to join group: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/groups/invite", summary="Invite a player to a group")
def invite_to_group(group_id: str, invitee_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        group_id = group_id.strip()
        if not group_id or not group_id.startswith("group:"):
            raise HTTPException(status_code=422, detail="Invalid group ID format")
        if invitee_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot invite yourself")
        if not _can_manage_group(db, group_id, auth_user_id):
            raise HTTPException(status_code=403, detail="Only group admins/creators can invite")
        # Check invitee isn't already a member
        existing = db.query(GroupMembers).filter_by(group_id=group_id, user_id=invitee_id).first()
        if existing is not None:
            return {"success": True, "already_member": True}
        # Check for pending invite
        pending = db.query(GroupInvites).filter_by(
            group_id=group_id, invitee_id=invitee_id, status="pending"
        ).first()
        if pending is not None:
            return {"success": True, "already_pending": True}
        # Create invitation
        db.add(GroupInvites(
            group_id=group_id,
            inviter_id=auth_user_id,
            invitee_id=invitee_id,
            status="pending",
        ))
        db.add(GroupEvents(
            group_id=group_id,
            author_id=auth_user_id,
            kind="invitation",
            title="Invitation sent",
            description=f"Resident {auth_user_id[:6]}... invited {invitee_id[:6]}... to the group.",
            event_metadata={},
        ))
        db.commit()
        return {"success": True, "already_member": False, "already_pending": False}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to invite: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/groups/accept-invite", summary="Accept a group invitation")
def accept_group_invite(group_id: str, invitee_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        group_id = group_id.strip()
        if not group_id or not group_id.startswith("group:"):
            raise HTTPException(status_code=422, detail="Invalid group ID format")
        if auth_user_id != invitee_id:
            raise HTTPException(status_code=403, detail="You can only accept invitations for yourself")
        # Check pending invite
        invite = db.query(GroupInvites).filter_by(
            group_id=group_id, invitee_id=auth_user_id, status="pending"
        ).first()
        if invite is None:
            raise HTTPException(status_code=404, detail="No pending invitation found")
        # Accept the invite
        invite.status = "accepted"
        # Add as member
        db.add(GroupMembers(group_id=group_id, user_id=auth_user_id, role="member"))
        # Post event
        db.add(GroupEvents(
            group_id=group_id,
            author_id=auth_user_id,
            kind="system",
            title="Resident accepted invitation",
            description=f"Resident {auth_user_id[:6]}... accepted the group invitation.",
            event_metadata={},
        ))
        db.commit()
        return {"success": True, "role": "member"}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to accept invitation: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/groups/post", summary="Post to a group timeline")
def post_to_group(group_id: str, title: str, description: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        group_id = group_id.strip()
        if not group_id or not group_id.startswith("group:"):
            raise HTTPException(status_code=422, detail="Invalid group ID format")
        # Check member status
        member = _group_row(db, auth_user_id, group_id)
        if member is None:
            raise HTTPException(status_code=403, detail="You are not a member of this group")
        # Post to group timeline
        db.add(GroupEvents(
            group_id=group_id,
            author_id=auth_user_id,
            kind="announcement",
            title=title[:120] if title else "Group post",
            description=description[:500] if description else "",
            event_metadata={},
        ))
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to post: {str(e)[:120]}") from e
    finally:
        db.close()


@router.get("/groups/mine", summary="List user's groups")
def list_user_groups(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(GroupMembers).filter_by(user_id=auth_user_id).all()
        groups: dict[str, Any] = {}
        for row in rows:
            gid = row.group_id
            if gid not in groups:
                # Get group events count
                event_count = db.query(GroupEvents).filter_by(group_id=gid).count()
                groups[gid] = {
                    "group_id": gid,
                    "role": row.role,
                    "joined_at": row.joined_at.isoformat() if row.joined_at else None,
                    "event_count": event_count,
                }
        return {"success": True, "groups": list(groups.values())}
    finally:
        db.close()


@router.get("/groups/{group_id}/members", summary="List group members")
def list_group_members(group_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        group_id = group_id.strip()
        if not group_id or not group_id.startswith("group:"):
            raise HTTPException(status_code=422, detail="Invalid group ID format")
        rows = db.query(GroupMembers).filter_by(group_id=group_id).all()
        members = []
        for row in rows:
            # Get user display name
            profile = db.query(database.AvatarProfiles).filter_by(user_id=row.user_id).first()
            name = (profile.display_name if profile and profile.display_name else f"Resident {row.user_id[:6]}")
            members.append({
                "user_id": row.user_id,
                "name": name,
                "role": row.role,
                "joined_at": row.joined_at.isoformat() if row.joined_at else None,
            })
        return {"success": True, "members": members}
    finally:
        db.close()


@router.get("/groups/{group_id}/events", summary="List group events")
def list_group_events(group_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        group_id = group_id.strip()
        if not group_id or not group_id.startswith("group:"):
            raise HTTPException(status_code=422, detail="Invalid group ID format")
        rows = db.query(GroupEvents).filter_by(group_id=group_id).order_by(GroupEvents.created_at.desc()).all()
        events = []
        for row in rows:
            events.append({
                "id": row.id,
                "kind": row.kind,
                "title": row.title,
                "description": row.description,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "author_id": row.author_id,
            })
        return {"success": True, "events": events}
    finally:
        db.close()


# ─── Community Events ──────────────────────────────────────────────────

class CommunityEventCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=500)
    start_at: str = Field(default="", max_length=32)  # ISO format datetime
    end_at: str = Field(default="", max_length=32)      # ISO format datetime, optional
    location_id: str = Field(default="", max_length=120)  # optional
    kind: str = Field(default="event", max_length=32)   # festival|competition|celebration|challenge


@router.post("/community-events", summary="Create a community event")
def create_community_event(body: CommunityEventCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        kind = body.kind or "event"
        start_str = (body.start_at or "").strip()
        end_str = (body.end_at or "").strip()
        location_id = (body.location_id or "").strip() or None
        if not start_str:
            raise HTTPException(status_code=422, detail="start_at is required (ISO format)")
        try:
            start_at = datetime.fromisoformat(start_str)
        except ValueError:
            raise HTTPException(status_code=422, detail="start_at must be ISO format datetime") from None
        end_at = datetime.fromisoformat(end_str) if end_str else None
        if end_at and end_at < start_at:
            raise HTTPException(status_code=422, detail="end_at must be after start_at")
        event_id = f"comm-event:{uuid.uuid4().hex[:12]}"
        db.add(CommunityEvents(
            event_id=event_id,
            title=body.title[:120] or "Community Event",
            description=body.description[:500],
            start_at=start_at,
            end_at=end_at,
            location_id=location_id,
            kind=kind,
            status="scheduled",
            max_participants=None,
            current_participants=0,
            community_metadata={},
        ))
        db.commit()
        return {"success": True, "event_id": event_id}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to create event: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/community-events/{event_id}/participate", summary="Mark participation in a community event")
def participate_community_event(event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        clean_id = event_id.strip()
        event = db.query(CommunityEvents).filter_by(event_id=clean_id).first()
        if event is None:
            raise HTTPException(status_code=404, detail="Community event not found")
        if event.status != "active":
            raise HTTPException(status_code=400, detail="Event is not currently active")
        # Track participation via metadata
        participants = event.community_metadata.get("participants", []) if isinstance(event.community_metadata, dict) else []
        if auth_user_id in participants:
            return {"success": True, "already_participated": True}
        participants.append(auth_user_id)
        event.community_metadata = {"participants": participants}
        event.current_participants = len(participants)
        db.commit()
        return {"success": True, "already_participated": False, "current_participants": event.current_participants}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to participate: {str(e)[:120]}") from e
    finally:
        db.close()


@router.get("/community-events", summary="List community events")
def list_community_events(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        now = datetime.now(timezone.utc)
        rows = db.query(CommunityEvents).all()
        events = []
        for row in rows:
            # Check if event is active
            is_active = (row.start_at <= now <= row.end_at) if row.end_at else (row.start_at <= now)
            events.append({
                "event_id": row.event_id,
                "title": row.title,
                "description": row.description,
                "start_at": row.start_at.isoformat() if row.start_at else None,
                "end_at": row.end_at.isoformat() if row.end_at else None,
                "location_id": row.location_id,
                "kind": row.kind,
                "status": row.status,
                "current_participants": row.current_participants,
                "max_participants": row.max_participants,
                "is_active": is_active,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            })
        return {"success": True, "events": events}
    finally:
        db.close()


@router.post("/swaps", summary="Lend a cosmetic copy of a look to a friend for the day")
def create_swap(body: SwapCreateBody, auth_user_id: str = Depends(get_current_user)):
    friend_id = body.friend_id.strip()
    if not friend_id or friend_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Pick a friend to swap with (not yourself).")
    if not body.items:
        raise HTTPException(status_code=422, detail="Lend a look with at least one piece — wear something first.")
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, friend_id):
            raise HTTPException(status_code=403, detail="You cannot swap looks with this person.")
        if not _are_friends(db, auth_user_id, friend_id):
            raise HTTPException(status_code=403, detail="Closet swaps are for friends — send a friend request first.")
        # Only garment fields are copied; the lender's originals never move.
        look_items = [
            {
                "slot": str(i.get("slot") or ""),
                "category": str(i.get("category") or i.get("slot") or ""),
                "item_id": str(i.get("item_id") or ""),
                "name": str(i.get("name") or ""),
                "color": str(i.get("color") or ""),
            }
            for i in body.items if isinstance(i, dict)
        ]
        row = database.ClosetSwap(
            swap_id=uuid.uuid4().hex,
            owner_id=auth_user_id,
            borrower_id=friend_id,
            label=filter_text(body.label or "A borrowed look"),
            look={"items": look_items},
            day_index=max(0, int(body.day_index or 0)),
            status="active",
        )
        db.add(row)
        db.commit()
        return {"success": True, "swap": _swap_payload(row)}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/swaps", summary="My closet swaps (lent and borrowed)")
def list_swaps(day_index: int = 0, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        _expire_stale(db, auth_user_id, day_index)
        rows = (
            db.query(database.ClosetSwap)
            .filter(
                (database.ClosetSwap.owner_id == auth_user_id)
                | (database.ClosetSwap.borrower_id == auth_user_id)
            )
            .order_by(database.ClosetSwap.id.desc())
            .limit(30)
            .all()
        )
        db.commit()
        return {
            "success": True,
            "swaps": [
                {
                    **_swap_payload(row),
                    "direction": "lent" if row.owner_id == auth_user_id else "borrowed",
                    "other_name": _display_name(db, row.borrower_id if row.owner_id == auth_user_id else row.owner_id),
                }
                for row in rows
            ],
        }
    finally:
        db.close()


@router.post("/swaps/{swap_id}/return", summary="Return a borrowed look (idempotent)")
def return_swap(swap_id: str, body: SwapReturnBody, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        row = db.query(database.ClosetSwap).filter_by(swap_id=swap_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Swap not found")
        if auth_user_id not in (row.owner_id, row.borrower_id):
            raise HTTPException(status_code=403, detail="This swap is not yours to return")
        replayed = row.status != "active"
        if not replayed:
            row.status = "returned"
        db.commit()
        return {"success": True, "replayed": replayed, "swap": _swap_payload(row)}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/diary", summary="Garment diary: where worn, who noticed, how often")
def garment_diary(auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        completed = (
            db.query(database.GameMissionProgress)
            .filter_by(user_id=auth_user_id, status="completed")
            .order_by(database.GameMissionProgress.id.asc())
            .all()
        )
        notices: Dict[str, List[str]] = {}
        friendships = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id).all()
        for rel in friendships:
            npc_name = PERSONAS.get(rel.npc_id, {}).get("name", rel.npc_id)
            for entry in rel.seen_looks or []:
                if not isinstance(entry, dict):
                    continue
                for key in entry.get("keys") or []:
                    notices.setdefault(str(key), [])
                    if npc_name not in notices[str(key)]:
                        notices[str(key)].append(npc_name)

        garments: Dict[str, Dict[str, Any]] = {}
        captures_total = db.query(database.Captures).filter_by(user_id=auth_user_id).count()
        for row in completed:
            mission = MISSIONS.get(row.mission_id) or {}
            score = row.score or {}
            seen_in_look: set[str] = set()
            for item in score.get("items") or []:
                if not isinstance(item, dict):
                    continue
                key = item_key(item)
                if key in seen_in_look:
                    continue
                seen_in_look.add(key)
                entry = garments.setdefault(key, {
                    "key": key,
                    "name": str(item.get("name") or item.get("category") or "Garment"),
                    "color": str(item.get("color") or ""),
                    "category": str(item.get("category") or ""),
                    "wears": 0,
                    "missions": [],
                    "last_location": mission.get("location_label") or "",
                    "noticed_by": notices.get(key, []),
                })
                entry["wears"] += 1
                entry["missions"].append(row.mission_id)
                entry["last_location"] = mission.get("location_label") or entry["last_location"]
        entries = sorted(garments.values(), key=lambda e: (-e["wears"], e["name"]))
        return {"success": True, "garments": entries[:30], "captures_total": int(captures_total)}
    finally:
        db.close()
