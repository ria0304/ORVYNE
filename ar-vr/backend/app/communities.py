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
from datetime import datetime, timezone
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
    row = _community(db, community_id)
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
