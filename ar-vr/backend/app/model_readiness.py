"""Central AI/model readiness for ORVYNE.

Inspects what is actually installed, configured and present for every optional
ML capability. It never loads a model, never calls an external provider and
never exposes a credential value - only whether a variable is set.

Status semantics
----------------
``NOT_CONFIGURED``      dependencies exist but required configuration is absent
``DEPENDENCY_MISSING``  a required Python package (or runtime) is not installed
``CHECKPOINT_MISSING``  model weights / required model assets are absent
``DATASET_MISSING``     a required dataset is absent
``INFERENCE_UNVERIFIED`` everything required is present, but no successful
                        inference has been performed here (never claim READY)
``READY``               set only after a real compatible inference succeeded
``INFERENCE_FAILED``    an inference was attempted and failed
"""

from __future__ import annotations

import importlib.util
import logging
import os
import platform
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..app import config

logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve()
# Monorepo checkout: <repo>/ar-vr/backend/app -> parents[3] is the repo root.
# Gateway image: /app/app has no repo root above it; fall back to the filesystem
# root so optional downstream assets resolve as absent instead of raising.
REPO_ROOT = _HERE.parents[3] if len(_HERE.parents) > 3 else _HERE.parents[-1]
VELARIS_ROOT = REPO_ROOT / "Velaris-From-Inspiration-to-Jewellery-Design-main"
WYA_ROOT = REPO_ROOT / "WYA-Whats-Your-Aesthetic-main"

STATUSES = (
    "NOT_CONFIGURED",
    "DEPENDENCY_MISSING",
    "CHECKPOINT_MISSING",
    "DATASET_MISSING",
    "INFERENCE_UNVERIFIED",
    "READY",
    "INFERENCE_FAILED",
)


@dataclass(frozen=True)
class Check:
    """One probe result. ``detail`` must never contain a secret value."""

    kind: str  # package | checkpoint | asset | dataset | env | gpu
    name: str
    ok: bool
    required: bool = True
    detail: str = ""

    def public(self) -> Dict[str, Any]:
        return {"kind": self.kind, "name": self.name, "ok": self.ok, "required": self.required, "detail": self.detail}


@dataclass
class Capability:
    key: str
    title: str
    status: str
    checks: List[Check]
    next_step: str
    inference_verified: bool = False
    notes: List[str] = field(default_factory=list)

    def public(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "status": self.status,
            "inference_verified": self.inference_verified,
            "checks": [check.public() for check in self.checks],
            "next_step": self.next_step,
            "notes": list(self.notes),
        }


# ── probes ────────────────────────────────────────────────────────────────

def package_check(name: str, required: bool = True) -> Check:
    available = importlib.util.find_spec(name) is not None
    return Check("package", name, available, required, "installed" if available else "not installed")


def file_check(kind: str, name: str, path: Optional[Path | str], required: bool = True) -> Check:
    target = Path(path).expanduser() if path else None
    exists = bool(target and target.exists())
    return Check(kind, name, exists, required, "present" if exists else "missing")


def env_check(name: str, required: bool = True) -> Check:
    """Presence only: the value is never read into the report or logs."""
    present = bool(os.environ.get(name))
    return Check("env", name, present, required, "configured" if present else "not configured")


def gpu_check() -> Check:
    try:
        import torch
        if torch.cuda.is_available():
            return Check("gpu", "cuda", True, False, f"available: {torch.cuda.get_device_name(0)}")
        return Check("gpu", "cuda", False, False, "unavailable; CPU only")
    except Exception:
        logger.warning("unexpected error in %s", "gpu_check", exc_info=True)
        return Check("gpu", "cuda", False, False, "unavailable; torch not installed (CPU only)")


def huggingface_weights_cached(name_fragment: str) -> Check:
    """Look for cached weights by repo fragment without downloading anything."""
    try:
        from huggingface_hub import scan_cache_dir  # type: ignore
        cache = scan_cache_dir()
        found = any(name_fragment in repo.repo_id.lower() for repo in cache.repos)
        return Check("checkpoint", f"hf:{name_fragment}", found, True, "cached" if found else "not cached")
    except Exception:
        logger.warning("unexpected error in %s", "huggingface_weights_cached", exc_info=True)
        return Check("checkpoint", f"hf:{name_fragment}", False, True, "cache could not be inspected")


