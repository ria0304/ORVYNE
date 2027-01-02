"""Social endpoints: profiles, friends, blocks, moderation, notifications, home visits.

Extracted from main.py. Also owns the shared visit-context helpers
(VisitContext, get_visit_context, _require_visit_context, ...) and the
world-state map helpers used by other routers.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from .. import database, home_access, player_relationships, reputation
from ..auth import get_current_user
from ..gateway_helpers import _advance_story_for_activity, _is_admin_user, _require_admin
from ..presence import core as presence
from ..rate_limiter import limiter
from ..schemas import (
    BlockUserBody,
    FriendRequestActionBody,
    FriendRequestCreateBody,
    HomeGrantCreateBody,
    HomeVisitRevokeAllBody,
    HomeVisitRevokeBody,
    InviteActionBody,
    InviteCreateBody,
    MuteUserBody,
    ProfileUpdateBody,
    ReportResolveBody,
    ReportUserBody,
)

router = APIRouter()

logger = logging.getLogger(__name__)

# ── Social: profiles, friends, blocks, notifications, home visits ─────────────

def _norm_username(value: str) -> str:
    return (value or "").strip().lower()


def _profile_row(db: Any, user_id: str) -> Any:
    row = db.query(database.UserProfile).filter_by(user_id=user_id).first()
    if row is None:
        row = database.UserProfile(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def _account_public(db: Any, user_id: str) -> Dict[str, Any] | None:
    acc = db.query(database.Account).filter_by(id=user_id, is_active=True).first()
    if not acc:
        return None
    prof = db.query(database.UserProfile).filter_by(user_id=user_id).first()
    avatar = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    friends_count = db.query(database.Friendship).filter(
        (database.Friendship.user_a_id == user_id) | (database.Friendship.user_b_id == user_id)
    ).count()
    # The email is private: never let it surface as a public handle or display name,
    # even for legacy rows that stored it in ``username``.
    email = (acc.email or "").strip().lower()
    raw_username = (acc.username or "").strip()
    public_username = "" if (not raw_username or "@" in raw_username or raw_username.lower() == email) else raw_username
    display_name = (
        (prof.display_name if prof and prof.display_name else "")
        or (acc.full_name or "")
        or public_username
        or f"Resident {str(acc.id)[:6]}"
    )
    online_visible = bool(prof.is_online_visible) if prof else True
    try:
        is_online = bool(presence.get_presence_hub().is_online(user_id)) if online_visible else False
    except Exception as e:
        logger.warning("Failed to check presence online status for user %s: %s", user_id, e, exc_info=True)
        is_online = False
    return {
        "user_id": acc.id,
        "username": public_username,
        "display_name": display_name,
        "email": None,  # never expose email publicly
        "bio": (prof.bio if prof else "") or "",
        "status": (prof.status if prof else "") or "",
        "profile_photo_url": (prof.profile_photo_url if prof else None),
        "interests": list((prof.interests if prof and prof.interests else []) or []),
        "friends_count": int(friends_count),
        "home_visit_policy": (prof.home_visit_policy if prof else "friends") or "friends",
        "show_in_discovery": bool(prof.show_in_discovery) if prof else True,
        "allow_friend_requests": bool(prof.allow_friend_requests) if prof else True,
        "is_online_visible": online_visible,
        "is_online": is_online,
        "is_admin": _is_admin_user(acc.id),
        "avatar": {
            "avatar_type": (avatar.avatar_type if avatar else "human"),
            "primary_color": (avatar.primary_color if avatar else "#6c5ce7"),
            "secondary_color": (avatar.secondary_color if avatar else "#a29bfe"),
            "generation_status": (avatar.generation_status if avatar else "none"),
        } if avatar else {"avatar_type": "human", "primary_color": "#6c5ce7", "secondary_color": "#a29bfe", "generation_status": "none"},
    }


def _is_blocked(db: Any, a: str, b: str) -> bool:
    return db.query(database.UserBlock).filter(
        ((database.UserBlock.blocker_id == a) & (database.UserBlock.blocked_id == b)) |
        ((database.UserBlock.blocker_id == b) & (database.UserBlock.blocked_id == a))
    ).first() is not None


def _is_muted(db: Any, muter_id: str, muted_id: str, scope: str = "all") -> bool:
    q = db.query(database.UserMute).filter_by(muter_id=muter_id, muted_id=muted_id)
    if scope != "all":
        q = q.filter(database.UserMute.scope.in_([scope, "all"]))
    return q.first() is not None


def _are_friends(db: Any, a: str, b: str) -> bool:
    ua, ub = (a, b) if a < b else (b, a)
    return db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first() is not None


def _create_notification(db: Any, user_id: str, kind: str, title: str, body: str = "", payload: Dict[str, Any] | None = None) -> None:
    db.add(database.Notification(user_id=user_id, kind=kind, title=title, body=body or "", payload=payload or {}))


def _home_visit_allowed(db: Any, host_user_id: str, visitor_user_id: str, *, has_accepted_invite: bool = False) -> bool:
    if host_user_id == visitor_user_id:
        return True
    # An explicit standing grant from the host outranks a policy default;
    # callers check blocks before asking.
    if home_access.visit_granted(db, host_user_id, visitor_user_id):
        return True
    prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
    policy = (prof.home_visit_policy if prof else "friends") or "friends"
    if policy == "private":
        return False
    if policy == "public":
        return True
    if policy == "invite":
        return has_accepted_invite
    # friends
    return _are_friends(db, host_user_id, visitor_user_id)

class VisitContext:
    __slots__ = ("host_user_id", "role", "session_id", "visitor_user_id")
    def __init__(self, host_user_id: str, visitor_user_id: str, session_id: str = "", role: str = "visitor"):
        self.host_user_id = host_user_id
        self.visitor_user_id = visitor_user_id
        self.session_id = session_id
        self.role = role or "visitor"

    @property
    def can_edit(self) -> bool:
        """Collaborators may modify the host's home (furniture); plain visitors may not."""
        return self.role == "collaborator"

    @property
    def can_moderate(self) -> bool:
        """Moderators may end other visitors' sessions in the host's home."""
        return self.role == "moderator"


