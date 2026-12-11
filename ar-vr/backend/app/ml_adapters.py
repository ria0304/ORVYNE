"""Model adapter architecture for ORVYNE's optional ML capabilities.

An adapter is the integration boundary between ORVYNE and one model. It has a
stable identity and version, belongs to a readiness capability, validates its
input, performs deterministic preprocessing and returns a *structured* result:

- when the model is not ready, the result carries the readiness status and an
  explanation - never a fabricated prediction;
- inference itself is executed by the owning service (VELARIS, TryOn) or by the
  avatar reconstruction provider, so the gateway cannot invent outputs;
- logging records adapter, version, status and duration only - never images,
  user text or other private data.
"""

from __future__ import annotations

import base64
import binascii
import io
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from . import model_readiness

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_MIME = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MIN_IMAGE_DIMENSION = 16
MAX_IMAGE_DIMENSION = 8000


@dataclass(frozen=True)
class PreprocessedImage:
    """Normalised image metadata plus re-encoded bytes with metadata stripped."""

    mime: str
    width: int
    height: int
    mode: str
    png_bytes: bytes

    def summary(self) -> Dict[str, Any]:
        return {"mime": self.mime, "width": self.width, "height": self.height, "mode": self.mode, "bytes": len(self.png_bytes)}


@dataclass
class AdapterResult:
    ok: bool
    adapter: str
    version: str
    status: str
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    duration_ms: float = 0.0
    meta: Dict[str, Any] = field(default_factory=dict)

    def public(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "adapter": self.adapter,
            "version": self.version,
            "status": self.status,
            "output": self.output,
            "error": self.error,
            "duration_ms": round(self.duration_ms, 2),
            "meta": self.meta,
        }


def decode_image_data_url(value: Any) -> tuple[bytes, str]:
    """Decode and validate an image data URL without trusting its header."""
    if not isinstance(value, str) or not value.startswith("data:") or "," not in value:
        raise ValueError("image must be a data URL")
    header, encoded = value.split(",", 1)
    if ";base64" not in header:
        raise ValueError("image data URL must be base64 encoded")
    mime = header[5:].split(";", 1)[0].strip().lower()
    if mime not in ALLOWED_IMAGE_MIME:
        raise ValueError(f"unsupported image type: {mime or '(missing)'}")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("image data is not valid base64") from exc
    if not raw:
        raise ValueError("image is empty")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError(f"image exceeds {MAX_IMAGE_BYTES // (1024 * 1024)} MB")

    from PIL import Image  # local optional dependency
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(raw)) as probe:
            width, height = probe.size
            fmt = (probe.format or "").lower()
    except Exception as exc:
        raise ValueError("image could not be decoded") from exc
    if fmt not in {"png", "jpeg", "jpg", "webp"}:
        raise ValueError(f"unsupported image format: {fmt or '(unknown)'}")
    if width < MIN_IMAGE_DIMENSION or height < MIN_IMAGE_DIMENSION:
        raise ValueError(f"image must be at least {MIN_IMAGE_DIMENSION}px")
    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
        raise ValueError(f"image must be at most {MAX_IMAGE_DIMENSION}px")
    return raw, mime


def preprocess_image(value: Any, *, target: Optional[int] = 300, max_side: int = 1024) -> PreprocessedImage:
    """Normalise to RGB, bound the size and re-encode, dropping EXIF metadata."""
    raw, mime = decode_image_data_url(value)
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as image:
        work = image.convert("RGB")
        if target:
            work = work.resize((target, target))
        else:
            work.thumbnail((max_side, max_side))
        buffer = io.BytesIO()
        work.save(buffer, format="PNG")
        return PreprocessedImage(mime=mime, width=work.width, height=work.height, mode=work.mode, png_bytes=buffer.getvalue())


class ModelAdapter:
    """Base contract: identity, versioning, validation, preprocessing, inference."""

    key: str = ""
    title: str = ""
    version: str = "0"
    capability_key: str = ""

    def status(self) -> Dict[str, Any]:
        return model_readiness.get_capability(self.capability_key) or {
            "key": self.capability_key, "status": "NOT_CONFIGURED", "checks": [], "next_step": "",
        }

    def validate_input(self, payload: Any) -> Dict[str, Any]:
        raise NotImplementedError

    def preprocess(self, payload: Dict[str, Any]) -> Any:
        raise NotImplementedError

    def infer(self, payload: Any) -> AdapterResult:
        """Run inference. Unready models return a typed failure, never output."""
        started = time.perf_counter()
        status = str(self.status().get("status") or "NOT_CONFIGURED")
        if status != "READY":
            result = AdapterResult(
                ok=False, adapter=self.key, version=self.version, status=status,
                error="The model is not ready in this environment; no prediction was produced.",
                duration_ms=(time.perf_counter() - started) * 1000,
            )
            self._log(result)
            return result
        result = self._infer_ready(payload)
        result.duration_ms = (time.perf_counter() - started) * 1000
        self._log(result)
        return result

    def _infer_ready(self, payload: Any) -> AdapterResult:
        # Every registered adapter is executed by its owning service, so even a
        # fully provisioned model cannot be run from the gateway registry.
        return AdapterResult(
            ok=False, adapter=self.key, version=self.version, status="INFERENCE_UNVERIFIED",
            error="Inference is executed by the owning service, not the gateway registry.",
        )

    def _log(self, result: AdapterResult) -> None:
        # Never log inputs, images, prompts or user identity.
        logger.info(
            "ml_inference adapter=%s version=%s status=%s ok=%s duration_ms=%.1f",
            result.adapter, result.version, result.status, result.ok, result.duration_ms,
        )

    def describe(self) -> Dict[str, Any]:
        status = self.status()
        return {
            "key": self.key, "title": self.title, "version": self.version,
            "capability": self.capability_key, "status": status.get("status"),
        }


