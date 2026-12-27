"""Storage, consent records and version history for reconstructed avatars.

Layout (all under ``config.AVATAR_ASSETS_DIR`` when using local backend;

when using minio backend, assets are stored in the configured bucket with the
same key structure).

The raw photograph is never written to disk by the default flow and is never
placed in ``AvatarProfiles.full_body_image`` for reconstructed avatars.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import config, database
from ..storage import (
    ASSETS_DIR as STORAGE_ASSETS_DIR,
    GARMENTS_DIR as STORAGE_GARMENTS_DIR,
    AVATAR_ASSETS_DIR as STORAGE_AVATAR_ASSETS_DIR,
    write_bytes,
    read_bytes,
    delete_path,
    path_exists,
    list_dir,
    get_size,
)

MAX_VERSIONS_KEPT = 5
_ASSET_ID = re.compile(r"^[0-9a-f]{32}$")


def assets_root() -> Path:
    if os.getenv("STORAGE_BACKEND", "local").strip().lower() == "minio":
        from ..storage import MINIO_BUCKET as _BUCKET  # type: ignore[attr-defined]
        return STORAGE_AVATAR_ASSETS_DIR  # type: ignore[return-value]  # placeholder; minio uses keys not paths
    root = Path(getattr(config, "AVATAR_ASSETS_DIR", os.path.join(config.ASSETS_DIR, "avatars")))
    (root / "public").mkdir(parents=True, exist_ok=True)
    return root


def _private_dir(user_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", user_id)[:80]
    path = assets_root() / "private" / safe
    path.mkdir(parents=True, exist_ok=True)
    return path


def valid_asset_id(asset_id: Any) -> bool:
    return isinstance(asset_id, str) and bool(_ASSET_ID.match(asset_id))


def write_public_glb(asset_id: str, glb_bytes: bytes) -> str:
    if not valid_asset_id(asset_id):
        raise ValueError("invalid asset id")
    target = assets_root() / "public" / f"{asset_id}.glb"
    target.write_bytes(glb_bytes)
    return str(target)


def public_glb_path(asset_id: str) -> Optional[Path]:
    if not valid_asset_id(asset_id):
        return None
    path = assets_root() / "public" / f"{asset_id}.glb"
    return path if path.is_file() else None


def write_private_bytes(user_id: str, name: str, data: bytes) -> str:
    if name not in {"raw.png", "atlas.png"}:
        raise ValueError("unsupported private asset name")
    target = _private_dir(user_id) / name
    target.write_bytes(data)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return str(target)


def read_raw_photo(user_id: str) -> Optional[bytes]:
    path = _private_dir(user_id) / "raw.png"
    return path.read_bytes() if path.is_file() else None


def delete_raw_photo(user_id: str) -> bool:
    path = _private_dir(user_id) / "raw.png"
    if path.is_file():
        path.unlink()
        return True
    return False


def remove_asset(asset_id: str) -> None:
    path = public_glb_path(asset_id)
    if path is not None:
        try:
            path.unlink()
        except OSError:
            pass


def delete_all_for_user(db: Any, user_id: str, *, keep_profile: bool = False) -> Dict[str, Any]:
    """Hard delete the photo, derived textures, GLB assets, versions and consent."""
    versions = db.query(database.AvatarVersions).filter_by(user_id=user_id).all()
    removed_assets = 0
    for row in versions:
        if valid_asset_id(row.asset_id):
            path = assets_root() / "public" / f"{row.asset_id}.glb"
            if path.is_file():
                try:
                    path.unlink()
                    removed_assets += 1
                except OSError:
                    pass
        db.delete(row)
    private = assets_root() / "private" / re.sub(r"[^A-Za-z0-9_.-]", "_", user_id)[:80]
    if private.is_dir():
        shutil.rmtree(private, ignore_errors=True)
    consent = db.query(database.AvatarConsents).filter_by(user_id=user_id).first()
    if consent is not None:
        db.delete(consent)
    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if profile is not None:
        profile.full_body_image = None
        if not keep_profile:
            profile.model_spec = None
            profile.generation_status = "none"
            profile.model_format = "parametric-v1"
            profile.generated_at = None
        else:
            profile.generation_status = "deleted"
            profile.model_spec = None
    db.commit()
    return {"deleted": True, "assets_removed": removed_assets}


def record_consent(db: Any, user_id: str, consent_version: str, keep_raw_photo: bool) -> database.AvatarConsents:
    row = db.query(database.AvatarConsents).filter_by(user_id=user_id).first()
    now = datetime.now(timezone.utc)
    if row is None:
        row = database.AvatarConsents(user_id=user_id)
        db.add(row)
    row.consent_version = consent_version
    row.accepted_at = now
    row.keep_raw_photo = bool(keep_raw_photo)
    db.commit()
    return row


def consent_payload(db: Any, user_id: str, current_version: str) -> Dict[str, Any]:
    row = db.query(database.AvatarConsents).filter_by(user_id=user_id).first()
    if row is None:
        return {
            "consented": False, "consent_version": current_version,
            "accepted_version": None, "accepted_at": None, "keep_raw_photo": False,
            "needs_reconsent": False,
        }
    return {
        "consented": True,
        "consent_version": current_version,
        "accepted_version": row.consent_version,
        "accepted_at": row.accepted_at.isoformat() if row.accepted_at else None,
        "keep_raw_photo": bool(row.keep_raw_photo),
        "needs_reconsent": row.consent_version != current_version,
    }


def save_version(
    db: Any,
    user_id: str,
    *,
    asset_id: str,
    base_spec: Dict[str, Any],
    spec: Dict[str, Any],
    fidelity: Dict[str, Any],
    estimated_regions: List[str],
    meta: Optional[Dict[str, Any]] = None,
) -> database.AvatarVersions:
    rows = db.query(database.AvatarVersions).filter_by(user_id=user_id).order_by(database.AvatarVersions.version.desc()).all()
    next_version = (rows[0].version + 1) if rows else 1
    for row in rows:
        row.active = False
    entry = database.AvatarVersions(
        user_id=user_id,
        version=next_version,
        asset_id=asset_id,
        base_spec=json.dumps(base_spec, sort_keys=True),
        spec=json.dumps(spec, sort_keys=True),
        fidelity=fidelity,
        estimated_regions=list(estimated_regions),
        meta=meta or {},
        active=True,
    )
    db.add(entry)
    db.flush()
    all_rows = db.query(database.AvatarVersions).filter_by(user_id=user_id).order_by(database.AvatarVersions.version.desc()).all()
    for old in all_rows[MAX_VERSIONS_KEPT:]:
        if old.asset_id != asset_id:
            remove_asset(old.asset_id)
        db.delete(old)
    db.commit()
    return entry


def list_versions(db: Any, user_id: str) -> List[Dict[str, Any]]:
    rows = db.query(database.AvatarVersions).filter_by(user_id=user_id).order_by(database.AvatarVersions.version.desc()).all()
    return [
        {
            "version": row.version,
            "asset_id": row.asset_id,
            "active": bool(row.active),
            "fidelity": row.fidelity or {},
            "estimated_regions": row.estimated_regions or [],
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def rollback(db: Any, user_id: str, version: int) -> Optional[Dict[str, Any]]:
    row = db.query(database.AvatarVersions).filter_by(user_id=user_id, version=version).first()
    if row is None:
        return None
    version_rows = db.query(database.AvatarVersions).filter_by(user_id=user_id).all()
    for entry in version_rows:
        entry.active = (entry.version == version)
    spec = json.loads(row.spec)
    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if profile is None:
        profile = database.AvatarProfiles(user_id=user_id)
        db.add(profile)
    profile.model_spec = json.dumps(spec, sort_keys=True)
    profile.model_format = "reconstruction-glb-v1"
    profile.generation_status = "ready"
    profile.generated_at = row.created_at or datetime.now(timezone.utc)
    db.commit()
    return {"version": version, "spec": spec, "fidelity": row.fidelity or {}, "asset_id": row.asset_id}