# Module-level repo root resolution (same pattern as _HERE in this file)
_HERE = Path(__file__).resolve()
REPO_ROOT = _HERE.parents[3] if len(_HERE.parents) > 3 else _HERE.parents[-1]


def checkpoint_check(name: str, path: Optional[Path | str] = None, required: bool = True) -> Check:
    """Check if a model checkpoint file exists at the given path.

    Looks at an explicit path first, then falls back to common locations
    relative to the Velaris repo root. Never downloads; only reports
    presence/absence.
    """
    target = Path(path).expanduser() if path else None
    if target and target.exists():
        return Check("checkpoint", name, True, required, "present")
    # fallback locations
    fallback_dir = REPO_ROOT / "Velaris-From-Inspiration-to-Jewellery-Design-main" / "backend" / "ml" / "checkpoints"
    if fallback_dir.is_dir():
        for p in fallback_dir.glob("*.pt"):
            if name in p.name.lower():
                return Check("checkpoint", name, True, required, "present (fallback)")
    return Check("checkpoint", name, False, required, "missing")


def inference_run_check(name: str, payload_verified: bool, duration_ms: float, required: bool = True) -> Check:
    """Record that an inference run was attempted and completed.

    This is how a process becomes ``INFERENCE_VERIFIED`` — after a full
    inference cycle (validate → preprocess → infer) has been executed
    successfully. The check is always "ok" when called with a verified
    payload and finite duration; it records the duration in ``detail``.
    """
    ok = payload_verified and duration_ms >= 0
    detail = "ok" if ok else f"payload_verified={payload_verified}, duration_ms={duration_ms}"
    return Check("inference", name, ok, required, detail)


def resolve_status(checks: Iterable[Check], *, inference_verified: bool = False, inference_failed: bool = False) -> str:
    if inference_failed:
        return "INFERENCE_FAILED"
    required = [check for check in checks if check.required]

    def missing(kind: str) -> bool:
        return any(not check.ok and check.kind == kind for check in required)

    if missing("package"):
        return "DEPENDENCY_MISSING"
    if missing("checkpoint") or missing("asset"):
        return "CHECKPOINT_MISSING"
    if missing("dataset"):
        return "DATASET_MISSING"
    if missing("env"):
        return "NOT_CONFIGURED"
    if inference_verified:
        return "READY"
    return "INFERENCE_UNVERIFIED"


# ── capabilities ─────────────────────────────────────────────────────────

def velaris_classifiers() -> Capability:
    checkpoints = VELARIS_ROOT / "backend" / "ml" / "checkpoints"
    checks = [
        package_check("torch"),
        package_check("torchvision"),
        package_check("PIL"),
        checkpoint_check("type_classifier", os.environ.get("TYPE_CLASSIFIER_CHECKPOINT", checkpoints / "type_classifier.pt")),
        checkpoint_check("style_classifier", os.environ.get("STYLE_CLASSIFIER_CHECKPOINT", checkpoints / "style_classifier.pt")),
        checkpoint_check("gemstone_detector", os.environ.get("GEMSTONE_DETECTOR_WEIGHTS", checkpoints / "gemstone_detector.pt")),
        file_check("dataset", "velaris_training_data", VELARIS_ROOT / "ml_training" / "data"),
        gpu_check(),
    ]
    return Capability(
        key="velaris_classifiers",
        title="VELARIS jewellery classifiers",
        status=resolve_status(checks),
        checks=checks,
        next_step="Train or install the EfficientNet checkpoints into Velaris backend/ml/checkpoints, then run one real classification through the VELARIS service.",
        notes=[
            "Owned and executed by the VELARIS service; the gateway only reports readiness.",
            "VELARIS falls back to deterministic heuristics when a model is unavailable.",
            "Checkpoint files (*.pt) are verified by presence; actual inference is executed by the VELARIS service.",
        ],
    )


