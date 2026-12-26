"""Avatar identity endpoints (profile, generation, models, consent, versions, photos) extracted from main.py."""
from __future__ import annotations

import base64
import binascii
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict

from .. import database
from ..auth import get_current_user
from ..avatar import generation as avatar_generation
from ..avatar import reconstruction as avatar_reconstruction
from ..avatar import store as avatar_store
from ..gateway_helpers import _record_activity
from ..rate_limiter import limiter
from ..schemas import (
    AvatarAdjustBody,
    AvatarConsentBody,
    AvatarGenerateBody,
    AvatarModelBody,
    AvatarProfileBody,
    AvatarReconstructBody,
)
from .social import _require_visit_context

router = APIRouter()

logger = logging.getLogger(__name__)

@router.get("/api/identity/avatar", tags=["identity"], summary="Restore the signed-in user's avatar identity")
def avatar_profile_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            return {
                "saved": False, "display_name": "", "avatar_type": "human",
                "primary_color": "#6c5ce7", "secondary_color": "#a29bfe",
                "full_body_image": None, "has_full_body_image": False,
                "model_spec": None, "generation_status": "none",
                "model_format": avatar_generation.MODEL_FORMAT, "generated_at": None,
                "reconstruction": avatar_reconstruction.provider_status(),
                "consent": avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION),
                "estimated_regions": [],
            }
        spec = avatar_generation.normalize_spec(row.model_spec)
        return {
            "saved": True, "display_name": row.display_name, "avatar_type": row.avatar_type,
            "primary_color": row.primary_color, "secondary_color": row.secondary_color,
            "full_body_image": row.full_body_image, "has_full_body_image": bool(row.full_body_image),
            "model_spec": spec,
            "generation_status": row.generation_status or ("ready" if spec else "none"),
            "model_format": row.model_format or avatar_generation.MODEL_FORMAT,
            "generated_at": row.generated_at.isoformat() if getattr(row, "generated_at", None) else None,
            "reconstruction": avatar_reconstruction.provider_status(),
            "consent": avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION),
            "estimated_regions": (spec or {}).get("estimated_regions") if isinstance(spec, dict) else [],
            "fidelity": (spec or {}).get("fidelity") if isinstance(spec, dict) else None,
            "raw_photo_retained": bool(avatar_store.read_raw_photo(auth_user_id) is not None),
        }
    finally:
        db.close()


def _validate_full_body_image_data_url(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.strip()
    if not v:
        return None
    if not v.startswith("data:image/") or ";base64," not in v[:64].lower():
        raise HTTPException(status_code=422, detail="full_body_image must be a base64 data image URL")
    header, b64 = v.split(",", 1)
    mime = header[5:].split(";", 1)[0].lower().strip()
    if mime not in {"image/png", "image/jpeg", "image/webp"}:
        raise HTTPException(status_code=422, detail="full_body_image must be PNG, JPEG or WEBP")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as __exc_2:
        raise HTTPException(status_code=422, detail="full_body_image has invalid base64 data") from __exc_2
    if len(raw) < 64 or len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="full_body_image must be between 64 bytes and 5 MB")
    png = raw.startswith(b"\x89PNG\r\n\x1a\n")
    jpeg = raw.startswith(b"\xff\xd8\xff")
    webp = raw.startswith(b"RIFF") and raw[8:12] == b"WEBP"
    if not (png or jpeg or webp):
        raise HTTPException(status_code=422, detail="full_body_image must be a valid PNG, JPEG or WEBP")
    return v


