"""Creator studio persistence endpoints (extracted from main.py)."""
from __future__ import annotations

import uuid
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import creation_collab, creation_studio, database
from ..auth import get_current_user
from ..gateway_helpers import _record_activity, _require_admin
from ..schemas import (
    CreationCollaboratorBody,
    CreationCollabPresenceBody,
    CreationCreateBody,
    CreationIntegrateBody,
    CreationMergeBody,
    CreationModerateBody,
    CreationReportBody,
    CreationUpdateBody,
    CreatorProfileBody,
)

router = APIRouter()


# ── Phase 6: creator studio and world editor persistence ─────────────────────

@router.get("/api/creations", tags=["creations"], summary="List my creations and shared creations")
async def creations_list(
    kind: str | None = Query(default=None, max_length=24),
    include_public: bool = Query(default=False),
    venue_id: str | None = Query(default=None, max_length=80),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"creations": creation_studio.list_creations(db, auth_user_id, kind=kind, include_public=include_public, venue_id=venue_id)}
    finally:
        db.close()


@router.post("/api/creations", status_code=201, tags=["creations"], summary="Create an environment, building, object or collection")
async def creation_create(body: CreationCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = creation_studio.create_creation(
            db, auth_user_id, kind=body.kind, title=body.title, description=body.description,
            data=body.data, visibility=body.visibility, attribution=body.attribution, license=body.license,
            venue_id=body.venue_id,
        )
        _record_activity(auth_user_id, "creation_created", {"kind": body.kind, "creation_id": result["creation_id"]}, db=db)
        return result
    finally:
        db.close()


@router.get("/api/creations/discover", tags=["creations"], summary="Discover approved public creations")
async def creations_discover(
    q: str = Query(default="", max_length=80),
    kind: str | None = Query(default=None, max_length=24),
    venue_id: str | None = Query(default=None, max_length=80),
    sort: str = Query(default="recent", pattern="^(recent|featured|popular)$"),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.discover_creations(
            db, auth_user_id, query=q, kind=kind, venue_id=venue_id, sort=sort, limit=limit, offset=offset,
        )
    finally:
        db.close()


@router.get("/api/destinations/{destination_id}/creations", tags=["creations"], summary="User-created places integrated into one city destination")
async def destination_creations(
    destination_id: str,
    limit: int = Query(default=20, ge=1, le=50),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"destination_id": destination_id, "creations": creation_studio.destination_creations(db, auth_user_id, destination_id, limit=limit)}
    finally:
        db.close()


@router.get("/api/creations/{creation_id}", tags=["creations"], summary="Read one creation with its scene data")
async def creation_get(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.get_creation(db, auth_user_id, creation_id)
    finally:
        db.close()


@router.get("/api/creations/{creation_id}/preview", tags=["creations"], summary="Renderable preview of a creation's scene")
async def creation_preview(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.scene_preview(db, auth_user_id, creation_id)
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/like", tags=["creations"], summary="Like a creation (idempotent per user)")
async def creation_like(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = creation_studio._creation_row(db, creation_id)
        if row.creator_id == auth_user_id:
            raise HTTPException(status_code=400, detail="You cannot like your own creation")
        creation_studio._require_role(db, row, auth_user_id, ("owner", "editor", "viewer"))
        if not creation_studio.record_creation_like(db, auth_user_id, creation_id):
            raise HTTPException(status_code=400, detail="Could not record like")
        profile = db.query(database.CreatorProfiles).filter_by(user_id=row.creator_id).first()
        return {
            "success": True,
            "creation_id": creation_id,
            "liked": True,
            "total_likes": int(profile.total_likes or 0) if profile else 0,
        }
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/integrate", tags=["creations"], summary="Attach an approved creation to a city destination")
async def creation_integrate(creation_id: str, body: CreationIntegrateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.integrate_creation(db, auth_user_id, creation_id, body.destination_id)
    finally:
        db.close()


@router.put("/api/creations/{creation_id}", tags=["creations"], summary="Save an edit as a new immutable version")
async def creation_update(creation_id: str, body: CreationUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.update_creation(
            db, auth_user_id, creation_id, title=body.title, description=body.description,
            data=body.data, visibility=body.visibility, note=body.note, venue_id=body.venue_id,
            base_version=body.base_version,
        )
    finally:
        db.close()


@router.delete("/api/creations/{creation_id}", tags=["creations"], summary="Delete a creation I own")
async def creation_delete(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.delete_creation(db, auth_user_id, creation_id)
    finally:
        db.close()


@router.get("/api/creations/{creation_id}/versions", tags=["creations"], summary="Version history of a creation")
async def creation_versions(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"versions": creation_studio.list_versions(db, auth_user_id, creation_id)}
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/versions/{version}/restore", tags=["creations"], summary="Restore a previous version as a new version")
async def creation_restore(creation_id: str, version: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.restore_version(db, auth_user_id, creation_id, version)
    finally:
        db.close()


@router.get("/api/creations/{creation_id}/collaborators", tags=["creations"], summary="List creation collaborators")
async def creation_collaborators(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"collaborators": creation_studio.list_collaborators(db, auth_user_id, creation_id)}
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/collaborators", tags=["creations"], summary="Invite a collaborator to a creation")
async def creation_add_collaborator(creation_id: str, body: CreationCollaboratorBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.add_collaborator(db, auth_user_id, creation_id, body.user_id, body.role)
    finally:
        db.close()


@router.delete("/api/creations/{creation_id}/collaborators/{user_id}", tags=["creations"], summary="Remove a creation collaborator")
async def creation_remove_collaborator(creation_id: str, user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.remove_collaborator(db, auth_user_id, creation_id, user_id)
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/collab/join", tags=["creations"], summary="Join a live editing session")
async def creation_collab_join(creation_id: str, body: CreationCollabPresenceBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_collab.join_session(db, auth_user_id, creation_id, label=body.label, cursor=body.cursor, selection=body.selection)
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/collab/heartbeat", tags=["creations"], summary="Publish cursor and selection to the editing session")
async def creation_collab_heartbeat(creation_id: str, body: CreationCollabPresenceBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_collab.heartbeat(db, auth_user_id, creation_id, cursor=body.cursor, selection=body.selection)
    finally:
        db.close()


@router.delete("/api/creations/{creation_id}/collab", tags=["creations"], summary="Leave the editing session")
async def creation_collab_leave(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_collab.leave_session(db, auth_user_id, creation_id)
    finally:
        db.close()


@router.get("/api/creations/{creation_id}/collab/editors", tags=["creations"], summary="Active editors in a creation")
async def creation_collab_editors(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_collab.active_editors(db, auth_user_id, creation_id)
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/merge", tags=["creations"], summary="Three-way merge of scene documents")
async def creation_merge(creation_id: str, body: CreationMergeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = creation_studio._creation_row(db, creation_id)
        creation_studio._require_role(db, row, auth_user_id, ("owner", "editor", "viewer"))
        return creation_collab.merge_scene(body.base, body.local, body.remote)
    finally:
        db.close()


@router.get("/api/creators/me", tags=["creations"], summary="My creator profile and attribution")
async def creator_profile(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.get_profile(db, auth_user_id)
    finally:
        db.close()


@router.put("/api/creators/me", tags=["creations"], summary="Update my creator profile")
async def creator_profile_update(body: CreatorProfileBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.update_profile(
            db, auth_user_id, display_name=body.display_name, bio=body.bio, attribution_name=body.attribution_name,
        )
    finally:
        db.close()




@router.get("/api/creators/{user_id}", tags=["creations"], summary="Public creator profile and reputation")
async def creator_reputation(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.creator_reputation(db, user_id)
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/publish", tags=["creations"], summary="Validate and submit a creation for publication")
async def creation_publish(creation_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = creation_studio.publish_creation(db, auth_user_id, creation_id)
        _record_activity(auth_user_id, "creation_published", {"creation_id": creation_id}, db=db)
        return result
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/report", tags=["creations", "moderation"], summary="Report a creation to the moderation queue")
async def creation_report(creation_id: str, body: CreationReportBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = creation_studio._creation_row(db, creation_id)
        if row.creator_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot report your own creation")
        report = database.UserReport(
            report_id=uuid.uuid4().hex,
            reporter_id=auth_user_id,
            target_user_id=row.creator_id,
            category=f"content:{body.category}"[:64],
            reason=(body.reason or "").strip()[:1000],
            context={"target_type": "creation", "target_id": creation_id, "title": row.title},
            status="open",
        )
        db.add(report)
        db.commit()
        return {"success": True, "report_id": report.report_id, "status": report.status}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/creations/{creation_id}/moderate", tags=["creations", "moderation"], summary="Approve or reject a creation (admin)")
async def creation_moderate(creation_id: str, body: CreationModerateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        return creation_studio.moderate_creation(db, auth_user_id, creation_id, body.decision, body.reason)
    finally:
        db.close()
