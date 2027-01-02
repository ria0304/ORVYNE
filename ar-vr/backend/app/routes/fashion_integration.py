"""Fashion ecosystem integration routes.

End-to-end flow: boutique purchase → WYA wardrobe → TryOn fitting → VELARIS
jewellery → BATISSE furniture → ORVYNE avatar inventory.

All endpoints require authentication and enforce role-based access.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .. import database
from ..auth import get_current_user
from ..services import fashion_integration_service

class SuccessBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    success: bool = True

router = APIRouter(prefix="/api/fashion/integration", tags=["fashion-integration"])


# ── Request/response models ──────────────────────────────────────────────


class ProductCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str = Field(..., description="garment | jewellery | accessory | furniture")
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    brand_id: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=32)
    material: Optional[str] = Field(default=None, max_length=32)
    color: Optional[str] = Field(default=None, max_length=32)
    size: Optional[str] = Field(default=None, max_length=16)
    price_cents: int = Field(..., ge=0, description="Price in cents")
    tags: list[str] = Field(default_factory=list, max_length=32)
    image_url: Optional[str] = Field(default=None, max_length=500)


class PurchaseProductBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(..., min_length=1, max_length=64)


class GetProductBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    product_id: str = Field(..., min_length=1, max_length=64)


class GetCrossAppOwnershipBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    product_id: str = Field(..., min_length=1, max_length=64)
    app_name: str = Field(
        ...,
        description="ORVYNE | WYA | TRYON | VELARIS | BATISSE",
    )


class ListUserProductsBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(..., min_length=1, max_length=64)
    kind: Optional[str] = Field(
        default=None,
        description="garment | jewellery | accessory | furniture",
    )


# ── Endpoints ────────────────────────────────────────────────────────────


@router.post("/products", response_model=SuccessBody, summary="Create shared fashion product")
async def create_product(
    body: ProductCreateBody,
    current_user: dict = Depends(get_current_user),
) -> Any:
    """Create a shared product identity across the ORVYNE ecosystem.

    One product record represents one purchasable item (garment, accessory,
    jewellery piece, furniture) that can be owned, tried on, displayed in
    wardrobes, and worn by avatars. All applications reference this stable
    product_id so ownership and inventory are consistent everywhere.

    The product is initialized with cross_app_ownership = {} and will be
    populated as the purchase flow progresses.
    """
    service = fashion_integration_service.FashionIntegrationService()
    async with service:
        product = await service.create_product(
            kind=body.kind,
            name=body.name,
            description=body.description,
            brand_id=body.brand_id,
            category=body.category,
            material=body.material,
            color=body.color,
            size=body.size,
            price_cents=body.price_cents,
            tags=body.tags,
            image_url=body.image_url,
        )
    return {"success": True, "product_id": product.product_id}


@router.post("/purchase", response_model=SuccessBody, summary="Execute complete purchase flow")
async def purchase_product(
    body: PurchaseProductBody,
    current_user: dict = Depends(get_current_user),
) -> Any:
    """Execute the complete end-to-end purchase flow across the fashion ecosystem.

    Steps performed atomically (with best-effort non-blocking steps):
    1. Mark product as reserved with single-use token
    2. Reserve in WYA wardrobe system
    3. Trigger TryOn fitting session
    4. Record in VELARIS jewellery catalogue (if jewellery kind)
    5. Update BATISSE furniture record (if furniture kind)
    6. Finalise ORVYNE inventory: mark as owned, update cross-app ownership

    The user_id must match the authenticated current_user.
    """
    user_id = body.user_id
    # Basic auth check: user can only purchase for themselves
    if user_id != current_user.get("id", ""):
        raise HTTPException(status_code=403, detail="Cannot purchase for another user")

    service = fashion_integration_service.FashionIntegrationService()
    async with service:
        result = await service.purchase_product(product_id=body.product_id, user_id=user_id)
    return {"success": True, "result": result}


@router.get("/products/{product_id}", response_model=SuccessBody, summary="Get product with ownership status")
async def get_product(
    product_id: str,
    current_user: dict = Depends(get_current_user),
) -> Any:
    """Get product details with ownership status across all applications."""
    service = fashion_integration_service.FashionIntegrationService()
    async with service:
        product = await service.discover_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"success": True, "product": product}


@router.post("/ownership/cross-app", response_model=SuccessBody, summary="Get cross-application ownership")
async def get_cross_app_ownership(
    body: GetCrossAppOwnershipBody,
    current_user: dict = Depends(get_current_user),
) -> Any:
    """Get ownership status for a product in a specific application."""
    service = fashion_integration_service.FashionIntegrationService()
    async with service:
        ownership = await service.get_cross_app_ownership(body.product_id, body.app_name)
    if not ownership:
        raise HTTPException(status_code=404, detail="Ownership record not found")
    return {"success": True, "ownership": ownership}


@router.post("/products/user", response_model=SuccessBody, summary="List user's ecosystem products")
async def list_user_products(
    body: ListUserProductsBody,
    current_user: dict = Depends(get_current_user),
) -> Any:
    """List all products owned by a user across the fashion ecosystem.

    Optionally filter by kind (garment, jewellery, accessory, furniture).
    """
    user_id = body.user_id
    if user_id != current_user.get("id", ""):
        raise HTTPException(status_code=403, detail="Cannot list another user's products")

    service = fashion_integration_service.FashionIntegrationService()
    async with service:
        products = await service.list_user_products(user_id=user_id, kind=body.kind)
    products_list = [
        {
            "product_id": p.product_id,
            "kind": p.kind,
            "name": p.name,
            "price_cents": p.price_cents,
            "owner_id": p.owner_id,
            "is_available": p.is_available,
            "cross_app_ownership": p.cross_app_ownership,
        }
        for p in products
    ]
    return {"success": True, "products": products_list}