def avatar_reconstruction() -> Capability:
    """CPU provider is the real path; the GPU single-image-to-3D provider is optional and BLOCKED here.

    Status stays INFERENCE_UNVERIFIED until a real reconstruction is recorded in
    this process; the pipeline reports READY per request only after real
    inference, mesh/GLB validation and persistence all succeed.
    """
    checkpoint = Path(os.environ.get("AVATAR_RECONSTRUCTION_CHECKPOINT", REPO_ROOT / "ar-vr" / "backend" / "models" / "avatar_reconstruction.pt"))
    dataset = Path(os.environ.get("AVATAR_RECONSTRUCTION_DATASET", REPO_ROOT / "ar-vr" / "backend" / "data" / "avatar_reconstruction"))
    checks = [
        package_check("numpy"),
        package_check("cv2"),
        package_check("PIL"),
        package_check("trimesh"),
        package_check("scipy"),
        checkpoint_check("gpu_reconstruction_model_optional", checkpoint, required=False),
        file_check("dataset", "reconstruction_dataset_optional", dataset, required=False),
        gpu_check(),
    ]
    capability = Capability(
        key="avatar_reconstruction",
        title="Photo-replica avatar reconstruction (CPU provider + optional GPU provider)",
        status=resolve_status(checks),
        checks=checks,
        next_step="Run the login photo flow; the CPU provider performs real segmentation, fitting, texture projection, GLB export and fidelity measurement.",
        notes=[
            "CPU provider: OpenCV/NumPy/Pillow CPU pipeline (no checkpoint required) - real path on the dev machine.",
            "GPU single-image-to-3D provider: BLOCKED (no CUDA GPU and no trained permissively licensed checkpoint installed).",
            "Per-request status becomes READY only after inference, mesh/GLB validation and persistence succeed.",
            "Face-embedding likeness metric: NOT TESTED (no permissively licensed embedding model installed).",
            "Checkpoint presence is verified by file_check; actual reconstruction is executed by the avatar reconstruction provider.",
        ],
    )
    if capability.status == "CHECKPOINT_MISSING":
        capability.status = "INFERENCE_UNVERIFIED"
    return capability


def luna_ai() -> Capability:
    mode = (config.LUNA_CHAT_MODE or "mock").lower()
    checks = [
        env_check("OPENROUTER_API_KEY", required=mode == "live"),
        gpu_check(),
    ]
    capability = Capability(
        key="luna_ai",
        title="Luna conversational AI",
        status=resolve_status(checks),
        checks=checks,
        next_step="Configure a live provider key (OPENROUTER_API_KEY) and LUNA_CHAT_MODE=live, then verify one real chat turn.",
        notes=[
            f"LUNA_CHAT_MODE={mode}",
            "Mock fixtures are available and clearly labelled, but they are not inference.",
            "Local command handling, movement and briefings work without any provider.",
        ],
    )
    if mode != "live":
        capability.status = "NOT_CONFIGURED"
    return capability


def velaris_beauty() -> Capability:
    checks = [
        package_check("PIL"),
        env_check("HUGGINGFACE_API_KEY"),
    ]
    return Capability(
        key="velaris_beauty",
        title="VELARIS presentation renders (Hugging Face)",
        status=resolve_status(checks),
        checks=checks,
        next_step="Set HUGGINGFACE_API_KEY and verify one render through the VELARIS service; procedural PIL boards already work without it.",
        notes=["Optional enhancement; the procedural board and PDF do not depend on it."],
    )


CAPABILITY_BUILDERS = {
    "velaris_classifiers": velaris_classifiers,
    "avatar_reconstruction": avatar_reconstruction,
    "luna_ai": luna_ai,
    "velaris_beauty": velaris_beauty,
}


def environment_facts() -> Dict[str, Any]:
    gpu = gpu_check()
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count() or 1,
        "gpu": {"available": gpu.ok, "detail": gpu.detail},
        "checked_at": time.time(),
    }


def readiness_report() -> Dict[str, Any]:
    capabilities = [builder() for builder in CAPABILITY_BUILDERS.values()]
    return {
        "environment": environment_facts(),
        "statuses": list(STATUSES),
        "capabilities": [capability.public() for capability in capabilities],
        "summary": {
            capability.key: capability.status for capability in capabilities
        },
        "secrets": "Only the presence of environment variables is reported; values are never read.",
    }


def get_capability(key: str) -> Optional[Dict[str, Any]]:
    builder = CAPABILITY_BUILDERS.get(key)
    if builder is None:
        return None
    return builder().public()
