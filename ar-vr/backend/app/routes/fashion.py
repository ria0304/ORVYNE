"""Fashion house endpoints: brands, teams, follows and collections.

All writes are authenticated and role-checked in ``fashion_house``; public
reads are limited to public brands and published collections.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ...app import database
from ..fashion import house as fashion_house
from ..auth import get_current_user

router = APIRouter(prefix="/api/fashion", tags=["fashion"])


class BrandCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=80)
    tagline: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=1000)
    aesthetic: str = Field(default="", max_length=80)
    price_tier: str = Field(default="contemporary", max_length=24)
    palette: list[str] = Field(default_factory=list, max_length=8)
    logo: dict[str, Any] = Field(default_factory=dict)
    visibility: str = Field(default="public", max_length=16)


class BrandUpdateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Optional[str] = Field(default=None, max_length=80)
    tagline: Optional[str] = Field(default=None, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    aesthetic: Optional[str] = Field(default=None, max_length=80)
    price_tier: Optional[str] = Field(default=None, max_length=24)
    palette: Optional[list[str]] = Field(default=None, max_length=8)
    logo: Optional[dict[str, Any]] = None
    visibility: Optional[str] = Field(default=None, max_length=16)
    status: Optional[str] = Field(default=None, max_length=16)


class BrandMemberBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    target_user_id: str = Field(min_length=1, max_length=64)
    role: str = Field(default="designer", max_length=16)


class CollectionCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1, max_length=120)
    season: str = Field(default="spring", max_length=16)
    year: int = Field(default=2026, ge=1900, le=2200)
    theme: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=1000)
    looks: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=12)


class CollectionUpdateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: Optional[str] = Field(default=None, max_length=120)
    season: Optional[str] = Field(default=None, max_length=16)
    year: Optional[int] = Field(default=None, ge=1900, le=2200)
    theme: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=1000)
    looks: Optional[list[dict[str, Any]]] = Field(default=None, max_length=20)
    tags: Optional[list[str]] = Field(default=None, max_length=12)


class CollectionStatusBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: str = Field(max_length=16)


@router.post("/brands", summary="Establish a fashion label")
def create_brand(body: BrandCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        brand = fashion_house.create_brand(
            db, auth_user_id,
            name=body.name,
            tagline=body.tagline,
            description=body.description,
            aesthetic=body.aesthetic,
            price_tier=body.price_tier,
            palette=body.palette,
            logo=body.logo,
            visibility=body.visibility,
        )
        return {"success": True, "brand": brand}
    finally:
        db.close()


@router.get("/brands", summary="Discover public labels or list your own")
def list_brands(
    q: str = Query(default="", max_length=80),
    mine: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=50),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        brands = fashion_house.list_brands(db, auth_user_id, query=q, mine=mine, limit=limit)
        return {"success": True, "brands": brands, "count": len(brands)}
    finally:
        db.close()


@router.get("/brands/{brand_id}", summary="One fashion label with its team and collections")
def get_brand(brand_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "brand": fashion_house.get_brand(db, auth_user_id, brand_id)}
    finally:
        db.close()


@router.patch("/brands/{brand_id}", summary="Edit your label's identity, palette or visibility")
def update_brand(
    brand_id: str,
    body: BrandUpdateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        brand = fashion_house.update_brand(
            db, auth_user_id, brand_id, body.model_dump(exclude_none=True),
        )
        return {"success": True, "brand": brand}
    finally:
        db.close()


@router.post("/brands/{brand_id}/follow", summary="Follow a label")
def follow_brand(brand_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "brand": fashion_house.follow_brand(db, auth_user_id, brand_id)}
    finally:
        db.close()


@router.delete("/brands/{brand_id}/follow", summary="Unfollow a label")
def unfollow_brand(brand_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "brand": fashion_house.unfollow_brand(db, auth_user_id, brand_id)}
    finally:
        db.close()


@router.post("/brands/{brand_id}/members", summary="Add or re-role a designer, model, stylist or manager")
def add_brand_member(
    brand_id: str,
    body: BrandMemberBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        brand = fashion_house.add_member(
            db, auth_user_id, brand_id,
            target_user_id=body.target_user_id,
            role=body.role,
        )
        return {"success": True, "brand": brand}
    finally:
        db.close()


@router.delete("/brands/{brand_id}/members/{target_user_id}", summary="Remove a player from your label's team")
def remove_brand_member(
    brand_id: str,
    target_user_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "brand": fashion_house.remove_member(db, auth_user_id, brand_id, target_user_id)}
    finally:
        db.close()


@router.post("/brands/{brand_id}/collections", summary="Start a seasonal collection")
def create_collection(
    brand_id: str,
    body: CollectionCreateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        collection = fashion_house.create_collection(
            db, auth_user_id, brand_id,
            title=body.title,
            season=body.season,
            year=body.year,
            theme=body.theme,
            description=body.description,
            looks=body.looks,
            tags=body.tags,
        )
        return {"success": True, "collection": collection}
    finally:
        db.close()


@router.get("/brands/{brand_id}/collections", summary="Published collections (drafts for members)")
def list_collections(
    brand_id: str,
    include_drafts: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=50),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        collections = fashion_house.list_collections(
            db, auth_user_id, brand_id, include_drafts=include_drafts, limit=limit,
        )
        return {"success": True, "collections": collections, "count": len(collections)}
    finally:
        db.close()


@router.get("/collections/{collection_id}", summary="One collection with its looks")
def get_collection(collection_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "collection": fashion_house.get_collection(db, auth_user_id, collection_id)}
    finally:
        db.close()


@router.patch("/collections/{collection_id}", summary="Edit a draft collection's looks and details")
def update_collection(
    collection_id: str,
    body: CollectionUpdateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        collection = fashion_house.update_collection(
            db, auth_user_id, collection_id, body.model_dump(exclude_none=True),
        )
        return {"success": True, "collection": collection}
    finally:
        db.close()


@router.post("/collections/{collection_id}/status", summary="Publish, archive or return a collection to draft")
def set_collection_status(
    collection_id: str,
    body: CollectionStatusBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        collection = fashion_house.set_collection_status(
            db, auth_user_id, collection_id, body.status,
        )
        return {"success": True, "collection": collection}
    finally:
        db.close()
