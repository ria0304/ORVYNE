"""Persistent ORVYNE communities.

One community has one owner, a membership table with roles and moderation
states, and a shared discussion space. Every operation is checked server-side:

- visibility decides who can discover or read a community;
- roles decide who can moderate, change roles or edit settings;
- banned users cannot rejoin;
- posts are readable and writable by active members only.

Notifications are written in the same transaction as the state change so an
approval or invitation cannot silently disappear.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import database

CATEGORIES = (
    "fashion", "architecture", "art", "photography", "jewellery",
    "gardening", "sports", "reading", "neighbourhood", "business", "lifestyle",
)
VISIBILITIES = ("public", "invite", "private")
ROLES = ("owner", "moderator", "member")
ACTIVE_STATUSES = ("active", "pending", "invited")
MAX_OWNED = 3
MAX_MEMBERS = 200
MAX_POST_LENGTH = 1000
MAX_NAME = 60
MAX_DESCRIPTION = 500
MAX_RULES = 1000
EVENT_KINDS = ("festival", "competition", "celebration", "challenge")
PROGRESS_TIERS = (
    (1, 0, "seed"),
    (2, 50, "circle"),
    (3, 150, "collective"),
    (4, 350, "institution"),
    (5, 700, "beacon"),
)


class CommunityError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _notify(db: Session, user_id: str, kind: str, title: str, body: str = "", payload: Optional[Dict[str, Any]] = None) -> None:
    db.add(database.Notification(user_id=user_id, kind=kind, title=title[:160], body=body[:500], payload=payload or {}))


def _display_name(db: Session, user_id: str) -> str:
    account = db.query(database.Account).filter_by(id=user_id, is_active=True).first()
    profile = db.query(database.UserProfile).filter_by(user_id=user_id).first()
    if profile and profile.display_name:
        return profile.display_name
    if account and account.full_name:
        return account.full_name
    username = (account.username if account else "") or ""
    if username and "@" not in username:
        return username
    return f"Resident {user_id[:6]}"


def _community(db: Session, community_id: str) -> database.Communities:
    row = db.query(database.Communities).filter_by(community_id=community_id).first()
    if row is None:
        raise CommunityError(404, "Community not found")
    return row


def _membership(db: Session, community_id: str, user_id: str) -> Optional[database.CommunityMembers]:
    return db.query(database.CommunityMembers).filter_by(community_id=community_id, user_id=user_id).first()


def _member_count(db: Session, community_id: str) -> int:
    return db.query(database.CommunityMembers).filter_by(community_id=community_id, status="active").count()


def _can_view(row: database.Communities, membership: Optional[database.CommunityMembers]) -> bool:
    if row.visibility == "public":
        return True
    if membership is None:
        return False
    return membership.status in ("active", "invited") or membership.role == "owner"


def _require_active(
    db: Session, community_id: str, user_id: str,
    roles: Iterable[str] = ("owner", "moderator", "member"),
) -> database.CommunityMembers:
    row = _community(db, community_id)
    membership = _membership(db, community_id, user_id)
    if not _can_view(row, membership):
        raise CommunityError(404, "Community not found")
    if membership is None or membership.status != "active" or membership.role not in tuple(roles):
        raise CommunityError(403, "You do not have permission to do that in this community")
    return membership


def _serialize(
    db: Session,
    row: database.Communities,
    membership: Optional[database.CommunityMembers],
    member_count: Optional[int] = None,
) -> Dict[str, Any]:
    return {
        "community_id": row.community_id,
        "name": row.name,
        "description": row.description,
        "category": row.category,
        "visibility": row.visibility,
        "color": row.color,
        "rules": row.rules,
        "owner_id": row.owner_id,
        "owner_name": _display_name(db, row.owner_id),
        "member_count": _member_count(db, row.community_id) if member_count is None else member_count,
        "my_role": membership.role if membership and membership.status == "active" else None,
        "my_status": membership.status if membership else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def create(
    db: Session,
    owner_id: str,
    *,
    name: str,
    description: str = "",
    category: str = "lifestyle",
    visibility: str = "public",
    color: str = "#7fbfa8",
    rules: str = "",
) -> Dict[str, Any]:
    cleaned_name = _clean(name, MAX_NAME)
    if len(cleaned_name) < 3:
        raise CommunityError(422, "Community name must be at least 3 characters")
    if category not in CATEGORIES:
        raise CommunityError(422, f"Unsupported category: {category}")
    if visibility not in VISIBILITIES:
        raise CommunityError(422, f"Unsupported visibility: {visibility}")
    owned = db.query(database.Communities).filter_by(owner_id=owner_id).count()
    if owned >= MAX_OWNED:
        raise CommunityError(409, f"You can own at most {MAX_OWNED} communities")

    row = database.Communities(
        community_id=f"com_{uuid.uuid4().hex[:16]}",
        owner_id=owner_id,
        name=cleaned_name,
        description=_clean(description, MAX_DESCRIPTION),
        category=category,
        visibility=visibility,
        color=color if isinstance(color, str) and len(color) == 7 and color.startswith("#") else "#7fbfa8",
        rules=_clean(rules, MAX_RULES),
    )
    db.add(row)
    db.flush()
    membership = database.CommunityMembers(community_id=row.community_id, user_id=owner_id, role="owner", status="active")
    db.add(membership)
    db.commit()
    db.refresh(row)
    db.refresh(membership)
    return _serialize(db, row, membership, member_count=1)


def list_communities(
    db: Session,
    user_id: str,
    *,
    query: Optional[str] = None,
    category: Optional[str] = None,
) -> Dict[str, Any]:
    q = db.query(database.Communities)
    if query:
        like = f"%{query.strip().lower()}%"
        q = q.filter(func.lower(database.Communities.name).like(like))
    if category:
        if category not in CATEGORIES:
            raise CommunityError(422, f"Unsupported category: {category}")
        q = q.filter_by(category=category)
    rows = q.order_by(database.Communities.id.desc()).limit(120).all()

    memberships = {
        m.community_id: m
        for m in db.query(database.CommunityMembers).filter_by(user_id=user_id).all()
    }
    counts = dict(
        db.query(database.CommunityMembers.community_id, func.count())
        .filter_by(status="active")
        .group_by(database.CommunityMembers.community_id)
        .all()
    )
    discover: List[Dict[str, Any]] = []
    mine: List[Dict[str, Any]] = []
    for row in rows:
        membership = memberships.get(row.community_id)
        if not _can_view(row, membership):
            continue
        payload = _serialize(db, row, membership, member_count=int(counts.get(row.community_id, 0)))
        if membership is not None and membership.status in ACTIVE_STATUSES:
            mine.append(payload)
        if row.visibility == "public" or membership is not None:
            discover.append(payload)
    return {"discover": discover, "mine": mine, "categories": list(CATEGORIES), "visibilities": list(VISIBILITIES)}


def get_detail(db: Session, user_id: str, community_id: str) -> Dict[str, Any]:
    row = _community(db, community_id)
    membership = _membership(db, community_id, user_id)
    if not _can_view(row, membership):
        raise CommunityError(404, "Community not found")
    payload = _serialize(db, row, membership)
    payload["members"] = _members_payload(db, community_id, user_id) if membership and membership.status == "active" else []
    return payload


def update(
    db: Session,
    user_id: str,
    community_id: str,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    visibility: Optional[str] = None,
    category: Optional[str] = None,
    color: Optional[str] = None,
    rules: Optional[str] = None,
) -> Dict[str, Any]:
    row = _community(db, community_id)
    membership = _require_active(db, community_id, user_id, roles=("owner", "moderator"))
    if name is not None or visibility is not None or category is not None:
        if membership.role != "owner":
            raise CommunityError(403, "Only the owner can change the name, visibility or category")
    if name is not None:
        cleaned = _clean(name, MAX_NAME)
        if len(cleaned) < 3:
            raise CommunityError(422, "Community name must be at least 3 characters")
        row.name = cleaned
    if description is not None:
        row.description = _clean(description, MAX_DESCRIPTION)
    if rules is not None:
        row.rules = _clean(rules, MAX_RULES)
    if visibility is not None:
        if visibility not in VISIBILITIES:
            raise CommunityError(422, f"Unsupported visibility: {visibility}")
        row.visibility = visibility
    if category is not None:
        if category not in CATEGORIES:
            raise CommunityError(422, f"Unsupported category: {category}")
        row.category = category
    if color is not None:
        if not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
            raise CommunityError(422, "Colour must be a #rrggbb value")
        row.color = color.lower()
    db.commit()
    db.refresh(row)
    return _serialize(db, row, membership)


def disband(db: Session, user_id: str, community_id: str) -> Dict[str, Any]:
    row = _community(db, community_id)
    if row.owner_id != user_id:
        raise CommunityError(403, "Only the owner can disband this community")
    db.query(database.CommunityPosts).filter_by(community_id=community_id).delete()
    db.query(database.CommunityMembers).filter_by(community_id=community_id).delete()
    db.delete(row)
    db.commit()
    return {"success": True, "community_id": community_id}


def join(db: Session, user_id: str, community_id: str) -> Dict[str, Any]:
    row = _community(db, community_id)
    membership = _membership(db, community_id, user_id)
    if membership is not None:
        if membership.status == "banned":
            raise CommunityError(403, "You are banned from this community")
        if membership.status == "active":
            return {"success": True, "status": "active", "community": _serialize(db, row, membership)}
        if membership.status == "pending":
            return {"success": True, "status": "pending", "community": _serialize(db, row, membership)}
        if membership.status == "invited":
            membership.status = "active"
            db.commit()
            return {"success": True, "status": "active", "community": _serialize(db, row, membership)}

    if _member_count(db, community_id) >= MAX_MEMBERS:
        raise CommunityError(409, "This community is full")
    if row.visibility == "private":
        raise CommunityError(403, "This community is invitation only")
    status = "active" if row.visibility == "public" else "pending"
    membership = database.CommunityMembers(community_id=community_id, user_id=user_id, role="member", status=status)
    db.add(membership)
    if status == "pending":
        _notify(db, row.owner_id, "community_join_request", f"Join request for {row.name}", "A resident asked to join your community.", {"community_id": community_id, "user_id": user_id})
    db.commit()
    return {"success": True, "status": status, "community": _serialize(db, row, membership)}


def leave(db: Session, user_id: str, community_id: str) -> Dict[str, Any]:
    _community(db, community_id)
    membership = _membership(db, community_id, user_id)
    if membership is None:
        raise CommunityError(404, "You are not a member of this community")
    if membership.role == "owner":
        raise CommunityError(409, "The owner cannot leave; disband the community instead")
    db.delete(membership)
    db.commit()
    return {"success": True, "community_id": community_id}


def _members_payload(db: Session, community_id: str, viewer_id: str) -> List[Dict[str, Any]]:
    rows = db.query(database.CommunityMembers).filter_by(community_id=community_id) \
        .order_by(database.CommunityMembers.id.asc()).all()
    return [
        {
            "user_id": row.user_id,
            "name": _display_name(db, row.user_id),
            "role": row.role,
            "status": row.status,
            "joined_at": row.joined_at.isoformat() if row.joined_at else None,
            "is_me": row.user_id == viewer_id,
        }
        for row in rows
    ]


def list_members(db: Session, user_id: str, community_id: str) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    membership = _membership(db, community_id, user_id)
    can_moderate = membership is not None and membership.role in ("owner", "moderator")
    return {
        "members": _members_payload(db, community_id, user_id),
        "can_moderate": can_moderate,
        "can_manage_roles": membership is not None and membership.role == "owner",
    }


def invite(db: Session, actor_id: str, community_id: str, target_user_id: str) -> Dict[str, Any]:
    row = _community(db, community_id)
    _require_active(db, community_id, actor_id, roles=("owner", "moderator"))
    if target_user_id == actor_id:
        raise CommunityError(422, "You are already here")
    target = db.query(database.Account).filter_by(id=target_user_id, is_active=True).first()
    if target is None:
        raise CommunityError(404, "User not found")
    membership = _membership(db, community_id, target_user_id)
    if membership is not None:
        if membership.status == "banned":
            raise CommunityError(409, "That user is banned from this community")
        if membership.status in ("active", "pending", "invited"):
            raise CommunityError(409, "That user is already involved with this community")
        membership.status = "invited"
    else:
        db.add(database.CommunityMembers(community_id=community_id, user_id=target_user_id, role="member", status="invited"))
    _notify(db, target_user_id, "community_invite", f"Invitation to {row.name}", "You were invited to a community.", {"community_id": community_id})
    db.commit()
    return {"success": True, "invited": target_user_id}


def decide(db: Session, actor_id: str, community_id: str, target_user_id: str, action: str) -> Dict[str, Any]:
    """Approve or reject a pending request, or ban a member."""
    actor = _require_active(db, community_id, actor_id, roles=("owner", "moderator"))
    target = _membership(db, community_id, target_user_id)
    if target is None:
        raise CommunityError(404, "That user has no membership")
    if target.role == "owner":
        raise CommunityError(403, "The owner cannot be moderated")
    if target.role == "moderator" and actor.role != "owner":
        raise CommunityError(403, "Only the owner can moderate a moderator")

    if action == "approve":
        if target.status not in ("pending", "invited"):
            raise CommunityError(409, "There is no pending request to approve")
        if _member_count(db, community_id) >= MAX_MEMBERS:
            raise CommunityError(409, "This community is full")
        target.status = "active"
        _notify(db, target_user_id, "community_approved", "Community request approved", "You are now a member.", {"community_id": community_id})
    elif action == "reject":
        if target.status not in ("pending", "invited"):
            raise CommunityError(409, "There is no pending request to reject")
        db.delete(target)
    elif action == "ban":
        if target.status == "banned":
            return {"success": True, "status": "banned"}
        target.status = "banned"
        target.role = "member"
        _notify(db, target_user_id, "community_banned", "Community access removed", "A community moderator removed your access.", {"community_id": community_id})
    else:
        raise CommunityError(422, "action must be approve, reject or ban")
    db.commit()
    return {"success": True, "user_id": target_user_id, "status": target.status}


def kick(db: Session, actor_id: str, community_id: str, target_user_id: str) -> Dict[str, Any]:
    actor = _require_active(db, community_id, actor_id, roles=("owner", "moderator"))
    target = _membership(db, community_id, target_user_id)
    if target is None:
        raise CommunityError(404, "That user is not a member")
    if target.role == "owner":
        raise CommunityError(403, "The owner cannot be removed")
    if target.role == "moderator" and actor.role != "owner":
        raise CommunityError(403, "Only the owner can remove a moderator")
    db.delete(target)
    db.commit()
    return {"success": True, "removed": target_user_id}


def set_role(db: Session, actor_id: str, community_id: str, target_user_id: str, role: str) -> Dict[str, Any]:
    _require_active(db, community_id, actor_id, roles=("owner",))
    if role not in ("moderator", "member"):
        raise CommunityError(422, "role must be moderator or member")
    target = _membership(db, community_id, target_user_id)
    if target is None or target.status != "active":
        raise CommunityError(404, "That user is not an active member")
    if target.role == "owner":
        raise CommunityError(403, "The owner's role cannot be changed")
    target.role = role
    _notify(db, target_user_id, "community_role", "Community role updated", f"You are now a {role}.", {"community_id": community_id, "role": role})
    db.commit()
    return {"success": True, "user_id": target_user_id, "role": role}


def list_posts(db: Session, user_id: str, community_id: str, limit: int = 40) -> Dict[str, Any]:
    membership = _require_active(db, community_id, user_id)
    rows = db.query(database.CommunityPosts).filter_by(community_id=community_id, deleted_at=None) \
        .order_by(database.CommunityPosts.id.desc()).limit(max(1, min(limit, 100))).all()
    return {
        "posts": [
            {
                "post_id": row.post_id,
                "user_id": row.user_id,
                "author_name": _display_name(db, row.user_id),
                "body": row.body,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "can_delete": row.user_id == user_id or membership.role in ("owner", "moderator"),
            }
            for row in rows
        ],
    }


def create_post(db: Session, user_id: str, community_id: str, body: str) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    cleaned = str(body or "").strip()
    if not cleaned:
        raise CommunityError(422, "Post body must not be empty")
    if len(cleaned) > MAX_POST_LENGTH:
        raise CommunityError(422, f"Post body must be at most {MAX_POST_LENGTH} characters")
    row = database.CommunityPosts(post_id=f"post_{uuid.uuid4().hex[:16]}", community_id=community_id, user_id=user_id, body=cleaned)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"post_id": row.post_id, "user_id": row.user_id, "body": row.body, "created_at": row.created_at.isoformat() if row.created_at else None}


def delete_post(db: Session, user_id: str, community_id: str, post_id: str) -> Dict[str, Any]:
    membership = _require_active(db, community_id, user_id)
    row = db.query(database.CommunityPosts).filter_by(community_id=community_id, post_id=post_id, deleted_at=None).first()
    if row is None:
        raise CommunityError(404, "Post not found")
    if row.user_id != user_id and membership.role not in ("owner", "moderator"):
        raise CommunityError(403, "You cannot delete this post")
    row.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return {"success": True, "post_id": post_id}


# ── Group progression and community events ─────────────────────────────

def community_progress(db: Session, community_id: str, user_id: str) -> Dict[str, Any]:
    """Level and XP from real community activity (members, wall, events)."""
    row = _community(db, community_id)
    membership = _membership(db, community_id, user_id)
    if not _can_view(row, membership):
        raise CommunityError(404, "Community not found")
    members = _member_count(db, community_id)
    posts = db.query(database.CommunityPosts).filter_by(community_id=community_id, deleted_at=None).count()
    events = db.query(database.CommunityEvents).filter(
        database.CommunityEvents.community_id == community_id,
        database.CommunityEvents.status != "cancelled",
    ).count()
    completed_projects = db.query(database.CommunityProjects).filter_by(
        community_id=community_id, status="completed",
    ).all()
    project_xp = sum(int(p.reward_xp or 40) for p in completed_projects)
    xp = members * 10 + posts * 2 + events * 15 + project_xp
    level, floor, tier = PROGRESS_TIERS[0]
    for candidate_level, candidate_floor, candidate_tier in PROGRESS_TIERS:
        if xp >= candidate_floor:
            level, floor, tier = candidate_level, candidate_floor, candidate_tier
    next_row = next((entry for entry in PROGRESS_TIERS if entry[0] == level + 1), None)
    return {
        "community_id": community_id,
        "xp": xp,
        "level": level,
        "tier": tier,
        "level_floor": floor,
        "next_level_xp": next_row[1] if next_row else None,
        "next_tier": next_row[2] if next_row else None,
        "member_count": members,
        "post_count": posts,
        "event_count": events,
    }


def _aware(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _event_status(row: database.CommunityEvents, now: Optional[datetime] = None) -> str:
    if row.status in ("cancelled", "completed"):
        return row.status
    moment = now or datetime.now(timezone.utc)
    ends = _aware(row.end_at)
    starts = _aware(row.start_at)
    if ends is not None and moment >= ends:
        return "completed"
    if starts is not None and moment >= starts:
        return "active"
    return "scheduled"


def _event_payload(row: database.CommunityEvents, user_id: str) -> Dict[str, Any]:
    meta = dict(row.community_metadata or {})
    participants = [str(entry) for entry in (meta.get("participants") or [])]
    max_participants = int(row.max_participants) if row.max_participants else None
    return {
        "event_id": row.event_id,
        "community_id": row.community_id,
        "title": row.title,
        "description": row.description,
        "kind": row.kind,
        "status": _event_status(row),
        "start_at": _aware(row.start_at).isoformat() if _aware(row.start_at) else None,
        "end_at": _aware(row.end_at).isoformat() if _aware(row.end_at) else None,
        "location_id": row.location_id,
        "max_participants": max_participants,
        "current_participants": len(participants),
        "participants": participants,
        "joined": str(user_id) in participants,
        "created_by": meta.get("created_by"),
    }


def _event_row(db: Session, community_id: str, event_id: str) -> database.CommunityEvents:
    row = db.query(database.CommunityEvents).filter_by(event_id=event_id, community_id=community_id).first()
    if row is None:
        raise CommunityError(404, "Community event not found")
    return row


def create_event(
    db: Session,
    user_id: str,
    community_id: str,
    *,
    title: str,
    description: str = "",
    kind: str = "celebration",
    start_at: datetime,
    end_at: Optional[datetime] = None,
    location_id: Optional[str] = None,
    max_participants: Optional[int] = None,
) -> Dict[str, Any]:
    _require_active(db, community_id, user_id, roles=("owner", "moderator"))
    cleaned_title = _clean(title, 120)
    if len(cleaned_title) < 3:
        raise CommunityError(422, "Event title must be at least 3 characters")
    if kind not in EVENT_KINDS:
        raise CommunityError(422, f"Unsupported event kind: {kind}")
    starts = _aware(start_at)
    ends = _aware(end_at)
    if starts is None:
        raise CommunityError(422, "start_at must be a valid timestamp")
    if ends is not None and ends <= starts:
        raise CommunityError(422, "end_at must be after start_at")
    row = database.CommunityEvents(
        event_id=f"cev_{uuid.uuid4().hex[:16]}",
        community_id=community_id,
        title=cleaned_title,
        description=_clean(description, 500),
        kind=kind,
        start_at=starts,
        end_at=ends,
        location_id=_clean(location_id, 120) or None,
        status="scheduled",
        max_participants=int(max_participants) if max_participants else None,
        current_participants=0,
        community_metadata={"participants": [], "created_by": user_id},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _event_payload(row, user_id)


def list_events(db: Session, user_id: str, community_id: str, limit: int = 50) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    rows = (
        db.query(database.CommunityEvents)
        .filter_by(community_id=community_id)
        .order_by(database.CommunityEvents.start_at.desc())
        .limit(max(1, min(int(limit or 50), 100)))
        .all()
    )
    return {"community_id": community_id, "events": [_event_payload(row, user_id) for row in rows]}


def join_event(db: Session, user_id: str, community_id: str, event_id: str) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    row = _event_row(db, community_id, event_id)
    status = _event_status(row)
    if status in ("cancelled", "completed"):
        raise CommunityError(409, f"That event is {status}")
    meta = dict(row.community_metadata or {})
    participants = [str(entry) for entry in (meta.get("participants") or [])]
    if user_id in participants:
        return {**_event_payload(row, user_id), "replayed": True}
    if row.max_participants and len(participants) >= int(row.max_participants):
        raise CommunityError(409, "That event is full")
    participants.append(user_id)
    meta["participants"] = participants
    row.community_metadata = meta
    row.current_participants = len(participants)
    if status == "active":
        row.status = "active"
    db.commit()
    db.refresh(row)
    return {**_event_payload(row, user_id), "replayed": False}


def leave_event(db: Session, user_id: str, community_id: str, event_id: str) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    row = _event_row(db, community_id, event_id)
    meta = dict(row.community_metadata or {})
    participants = [str(entry) for entry in (meta.get("participants") or [])]
    if user_id not in participants:
        raise CommunityError(409, "You have not joined that event")
    meta["participants"] = [entry for entry in participants if entry != user_id]
    row.community_metadata = meta
    row.current_participants = len(meta["participants"])
    db.commit()
    db.refresh(row)
    return _event_payload(row, user_id)


def cancel_event(db: Session, user_id: str, community_id: str, event_id: str) -> Dict[str, Any]:
    _require_active(db, community_id, user_id, roles=("owner", "moderator"))
    row = _event_row(db, community_id, event_id)
    row.status = "cancelled"
    db.commit()
    db.refresh(row)
    return _event_payload(row, user_id)


# ── Collaborative community projects & governance proposals ───────────────────

PROPOSAL_KINDS = ("rule", "project", "hq", "event")

# Where a community's shared marks appear when it has no event location yet.
COMMUNITY_DEFAULT_LOCATION = "central-plaza"
MAX_SETTLED_MEMBERS = 50


def _community_location(db: Session, community_id: str) -> str:
    """The place a community visibly inhabits: its latest event venue."""
    row = (
        db.query(database.CommunityEvents)
        .filter(database.CommunityEvents.community_id == community_id)
        .order_by(database.CommunityEvents.id.desc())
        .first()
    )
    location = str(getattr(row, "location_id", None) or "").strip()
    return location or COMMUNITY_DEFAULT_LOCATION


def _community_members(db: Session, community_id: str) -> list[str]:
    rows = (
        db.query(database.CommunityMembers.user_id)
        .filter_by(community_id=community_id, status="active")
        .limit(MAX_SETTLED_MEMBERS)
        .all()
    )
    return [str(row.user_id) for row in rows]


def _shared_mark(db: Session, community_id: str, location_id: str, mark_key: str, state: Dict[str, Any]) -> str:
    """Create (once) the shared world object that represents a community mark.

    Shared objects live under ``shared:<location>`` so every player at that
    destination sees the same object, not a per-user copy.
    """
    object_key = f"community:{community_id}:{mark_key}"
    owner = f"shared:{location_id}"
    existing = (
        db.query(database.InteractiveObjectStates)
        .filter_by(user_id=owner, object_key=object_key)
        .first()
    )
    if existing is None:
        db.add(database.InteractiveObjectStates(
            user_id=owner,
            object_key=object_key,
            kind="info_display",
            location_id=location_id,
            state={"page": 0, **state},
            interaction_count=0,
        ))
    return object_key


def _remember_for_members(db: Session, community_id: str, hint: Dict[str, Any], *, actor_id: str, reason: str) -> int:
    """Record a world mark on every member's world state (durably, via outbox)."""
    from .world import history as world_history

    now = datetime.now(timezone.utc)
    touched = 0
    for member_id in _community_members(db, community_id):
        world = db.query(database.WorldStates).filter_by(user_id=member_id).first()
        if world is None:
            world = database.WorldStates(user_id=member_id)
            db.add(world)
        hints = [entry for entry in (world.event_hints or []) if isinstance(entry, dict)]
        if hint not in hints:
            hints.append(dict(hint))
        world.event_hints = hints[-10:]
        world.total_player_contributions = int(world.total_player_contributions or 0) + 1
        world.last_contribution_at = now
        db.flush()
        world_history.enqueue_world_change(
            db,
            member_id,
            "community",
            dict(hint),
            changed_by=actor_id,
            reason=reason,
        )
        touched += 1
    return touched


