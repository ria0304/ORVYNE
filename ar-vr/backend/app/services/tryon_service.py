"""Service adapter for TryOn — Virtual clothing try-on system.

Mediates communication between the ar-vr integration layer and the TryOn
backend. Does NOT modify TryOn code or database; only calls its verified
REST APIs.

Important: The existing TryOn pipeline is image-based only — it does NOT
support complete 3D garment simulation, avatar rigging, or cloth simulation.
Phase 1 provides image-based fitting previews; 3D garment pipeline is
investigated incrementally in later phases.
"""

from __future__ import annotations

import base64
import binascii
import ipaddress
import json
import re
import socket
from urllib.parse import urlsplit

import httpx
from typing import Any, Dict, Optional, List

from ..schemas import (
    UserReference,
    AssetReference,
    AssetType,
)
from ..progression_service import emit_world_event
from .health import health_response_ok
from .http_client import LoopBoundClient, forward_service_token

# TryOn backend base URL
from ..config import (  # configured via config in production
    BATISSE_BASE_URL,
    TRYON_BASE_URL as TRYON_BASE,
    VELARIS_BASE_URL,
    WYA_BASE_URL,
)

_MAX_GARMENT_BYTES = 12 * 1024 * 1024
_GARMENT_CONTENT_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
_SAFE_STATIC_PATH = re.compile(r"^/static/(?:cutouts|uploads|warped)/[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")
_DATA_IMAGE_URL = re.compile(r"^data:image/(?P<type>png|jpeg|webp);base64,(?P<data>[A-Za-z0-9+/=]+)$", re.IGNORECASE)