def _active_home_visit_session(db: Any, host_user_id: str, visitor_user_id: str):
    row = db.query(database.HomeVisitSession).filter(
        database.HomeVisitSession.host_user_id == host_user_id,
        database.HomeVisitSession.visitor_user_id == visitor_user_id,
        database.HomeVisitSession.status == "active",
    ).order_by(database.HomeVisitSession.id.desc()).first()
    if row is not None and getattr(row, "expires_at", None) is not None:
        expires_at = row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < datetime.now(timezone.utc):
            row.status = "expired"
            db.flush()
            return None
    return row


def get_visit_context(request: Request, auth_user_id: str, db: Any = None) -> VisitContext | None:
    """Validate X-Visit-Host-Id against an active session / permitted policy.

    Returns a VisitContext only when the authenticated user is allowed to view the
    host home. Mutations must still reject any non-None context. This is checked on
    every request so revocation takes effect immediately.
    """
    host = (request.headers.get("X-Visit-Host-Id") or "").strip()
    if not host or host == auth_user_id:
        return None
    owns = db is None
    if owns:
        db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host) or _is_blocked(db, host, auth_user_id):
            raise HTTPException(status_code=403, detail="Access denied")
        sess = _active_home_visit_session(db, host, auth_user_id)
        grant_role = home_access.grant_role(db, host, auth_user_id)
        if sess is not None or grant_role:
            role = home_access.effective_role(
                db, host, auth_user_id,
                session_role=str(getattr(sess, "role", "") or "") if sess is not None else None,
            )
            return VisitContext(
                host_user_id=host, visitor_user_id=auth_user_id,
                session_id=sess.session_id if sess is not None else "",
                role=role or "visitor",
            )
        prof = db.query(database.UserProfile).filter_by(user_id=host).first()
        policy = (prof.home_visit_policy if prof else "friends") or "friends"
        # Invite-accepted is not enough; invite policy requires an active session.
        if policy == "invite":
            raise HTTPException(status_code=403, detail="An active home visit session is required")
        if _home_visit_allowed(db, host, auth_user_id, has_accepted_invite=False):
            return VisitContext(host_user_id=host, visitor_user_id=auth_user_id, session_id="")
        raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
    finally:
        if owns:
            db.close()


def _require_visit_context(request: Request, auth_user_id: str) -> str | None:
    ctx = get_visit_context(request, auth_user_id)
    return ctx.host_user_id if ctx else None


def _resolve_home_owner(request: Request, auth_user_id: str) -> tuple[str, VisitContext | None]:
    ctx = get_visit_context(request, auth_user_id)
    if ctx is None:
        return auth_user_id, None
    return ctx.host_user_id, ctx



# ── Social: profiles, friends, blocks, notifications, home visits ─────────────