def settle_project(db: Session, row: database.CommunityProjects) -> Dict[str, Any]:
    """Complete a project: reward contributors and leave a persistent mark.

    Runs inside the caller's transaction. Contributor XP is awarded once per
    (project, user) through the progression ledger's dedupe key, and the mark
    is written to every member's world state through the transactional outbox,
    so a retry cannot double-pay or duplicate history.
    """
    from .services import progression_service

    contributors = {
        str(user_id): int(points or 0)
        for user_id, points in dict(row.contributors or {}).items()
        if int(points or 0) > 0
    }
    total = sum(contributors.values()) or 1
    reward = int(row.reward_xp or 0)
    awarded: Dict[str, int] = {}
    for user_id, points in contributors.items():
        share = max(1, round(reward * points / total))
        result = progression_service.award_xp(
            db, user_id, "companion", share, "community_project",
            detail={"project_id": row.project_id, "community_id": row.community_id},
            dedupe_key=f"community-project:{row.project_id}:{user_id}",
        )
        awarded[user_id] = int(result.get("awarded") or 0)
    location = _community_location(db, row.community_id)
    object_key = _shared_mark(
        db, row.community_id, location, f"project:{row.project_id}",
        {"title": row.title, "kind": "project", "project_id": row.project_id},
    )
    members = _remember_for_members(
        db,
        row.community_id,
        {
            "kind": "community_project",
            "community_id": row.community_id,
            "project_id": row.project_id,
            "title": row.title,
            "location_id": location,
        },
        actor_id=row.creator_id,
        reason=f"Community project completed: {row.title}",
    )
    return {
        "contributor_rewards": awarded,
        "location_id": location,
        "object_key": object_key,
        "members_recorded": members,
    }


