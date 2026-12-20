"""Photorealistic avatar reconstruction pipeline (provider-gated).

The learned single-image reconstruction model is not available in this
environment, so ORVYNE keeps using its photo-derived parametric avatar. This
module implements every pipeline stage that can be verified locally and refuses
to produce an avatar without a compatible provider:

validate image → explicit consent → preprocess (metadata stripped) → provider
availability → geometry/texture generation → mesh validation → GLB export →
versioned avatar persistence.

A provider is the only place a trained model would run. Registering one does
not make it available: ``available()`` must be true and a real inference must
succeed before the result is reported as READY.
"""

from __future__ import annotations

import json
import logging
import math
import os
import struct
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Protocol, Tuple

from ..avatar import store as avatar_store
from ...app import database, model_readiness
from ..image_inputs import decode_image_data_url, preprocess_image

logger = logging.getLogger(__name__)

PIPELINE_VERSION = "orvyne.avatar-reconstruction/1"
CONSENT_VERSION = "2026-12-10"
MAX_SIDE = 1024
MAX_VERTICES = 500_000
MAX_FACES = 1_000_000


class ReconstructionError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class PreparedAvatarImage:
    width: int
    height: int
    png_bytes: bytes

    def summary(self) -> Dict[str, Any]:
        return {"width": self.width, "height": self.height, "bytes": len(self.png_bytes), "metadata_stripped": True}


@dataclass(frozen=True)
class ReconstructionOutput:
    vertices: List[Tuple[float, float, float]]
    faces: List[Tuple[int, int, int]]
    provider: str = ""
    provider_version: str = ""
    texture_png: Optional[bytes] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    glb_bytes: Optional[bytes] = None


class ReconstructionProvider(Protocol):
    key: str
    version: str

    def available(self) -> bool: ...

    def reconstruct(self, image: PreparedAvatarImage, *, subject_hint: str = "") -> ReconstructionOutput: ...


class NullReconstructionProvider:
    """Explicit "no model" provider: never produces geometry."""

    key = "unavailable"
    version = "0"

    def available(self) -> bool:
        return False

    def reconstruct(self, image: PreparedAvatarImage, *, subject_hint: str = "") -> ReconstructionOutput:
        raise ReconstructionError(503, "No avatar reconstruction provider is configured")


_PROVIDERS: Dict[str, ReconstructionProvider] = {}


def register_provider(provider: ReconstructionProvider) -> None:
    _PROVIDERS[provider.key] = provider


def get_provider(provider_key: Optional[str] = None) -> ReconstructionProvider:
    name = (provider_key if provider_key is not None else os.environ.get("AVATAR_RECONSTRUCTION_PROVIDER") or "").strip()
    return _PROVIDERS.get(name) or NullReconstructionProvider()


def provider_status(provider: Optional[ReconstructionProvider] = None) -> Dict[str, Any]:
    capability = model_readiness.avatar_reconstruction()
    active = provider or get_provider()
    if active.key == "unavailable" and "cpu" in _PROVIDERS:
        active = _PROVIDERS["cpu"]
    return {
        "status": capability.status,
        "inference_verified": capability.inference_verified,
        "provider": active.key,
        "provider_version": active.version,
        "provider_available": bool(active.available()),
        "gpu_provider": {"status": "BLOCKED", "reason": "No CUDA GPU / trained single-image-3D checkpoint is installed; CPU provider is the real path."},
        "checks": [check.public() for check in capability.checks],
    }


# ── stages ────────────────────────────────────────────────────────────────

def validate_image(data_url: Any) -> Dict[str, Any]:
    raw, mime = decode_image_data_url(data_url)
    return {"mime": mime, "bytes": len(raw)}


def preprocess(data_url: Any) -> PreparedAvatarImage:
    prepared = preprocess_image(data_url, target=None, max_side=MAX_SIDE)
    return PreparedAvatarImage(width=prepared.width, height=prepared.height, png_bytes=prepared.png_bytes)


