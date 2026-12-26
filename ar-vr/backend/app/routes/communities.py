"""Communities + careers endpoints (extracted from main.py)."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import careers, communities, database
from ..auth import get_current_user
from ..gateway_helpers import _advance_story_for_activity
from ..schemas import (
    CareerStartBody,
    CommunityCreateBody,
    CommunityEventCreateBody,
    CommunityInviteBody,
    CommunityMemberDecisionBody,
    CommunityPostBody,
    CommunityRoleBody,
    CommunityUpdateBody,
)

router = APIRouter()


# ── Communities ───────────────────────────────────────────────────────────────

@router.get("/api/communities", tags=["communities"], summary="Discover communities and list yours")
def communities_list(
    query: Optional[str] = None,
    category: Optional[str] = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.list_communities(db, auth_user_id, query=query, category=category)
    finally:
        db.close()


@router.post("/api/communities", status_code=201, tags=["communities"], summary="Create a community")
def communities_create(body: CommunityCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.create(
            db, auth_user_id,
            name=body.name, description=body.description, category=body.category,
            visibility=body.visibility, color=body.color or "#7fbfa8", rules=body.rules,
        )
    finally:
        db.close()


@router.get("/api/communities/{community_id}", tags=["communities"], summary="Community detail")
def communities_detail(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.get_detail(db, auth_user_id, community_id)
    finally:
        db.close()


@router.put("/api/communities/{community_id}", tags=["communities"], summary="Update a community you moderate")
def communities_update(community_id: str, body: CommunityUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.update(
            db, auth_user_id, community_id,
            name=body.name, description=body.description, visibility=body.visibility,
            category=body.category, color=body.color, rules=body.rules,
        )
    finally:
        db.close()


@router.delete("/api/communities/{community_id}", tags=["communities"], summary="Disband a community you own")
def communities_disband(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.disband(db, auth_user_id, community_id)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/join", tags=["communities"], summary="Join or request to join")
def communities_join(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.join(db, auth_user_id, community_id)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/leave", tags=["communities"], summary="Leave a community")
def communities_leave(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.leave(db, auth_user_id, community_id)
    finally:
        db.close()


@router.get("/api/communities/{community_id}/members", tags=["communities"], summary="Member list (members only)")
def communities_members(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.list_members(db, auth_user_id, community_id)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/invite", tags=["communities"], summary="Invite a user")
def communities_invite(community_id: str, body: CommunityInviteBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.invite(db, auth_user_id, community_id, body.user_id)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/members/{target_user_id}/decide", tags=["communities"], summary="Approve, reject or ban")
def communities_decide(community_id: str, target_user_id: str, body: CommunityMemberDecisionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.decide(db, auth_user_id, community_id, target_user_id, body.action)
    finally:
        db.close()


@router.delete("/api/communities/{community_id}/members/{target_user_id}", tags=["communities"], summary="Remove a member")
def communities_kick(community_id: str, target_user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.kick(db, auth_user_id, community_id, target_user_id)
    finally:
        db.close()


@router.put("/api/communities/{community_id}/members/{target_user_id}/role", tags=["communities"], summary="Set a member role (owner)")
def communities_set_role(community_id: str, target_user_id: str, body: CommunityRoleBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.set_role(db, auth_user_id, community_id, target_user_id, body.role)
    finally:
        db.close()


@router.get("/api/communities/{community_id}/posts", tags=["communities"], summary="Read the community wall (members)")
def communities_posts(community_id: str, limit: int = 40, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.list_posts(db, auth_user_id, community_id, limit)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/posts", status_code=201, tags=["communities"], summary="Post to the community wall (members)")
def communities_post(community_id: str, body: CommunityPostBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = communities.create_post(db, auth_user_id, community_id, body.body)
        _advance_story_for_activity(auth_user_id, "social", text="community-wall")
        return result
    finally:
        db.close()


@router.delete("/api/communities/{community_id}/posts/{post_id}", tags=["communities"], summary="Delete a post (author or moderator)")
def communities_delete_post(community_id: str, post_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.delete_post(db, auth_user_id, community_id, post_id)
    finally:
        db.close()


@router.get("/api/communities/{community_id}/progress", tags=["communities"], summary="Community level and activity progress")
def communities_progress(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.community_progress(db, community_id, auth_user_id)
    finally:
        db.close()


@router.get("/api/communities/{community_id}/events", tags=["communities"], summary="List community events (members)")
def communities_events(community_id: str, limit: int = 50, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.list_events(db, auth_user_id, community_id, limit)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/events", status_code=201, tags=["communities"], summary="Create a community event (owner/moderator)")
def communities_create_event(community_id: str, body: CommunityEventCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.create_event(
            db, auth_user_id, community_id,
            title=body.title, description=body.description, kind=body.kind,
            start_at=body.start_at, end_at=body.end_at,
            location_id=body.location_id, max_participants=body.max_participants,
        )
    finally:
        db.close()


@router.post("/api/communities/{community_id}/events/{event_id}/join", tags=["communities"], summary="Join a community event")
def communities_join_event(community_id: str, event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.join_event(db, auth_user_id, community_id, event_id)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/events/{event_id}/leave", tags=["communities"], summary="Leave a community event")
def communities_leave_event(community_id: str, event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.leave_event(db, auth_user_id, community_id, event_id)
    finally:
        db.close()


@router.delete("/api/communities/{community_id}/events/{event_id}", tags=["communities"], summary="Cancel a community event (owner/moderator)")
def communities_cancel_event(community_id: str, event_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.cancel_event(db, auth_user_id, community_id, event_id)
    finally:
        db.close()


class CommunityProjectCreateBody(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)
    goal_points: int = Field(default=100, ge=10, le=10000)


class CommunityProjectContributeBody(BaseModel):
    points: int = Field(default=10, ge=1, le=250)


class CommunityProposalCreateBody(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)
    kind: str = Field(default="rule")


class CommunityProposalVoteBody(BaseModel):
    vote: str


@router.get("/api/communities/{community_id}/projects", tags=["communities"], summary="List collaborative community projects")
def communities_projects(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.list_projects(db, auth_user_id, community_id)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/projects", status_code=201, tags=["communities"], summary="Start a collaborative community project")
def communities_create_project(community_id: str, body: CommunityProjectCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.create_project(
            db, auth_user_id, community_id,
            title=body.title, description=body.description, goal_points=body.goal_points,
        )
    finally:
        db.close()


@router.post("/api/communities/{community_id}/projects/{project_id}/contribute", tags=["communities"], summary="Contribute to a community project")
def communities_contribute_project(
    community_id: str,
    project_id: str,
    body: CommunityProjectContributeBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.contribute_project(db, auth_user_id, community_id, project_id, points=body.points)
    finally:
        db.close()


@router.get("/api/communities/{community_id}/proposals", tags=["communities"], summary="List community governance proposals")
def communities_proposals(community_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.list_proposals(db, auth_user_id, community_id)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/proposals", status_code=201, tags=["communities"], summary="Create a governance proposal")
def communities_create_proposal(community_id: str, body: CommunityProposalCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.create_proposal(
            db, auth_user_id, community_id,
            title=body.title, description=body.description, kind=body.kind,
        )
    finally:
        db.close()


@router.post("/api/communities/{community_id}/proposals/{proposal_id}/vote", tags=["communities"], summary="Vote on a governance proposal")
def communities_vote_proposal(
    community_id: str,
    proposal_id: str,
    body: CommunityProposalVoteBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.vote_proposal(db, auth_user_id, community_id, proposal_id, vote=body.vote)
    finally:
        db.close()


@router.post("/api/communities/{community_id}/proposals/{proposal_id}/resolve", tags=["communities"], summary="Resolve a governance proposal (owner/moderator)")
def communities_resolve_proposal(community_id: str, proposal_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return communities.resolve_proposal(db, auth_user_id, community_id, proposal_id)
    finally:
        db.close()


# ── Careers and skills ────────────────────────────────────────────────────────

@router.get("/api/careers", tags=["careers"], summary="Career profiles, skills and active projects")
def careers_overview(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return careers.payload(db, auth_user_id)
    finally:
        db.close()


@router.get("/api/careers/history", tags=["careers"], summary="Career activity history")
def careers_history(limit: int = 30, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return careers.history(db, auth_user_id, limit)
    finally:
        db.close()


@router.post("/api/careers/{career_key}/projects", status_code=201, tags=["careers"], summary="Start a career project")
def careers_start(career_key: str, body: CareerStartBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return careers.start_project(db, auth_user_id, career_key, body.template_key)
    finally:
        db.close()


@router.post("/api/careers/projects/{project_id}/claim", tags=["careers"], summary="Claim a completed project's rewards")
def careers_claim(project_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return careers.claim_project(db, auth_user_id, project_id)
    finally:
        db.close()


@router.delete("/api/careers/projects/{project_id}", tags=["careers"], summary="Abandon an active project")
def careers_abandon(project_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return careers.abandon_project(db, auth_user_id, project_id)
    finally:
        db.close()