class VelarisImageClassifierAdapter(ModelAdapter):
    """One of VELARIS's image classifiers (type, style, gemstone)."""

    capability_key = "velaris_classifiers"

    def __init__(self, key: str, title: str, version: str = "efficientnet-b0") -> None:
        self.key = key
        self.title = title
        self.version = version

    def validate_input(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        if not payload.get("image"):
            raise ValueError("image is required")
        decode_image_data_url(payload["image"])
        return {"image": True}

    def preprocess(self, payload: Dict[str, Any]) -> PreprocessedImage:
        self.validate_input(payload)
        return preprocess_image(payload["image"], target=300)


class CatVTONAdapter(ModelAdapter):
    key = "catvton"
    title = "CatVTON photorealistic try-on"
    version = "catvton-hf"
    capability_key = "catvton"

    def validate_input(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        if not payload.get("person_image"):
            raise ValueError("person_image is required")
        if not payload.get("garment_image"):
            raise ValueError("garment_image is required")
        decode_image_data_url(payload["person_image"])
        decode_image_data_url(payload["garment_image"])
        if payload.get("mask") is not None:
            decode_image_data_url(payload["mask"])
        return {"person_image": True, "garment_image": True, "mask": payload.get("mask") is not None}

    def preprocess(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.validate_input(payload)
        return {
            "person": preprocess_image(payload["person_image"], target=None).summary(),
            "garment": preprocess_image(payload["garment_image"], target=None).summary(),
        }


class AvatarReconstructionAdapter(ModelAdapter):
    key = "avatar_reconstruction"
    title = "Photorealistic avatar reconstruction"
    version = "pipeline-v1"
    capability_key = "avatar_reconstruction"

    def validate_input(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        if payload.get("consent") is not True:
            raise ValueError("explicit consent is required")
        decode_image_data_url(payload.get("image"))
        return {"image": True, "consent": True}

    def preprocess(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.validate_input(payload)
        return preprocess_image(payload["image"], target=None).summary()

    def _infer_ready(self, payload: Any) -> AdapterResult:
        from . import avatar_reconstruction
        try:
            outcome = avatar_reconstruction.reconstruct(
                user_id="", data_url=payload["image"], consent=True,
            )
        except Exception as exc:  # structured failure, never a fake avatar
            return AdapterResult(ok=False, adapter=self.key, version=self.version, status="INFERENCE_FAILED", error=str(exc)[:160])
        return AdapterResult(
            ok=outcome.get("available") is True, adapter=self.key, version=self.version,
            status=str(outcome.get("status") or "INFERENCE_UNVERIFIED"),
            output=outcome, error=None if outcome.get("available") else str(outcome.get("message") or ""),
        )


class ModelRegistry:
    """Registration and versioning of every model integration."""

    def __init__(self) -> None:
        self._adapters: Dict[str, ModelAdapter] = {}

    def register(self, adapter: ModelAdapter) -> None:
        if not adapter.key or not adapter.version:
            raise ValueError("an adapter needs a key and a version")
        if adapter.key in self._adapters:
            raise ValueError(f"adapter already registered: {adapter.key}")
        self._adapters[adapter.key] = adapter

    def get(self, key: str) -> Optional[ModelAdapter]:
        return self._adapters.get(key)

    def describe(self) -> list[Dict[str, Any]]:
        return [adapter.describe() for adapter in self._adapters.values()]


REGISTRY = ModelRegistry()


def register_default_adapters(registry: ModelRegistry = REGISTRY) -> ModelRegistry:
    registry.register(VelarisImageClassifierAdapter("velaris_type_classifier", "VELARIS type classifier"))
    registry.register(VelarisImageClassifierAdapter("velaris_style_classifier", "VELARIS style classifier"))
    registry.register(VelarisImageClassifierAdapter("velaris_gemstone_detector", "VELARIS gemstone detector"))
    registry.register(CatVTONAdapter())
    registry.register(AvatarReconstructionAdapter())
    return registry


register_default_adapters()