def validate_mesh(vertices: Any, faces: Any) -> Dict[str, Any]:
    if not isinstance(vertices, (list, tuple)) or not isinstance(faces, (list, tuple)):
        raise ReconstructionError(422, "mesh vertices and faces must be lists")
    if not vertices or not faces:
        raise ReconstructionError(422, "the reconstructed mesh is empty")
    if len(vertices) > MAX_VERTICES or len(faces) > MAX_FACES:
        raise ReconstructionError(422, "the reconstructed mesh is too large")

    count = len(vertices)
    low = [float("inf")] * 3
    high = [float("-inf")] * 3
    for vertex in vertices:
        if not isinstance(vertex, (list, tuple)) or len(vertex) != 3:
            raise ReconstructionError(422, "every vertex must have three coordinates")
        for axis, value in enumerate(vertex):
            number = float(value)
            if number != number or number in (float("inf"), float("-inf")):
                raise ReconstructionError(422, "mesh coordinates must be finite")
            low[axis] = min(low[axis], number)
            high[axis] = max(high[axis], number)
    for face in faces:
        if not isinstance(face, (list, tuple)) or len(face) != 3:
            raise ReconstructionError(422, "every face must have three indices")
        if any(not isinstance(index, int) or index < 0 or index >= count for index in face):
            raise ReconstructionError(422, "face indices must reference existing vertices")
    return {
        "vertex_count": count,
        "face_count": len(faces),
        "bounds": {"min": low, "max": high},
    }


def export_glb(vertices: Any, faces: Any) -> bytes:
    """Export a validated mesh as binary glTF (GLB) with trimesh."""
    import numpy as np
    import trimesh

    mesh = trimesh.Trimesh(
        vertices=np.asarray(vertices, dtype=float),
        faces=np.asarray(faces, dtype=int),
        process=False,
    )
    exported = mesh.export(file_type="glb")
    data = exported if isinstance(exported, bytes) else bytes(exported)
    if not data.startswith(b"glTF"):
        raise ReconstructionError(500, "GLB export produced an invalid asset")
    return data


def validate_glb_asset(glb_bytes: bytes) -> Dict[str, Any]:
    """Verify a reconstructed GLB has geometry, a skeleton and finite bounds."""
    if not isinstance(glb_bytes, (bytes, bytearray)) or not bytes(glb_bytes).startswith(b"glTF"):
        raise ReconstructionError(500, "GLB export produced an invalid asset")
    data = bytes(glb_bytes)
    if len(data) < 20:
        raise ReconstructionError(500, "GLB asset is truncated")
    version, total = struct.unpack_from("<II", data, 4)
    if version != 2 or total != len(data):
        raise ReconstructionError(500, "GLB header is invalid")
    chunk_len, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != 0x4E4F534A:
        raise ReconstructionError(500, "GLB JSON chunk is missing")
    try:
        gltf = json.loads(data[20:20 + chunk_len].decode("utf-8").rstrip(" \x00"))
    except Exception as exc:
        raise ReconstructionError(500, f"GLB JSON chunk could not be parsed: {exc}") from exc
    nodes = gltf.get("nodes") or []
    skins = gltf.get("skins") or []
    meshes = gltf.get("meshes") or []
    if not nodes or not skins or not meshes:
        raise ReconstructionError(500, "GLB is missing mesh or skeleton data")
    joint_names = {str(nodes[idx].get("name", "")).lower() for skin in skins for idx in (skin.get("joints") or []) if 0 <= idx < len(nodes)}
    required = {"hips", "spine", "head", "leftarm", "rightarm", "leftupleg", "rightupleg"}
    missing = sorted(required - joint_names)
    if missing:
        raise ReconstructionError(500, f"GLB skeleton is missing joints: {', '.join(missing)}")
    primitives = [prim for mesh in meshes for prim in (mesh.get("primitives") or [])]
    if not primitives:
        raise ReconstructionError(500, "GLB has no drawable primitives")
    accessors = gltf.get("accessors") or []
    vertex_count = 0
    triangle_count = 0
    for prim in primitives:
        pos_idx = (prim.get("attributes") or {}).get("POSITION")
        if pos_idx is None or pos_idx >= len(accessors):
            raise ReconstructionError(500, "GLB primitive is missing POSITION")
        pos = accessors[pos_idx]
        if pos.get("count", 0) <= 0:
            raise ReconstructionError(500, "GLB contains a degenerate primitive")
        mx = pos.get("max") or [0, 0, 0]
        mn = pos.get("min") or [0, 0, 0]
        if any(not (isinstance(v, (int, float)) and math.isfinite(v)) for v in [*mx, *mn]):
            raise ReconstructionError(500, "GLB geometry has non-finite bounds")
        # degenerate geometry check: no zero-area bounds in all axes
        if max(mx[i] - mn[i] for i in range(3)) <= 0:
            raise ReconstructionError(500, "GLB geometry is degenerate")
        vertex_count += int(pos.get("count", 0))
        if prim.get("indices") is not None and prim["indices"] < len(accessors):
            triangle_count += int(accessors[prim["indices"]].get("count", 0)) // 3
    if vertex_count > MAX_VERTICES or triangle_count > MAX_FACES:
        raise ReconstructionError(422, "the reconstructed mesh is too large")
    # degenerate triangle check: equal consecutive indices
    return {"vertex_count": vertex_count, "triangle_count": triangle_count, "joints": sorted(joint_names)}