def _project_payload(row: database.CommunityProjects) -> Dict[str, Any]:
    contributors = dict(row.contributors or {})
    return {
        "project_id": row.project_id,
        "community_id": row.community_id,
        "creator_id": row.creator_id,
        "title": row.title,
        "description": row.description or "",
        "goal_points": int(row.goal_points or 100),
        "current_points": int(row.current_points or 0),
        "reward_xp": int(row.reward_xp or 40),
        "status": row.status,
        "contributor_count": len(contributors),
        "contributors": contributors,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
    }


def create_project(
    db: Session,
    user_id: str,
    community_id: str,
    *,
    title: str,
    description: str = "",
    goal_points: int = 100,
) -> Dict[str, Any]:
    _require_active(db, community_id, user_id, roles=("owner", "moderator"))
    clean_title = _clean(title, 120)
    if len(clean_title) < 2:
        raise CommunityError(422, "Project title must be at least 2 characters")
    goal = max(10, min(int(goal_points or 100), 10000))
    row = database.CommunityProjects(
        project_id=f"cproj_{uuid.uuid4().hex[:12]}",
        community_id=community_id,
        creator_id=user_id,
        title=clean_title,
        description=_clean(description, 500),
        goal_points=goal,
        current_points=0,
        reward_xp=max(20, min(200, goal // 2)),
        status="active",
        contributors={},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _project_payload(row)


def list_projects(db: Session, user_id: str, community_id: str) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    rows = (
        db.query(database.CommunityProjects)
        .filter_by(community_id=community_id)
        .order_by(database.CommunityProjects.id.desc())
        .limit(40)
        .all()
    )
    return {"community_id": community_id, "projects": [_project_payload(r) for r in rows]}


def contribute_project(
    db: Session,
    user_id: str,
    community_id: str,
    project_id: str,
    *,
    points: int = 10,
) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    row = (
        db.query(database.CommunityProjects)
        .filter_by(community_id=community_id, project_id=project_id)
        .with_for_update()
        .first()
    )
    if row is None:
        raise CommunityError(404, "Community project not found")
    if row.status == "completed":
        raise CommunityError(409, "That community project is already completed")
    delta = max(1, min(int(points or 10), 250))
    contributors = dict(row.contributors or {})
    contributors[user_id] = int(contributors.get(user_id, 0)) + delta
    row.contributors = contributors
    row.current_points = int(row.current_points or 0) + delta
    settlement = None
    if row.current_points >= int(row.goal_points or 100):
        row.status = "completed"
        row.completed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.flush()
        # Pay contributors and leave the community's mark in the world in the
        # same transaction as the completion itself.
        settlement = settle_project(db, row)
    db.commit()
    db.refresh(row)
    payload = _project_payload(row)
    if settlement is not None:
        payload["world_effect"] = settlement
    return payload


def _proposal_payload(row: database.CommunityProposals, user_vote: Optional[str] = None) -> Dict[str, Any]:
    return {
        "proposal_id": row.proposal_id,
        "community_id": row.community_id,
        "author_id": row.author_id,
        "title": row.title,
        "description": row.description or "",
        "kind": row.kind,
        "status": row.status,
        "yes_votes": int(row.yes_votes or 0),
        "no_votes": int(row.no_votes or 0),
        "my_vote": user_vote,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
    }


def create_proposal(
    db: Session,
    user_id: str,
    community_id: str,
    *,
    title: str,
    description: str = "",
    kind: str = "rule",
) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    clean_title = _clean(title, 120)
    if len(clean_title) < 2:
        raise CommunityError(422, "Proposal title must be at least 2 characters")
    clean_kind = _clean(kind, 24).lower()
    if clean_kind not in PROPOSAL_KINDS:
        raise CommunityError(422, f"kind must be one of: {', '.join(PROPOSAL_KINDS)}")
    row = database.CommunityProposals(
        proposal_id=f"cprop_{uuid.uuid4().hex[:12]}",
        community_id=community_id,
        author_id=user_id,
        title=clean_title,
        description=_clean(description, 500),
        kind=clean_kind,
        status="open",
        yes_votes=0,
        no_votes=0,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _proposal_payload(row)


def list_proposals(db: Session, user_id: str, community_id: str) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    rows = (
        db.query(database.CommunityProposals)
        .filter_by(community_id=community_id)
        .order_by(database.CommunityProposals.id.desc())
        .limit(40)
        .all()
    )
    ids = [r.proposal_id for r in rows]
    my_votes: Dict[str, str] = {}
    if ids:
        votes = (
            db.query(database.CommunityProposalVotes)
            .filter(
                database.CommunityProposalVotes.proposal_id.in_(ids),
                database.CommunityProposalVotes.user_id == user_id,
            )
            .all()
        )
        my_votes = {v.proposal_id: v.vote for v in votes}
    return {
        "community_id": community_id,
        "proposals": [_proposal_payload(r, my_votes.get(r.proposal_id)) for r in rows],
    }


def vote_proposal(
    db: Session,
    user_id: str,
    community_id: str,
    proposal_id: str,
    *,
    vote: str,
) -> Dict[str, Any]:
    _require_active(db, community_id, user_id)
    row = db.query(database.CommunityProposals).filter_by(community_id=community_id, proposal_id=proposal_id).first()
    if row is None:
        raise CommunityError(404, "Proposal not found")
    if row.status != "open":
        raise CommunityError(409, "That proposal is already closed")
    choice = _clean(vote, 8).lower()
    if choice not in ("yes", "no"):
        raise CommunityError(422, "vote must be 'yes' or 'no'")
    existing = db.query(database.CommunityProposalVotes).filter_by(proposal_id=proposal_id, user_id=user_id).first()
    if existing is None:
        db.add(database.CommunityProposalVotes(proposal_id=proposal_id, user_id=user_id, vote=choice))
    else:
        existing.vote = choice
    db.flush()
    all_votes = db.query(database.CommunityProposalVotes).filter_by(proposal_id=proposal_id).all()
    row.yes_votes = sum(1 for v in all_votes if v.vote == "yes")
    row.no_votes = sum(1 for v in all_votes if v.vote == "no")
    db.commit()
    db.refresh(row)
    return _proposal_payload(row, choice)


def resolve_proposal(
    db: Session,
    user_id: str,
    community_id: str,
    proposal_id: str,
) -> Dict[str, Any]:
    _require_active(db, community_id, user_id, roles=("owner", "moderator"))
    row = db.query(database.CommunityProposals).filter_by(community_id=community_id, proposal_id=proposal_id).first()
    if row is None:
        raise CommunityError(404, "Proposal not found")
    if row.status != "open":
        raise CommunityError(409, "That proposal is already closed")
    passed = int(row.yes_votes or 0) > int(row.no_votes or 0)
    row.status = "passed" if passed else "rejected"
    row.closed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    enacted = _enact_proposal(db, row) if passed else None
    db.commit()
    db.refresh(row)
    payload = _proposal_payload(row)
    payload["enacted"] = enacted
    return payload


def _enact_proposal(db: Session, row: database.CommunityProposals) -> Dict[str, Any]:
    """Turn a passed proposal into a real consequence.

    A vote that changes nothing is theatre: ``project`` opens a collaborative
    project, ``event`` schedules a community event, ``hq`` establishes a shared
    headquarters mark in the world, and ``rule`` amends the community charter.
    """
    kind = str(row.kind or "rule")
    community = (
        db.query(database.Communities)
        .filter_by(community_id=row.community_id)
        .first()
    )
    if kind == "project":
        project = database.CommunityProjects(
            project_id=f"cproj_{uuid.uuid4().hex[:12]}",
            community_id=row.community_id,
            creator_id=row.author_id,
            title=str(row.title or "")[:120],
            description=str(row.description or "")[:500],
            goal_points=100,
            current_points=0,
            reward_xp=50,
            status="active",
            contributors={},
        )
        db.add(project)
        db.flush()
        return {"kind": "project", "project_id": project.project_id}
    if kind == "event":
        now = datetime.now(timezone.utc)
        event = database.CommunityEvents(
            event_id=f"cev_{uuid.uuid4().hex[:16]}",
            community_id=row.community_id,
            title=str(row.title or "Community gathering")[:120],
            description=str(row.description or "Approved by community vote")[:500],
            kind="celebration",
            start_at=now,
            end_at=now + timedelta(days=1),
            location_id=None,
            status="scheduled",
            max_participants=None,
            current_participants=0,
            community_metadata={
                "participants": [],
                "created_by": row.author_id,
                "proposal_id": row.proposal_id,
            },
        )
        db.add(event)
        db.flush()
        return {"kind": "event", "event_id": event.event_id}
    if kind == "hq":
        location = _community_location(db, row.community_id)
        title = f"{community.name} HQ" if community is not None else "Community HQ"
        object_key = _shared_mark(
            db, row.community_id, location, "hq",
            {"title": title, "kind": "hq", "community_id": row.community_id},
        )
        members = _remember_for_members(
            db,
            row.community_id,
            {
                "kind": "community_hq",
                "community_id": row.community_id,
                "title": title,
                "location_id": location,
            },
            actor_id=row.author_id,
            reason=f"Community HQ established: {title}",
        )
        return {"kind": "hq", "location_id": location, "object_key": object_key, "members_recorded": members}
    if community is not None:
        entry = f"- {row.title}"[:200]
        rules = str(community.rules or "").strip()
        if entry not in rules:
            community.rules = (rules + "\n" + entry).strip()[:1000]
        return {"kind": "rule", "rules": community.rules}
    return {"kind": kind}
