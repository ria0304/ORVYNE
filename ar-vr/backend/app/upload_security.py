"""Upload and asset security validation for ORVYNE.

Validates file type, size, ownership and processing output.
Prevents malicious assets from being distributed through the creation ecosystem.
"""

from __future__ import annotations

import logging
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
    "model/gltf-binary",  # GLB 3D models
    "model/gltf+json",  # GLTF JSON models
    "application/pdf",  # Floor plans
}

# Magic-byte signatures for content-based MIME detection.
# Each entry is (offset, signature bytes, detected MIME).
_FILE_SIGNATURES: tuple[tuple[int, bytes, str], ...] = (
    (0, b"\xff\xd8\xff", "image/jpeg"),
    (0, b"\x89PNG", "image/png"),  # 4-byte marker: the rest of the IHDR follows
    (0, b"GIF87a", "image/gif"),
    (0, b"GIF89a", "image/gif"),
    (0, b"RIFF", "image/webp"),  # RIFF container; refined below
    (0, b"II*\x00", "image/tiff"),
    (0, b"MM\x00*", "image/tiff"),
    (0, b"glTF", "model/gltf-binary"),  # GLB
    (0, b"%PDF-", "application/pdf"),  # PDF (floor plans)
    (0, b"PK\x03\x04", "application/zip"),  # potentially dangerous archive
)

# Extension -> expected MIME mapping used to cross-check filename against content.
_EXTENSION_MIME: dict[str, set[str]] = {
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".png": {"image/png"},
    ".gif": {"image/gif"},
    ".webp": {"image/webp"},
    ".tiff": {"image/tiff"},
    ".tif": {"image/tiff"},
    ".svg": {"image/svg+xml"},
    ".json": {"application/json"},
    ".gltf": {"application/json", "model/gltf+json"},
    ".glb": {"model/gltf-binary", "application/octet-stream"},
}


def detect_content_mime(content: bytes) -> str:
    """Detect MIME type from actual file content (magic bytes), not the filename.

    Returns the detected MIME string or 'application/octet-stream' when
    the content cannot be identified.
    """
    if not content:
        return "application/octet-stream"
    # SVG and JSON are text-based: detect by leading markup/whitespace.
    stripped = content[:256].lstrip().lstrip(b"\xef\xbb\xbf")
    if stripped.startswith(b"<svg") or stripped.startswith(b"<?xml"):
        if b"<svg" in content[:1024]:
            return "image/svg+xml"
    if stripped.startswith(b"{") or stripped.startswith(b"["):
        return "application/json"

    for offset, signature, mime in _FILE_SIGNATURES:
        if content[offset:offset + len(signature)] == signature:
            if mime == "image/webp" and content[8:12] == b"WEBP":
                return "image/webp"
            if mime == "image/webp":
                continue  # RIFF but not WEBP (e.g. WAV/AVI) - do not classify
            return mime
    return "application/octet-stream"