@router.get("/api/social/profile/me", tags=["social"], summary="Get my social profile")
@router.get("/api/social/me/profile", tags=["social"], summary="Get my social profile (legacy)")
def social_my_profile(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        prof = _profile_row(db, auth_user_id)
        acc = db.query(database.Account).filter_by(id=auth_user_id).first()
        payload = _account_public(db, auth_user_id) or {"user_id": auth_user_id}
        payload["username"] = (acc.username if acc else "") or ""
        payload["email"] = (acc.email if acc else None)
        payload["profile"] = {
            "display_name": prof.display_name,
            "bio": prof.bio,
            "status": prof.status,
            "profile_photo_url": prof.profile_photo_url,
            "is_online_visible": prof.is_online_visible,
            "allow_friend_requests": prof.allow_friend_requests,
            "allow_invites": prof.allow_invites,
            "show_in_discovery": prof.show_in_discovery,
            "home_visit_policy": prof.home_visit_policy,
            "interests": prof.interests or [],
        }
        payload["reputation"] = reputation.reputation_summary(db, auth_user_id)
        return payload
    finally:
        db.close()


@router.put("/api/social/me/profile", tags=["social"], summary="Update my social profile")
def social_update_profile(body: ProfileUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        prof = _profile_row(db, auth_user_id)
        if body.display_name is not None:
            prof.display_name = body.display_name.strip()[:80]
        if body.bio is not None:
            prof.bio = body.bio.strip()[:500]
        if body.status is not None:
            prof.status = body.status.strip()[:160]
        if body.profile_photo_url is not None:
            prof.profile_photo_url = body.profile_photo_url.strip()[:4000] or None
        if body.is_online_visible is not None:
            prof.is_online_visible = body.is_online_visible
        if body.allow_friend_requests is not None:
            prof.allow_friend_requests = body.allow_friend_requests
        if body.allow_invites is not None:
            prof.allow_invites = body.allow_invites
        if body.show_in_discovery is not None:
            prof.show_in_discovery = body.show_in_discovery
        if body.home_visit_policy is not None:
            prof.home_visit_policy = body.home_visit_policy
        if body.interests is not None:
            prof.interests = [str(i).strip()[:40] for i in body.interests if str(i).strip()][:30]
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update profile: {str(e)[:120]}") from e
    finally:
        db.close()


@router.get("/api/social/search", tags=["social"], summary="Search users by username or display name (compat)")
@router.get("/api/social/users/search", tags=["social"], summary="Search users by username or display name")
def social_search_users(q: str = Query(..., min_length=1, max_length=64), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        term = q.strip().lower()
        if not term:
            return {"users": []}
        # Search by username
        accs = db.query(database.Account).filter(database.Account.is_active.is_(True)).all()
        results = []
        for acc in accs:
            if acc.id == auth_user_id:
                continue
            uname = (acc.username or "").lower()
            prof = db.query(database.UserProfile).filter_by(user_id=acc.id).first()
            dname = (prof.display_name if prof and prof.display_name else (acc.full_name or "")).lower()
            if term in uname or term in dname:
                if _is_blocked(db, auth_user_id, acc.id):
                    continue
                if prof and not prof.show_in_discovery:
                    continue
                pub = _account_public(db, acc.id)
                if pub:
                    results.append(pub)
            if len(results) >= 20:
                break
        return {"users": results}
    finally:
        db.close()


@router.get("/api/social/users/{user_id}", tags=["social"], summary="Public profile by user id")
def social_get_user(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, user_id):
            raise HTTPException(status_code=404, detail="User not found")
        pub = _account_public(db, user_id)
        if not pub:
            raise HTTPException(status_code=404, detail="User not found")
        pub["is_friend"] = _are_friends(db, auth_user_id, user_id)
        # friendship status
        fr = db.query(database.FriendRequest).filter(
            ((database.FriendRequest.sender_id == auth_user_id) & (database.FriendRequest.receiver_id == user_id)) |
            ((database.FriendRequest.sender_id == user_id) & (database.FriendRequest.receiver_id == auth_user_id))
        ).order_by(database.FriendRequest.id.desc()).first()
        pub["friend_request_status"] = fr.status if fr else None
        pub["friend_request_direction"] = ("outgoing" if fr and fr.sender_id == auth_user_id else "incoming") if fr else None
        pub["reputation"] = reputation.reputation_summary(db, user_id)
        pub["relationship"] = player_relationships.relationship_summary(db, auth_user_id, user_id)
        return pub
    finally:
        db.close()


@router.get("/api/social/friends", tags=["social"], summary="List my friends")
def social_list_friends(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.Friendship).filter(
            (database.Friendship.user_a_id == auth_user_id) | (database.Friendship.user_b_id == auth_user_id)
        ).all()
        friends = []
        for r in rows:
            other = r.user_b_id if r.user_a_id == auth_user_id else r.user_a_id
            pub = _account_public(db, other)
            if pub:
                pub["friendship_id"] = r.id
                pub["relationship"] = player_relationships.relationship_summary(db, auth_user_id, other)
                friends.append(pub)
        return {"friends": friends}
    finally:
        db.close()


@router.get("/api/social/suggestions", tags=["social"], summary="Get friend suggestions for the current user")
def social_list_suggestions(limit: int = Query(default=10, ge=1, le=50), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Get users who have sent friend requests but aren't yet mutual friends
        requested = db.query(database.FriendRequest).filter(
            database.FriendRequest.receiver_id == auth_user_id,
            database.FriendRequest.status == "pending"
        ).all()
        requested_senders = set(r.sender_id for r in requested)

        # Get users who received requests from auth_user but not yet accepted
        sent_requests = db.query(database.FriendRequest).filter(
            database.FriendRequest.sender_id == auth_user_id,
            database.FriendRequest.status == "pending"
        ).all()
        sent_receivers = set(r.receiver_id for r in sent_requests)

        # Get users already friends
        existing_friends = set()
        rows = db.query(database.Friendship).filter(
            (database.Friendship.user_a_id == auth_user_id) | (database.Friendship.user_b_id == auth_user_id)
        ).all()
        for r in rows:
            other = r.user_b_id if r.user_a_id == auth_user_id else r.user_a_id
            existing_friends.add(other)

        # Build suggestions: users who have mutual connection or sent request
        # Exclude already friends, self, and pending request participants
        all_users = db.query(database.Account).filter(database.Account.is_active.is_(True)).all()
        suggestions = []
        for user in all_users:
            user_id = user.id
            if user_id == auth_user_id:
                continue
            if user_id in existing_friends:
                continue
            if user_id in requested_senders or user_id in sent_receivers:
                continue
            # Check if they have mutual friends with anyone already known
            # Simple approach: just include active users not already connected
            pub = _account_public(db, user_id)
            if pub:
                suggestions.append(pub)
            if len(suggestions) >= limit:
                break

        return {"suggestions": suggestions}
    finally:
        db.close()


@router.post("/api/social/friends/request", tags=["social"], summary="Send a friend request (compat)")
@router.post("/api/social/friend-requests", tags=["social"], summary="Send a friend request")
def social_send_friend_request(body: FriendRequestCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        target_id = (body.user_id or "").strip()
        if not target_id and body.username:
            acc = db.query(database.Account).filter(database.Account.username == _norm_username(body.username)).first()
            target_id = acc.id if acc else ""
        if not target_id:
            raise HTTPException(status_code=404, detail="User not found")
        if target_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot friend yourself")
        if _is_blocked(db, auth_user_id, target_id):
            raise HTTPException(status_code=403, detail="Cannot send request due to block")
        target_acc = db.query(database.Account).filter_by(id=target_id, is_active=True).first()
        if not target_acc:
            raise HTTPException(status_code=404, detail="User not found")
        tprof = db.query(database.UserProfile).filter_by(user_id=target_id).first()
        if tprof and not tprof.allow_friend_requests:
            raise HTTPException(status_code=403, detail="User does not accept friend requests")
        if _are_friends(db, auth_user_id, target_id):
            raise HTTPException(status_code=409, detail="Already friends")
        # existing request?
        existing = db.query(database.FriendRequest).filter(
            ((database.FriendRequest.sender_id == auth_user_id) & (database.FriendRequest.receiver_id == target_id)) |
            ((database.FriendRequest.sender_id == target_id) & (database.FriendRequest.receiver_id == auth_user_id))
        ).order_by(database.FriendRequest.id.desc()).first()
        if existing and existing.status == "pending":
            raise HTTPException(status_code=409, detail="Friend request already pending")
        fr = database.FriendRequest(sender_id=auth_user_id, receiver_id=target_id, status="pending", message=(body.message or "")[:240])
        db.add(fr)
        db.flush()
        _create_notification(db, target_id, "friend_request", "New friend request", body.message or "", {"request_id": fr.id, "sender_id": auth_user_id})
        db.commit()
        return {"success": True, "request_id": fr.id, "status": "pending"}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to send request: {str(e)[:120]}") from e
    finally:
        db.close()


@router.get("/api/social/friend-requests", tags=["social"], summary="List friend requests (incoming/outgoing)")
def social_list_friend_requests(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        incoming = db.query(database.FriendRequest).filter_by(receiver_id=auth_user_id, status="pending").order_by(database.FriendRequest.id.desc()).all()
        outgoing = db.query(database.FriendRequest).filter_by(sender_id=auth_user_id, status="pending").order_by(database.FriendRequest.id.desc()).all()
        def pack(fr):
            other_id = fr.sender_id if fr.receiver_id == auth_user_id else fr.receiver_id
            pub = _account_public(db, other_id) or {"user_id": other_id, "username": "", "display_name": other_id}
            return {"id": fr.id, "sender_id": fr.sender_id, "receiver_id": fr.receiver_id, "message": fr.message, "created_at": fr.created_at.isoformat() if fr.created_at else None, "user": pub}
        return {"incoming": [pack(fr) for fr in incoming], "outgoing": [pack(fr) for fr in outgoing]}
    finally:
        db.close()


@router.post("/api/social/friends/request/{request_id}/accept", tags=["social"], summary="Accept a friend request (compat)")
def social_accept_friend_request_path(request_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return social_accept_friend_request(FriendRequestActionBody(request_id=request_id), auth_user_id)

@router.post("/api/social/friend-requests/accept", tags=["social"], summary="Accept a friend request")
def social_accept_friend_request(body: FriendRequestActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        fr = db.query(database.FriendRequest).filter_by(id=body.request_id, receiver_id=auth_user_id, status="pending").first()
        if not fr:
            raise HTTPException(status_code=404, detail="Friend request not found")
        if _is_blocked(db, auth_user_id, fr.sender_id):
            raise HTTPException(status_code=403, detail="Blocked")
        fr.status = "accepted"
        ua, ub = (fr.sender_id, fr.receiver_id) if fr.sender_id < fr.receiver_id else (fr.receiver_id, fr.sender_id)
        exists = db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first()
        if not exists:
            db.add(database.Friendship(user_a_id=ua, user_b_id=ub))
        _create_notification(db, fr.sender_id, "friend_request_accepted", "Friend request accepted", "", {"user_id": auth_user_id})
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to accept: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/api/social/friends/request/{request_id}/decline", tags=["social"], summary="Decline a friend request (compat)")
def social_decline_friend_request_path(request_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return social_decline_friend_request(FriendRequestActionBody(request_id=request_id), auth_user_id)

@router.post("/api/social/friend-requests/decline", tags=["social"], summary="Decline a friend request")
def social_decline_friend_request(body: FriendRequestActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        fr = db.query(database.FriendRequest).filter_by(id=body.request_id, receiver_id=auth_user_id, status="pending").first()
        if not fr:
            raise HTTPException(status_code=404, detail="Friend request not found")
        fr.status = "declined"
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/social/friends/request/{request_id}/cancel", tags=["social"], summary="Cancel an outgoing friend request (compat)")
def social_cancel_friend_request_path(request_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return social_cancel_friend_request(FriendRequestActionBody(request_id=request_id), auth_user_id)

@router.post("/api/social/friend-requests/cancel", tags=["social"], summary="Cancel an outgoing friend request")
def social_cancel_friend_request(body: FriendRequestActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        fr = db.query(database.FriendRequest).filter_by(id=body.request_id, sender_id=auth_user_id, status="pending").first()
        if not fr:
            raise HTTPException(status_code=404, detail="Friend request not found")
        fr.status = "cancelled"
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.delete("/api/social/friends/{user_id}", tags=["social"], summary="Remove a friend")
def social_remove_friend(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        ua, ub = (auth_user_id, user_id) if auth_user_id < user_id else (user_id, auth_user_id)
        frd = db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first()
        if not frd:
            raise HTTPException(status_code=404, detail="Friendship not found")
        db.delete(frd)
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/social/block", tags=["social"], summary="Block a user")
def social_block_user(body: BlockUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if body.user_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Cannot block yourself")
    db = database.get_db_session()
    try:
        exists = db.query(database.UserBlock).filter_by(blocker_id=auth_user_id, blocked_id=body.user_id).first()
        if not exists:
            db.add(database.UserBlock(blocker_id=auth_user_id, blocked_id=body.user_id))
        # remove friendship if any
        ua, ub = (auth_user_id, body.user_id) if auth_user_id < body.user_id else (body.user_id, auth_user_id)
        frd = db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first()
        if frd:
            db.delete(frd)
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to block: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/api/social/unblock", tags=["social"], summary="Unblock a user")
def social_unblock_user(body: BlockUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.UserBlock).filter_by(blocker_id=auth_user_id, blocked_id=body.user_id).first()
        if row:
            db.delete(row)
            db.commit()
        return {"success": True}
    finally:
        db.close()


@router.get("/api/social/blocks", tags=["social"], summary="List blocked users")
def social_list_blocks(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.UserBlock).filter_by(blocker_id=auth_user_id).all()
        users = []
        for r in rows:
            pub = _account_public(db, r.blocked_id)
            if pub:
                users.append(pub)
        return {"blocked": users}
    finally:
        db.close()


@router.post("/api/social/mute", tags=["social"], summary="Mute a user")
def social_mute_user(body: MuteUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if body.user_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Cannot mute yourself")
    db = database.get_db_session()
    try:
        exists = db.query(database.UserMute).filter_by(muter_id=auth_user_id, muted_id=body.user_id, scope=body.scope).first()
        if not exists:
            db.add(database.UserMute(muter_id=auth_user_id, muted_id=body.user_id, scope=body.scope))
            db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to mute: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/api/social/unmute", tags=["social"], summary="Unmute a user")
def social_unmute_user(body: MuteUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.UserMute).filter_by(muter_id=auth_user_id, muted_id=body.user_id, scope=body.scope).first()
        if row:
            db.delete(row)
            db.commit()
        return {"success": True}
    finally:
        db.close()


@router.get("/api/social/mutes", tags=["social"], summary="List muted users")
def social_list_mutes(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.UserMute).filter_by(muter_id=auth_user_id).all()
        out = []
        for r in rows:
            pub = _account_public(db, r.muted_id) or {"user_id": r.muted_id}
            pub["scope"] = r.scope
            out.append(pub)
        return {"muted": out}
    finally:
        db.close()


@router.post("/api/social/report", tags=["social"], summary="Report a user for moderation review")
@limiter.limit("5/minute")
def social_report_user(
    request: Request,
    response: Response,
    body: ReportUserBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if body.target_user_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Cannot report yourself")
    db = database.get_db_session()
    try:
        target = db.query(database.Account).filter_by(id=body.target_user_id, is_active=True).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        report = database.UserReport(
            report_id=uuid.uuid4().hex,
            reporter_id=auth_user_id,
            target_user_id=body.target_user_id,
            category=body.category,
            reason=(body.reason or "").strip()[:1000],
            context=dict(body.context or {}),
            status="open",
        )
        db.add(report)
        db.commit()
        return {"success": True, "report_id": report.report_id, "status": report.status}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to submit report: {str(e)[:120]}") from e
    finally:
        db.close()


@router.get("/api/moderation/reports", tags=["moderation"], summary="List moderation reports (admin)")
def moderation_list_reports(status: str | None = Query(default=None), limit: int = Query(default=50, ge=1, le=200), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        q = db.query(database.UserReport)
        if status:
            q = q.filter_by(status=status)
        rows = q.order_by(database.UserReport.id.desc()).limit(limit).all()
        return {"reports": [{
            "report_id": r.report_id,
            "reporter": _account_public(db, r.reporter_id) or {"user_id": r.reporter_id},
            "target": _account_public(db, r.target_user_id) or {"user_id": r.target_user_id},
            "category": r.category,
            "reason": r.reason,
            "context": r.context or {},
            "status": r.status,
            "resolution_note": r.resolution_note,
            "resolved_by": r.resolved_by,
            "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows]}
    finally:
        db.close()


@router.post("/api/moderation/reports/{report_id}/resolve", tags=["moderation"], summary="Resolve a moderation report (admin)")
def moderation_resolve_report(report_id: str, body: ReportResolveBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        row = db.query(database.UserReport).filter_by(report_id=report_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Report not found")
        row.status = body.status
        row.resolution_note = (body.resolution_note or "")[:1000]
        row.resolved_by = auth_user_id
        row.resolved_at = datetime.now(timezone.utc) if body.status in ("resolved", "dismissed") else None
        db.commit()
        return {"success": True, "report_id": row.report_id, "status": row.status}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/api/social/notifications", tags=["social"], summary="List notifications")
def social_list_notifications(unread_only: bool = False, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        q = db.query(database.Notification).filter_by(user_id=auth_user_id)
        if unread_only:
            q = q.filter(database.Notification.read_at == None)  # noqa: E711
        rows = q.order_by(database.Notification.id.desc()).limit(100).all()
        return {"notifications": [{
            "id": r.id, "kind": r.kind, "title": r.title, "body": r.body, "payload": r.payload or {},
            "read_at": r.read_at.isoformat() if r.read_at else None, "created_at": r.created_at.isoformat() if r.created_at else None
        } for r in rows]}
    finally:
        db.close()


@router.post("/api/social/notifications/{nid}/read", tags=["social"], summary="Mark notification read")
def social_mark_notification_read(nid: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.Notification).filter_by(id=nid, user_id=auth_user_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found")
        if not row.read_at:
            row.read_at = datetime.now(timezone.utc)
            db.commit()
        return {"success": True}
    finally:
        db.close()


# ── Home visit invites/sessions ───────────────────────────────────────────

@router.post("/api/social/home-invites", tags=["social"], summary="Invite a friend to my home")
def social_create_home_invite(body: InviteCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if body.invitee_user_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot invite yourself")
        if _is_blocked(db, auth_user_id, body.invitee_user_id):
            raise HTTPException(status_code=403, detail="Blocked")
        if not _are_friends(db, auth_user_id, body.invitee_user_id):
            raise HTTPException(status_code=403, detail="Only friends can be invited (or adjust home policy)")
        invitee_acc = db.query(database.Account).filter_by(id=body.invitee_user_id, is_active=True).first()
        if not invitee_acc:
            raise HTTPException(status_code=404, detail="User not found")
        prof = _profile_row(db, auth_user_id)
        if not prof.allow_invites:
            raise HTTPException(status_code=403, detail="Invites are disabled for your account")
        expires = datetime.now(timezone.utc) + timedelta(minutes=body.expires_in_minutes)
        inv = database.HomeVisitInvite(
            invite_id=uuid.uuid4().hex,
            host_user_id=auth_user_id,
            invitee_user_id=body.invitee_user_id,
            status="pending",
            role=body.role or "visitor",
            expires_at=expires,
        )
        db.add(inv)
        db.flush()
        _create_notification(db, body.invitee_user_id, "home_invite", "Home visit invite", "A friend invited you to visit their home.", {"invite_id": inv.invite_id, "host_user_id": auth_user_id})
        db.commit()
        _advance_story_for_activity(auth_user_id, "social", text="friend-invite")
        return {"success": True, "invite_id": inv.invite_id, "expires_at": expires.isoformat(), "role": inv.role}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create invite: {str(e)[:120]}") from e
    finally:
        db.close()


@router.get("/api/social/home-invites", tags=["social"], summary="List home invites (incoming/outgoing)")
def social_list_home_invites(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        incoming = db.query(database.HomeVisitInvite).filter_by(invitee_user_id=auth_user_id).order_by(database.HomeVisitInvite.id.desc()).limit(50).all()
        outgoing = db.query(database.HomeVisitInvite).filter_by(host_user_id=auth_user_id).order_by(database.HomeVisitInvite.id.desc()).limit(50).all()
        def pack(inv):
            other_id = inv.host_user_id if inv.invitee_user_id == auth_user_id else inv.invitee_user_id
            pub = _account_public(db, other_id) or {"user_id": other_id, "username": "", "display_name": other_id}
            return {
                "invite_id": inv.invite_id, "host_user_id": inv.host_user_id, "invitee_user_id": inv.invitee_user_id,
                "status": inv.status, "role": getattr(inv, "role", None) or "visitor",
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
                "created_at": inv.created_at.isoformat() if inv.created_at else None, "user": pub,
            }
        return {"incoming": [pack(i) for i in incoming], "outgoing": [pack(i) for i in outgoing]}
    finally:
        db.close()


@router.post("/api/social/home-invites/accept", tags=["social"], summary="Accept a home visit invite and start a session")
def social_accept_home_invite(body: InviteActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        inv = db.query(database.HomeVisitInvite).filter_by(invite_id=body.invite_id, invitee_user_id=auth_user_id, status="pending").first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invite not found")
        now = datetime.now(timezone.utc)
        expires_at = inv.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at is not None and expires_at < now:
            inv.status = "expired"
            db.commit()
            raise HTTPException(status_code=410, detail="Invite expired")
        if _is_blocked(db, auth_user_id, inv.host_user_id):
            raise HTTPException(status_code=403, detail="Blocked")
        inv.status = "accepted"
        session_expires_at = now + timedelta(hours=4)
        session = database.HomeVisitSession(
            session_id=uuid.uuid4().hex,
            invite_id=inv.invite_id,
            host_user_id=inv.host_user_id,
            visitor_user_id=auth_user_id,
            status="active",
            role=str(getattr(inv, "role", "") or "visitor"),
            expires_at=session_expires_at,
        )
        db.add(session)
        _create_notification(db, inv.host_user_id, "home_invite_accepted", "Home invite accepted", "", {"invite_id": inv.invite_id, "visitor_id": auth_user_id, "session_id": session.session_id})
        db.commit()
        return {
            "success": True, "session_id": session.session_id, "host_user_id": inv.host_user_id,
            "role": session.role, "expires_at": session_expires_at.isoformat(),
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to accept invite: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/api/social/home-invites/decline", tags=["social"], summary="Decline a home visit invite")
def social_decline_home_invite(body: InviteActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        inv = db.query(database.HomeVisitInvite).filter_by(invite_id=body.invite_id, invitee_user_id=auth_user_id, status="pending").first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invite not found")
        inv.status = "declined"
        _create_notification(db, inv.host_user_id, "home_invite_declined", "Home invite declined", "", {"invite_id": inv.invite_id})
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/social/home-invites/cancel", tags=["social"], summary="Cancel an outgoing home invite")
def social_cancel_home_invite(body: InviteActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        inv = db.query(database.HomeVisitInvite).filter_by(invite_id=body.invite_id, host_user_id=auth_user_id, status="pending").first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invite not found")
        inv.status = "cancelled"
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/api/social/home-visits/active", tags=["social"], summary="List active home visit sessions involving me")
def social_active_home_visits(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.HomeVisitSession).filter(
            database.HomeVisitSession.status == "active",
            (database.HomeVisitSession.host_user_id == auth_user_id) | (database.HomeVisitSession.visitor_user_id == auth_user_id),
        ).order_by(database.HomeVisitSession.id.desc()).limit(50).all()
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        out = []
        for r in rows:
            expires_at = getattr(r, "expires_at", None)
            if expires_at is not None:
                aware = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=timezone.utc)
                # Expired rows keep status="active"; listing them as active
                # visits let stale sessions look live to the UI.
                if aware < now:
                    continue
            other_id = r.visitor_user_id if r.host_user_id == auth_user_id else r.host_user_id
            out.append({
                "session_id": r.session_id, "invite_id": r.invite_id,
                "host_user_id": r.host_user_id, "visitor_user_id": r.visitor_user_id,
                "status": r.status, "role": getattr(r, "role", None) or "visitor",
                "expires_at": r.expires_at.isoformat() if getattr(r, "expires_at", None) else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "other_user": _account_public(db, other_id) or {"user_id": other_id, "username": "", "display_name": other_id},
            })
        return {"sessions": out}
    finally:
        db.close()


@router.post("/api/social/home-visits/revoke", tags=["social"], summary="Revoke/end a home visit session (host or visitor)")
async def social_revoke_home_visit(body: HomeVisitRevokeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        sess = db.query(database.HomeVisitSession).filter_by(session_id=body.session_id).first()
        if not sess or sess.status != "active":
            raise HTTPException(status_code=404, detail="Active session not found")
        if sess.host_user_id != auth_user_id and sess.visitor_user_id != auth_user_id:
            # A moderator for this host may end another visitor's session.
            mod = _active_home_visit_session(db, sess.host_user_id, auth_user_id)
            if mod is None or str(getattr(mod, "role", "") or "") != "moderator":
                raise HTTPException(status_code=403, detail="Not allowed")
        sess.status = "revoked"
        sess.ended_at = datetime.now(timezone.utc)
        visitor_id = sess.visitor_user_id
        host_id = sess.host_user_id
        if sess.host_user_id == auth_user_id:
            _create_notification(db, sess.visitor_user_id, "home_visit_revoked", "Home visit ended", "The host ended the visit.", {"session_id": sess.session_id})
        else:
            _create_notification(db, sess.host_user_id, "home_visit_ended", "Visitor left", "The visitor ended the visit.", {"session_id": sess.session_id})
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()
    # Proactively close the visitor's home-presence socket so revocation is immediate.
    try:
        hub = presence.get_presence_hub()
        await hub.close_user(visitor_id, code=1008, scope=f'home:{host_id}')
        await hub.publish_event(
            "force_close", f"home:{host_id}",
            {"type": "force_close", "user_id": visitor_id},
        )
    except Exception as e:
        logger.debug("Error during home visit session close: %s", e, exc_info=True)
    return {"success": True}


@router.post("/api/social/home-visits/revoke-all", tags=["social"], summary="End every active visit to a home (host or moderator)")
async def social_revoke_all_home_visits(body: HomeVisitRevokeAllBody | None = None, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    visitor_ids: list[str] = []
    revoked = 0
    try:
        # Host defaults to the caller; body.host_user_id names the home for a
        # moderator caller (validated against their moderator session below).
        requested_host = (body.host_user_id or "").strip() if body else ""
        if requested_host and requested_host != auth_user_id:
            mod = _active_home_visit_session(db, requested_host, auth_user_id)
            if mod is None or str(getattr(mod, "role", "") or "") != "moderator":
                raise HTTPException(status_code=403, detail="Only the host or a home moderator can end visits")
            target_host = requested_host
        else:
            target_host = auth_user_id
        sessions = db.query(database.HomeVisitSession).filter_by(host_user_id=target_host, status="active").all()
        now = datetime.now(timezone.utc)
        for sess in sessions:
            if sess.visitor_user_id == auth_user_id:
                continue
            sess.status = "revoked"
            sess.ended_at = now
            visitor_ids.append(sess.visitor_user_id)
            _create_notification(db, sess.visitor_user_id, "home_visit_revoked", "Home visit ended", "The host ended the visit.", {"session_id": sess.session_id})
            revoked += 1
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()
    try:
        hub = presence.get_presence_hub()
        for visitor_id in visitor_ids:
            await hub.close_user(visitor_id, code=1008, scope=f'home:{target_host}')
            await hub.publish_event("force_close", f"home:{target_host}", {"type": "force_close", "user_id": visitor_id})
    except Exception:
        logger.warning("unexpected error in %s", "social_revoke_all_home_visits", exc_info=True)
        pass
    return {"success": True, "revoked": revoked, "host_user_id": target_host}


@router.get("/api/social/home-grants", tags=["social"], summary="Standing home-access grants I gave or received")
def social_home_grants(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        data = home_access.list_grants(db, auth_user_id)
        for key, other_key in (("given", "guest_user_id"), ("received", "host_user_id")):
            for entry in data[key]:
                other = entry[other_key]
                entry["user"] = _account_public(db, other) or {"user_id": other, "username": "", "display_name": other}
        return {"success": True, **data, "roles": list(home_access.ROLES)}
    finally:
        db.close()


@router.post("/api/social/home-grants", status_code=201, tags=["social"], summary="Grant standing access to my home")
def social_create_home_grant(body: HomeGrantCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        grant = home_access.grant_access(
            db, auth_user_id, body.user_id,
            role=body.role, note=body.note, commit=False,
        )
        _create_notification(
            db, body.user_id, "home_access_granted", "Home access granted",
            f"You now have {body.role} access to a neighbour's home.",
            {"grant_id": grant["grant_id"], "host_user_id": auth_user_id, "role": body.role},
        )
        db.commit()
        return {"success": True, "grant": grant}
    except home_access.HomeAccessError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        db.close()


@router.delete("/api/social/home-grants/{grant_id}", tags=["social"], summary="Revoke a standing home-access grant")
def social_revoke_home_grant(grant_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        grant = home_access.revoke_access(db, auth_user_id, grant_id, commit=False)
        other = grant["guest_user_id"] if grant["host_user_id"] == auth_user_id else grant["host_user_id"]
        if grant["status"] == "revoked":
            _create_notification(
                db, other, "home_access_revoked", "Home access revoked",
                "A standing home-access grant was revoked.",
                {"grant_id": grant["grant_id"], "host_user_id": grant["host_user_id"]},
            )
        db.commit()
        return {"success": True, "grant": grant}
    except home_access.HomeAccessError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        db.close()


@router.get("/api/social/home-access/{host_user_id}", tags=["social"], summary="Check if I can access a host's home")
def social_home_access(host_user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host_user_id):
            return {"allowed": False, "reason": "blocked"}
        has_active = _active_home_visit_session(db, host_user_id, auth_user_id) is not None
        grant_role = home_access.grant_role(db, host_user_id, auth_user_id)
        prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
        policy = (prof.home_visit_policy if prof else "friends") or "friends"
        # Accepted invite is not enough when policy is invite-only; a standing
        # grant is the host's explicit permission and does count.
        allowed = host_user_id == auth_user_id or bool(grant_role) or (has_active if policy == "invite" else _home_visit_allowed(db, host_user_id, auth_user_id, has_accepted_invite=has_active))
        return {"allowed": allowed, "policy": policy, "has_active_session": has_active, "has_access_grant": bool(grant_role), "grant_role": grant_role}
    finally:
        db.close()


@router.get("/api/social/activities/recent", tags=["social"], summary="Recent completed shared activities")
def social_recent_shared_activities(limit: int = Query(default=10, ge=1, le=50), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.ActivityEvents).filter(
            database.ActivityEvents.user_id == auth_user_id,
            database.ActivityEvents.kind == "shared_activity_completed",
        ).order_by(database.ActivityEvents.id.desc()).limit(limit).all()
        activities = []
        for row in rows:
            detail = row.detail if isinstance(row.detail, dict) else {}
            activities.append({
                "event_id": row.event_id,
                "activity_id": detail.get("activity_id"),
                "kind": detail.get("kind"),
                "participants": detail.get("participants") if isinstance(detail.get("participants"), list) else [],
                "completed_at": row.created_at.isoformat() if row.created_at else None,
            })
        return {"activities": activities}
    finally:
        db.close()


