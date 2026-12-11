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

import io
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Protocol, Tuple

from . import database, model_readiness
from .image_inputs import decode_image_data_url, preprocess_image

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


def get_provider() -> ReconstructionProvider:
    name = (os.environ.get("AVATAR_RECONSTRUCTION_PROVIDER") or "").strip()
    return _PROVIDERS.get(name) or NullReconstructionProvider()


def provider_status() -> Dict[str, Any]:
    capability = model_readiness.avatar_reconstruction()
    return {
        "status": capability.status,
        "inference_verified": capability.inference_verified,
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


def reconstruct(user_id: str, data_url: Any, consent: bool, subject_hint: str = "") -> Dict[str, Any]:
    """Run the pipeline. Returns an honest status instead of a fake avatar when blocked."""
    if consent is not True:
        raise ReconstructionError(422, "Explicit consent is required before processing a photo")
    prepared = preprocess(data_url)
    provider = get_provider()
    status = provider_status()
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

    output = provider.reconstruct(prepared, subject_hint=subject_hint)
    validation = validate_mesh(output.vertices, output.faces)
    glb = export_glb(output.vertices, output.faces)
    saved = persist_avatar(user_id, glb, output) if user_id else {"avatar_saved": False}
    logger.info(
        "avatar_reconstruction provider=%s version=%s vertices=%s faces=%s saved=%s",
        output.provider, output.provider_version, validation["vertex_count"], validation["face_count"], saved.get("avatar_saved"),
    )
    return {
        **base,
        "available": True,
        "status": "READY",
        "validation": validation,
        **saved,
    }