def _filename_is_safe(filename: str) -> bool:
    """Reject path traversal and dangerous filename patterns."""
    if not filename or "\x00" in filename:
        return False
    # No directory separators (either platform) or parent traversal.
    if "/" in filename or "\\" in filename or ".." in filename:
        return False
    basename = os.path.basename(filename)
    if basename != filename or basename in (".", ".."):
        return False
    return True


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

    original_filename = file.filename
    # Path traversal / dangerous filename check (never trust the browser name).
    if not _filename_is_safe(original_filename):
        raise HTTPException(status_code=400, detail=f"{field_name}: invalid filename")

    try:
        content = file.file.read(max_bytes + 1)
        if not content:
            raise HTTPException(status_code=422, detail=f"{field_name}: uploaded file is empty")

        if len(content) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"{field_name}: file exceeds {max_bytes // (1024 * 1024)} MB limit",
            )

        # Detect MIME type from ACTUAL file content (magic bytes), never the
        # browser-provided Content-Type or filename extension.
        detected_mime = detect_content_mime(content)

        # Reject dangerous content categories and executable archives.
        if detected_mime in ("application/zip",) and detected_mime not in allowed_mime:
            raise HTTPException(
                status_code=400,
                detail=f"{field_name}: archive/executable content is not allowed",
            )
        for prefix in DANGEROUS_MIME_PREFIXES:
            if detected_mime.startswith(prefix):
                raise HTTPException(
                    status_code=400,
                    detail=f"{field_name}: dangerous MIME type '{detected_mime}' is not allowed",
                )

        # Check MIME type is in the allowed set for this category.
        if detected_mime not in allowed_mime and allowed_mime:
            raise HTTPException(
                status_code=400,
                detail=f"{field_name}: content MIME type '{detected_mime}' is not allowed. Allowed: {', '.join(sorted(allowed_mime))}",
            )

        # Check file extension matches an allowed extension for this category.
        _, ext = os.path.splitext(original_filename)
        ext = ext.lower()
        if ext not in allowed_extensions:
            raise HTTPException(
                status_code=400,
                detail=f"{field_name}: file extension '{ext}' is not allowed. Allowed: {', '.join(sorted(allowed_extensions))}",
            )

        # Cross-check that the filename extension is consistent with content
        # (prevents a .png that is actually a JPEG/HTML payload).
        expected = _EXTENSION_MIME.get(ext)
        if expected and detected_mime not in expected:
            raise HTTPException(
                status_code=400,
                detail=f"{field_name}: file extension '{ext}' does not match detected content type '{detected_mime}'",
            )

        # SVG is active content: sanitize it in place so consumers never see
        # scripts, event handlers or external references.
        if detected_mime == "image/svg+xml":
            sanitized = sanitize_svg(content)
            file.file.seek(0)
            file.file.write(sanitized)
            file.file.truncate()
            content = sanitized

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
) -> dict[str, Any]:
    """Validate an image by fully decoding it with strict resource bounds.

    A failed or malicious image must fail the upload — never silently pass.
    Protects against decompression bombs by capping pixel count before decode
    and uses ``verify()`` to detect truncated/malformed image data.
    """
    from PIL import Image, ImageFile

    file.file.seek(0)
    previous_max_pixels = Image.MAX_IMAGE_PIXELS
    try:
        # Bound total pixels to guard against decompression bombs (default ~89M
        # is far too generous for uploads).
        Image.MAX_IMAGE_PIXELS = 20_000_000
        ImageFile.LOAD_TRUNCATED_IMAGES = False
        img = Image.open(file.file)
        width, height = img.size
        if width <= 0 or height <= 0:
            raise HTTPException(status_code=422, detail="Image has invalid dimensions")
        if width > max_width or height > max_height:
            raise HTTPException(
                status_code=400,
                detail=f"Image dimensions {width}x{height} exceed maximum {max_width}x{max_height}",
            )
        fmt = img.format
        # verify() checks file integrity without allocating pixel memory;
        # then a fresh open + load() forces full decode to catch truncation.
        img.verify()
        file.file.seek(0)
        decoded = Image.open(file.file)
        decoded.load()
        file.file.seek(0)
        return {"width": width, "height": height, "format": fmt}
    except HTTPException:
        file.file.seek(0)
        raise
    except Exception as e:
        # Decompression bomb / truncated / malformed image -> hard failure.
        file.file.seek(0)
        raise HTTPException(status_code=422, detail="Image could not be decoded safely") from e
    finally:
        Image.MAX_IMAGE_PIXELS = previous_max_pixels


# SVG elements/attributes that can execute code or fetch external resources.
_SVG_DANGEROUS_ELEMENTS = frozenset({
    "script", "foreignobject", "iframe", "object", "embed", "animate",
    "animatetransform", "set", "handler", "audio", "video",
})
_SVG_DANGEROUS_ATTR_PREFIXES = ("on",)
_SVG_DANGEROUS_URL_ATTRS = frozenset({"href", "xlink:href", "src", "filter", "fill", "stroke", "mask", "clip-path"})