class TryOnService:
    """Adapter for TryOn project services."""

    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or TRYON_BASE
        self.client = LoopBoundClient(timeout=120.0, event_hooks={"request": [forward_service_token]})

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.client.aclose()

    # ── Health ───────────────────────────────────────────────────────────

    async def ping(self) -> bool:
        """Check if TryOn backend is reachable."""
        try:
            response = await self.client.get(f"{self.base_url}/api/health")
            return health_response_ok(response, {"ok", "healthy"})
        except Exception:
            return False

    # ── Authentication ────────────────────────────────────────────────────

    async def create_user(self) -> Dict[str, Any]:
        """Create a guest user in TryOn backend.

        TryOn uses guest-style auth with X-User-Id header; no password login.
        """
        response = await self.client.post(f"{self.base_url}/api/users")
        response.raise_for_status()
        return response.json()

    # ── Garments ───────────────────────────────────────────────────────────

    async def list_garments(self, user_id: str) -> Dict[str, Any]:
        """List user's garments from TryOn backend."""
        response = await self.client.get(f"{self.base_url}/api/garments", headers={"X-User-Id": user_id})
        response.raise_for_status()
        return response.json()

    async def upload_garment(self, user_id: str, file_data: Dict[str, Any]) -> Dict[str, Any]:
        """Upload a garment image to TryOn backend."""
        response = await self.client.post(f"{self.base_url}/api/uploads", headers={"X-User-Id": user_id}, data=file_data)
        response.raise_for_status()
        return response.json()

    # ── Try-on ────────────────────────────────────────────────────────────

    def _remote_host_is_allowed(self, parsed: urlsplit) -> bool:
        configured = {
            urlsplit(url).netloc.lower()
            for url in (TRYON_BASE, WYA_BASE_URL, VELARIS_BASE_URL, BATISSE_BASE_URL)
            if urlsplit(url).netloc
        }
        if parsed.netloc.lower() in configured:
            return True
        host = parsed.hostname
        if not host:
            return False
        try:
            try:
                literal = ipaddress.ip_address(host)
                addresses = [literal]
            except ValueError:
                port = parsed.port or (443 if parsed.scheme == "https" else 80)
                addresses = [
                    ipaddress.ip_address(info[4][0]) for info in socket.getaddrinfo(host, port)
                ]
        except (ValueError, OSError):
            return False
        return bool(addresses) and all(address.is_global for address in addresses)

    async def _upload_garment_bytes(
        self, raw: bytes, content_type: str, tryon_user_id: str
    ) -> str:
        extension = _GARMENT_CONTENT_TYPES[content_type]
        response = await self.client.post(
            f"{self.base_url}/api/uploads/garment",
            headers={"X-User-Id": tryon_user_id},
            files={"file": (f"gateway-garment{extension}", raw, content_type)},
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("TryOn upload response is not an object")
        for key in ("cutoutUrl", "cutout_url", "url"):
            candidate = data.get(key)
            if isinstance(candidate, str) and _SAFE_STATIC_PATH.fullmatch(candidate):
                return candidate
        raise ValueError("TryOn upload response has no local garment asset")

    async def _prepare_garment_url(self, url: str, tryon_user_id: str) -> str:
        """Convert a gateway-accepted reference into TryOn's local static contract."""
        parsed = urlsplit(url)
        if not parsed.scheme:
            if not _SAFE_STATIC_PATH.fullmatch(parsed.path):
                raise ValueError("garment_image_url must name a local TryOn static file")
            return parsed.path

        if parsed.scheme.lower() == "data":
            match = _DATA_IMAGE_URL.fullmatch(url)
            if not match or len(match.group("data")) > int(_MAX_GARMENT_BYTES * 4 / 3) + 8:
                raise ValueError("garment_image_url must be a supported base64 image data URL")
            try:
                raw = base64.b64decode(match.group("data"), validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError("garment_image_url has invalid base64 data") from exc
            if not raw or len(raw) > _MAX_GARMENT_BYTES:
                raise ValueError("garment_image_url exceeds the TryOn upload limit")
            return await self._upload_garment_bytes(
                raw, f"image/{match.group('type').lower()}", tryon_user_id
            )

        if parsed.scheme.lower() not in ("http", "https"):
            raise ValueError("garment_image_url must be http(s), a data image or a local static path")
        base = urlsplit(self.base_url)
        if parsed.netloc.lower() == base.netloc.lower():
            if parsed.query or parsed.fragment or not _SAFE_STATIC_PATH.fullmatch(parsed.path):
                raise ValueError("garment_image_url must name a local TryOn static file")
            return parsed.path
        if parsed.query or parsed.fragment or not self._remote_host_is_allowed(parsed):
            raise ValueError("garment_image_url host is not allowed for remote import")
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as fetcher:
            current_url = url
            for _ in range(11):  # allow up to 10 redirects + final request
                resp = await fetcher.get(current_url, follow_redirects=False)
                if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("Location")
                    if not location:
                        raise ValueError("redirect without Location header")
                    loc_parsed = urlsplit(location)
                    # Re‑validate the redirect target host
                    if not self._remote_host_is_allowed(loc_parsed):
                        raise ValueError("redirect to disallowed host")
                    current_url = urlsplit(current_url)._replace(
                        netloc=loc_parsed.netloc,
                        path=loc_parsed.path,
                        query=loc_parsed.query,
                        fragment=loc_parsed.fragment,
                    ).geturl()
                    continue
                # final (non‑redirect) response
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if content_type not in _GARMENT_CONTENT_TYPES:
                    raise ValueError("remote garment_image_url is not a supported image")
                raw = resp.content
                if not raw or len(raw) > _MAX_GARMENT_BYTES:
                    raise ValueError("remote garment_image_url exceeds the TryOn upload limit")
                return await self._upload_garment_bytes(raw, content_type, tryon_user_id)
            raise ValueError("too many redirects")

    async def generate_tryon(
        self, garment_image_url: str, avatar: str, category: str, tryon_user_id: str
    ) -> Dict[str, Any]:
        """Image-based try-on: TryOn `POST /api/tryon` (X-User-Id = the user's TryOn guest id).

        TryOn dresses its own stand-in body; it takes no person photo. If it
        rejects a remote or data URL, import the image through TryOn's own
        upload endpoint once and retry with the returned local static asset.
        """
        async def post(value: str) -> httpx.Response:
            return await self.client.post(
                f"{self.base_url}/api/tryon",
                headers={"X-User-Id": tryon_user_id},
                json={"avatar": avatar, "garmentImageUrl": value, "category": category},
            )

        response = await post(garment_image_url)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 400:
                raise
            prepared = await self._prepare_garment_url(garment_image_url, tryon_user_id)
            response = await post(prepared)
            response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("TryOn preview response is not an object")
        url = data.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("TryOn preview response has no url")
        if url.startswith("/"):
            data["url"] = f"{self.base_url}{url}"

        # Award stylist XP for try-on generation
        try:
            emit_world_event(
                db=None,  # Will be provided by caller
                user_id=tryon_user_id,
                kind="tryon_generated",
                detail={"category": category, "has_garment": True},
                dedupe_key=f"tryon:{tryon_user_id}:{category}",
            )
        except Exception:
            pass  # Non-critical; progression is best-effort

        return data

    async def get_tryon_status(self) -> Dict[str, Any]:
        """Pipeline readiness: TryOn `GET /api/tryon/status` (no user needed)."""
        response = await self.client.get(f"{self.base_url}/api/tryon/status")
        response.raise_for_status()
        return response.json()

    # ── Asset reference ────────────────────────────────────────────────────

    async def get_garment_asset(self, garment_id: str, user_id: str) -> Dict[str, Any]:
        """Get garment asset reference from TryOn backend."""
        response = await self.client.get(
            f"{self.base_url}/api/garments/{garment_id}",
            headers={"X-User-Id": user_id},
        )
        response.raise_for_status()
        return response.json()


# Singleton instance — created lazily
_tryon_service: Optional[TryOnService] = None


def get_tryon_service() -> TryOnService:
    """Get or create the TryOn service singleton."""
    global _tryon_service
    if _tryon_service is None:
        _tryon_service = TryOnService()
    return _tryon_service
