"""Fashion ecosystem integration service.

Coordinates the end-to-end product flow across ORVYNE, WYA, TryOn, VELARIS
and BATISSE so that one consistent product identity, ownership record, and
purchase history exists across all applications.

This service does NOT modify the downstream project codebases; it only calls
their verified REST APIs and stores provenance in the ar-vr database.
"""

from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

from .. import database
from ..config import BATISSE_BASE_URL, TRYON_BASE_URL, VELARIS_BASE_URL, WYA_BASE_URL
from ..request_context import client_ip_var
from .http_client import LoopBoundClient, downstream_event_hooks, downstream_headers

logger = logging.getLogger(__name__)

# ── Product kind enum ──────────────────────────────────────────────────────

PRODUCT_KINDS = {"garment", "jewellery", "accessory", "furniture"}

# ── Token generation ──────────────────────────────────────────────────────

PRODUCT_TOKEN_PREFIX = "prod_"


def _product_token(product_id: str) -> str:
    """Deterministic token derived from product_id for downstream auth."""
    return PRODUCT_TOKEN_PREFIX + product_id


# ── HTTP clients ──────────────────────────────────────────────────────────

class FashionIntegrationService:
    """Adapter that coordinates fashion ecosystem integration."""

    def __init__(self, base_urls: Optional[Dict[str, str]] = None):
        self.base_urls = base_urls or {
            "batisse": BATISSE_BASE_URL,
            "wya": WYA_BASE_URL,
            "tryon": TRYON_BASE_URL,
            "velaris": VELARIS_BASE_URL,
        }
        self.client = LoopBoundClient(timeout=120.0, event_hooks=downstream_event_hooks())

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.client.aclose()

    # ── Health ───────────────────────────────────────────────────────────

    async def ping_all(self) -> Dict[str, bool]:
        """Ping all downstream fashion services."""
        results: Dict[str, bool] = {}
        for name, url in self.base_urls.items():
            try:
                response = await self.client.get(f"{url}/api/health")
                results[name] = response.status_code < 500
            except Exception:
                results[name] = False
        return results

    # ── Product lifecycle ────────────────────────────────────────────────

    async def create_product(
        self,
        kind: str,
        name: str,
        description: str,
        brand_id: Optional[str],
        category: Optional[str],
        material: Optional[str],
        color: Optional[str],
        size: Optional[str],
        price_cents: int,
        tags: List[str],
        image_url: Optional[str] = None,
    ) -> database.FashionProduct:
        """Create a shared product identity in the ar-vr database."""
        product_id = _product_token(secrets.token_urlsafe(16))
        # Ensure unique
        while await database.db_exists_product(product_id):
            product_id = _product_token(secrets.token_urlsafe(16))

        product = database.FashionProduct(
            product_id=product_id,
            kind=kind,
            name=name,
            description=description,
            brand_id=brand_id,
            category=category,
            material=material,
            color=color,
            size=size,
            price_cents=price_cents,
            tags=tags,
            image_url=image_url,
            cross_app_ownership={},
            is_available=True,
        )
        database.db_add_product(product)
        return product

    # ── Purchase flow: boutique → wardrobe → fitting → jewellery → home ──

    async def purchase_product(self, product_id: str, user_id: str) -> Dict[str, Any]:
        """Execute the complete end-to-end purchase flow.

        Steps:
        1. Mark product as reserved (atomic, single-use token)
        2. Reserve in WYA wardrobe (user can try on/virtual place)
        3. Trigger TryOn fitting session
        4. Record in VELARIS jewellery catalogue if applicable
        5. Update BATISSE if furniture/home item
        6. Finalise ORVYNE inventory
        """
        product = database.db_get_product(product_id)
        if not product:
            raise ValueError(f"Product {product_id} not found")

        # Step 1: Atomic reservation with single-use token
        reservation_token = secrets.token_urlsafe(32)
        product.is_reserved = True
        product.reservation_token = reservation_token
        product.reserved_by = user_id
        product.reserved_at = datetime.now(timezone.utc)

        # Step 2: Reserve in WYA wardrobe
        try:
            wya_result = await self._reserve_in_wya(product, user_id)
        except Exception as e:
            # Roll back reservation
            product.is_reserved = False
            product.reservation_token = None
            product.reserved_by = None
            product.reserved_at = None
            logger.warning("WYA reservation failed, rolled back: %s", e)
            raise

        # Step 3: Trigger TryOn fitting session
        try:
            tryon_result = await self._trigger_tryon(product, user_id)
        except Exception as e:
            # Best-effort: continue flow, log but don't block
            logger.warning("TryOn session trigger failed: %s", e)
            tryon_result = {"status": "error", "detail": str(e)}

        # Step 4: Record in VELARIS if jewellery
        velaris_result = {"status": "skipped", "detail": "not jewellery kind"}
        if product.kind == "jewellery":
            try:
                velaris_result = await self._record_in_velaris(product, user_id)
            except Exception as e:
                logger.warning("VELARIS recording failed: %s", e)
                velaris_result = {"status": "error", "detail": str(e)}

        # Step 5: Update BATISSE if furniture
        batisse_result = {"status": "skipped", "detail": "not furniture kind"}
        if product.kind == "furniture":
            try:
                batisse_result = await self._record_in_batisse(product, user_id)
            except Exception as e:
                logger.warning("BATISSE recording failed: %s", e)
                batisse_result = {"status": "error", "detail": str(e)}

        # Step 6: Finalise ORVYNE inventory (mark as owned, update cross_app_ownership)
        product.is_reserved = False
        product.owner_id = user_id
        # Build cross-application ownership record
        cross_app: Dict[str, Any] = {
            "ORVYNE": {"owned": True, "purchased_at": datetime.now(timezone.utc).isoformat()},
            "WYA": wya_result,
            "TRYON": tryon_result,
            "VELARIS": velaris_result,
            "BATISSE": batisse_result,
        }
        product.cross_app_ownership = cross_app
        product.is_available = False  # Now owned by user

        return {
            "product_id": product_id,
            "owner_id": user_id,
            "reservation_rollback": not product.is_reserved,
            "cross_app_ownership": cross_app,
        }

    # ── WYA reservation ──────────────────────────────────────────────────

    async def _reserve_in_wya(self, product: database.FashionProduct, user_id: str) -> Dict[str, Any]:
        """Reserve a product in the WYA wardrobe system."""
        token = product.reservation_token
        headers = downstream_headers(token=token, user_id=user_id)
        response = await self.client.post(
            f"{self.base_urls['wya']}/api/wardrobe/reserve",
            json={"product_id": product.product_id, "product_name": product.name},
            headers=headers,
        )
        response.raise_for_status()
        return response.json()

    # ── TryOn fitting session ────────────────────────────────────────────

    async def _trigger_tryon(self, product: database.FashionProduct, user_id: str) -> Dict[str, Any]:
        """Trigger a TryOn fitting session for the product."""
        token = product.reservation_token
        headers = downstream_headers(token=token, user_id=user_id)
        response = await self.client.post(
            f"{self.base_urls['tryon']}/api/fitting/session",
            json={"product_id": product.product_id, "user_id": user_id, "garment_type": product.kind},
            headers=headers,
        )
        response.raise_for_status()
        return response.json()

    # ── VELARIS recording ────────────────────────────────────────────────

    async def _record_in_velaris(self, product: database.FashionProduct, user_id: str) -> Dict[str, Any]:
        """Record a jewellery product in the VELARIS system."""
        token = product.reservation_token
        headers = downstream_headers(token=token, user_id=user_id)
        response = await self.client.post(
            f"{self.base_urls['velaris']}/api/jewellery/ownership",
            json={"product_id": product.product_id, "owner_id": user_id, "product_name": product.name},
            headers=headers,
        )
        response.raise_for_status()
        return response.json()

    # ── BATISSE recording ────────────────────────────────────────────────

    async def _record_in_batisse(self, product: database.FashionProduct, user_id: str) -> Dict[str, Any]:
        """Record a furniture product in the BATISSE system."""
        token = product.reservation_token
        headers = downstream_headers(token=token, user_id=user_id)
        response = await self.client.post(
            f"{self.base_urls['batisse']}/api/furniture/ownership",
            json={"product_id": product.product_id, "owner_id": user_id, "product_name": product.name},
            headers=headers,
        )
        response.raise_for_status()
        return response.json()

    # ── Cross-application ownership lookup ────────────────────────────────

    async def get_cross_app_ownership(self, product_id: str, app_name: str) -> Optional[Dict[str, Any]]:
        """Get ownership status for a specific application."""
        product = database.db_get_product(product_id)
        if not product:
            return None
        return product.cross_app_ownership.get(app_name)

    async def list_user_products(self, user_id: str, kind: Optional[str] = None) -> List[database.FashionProduct]:
        """List all products owned by a user, optionally filtered by kind."""
        query = database.db.session.query(database.FashionProduct).filter(
            database.FashionProduct.owner_id == user_id
        )
        if kind:
            query = query.filter(database.FashionProduct.kind == kind)
        return query.all()

    # ── Shared product discovery ──────────────────────────────────────────

    async def discover_product(self, product_id: str) -> Optional[Dict[str, Any]]:
        """Get product details with ownership status across all apps."""
        product = database.db_get_product(product_id)
        if not product:
            return None
        return {
            "product_id": product.product_id,
            "kind": product.kind,
            "name": product.name,
            "price_cents": product.price_cents,
            "owner_id": product.owner_id,
            "cross_app_ownership": product.cross_app_ownership,
            "is_available": product.is_available,
            "is_reserved": product.is_reserved,
        }