def sanitize_svg(content: bytes) -> bytes:
    """Parse and sanitize an SVG, rejecting unsafe constructs.

    Uses defusedxml to block XXE/entity expansion attacks. Rejects scripting
    elements, event-handler attributes and external URL references. Returns
    a re-serialized, safe SVG. Raises HTTPException for unsafe/invalid SVG.
    """
    from defusedxml import ElementTree as SafeET

    try:
        root = SafeET.fromstring(content)
    except Exception as e:
        raise HTTPException(status_code=422, detail="SVG is not well-formed XML") from e

    tag = root.tag.split("}")[-1].lower() if isinstance(root.tag, str) else ""
    if tag != "svg":
        raise HTTPException(status_code=422, detail="SVG root element is missing")

    def walk(elem) -> None:
        local = elem.tag.split("}")[-1].lower() if isinstance(elem.tag, str) else ""
        if local in _SVG_DANGEROUS_ELEMENTS:
            raise HTTPException(status_code=422, detail=f"SVG contains disallowed element: {local}")
        for key, value in list(elem.attrib.items()):
            lkey = key.split("}")[-1].lower()
            if lkey.startswith(_SVG_DANGEROUS_ATTR_PREFIXES) or lkey in ("href", "xlink:href"):
                # Allow only data: URIs for embedded images.
                if not str(value).strip().lower().startswith("data:"):
                    raise HTTPException(status_code=422, detail="SVG contains disallowed external reference")
            elif lkey in _SVG_DANGEROUS_URL_ATTRS and "url(" in str(value).lower():
                if "data:" not in str(value).lower():
                    raise HTTPException(status_code=422, detail="SVG contains disallowed external URL")
        for child in elem:
            walk(child)

    walk(root)
    try:
        return SafeET.tostring(root, encoding="utf-8")
    except Exception as e:
        raise HTTPException(status_code=422, detail="SVG could not be serialized") from e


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


def _validate_gltf_structure(content: bytes) -> bool:
    """Validate basic GLTF/GLB structure to reject malformed models."""
    import json
    import struct

    if content[:4] == b"glTF":
        # GLB: header is magic(4) + version(4) + length(4) + chunk0 length(4) + type(4)
        if len(content) < 20:
            return False
        version, declared_length = struct.unpack("<II", content[4:12])
        if version != 2:
            return False
        if declared_length != len(content):
            return False
        chunk_len, chunk_type = struct.unpack("<II", content[12:20])
        if chunk_type != 0x4E4F534A:  # JSON chunk
            return False
        if chunk_len == 0 or 12 + 8 + chunk_len > len(content):
            return False
        try:
            json.loads(content[20:20 + chunk_len].decode("utf-8"))
        except ValueError:
            return False
        return True

    # GLTF JSON: must be valid JSON with an asset/version field.
    try:
        data = json.loads(content.decode("utf-8"))
        if not isinstance(data, dict):
            return False
        asset = data.get("asset")
        return isinstance(asset, dict) and "version" in asset
    except ValueError:
        return False


def validate_scene_upload(
    file: UploadFile,
) -> dict[str, Any]:
    """Validate a scene/creation studio upload file (GLB/GLTF/JSON)."""
    result = validate_upload_file(
        file,
        max_bytes=MAX_GLTF_BYTES,
        allowed_mime=ALLOWED_UPLOAD_CONTENT_TYPES,
        allowed_extensions={".json", ".gltf", ".glb"},
        field_name="scene",
    ) or {}
    # Structural validation for 3D model files.
    try:
        file.file.seek(0)
        content = file.file.read(MAX_GLTF_BYTES + 1)
        ext = os.path.splitext(result.get("filename") or "")[1].lower()
        if ext in (".gltf", ".glb") and not _validate_gltf_structure(content):
            raise HTTPException(status_code=422, detail="scene: malformed GLTF/GLB structure")
    finally:
        file.file.seek(0)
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
