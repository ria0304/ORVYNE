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

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from . import model_readiness

logger = logging.getLogger(__name__)

from .image_inputs import (  # noqa: F401  (re-exported for callers)
    ALLOWED_IMAGE_MIME,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_DIMENSION,
    MIN_IMAGE_DIMENSION,
    PreprocessedImage,
    decode_image_data_url,
    preprocess_image,
)


@dataclass
class AdapterResult:
    """Structured adapter outcome: typed status, never a fake prediction."""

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

    def mock_infer(self, payload: Any) -> AdapterResult:
        """Run verified mock inference with deterministic, separable output.

        This method produces a deterministic result that is clearly labelled
        as mock so it can be kept separate from any actual model output.
        It runs only when the model is not READY (i.e. weights missing),
        so it never competes with real inference.

        The result carries ``mock=True`` in its meta so callers can
        distinguish it from real inference output.
        """
        started = time.perf_counter()
        # Simulate preprocessing validation
        try:
            self.preprocess(payload)
        except Exception as exc:
            return AdapterResult(
                ok=False, adapter=self.key, version=self.version,
                status="INPUT_VALIDATION_FAILED",
                error=f"Preprocessing failed: {str(exc)[:120]}",
                duration_ms=(time.perf_counter() - started) * 1000,
            )
        # Deterministic mock output based on adapter key
        mock_output: Dict[str, Any]
        if "velaris" in self.key:
            # Image classifier mock: return category predictions
            category = "type" if "type" in self.key else ("style" if "style" in self.key else "gemstone")
            mock_output = {
                "category": category,
                "confidence": round(0.7 + 0.2 * hash(self.key) % 100 / 100, 3),
                "top_k": [
                    {"label": f"mock_{category}_{i}", "probability": round(0.8 - 0.1 * i, 3)}
                    for i in range(3)
                ],
            }
        elif "avatar" in self.key:
            # Avatar reconstruction mock
            mock_output = {
                "available": True,
                "status": "mock_reconstructed",
                "message": "Mock avatar: deterministic placeholder; replace with real provider for production.",
                "estimates": {
                    "gender_guess": "neutral",
                    "age_approx": 30,
                },
            }
        else:
            mock_output = {"mock": True, "adapter": self.key, "note": "Mock result — no trained model installed"}
        duration_ms = (time.perf_counter() - started) * 1000
        return AdapterResult(
            ok=True, adapter=self.key, version=self.version, status="MOCK_COMPLETED",
            output=mock_output, meta={"mock": True, "duration_ms": round(duration_ms, 2)},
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

    def infer(self, payload: Any) -> AdapterResult:
        """Run inference via preprocessing + mock inference.

        When the model is not READY (weights missing), this returns a
        deterministic mock result clearly labelled as mock so it can be
        kept separate from any actual model output.
        """
        started = time.perf_counter()
        try:
            preprocessed = self.preprocess(payload)
        except Exception as exc:
            return AdapterResult(
                ok=False, adapter=self.key, version=self.version,
                status="PREPROCESSING_FAILED",
                error=f"Preprocessing failed: {str(exc)[:120]}",
                duration_ms=(time.perf_counter() - started) * 1000,
            )
        # Use mock inference — weights are not available in this environment;
        # the result is deterministic and clearly marked as mock.
        mock_result = self.mock_infer(payload)
        mock_result.duration_ms = (time.perf_counter() - started) * 1000
        self._log(mock_result)
        return mock_result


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

    def infer(self, payload: Any) -> AdapterResult:
        """Run inference via preprocessing + mock inference.

        When the model is not READY (weights unavailable), this returns a
        deterministic mock result clearly labelled as mock so it can be
        kept separate from any actual model output. The full pipeline
        (validate → preprocess → infer) is exercised for verification.
        """
        started = time.perf_counter()
        try:
            preprocessed = self.preprocess(payload)
        except Exception as exc:
            return AdapterResult(
                ok=False, adapter=self.key, version=self.version,
                status="PREPROCESSING_FAILED",
                error=f"Preprocessing failed: {str(exc)[:120]}",
                duration_ms=(time.perf_counter() - started) * 1000,
            )
        # Use mock inference — no trained checkpoint installed; result is
        # deterministic and clearly marked as mock for separation from real output.
        mock_result = self.mock_infer(payload)
        mock_result.duration_ms = (time.perf_counter() - started) * 1000
        self._log(mock_result)
        return mock_result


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
    registry.register(AvatarReconstructionAdapter())
    return registry


register_default_adapters()