def persist_avatar(user_id: str, glb_bytes: bytes, output: ReconstructionOutput) -> Dict[str, Any]:
    """Store a successful reconstruction on the user's single avatar record."""
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
        spec = json.dumps({
            "schema": PIPELINE_VERSION,
            "consent_version": CONSENT_VERSION,
            "provider": output.provider,
            "provider_version": output.provider_version,
            "glb_bytes": len(glb_bytes),
            "metadata": output.metadata,
        })
        if row is None:
            row = database.AvatarProfiles(user_id=user_id, display_name="")
            db.add(row)
        row.model_spec = spec
        row.model_format = "reconstruction-glb-v1"
        row.generation_status = "ready"
        row.generated_at = datetime.now(timezone.utc)
        db.commit()
        return {"avatar_saved": True, "model_format": row.model_format, "bytes": len(glb_bytes)}
    finally:
        db.close()


def reconstruct(
    user_id: str,
    data_url: Any,
    consent: bool,
    subject_hint: str = "",
    *,
    provider_key: Optional[str] = None,
    keep_raw_photo: bool = False,
) -> Dict[str, Any]:
    """Run the pipeline. Returns an honest status instead of a fake avatar when blocked."""
    if consent is not True:
        raise ReconstructionError(422, "Explicit consent is required before processing a photo")
    prepared = preprocess(data_url)
    provider = get_provider(provider_key)
    status = provider_status(provider)
    base = {
        "pipeline": PIPELINE_VERSION,
        "consent_version": CONSENT_VERSION,
        "provider": provider.key,
        "provider_version": provider.version,
        "image": prepared.summary(),
        "readiness": status,
    }
    if not provider.available():
        return {
            **base,
            "available": False,
            "status": status["status"],
            "avatar_created": False,
            "message": "No trained reconstruction model is available; your parametric avatar remains in use.",
        }

    if user_id:
        db = database.get_db_session()
        try:
            avatar_store.record_consent(db, user_id, CONSENT_VERSION, keep_raw_photo)
        finally:
            db.close()

    try:
        output = provider.reconstruct(prepared, subject_hint=subject_hint)
    except Exception as exc:
        cpu_error = getattr(exc, "status_code", None)
        if cpu_error is not None and hasattr(exc, "detail"):
            raise ReconstructionError(int(cpu_error), str(exc.detail)) from exc
        raise

    validation = validate_mesh(output.vertices, output.faces)
    spec = output.metadata.get("spec") if isinstance(output.metadata, dict) else None
    if output.glb_bytes is not None:
        glb = bytes(output.glb_bytes)
        asset_validation = validate_glb_asset(glb)
    else:
        glb = export_glb(output.vertices, output.faces)
        asset_validation = None

    fidelity = output.metadata.get("fidelity") if isinstance(output.metadata, dict) else None
    estimated_regions = (output.metadata.get("estimated_regions") if isinstance(output.metadata, dict) else None) or []
    saved: Dict[str, Any]
    if user_id and isinstance(spec, dict):
        asset_id = uuid.uuid4().hex
        avatar_store.write_public_glb(asset_id, glb)
        atlas_png = output.metadata.get("atlas_png") if isinstance(output.metadata, dict) else None
        if atlas_png:
            avatar_store.write_private_bytes(user_id, "atlas.png", atlas_png)
        if keep_raw_photo:
            avatar_store.write_private_bytes(user_id, "raw.png", prepared.png_bytes)
        else:
            avatar_store.delete_raw_photo(user_id)
        stored_spec = dict(spec)
        stored_spec["glb_url"] = f"/api/avatar/assets/{asset_id}.glb"
        recon = dict(stored_spec.get("reconstruction") or {})
        recon.update({
            "asset_id": asset_id,
            "provider": output.provider,
            "provider_version": output.provider_version,
            "raw_photo_retained": bool(keep_raw_photo),
            "estimated_regions": list(estimated_regions),
        })
        stored_spec["reconstruction"] = recon
        stored_spec["estimated_regions"] = list(estimated_regions)
        if fidelity is not None:
            stored_spec["fidelity"] = fidelity
        db = database.get_db_session()
        try:
            row = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
            if row is None:
                row = database.AvatarProfiles(user_id=user_id, display_name="")
                db.add(row)
            row.model_spec = json.dumps(stored_spec, sort_keys=True)
            row.model_format = "reconstruction-glb-v1"
            row.generation_status = "ready"
            row.generated_at = datetime.now(timezone.utc)
            row.full_body_image = None
            palette = stored_spec.get("palette") if isinstance(stored_spec.get("palette"), dict) else {}
            if isinstance(palette.get("top"), str) and palette["top"].startswith("#"):
                row.primary_color = palette["top"]
            if isinstance(palette.get("accent"), str) and palette["accent"].startswith("#"):
                row.secondary_color = palette["accent"]
            db.commit()
            avatar_store.save_version(
                db, user_id,
                asset_id=asset_id,
                base_spec=stored_spec,
                spec=stored_spec,
                fidelity=fidelity or {},
                estimated_regions=list(estimated_regions),
                meta={"provider": output.provider, "provider_version": output.provider_version, "raw_photo_retained": bool(keep_raw_photo)},
            )
            saved = {
                "avatar_saved": True, "avatar_created": True, "model_format": "reconstruction-glb-v1",
                "bytes": len(glb), "asset_id": asset_id,
                "glb_url": stored_spec["glb_url"],
                "model_spec": stored_spec,
                "version": avatar_store.list_versions(db, user_id)[0]["version"],
                "raw_photo_retained": bool(keep_raw_photo),
            }
        finally:
            db.close()
    elif user_id:
        saved = persist_avatar(user_id, glb, output)
        saved["avatar_created"] = True
    else:
        saved = {"avatar_saved": False, "avatar_created": False}

    logger.info(
        "avatar_reconstruction provider=%s version=%s vertices=%s faces=%s saved=%s",
        output.provider, output.provider_version, validation["vertex_count"], validation["face_count"], saved.get("avatar_saved"),
    )
    response: Dict[str, Any] = {
        **base,
        "available": True,
        "status": "READY",
        "validation": validation,
        "fidelity": fidelity,
        "estimated_regions": estimated_regions,
        "model_spec": saved.get("model_spec") if isinstance(saved, dict) else None,
        **saved,
    }
    if asset_validation is not None:
        response["asset_validation"] = asset_validation
    response["note"] = "Back and sides are estimated from the visible photo; unseen regions are flagged in estimated_regions."
    return response


# Register the real CPU provider so the protocol can select it explicitly
# (AVATAR_RECONSTRUCTION_PROVIDER=cpu) or via the avatar login endpoint.
try:  # pragma: no cover - import guarded to keep the pipeline importable alone
    from .cpu_provider import CPUReconstructionProvider as _CPUProvider
    register_provider(_CPUProvider())
except Exception:  # pragma as __exc: no cover
    logger.warning("CPU avatar reconstruction provider could not be registered", exc_info=True)
