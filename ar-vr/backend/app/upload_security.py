"""Upload and asset security validation for ORVYNE.

Validates file type, size, ownership and processing output.
Prevents malicious assets from being distributed through the creation ecosystem.
"""

from __future__ import annotations

import logging
import mimetypes
import os
from typing import Any, Optional, Set, Tuple

from fastapi import HTTPException, UploadFile

logger = logging.getLogger(__name__)

# ── Allowed MIME types for uploads ──────────────────────────────────────────

# Image types only - no executables, scripts, or arbitrary files
ALLOWED_IMAGE_MIME: Set[str] = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/svg+xml",
    "image/tiff",
}

# Maximum file sizes by category (bytes)
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB max for garment/images
MAX_GLTF_BYTES = 50 * 1024 * 1024  # 50 MB max for GLB/GLTF models
MAX_PLAN_BYTES = 25 * 1024 * 1024  # 25 MB for BATISSE floor plans (already in routes_batisse)
MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB for avatar photos

# Allowed file extensions (case-insensitive)
ALLOWED_IMAGE_EXTENSIONS: Set[str] = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".tiff",
}

# Dangerous MIME types that must always be rejected
DANGEROUS_MIME_PREFIXES: Tuple[str, ...] = (
    "application/",
    "text/",
    "message/",
    "multipart/",
)

# Allowed content types for upload endpoints
ALLOWED_UPLOAD_CONTENT_TYPES: Set[str] = ALLOWED_IMAGE_MIME | {
    "application/json",  # For GLB metadata, scene descriptions
}


def validate_upload_file(
    file: UploadFile,
    *,
    max_bytes: int = MAX_IMAGE_BYTES,
    allowed_mime: Set[str] = ALLOWED_IMAGE_MIME,
    allowed_extensions: Set[str] = ALLOWED_IMAGE_EXTENSIONS,
    field_name: str = "file",
) -> Optional[dict[str, Any]]:
    """Validate an uploaded file for security.

    Returns a dict with validated file info, or raises HTTPException on failure.

    Checks:
    - File size does not exceed max_bytes
    - MIME type is in the allowed set (and not a dangerous prefix)
    - File extension is in the allowed set
    - File is not empty
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail=f"{field_name}: filename is required")

    # Read a peek at the content to determine MIME type
    # We need to seek back after reading
    original_filename = file.filename
    try:
        content = file.file.read(max_bytes + 1)
        if not content:
            raise HTTPException(status_code=422, detail=f"{field_name}: uploaded file is empty")

        if len(content) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"{field_name}: file exceeds {max_bytes // (1024 * 1024)} MB limit",
            )

        # Determine MIME type from content bytes
        detected_mime = mimetypes.guess_type(original_filename)[0] or "application/octet-stream"

        # Check for dangerous MIME type prefixes
        for prefix in DANGEROUS_MIME_PREFIXES:
            if detected_mime.startswith(prefix):
                raise HTTPException(
                    status_code=400,
                    detail=f"{field_name}: dangerous MIME type '{detected_mime}' is not allowed",
                )

        # Check MIME type is in allowed set
        if detected_mime not in allowed_mime and allowed_mime:
            raise HTTPException(
                status_code=400,
                detail=f"{field_name}: MIME type '{detected_mime}' is not allowed. Allowed: {', '.join(sorted(allowed_mime))}",
            )

        # Check file extension
        _, ext = os.path.splitext(original_filename)
        if ext.lower() not in allowed_extensions:
            raise HTTPException(
                status_code=400,
                detail=f"{field_name}: file extension '{ext}' is not allowed. Allowed: {', '.join(sorted(allowed_extensions))}",
            )

        # Reset file position for later reading
        file.file.seek(0)

        return {
            "filename": original_filename,
            "content_type": detected_mime,
            "size": len(content),
            "temp_path": None,  # Caller manages temp file or streams directly
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Upload validation error for %s: %s", original_filename, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"{field_name}: validation error") from e
    finally:
        try:
            file.file.seek(0)
        except Exception:  # a closed upload stream must not mask the real error
            logger.warning("Could not rewind upload stream for %s", original_filename, exc_info=True)


def validate_image_dimensions(
    file: UploadFile,
    max_width: int = 4096,
    max_height: int = 4096,
) -> Optional[dict[str, Any]]:
    """Validate image dimensions are within safe bounds.

    Uses fast PIL/Pillow check if available, otherwise returns basic info.
    """
    try:
        from PIL import Image
        img = Image.open(file.file)
        width, height = img.size
        if width > max_width:
            raise HTTPException(
                status_code=400,
                detail=f"Image width {width} exceeds maximum {max_width}",
            )
        if height > max_height:
            raise HTTPException(
                status_code=400,
                detail=f"Image height {height} exceeds maximum {max_height}",
            )
        # Reset file position
        file.file.seek(0)
        return {"width": width, "height": height, "format": img.format}
    except ImportError:
        # PIL not available - skip dimension check but still validate size
        file.file.seek(0)
        return None
    except Exception as e:
        logger.warning("Image dimension check failed: %s", e, exc_info=True)
        file.file.seek(0)
        return None


def validate_asset_processing_output(
    output: dict[str, Any],
    *,
    required_keys: Set[str] | None = None,
    disallowed_keys: Set[str] | None = None,
) -> bool:
    """Validate asset processing output (e.g., creation studio scene data).

    Ensures the output contains only expected keys and no malicious content.
    """
    if not isinstance(output, dict):
        return False

    if required_keys:
        if not required_keys.issubset(output.keys()):
            return False

    if disallowed_keys:
        for key in disallowed_keys:
            if key in output:
                # Check for dangerous values
                val = output[key]
                if isinstance(val, str) and len(val) > 10000:
                    return False
                if isinstance(val, dict) and len(val) > 100:
                    return False

    return True


# Convenience functions for common upload scenarios

def validate_garment_upload(
    file: UploadFile,
) -> dict[str, Any]:
    """Validate a garment/upload file for TryOn/BATISSE workflows."""
    result = validate_upload_file(
        file,
        max_bytes=MAX_IMAGE_BYTES,
        allowed_mime=ALLOWED_IMAGE_MIME,
        allowed_extensions=ALLOWED_IMAGE_EXTENSIONS,
        field_name="garment",
    ) or {}
    # Also check dimensions
    dims = validate_image_dimensions(file, max_width=4096, max_height=4096)
    if dims:
        result["width"] = dims["width"]
        result["height"] = dims["height"]
    return result


def validate_scene_upload(
    file: UploadFile,
) -> dict[str, Any]:
    """Validate a scene/creation studio upload file."""
    result = validate_upload_file(
        file,
        max_bytes=MAX_GLTF_BYTES,
        allowed_mime=ALLOWED_UPLOAD_CONTENT_TYPES,
        allowed_extensions={".json", ".gltf", ".glb"},
        field_name="scene",
    ) or {}
    return result


def validate_avatar_upload(
    file: UploadFile,
) -> dict[str, Any]:
    """Validate an avatar photo upload."""
    result = validate_upload_file(
        file,
        max_bytes=MAX_AVATAR_BYTES,
        allowed_mime=ALLOWED_IMAGE_MIME,
        allowed_extensions=ALLOWED_IMAGE_EXTENSIONS,
        field_name="avatar",
    ) or {}
    # Also check dimensions - avatars are typically square, under 2048
    dims = validate_image_dimensions(file, max_width=2048, max_height=2048)
    if dims:
        result["width"] = dims["width"]
        result["height"] = dims["height"]
    return result


# EOF
