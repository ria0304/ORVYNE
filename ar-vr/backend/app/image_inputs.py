"""Validated image inputs for model pipelines.

One implementation of image decoding, bounding and metadata stripping, shared
by the adapter registry and the avatar reconstruction pipeline. Nothing here
trusts a client-provided MIME type or keeps EXIF metadata.
"""

from __future__ import annotations

import base64
import binascii
import io
from dataclasses import dataclass
from typing import Any, Dict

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


def preprocess_image(value: Any, *, target: int | None = 300, max_side: int = 1024) -> PreprocessedImage:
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