@router.put("/api/identity/avatar", tags=["identity"], summary="Save the signed-in user's avatar identity")
def avatar_profile_put(body: AvatarProfileBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify avatar while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        row.display_name = body.display_name.strip()
        row.avatar_type = body.avatar_type
        row.primary_color = body.primary_color.lower()
        row.secondary_color = body.secondary_color.lower()
        if body.full_body_image is not None:
            row.full_body_image = _validate_full_body_image_data_url(body.full_body_image)
        db.commit()
        if body.full_body_image:
            try:
                _generate_and_store_avatar(db, auth_user_id, row.full_body_image)
            except Exception:
                # Identity still saves; generation status is reported honestly.
                logger.warning("unexpected error in %s", "avatar_profile_put", exc_info=True)
                row.generation_status = "failed"
                db.commit()
        _record_activity(auth_user_id, "avatar_customised", {"avatar_type": row.avatar_type}, db=db)
        spec = avatar_generation.normalize_spec(row.model_spec)
        return {
            "success": True, "display_name": row.display_name, "avatar_type": row.avatar_type,
            "primary_color": row.primary_color, "secondary_color": row.secondary_color,
            "full_body_image": row.full_body_image, "has_full_body_image": bool(row.full_body_image),
            "model_spec": spec, "generation_status": row.generation_status or "none",
            "model_format": row.model_format or avatar_generation.MODEL_FORMAT,
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save avatar: {str(e)[:100]}") from e
    finally:
        db.close()


def _generate_and_store_avatar(db, user_id: str, image_data_url: str) -> Dict[str, Any]:
    """Generate a photo-derived parametric spec and persist it for one user."""
    spec = avatar_generation.generate_avatar_spec(image_data_url, seed=user_id)
    row = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if row is None:
        row = database.AvatarProfiles(user_id=user_id)
        db.add(row)
    previous = avatar_generation.normalize_spec(row.model_spec)
    if previous and previous.get("glb_url"):
        spec = avatar_generation.with_glb_url(spec, previous["glb_url"], user_id)  # a regenerated photo spec keeps an uploaded GLB
    row.model_spec = json.dumps(spec, sort_keys=True)
    row.generation_status = avatar_generation.GENERATION_STATUS
    row.model_format = avatar_generation.MODEL_FORMAT
    row.generated_at = datetime.now(timezone.utc)
    palette = spec.get("palette") if isinstance(spec.get("palette"), dict) else {}
    if isinstance(palette.get("top"), str) and palette["top"].startswith("#"):
        row.primary_color = palette["top"]
    if isinstance(palette.get("accent"), str) and palette["accent"].startswith("#"):
        row.secondary_color = palette["accent"]
    db.commit()
    _record_activity(user_id, "avatar_generated", {
        "method": spec.get("method"), "model_format": spec.get("model_format"),
    }, db=db)
    return spec


@router.post("/api/avatar/generate", tags=["identity"], summary="Generate a 3D humanoid avatar from the user's photograph")
def avatar_generate(body: AvatarGenerateBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot generate avatar while visiting another home")
    """Analyse a photograph into a versioned 3D model spec.

    Honest scope: this derives colours and proportions and builds a genuine
    stylised humanoid mesh. It is not photogrammetry or a biometric
    reconstruction; the response carries explicit limitations.
    """
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        image = body.full_body_image or (row.full_body_image if row is not None else None)
        if not image:
            raise HTTPException(status_code=422, detail="Upload a full-body photograph before generating an avatar")
        validated = _validate_full_body_image_data_url(image)
        if validated is None:
            raise HTTPException(status_code=422, detail="Upload a valid photograph before generating an avatar")
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        if body.full_body_image:
            row.full_body_image = validated
            db.commit()
        spec = _generate_and_store_avatar(db, auth_user_id, validated)
        return {
            "success": True,
            "generation_status": avatar_generation.GENERATION_STATUS,
            "model_format": avatar_generation.MODEL_FORMAT,
            "model_spec": spec,
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Avatar generation failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.get("/api/avatar/model", tags=["identity"], summary="The signed-in user's generated 3D avatar model spec")
def avatar_model_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            return {"saved": False, "generation_status": "none", "model_spec": None,
                    "model_format": avatar_generation.MODEL_FORMAT}
        spec = avatar_generation.normalize_spec(row.model_spec)
        return {
            "saved": True,
            "generation_status": row.generation_status or ("ready" if spec else "none"),
            "model_spec": spec,
            "model_format": row.model_format or avatar_generation.MODEL_FORMAT,
            "generated_at": row.generated_at.isoformat() if getattr(row, "generated_at", None) else None,
            "has_full_body_image": bool(row.full_body_image),
        }
    finally:
        db.close()


@router.put("/api/avatar/model", tags=["identity"], summary="Save hand-edited avatar proportions, skin and hair")
def avatar_model_put(body: AvatarModelBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Persist manual Avatar Studio edits to the same spec the world renders.

    The gateway canonicalises the spec (ranges, colours, provenance and a
    server-side fingerprint) and preserves any uploaded GLB, so a reload or a
    second device draws the body the player actually edited. Photo-derived
    provenance is kept when a generated spec already exists.
    """
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify avatar while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        existing = avatar_generation.normalize_spec(row.model_spec)
        spec = avatar_generation.canonical_manual_spec(body.model_spec, existing, auth_user_id)
        if spec is None:
            raise HTTPException(status_code=422, detail="model_spec must be an orvyne.avatar/1 spec with palette, body, hair and outfit sections")
        row.model_spec = json.dumps(spec, sort_keys=True)
        if not row.generation_status or row.generation_status == "none":
            row.generation_status = avatar_generation.GENERATION_STATUS
        if not row.model_format:
            row.model_format = spec["model_format"]
        palette = spec.get("palette") if isinstance(spec.get("palette"), dict) else {}
        if isinstance(palette.get("top"), str) and palette["top"].startswith("#"):
            row.primary_color = palette["top"]
        if isinstance(palette.get("accent"), str) and palette["accent"].startswith("#"):
            row.secondary_color = palette["accent"]
        db.commit()
        _record_activity(auth_user_id, "avatar_customised", {"manual": True}, db=db)
        return {"success": True, "model_spec": spec}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save avatar model: {str(e)[:100]}") from e
    finally:
        db.close()


class AvatarGlbBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    glb_url: str | None = None


@router.put("/api/avatar/glb", tags=["identity"], summary="Use (or remove) an uploaded GLB as the avatar body")
def avatar_glb_put(body: AvatarGlbBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Store a GLB reference on the avatar spec. The browser verifies the skeleton before drawing it and falls back to
    the built-in body if it is unusable; the gateway only validates the URL shape."""
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify avatar while visiting another home")
    try:
        url = avatar_generation.validate_glb_url(body.glb_url) if body.glb_url else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        spec = avatar_generation.with_glb_url(avatar_generation.normalize_spec(row.model_spec), url, auth_user_id)
        row.model_spec = json.dumps(spec, sort_keys=True)
        if not row.generation_status or row.generation_status == "none":
            row.generation_status = avatar_generation.GENERATION_STATUS
        if not row.model_format:
            row.model_format = avatar_generation.MODEL_FORMAT
        db.commit()
        _record_activity(auth_user_id, "avatar_customised", {"glb": bool(url)}, db=db)
        return {"success": True, "model_spec": spec, "has_glb": bool(url)}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save GLB avatar: {str(e)[:100]}") from e
    finally:
        db.close()


def _avatar_recon_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    status_code = getattr(exc, "status_code", None)
    detail = getattr(exc, "detail", None)
    if status_code is not None and detail is not None:
        return HTTPException(status_code=int(status_code), detail=str(detail))
    if isinstance(exc, HTTPException):
        return exc
    logger.exception("avatar reconstruction failed")
    return HTTPException(status_code=500, detail="Avatar reconstruction failed; your previous avatar was kept")


@router.post("/api/avatar/reconstruct", tags=["identity"], summary="Reconstruct a rigged photo-replica avatar on CPU")
@limiter.limit("5/minute")
def avatar_reconstruct(
    request: Request, response: Response, body: AvatarReconstructBody, auth_user_id: str = Depends(get_current_user)
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot reconstruct avatar while visiting another home")
    if body.consent is not True:
        raise HTTPException(status_code=422, detail="Explicit consent is required before processing a photo of yourself")
    image = body.full_body_image
    if not image:
        raise HTTPException(status_code=422, detail="Upload or capture a full-body photograph before reconstruction")
    validated = _validate_full_body_image_data_url(image)
    if validated is None:
        raise HTTPException(status_code=422, detail="Upload a valid photograph before reconstruction")
    try:
        result = avatar_reconstruction.reconstruct(
            auth_user_id,
            validated,
            True,
            body.subject_hint,
            provider_key="cpu",
            keep_raw_photo=bool(body.keep_raw_photo),
        )
    except Exception as exc:
        raise _avatar_recon_error(exc) from exc
    if result.get("avatar_saved"):
        _record_activity(auth_user_id, "avatar_reconstructed", {
            "provider": result.get("provider"), "version": result.get("version"),
            "raw_photo_retained": bool(body.keep_raw_photo),
        })
    return result


@router.get("/api/avatar/consent", tags=["identity"], summary="Current photo-processing consent status")
def avatar_consent_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        payload = avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION)
        payload["consent_version_available"] = avatar_reconstruction.CONSENT_VERSION
        payload["raw_photo_retained"] = bool(avatar_store.read_raw_photo(auth_user_id) is not None)
        return payload
    finally:
        db.close()


@router.put("/api/avatar/consent", tags=["identity"], summary="Record explicit consent for photo reconstruction")
def avatar_consent_put(body: AvatarConsentBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot change avatar consent while visiting another home")
    if body.accepted is not True:
        raise HTTPException(status_code=422, detail="Consent must be accepted explicitly")
    db = database.get_db_session()
    try:
        avatar_store.record_consent(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION, bool(body.keep_raw_photo))
        return avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION)
    finally:
        db.close()


@router.put("/api/avatar/adjust", tags=["identity"], summary="Fine-tune the reconstructed avatar while keeping the photo replica base")
def avatar_adjust(body: AvatarAdjustBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot adjust avatar while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="No avatar to adjust")
        existing = avatar_generation.normalize_spec(row.model_spec)
        if not existing:
            raise HTTPException(status_code=404, detail="No avatar to adjust")
        spec = avatar_generation.canonical_manual_spec(body.model_spec, existing, auth_user_id)
        if spec is None:
            raise HTTPException(status_code=422, detail="model_spec must be an orvyne.avatar/1 spec with palette, body, hair and outfit sections")
        row.model_spec = json.dumps(spec, sort_keys=True)
        db.commit()
        versions = db.query(database.AvatarVersions).filter_by(user_id=auth_user_id, active=True).first()
        if versions is not None:
            versions.spec = json.dumps(spec, sort_keys=True)
            db.commit()
        _record_activity(auth_user_id, "avatar_adjusted", {"has_glb": bool(spec.get("glb_url"))}, db=db)
        return {"success": True, "model_spec": spec, "generation_status": row.generation_status or "ready"}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/api/avatar/reset", tags=["identity"], summary="Reset fine-tuning back to the original reconstructed photo replica")
def avatar_reset(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot reset avatar while visiting another home")
    db = database.get_db_session()
    try:
        vrow = db.query(database.AvatarVersions).filter_by(user_id=auth_user_id).order_by(database.AvatarVersions.version.asc()).first()
        if vrow is None:
            raise HTTPException(status_code=404, detail="No reconstructed avatar to reset")
        spec = json.loads(vrow.base_spec or vrow.spec)
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        row.model_spec = json.dumps(spec, sort_keys=True)
        row.model_format = "reconstruction-glb-v1"
        row.generation_status = "ready"
        active = db.query(database.AvatarVersions).filter_by(user_id=auth_user_id, active=True).first()
        if active is not None:
            active.spec = json.dumps(spec, sort_keys=True)
        db.commit()
        return {"success": True, "model_spec": spec, "generation_status": "ready"}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/api/avatar/versions", tags=["identity"], summary="List stored avatar reconstruction versions")
def avatar_versions_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"versions": avatar_store.list_versions(db, auth_user_id), "max_kept": avatar_store.MAX_VERSIONS_KEPT}
    finally:
        db.close()


@router.post("/api/avatar/versions/{version}/rollback", tags=["identity"], summary="Roll back to a stored avatar version")
def avatar_version_rollback(version: int, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot roll back avatar while visiting another home")
    db = database.get_db_session()
    try:
        result = avatar_store.rollback(db, auth_user_id, version)
        if result is None:
            raise HTTPException(status_code=404, detail="Avatar version not found")
        return {"success": True, **result}
    finally:
        db.close()


@router.get("/api/avatar/photo", tags=["identity"], summary="Download your own retained source photograph")
def avatar_photo_get(auth_user_id: str = Depends(get_current_user)) -> Response:
    raw = avatar_store.read_raw_photo(auth_user_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="No retained source photograph")
    return Response(content=raw, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.delete("/api/avatar/photo", tags=["identity"], summary="Delete your retained source photograph")
def avatar_photo_delete(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete avatar photo while visiting another home")
    removed = avatar_store.delete_raw_photo(auth_user_id)
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarConsents).filter_by(user_id=auth_user_id).first()
        if row is not None:
            row.keep_raw_photo = False
            db.commit()
    finally:
        db.close()
    return {"deleted": removed, "raw_photo_retained": False}


@router.delete("/api/avatar", tags=["identity"], summary="Permanently delete your avatar, source photo and derived assets")
def avatar_delete(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete avatar while visiting another home")
    db = database.get_db_session()
    try:
        result = avatar_store.delete_all_for_user(db, auth_user_id)
        _record_activity(auth_user_id, "avatar_deleted", {}, db=db)
        return result
    finally:
        db.close()


@router.get("/api/avatar/assets/{asset_id}.glb", tags=["avatar-public"], summary="Public render-only GLB for a reconstructed avatar")
def avatar_public_asset(asset_id: str) -> Response:
    """Opaque-id render asset: no owner data, no listing, no raw photo access."""
    path = avatar_store.public_glb_path(asset_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Avatar asset not found")
    return Response(
        content=path.read_bytes(),
        media_type="model/gltf-binary",
        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/api/avatar/readiness", tags=["identity"], summary="Avatar reconstruction capability and limitations")
def avatar_readiness_get() -> Dict[str, Any]:
    return avatar_reconstruction.provider_status()


