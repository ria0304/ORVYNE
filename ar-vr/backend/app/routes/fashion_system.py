"""Fashion System 2.0 API routes.

Exposes the personal wardrobe, design customisation, body fitting, beauty,
catalogue, careers, studio, runway sessions, competitions, boutiques,
marketplace, social network, trends, NPC fashion culture, events, AI
assistance and multiplayer sessions. Business rules and validation live in
``fashion_wardrobe``, ``fashion_industry`` and ``fashion_society``; these
routes authenticate the player and pass bounded inputs through.

Static paths are declared before their ``/{id}`` counterparts so FastAPI never
mistakes a named action for an id.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from .. import database
from ..auth import get_current_user
from ..fashion import industry as fashion_industry
from ..fashion import society as fashion_society
from ..fashion import wardrobe as fashion_wardrobe
from ..fashion.common import FashionSystemError
from ..game import clock as game_clock

router = APIRouter(prefix="/api/fashion", tags=["fashion-system"])


class FashionBody(BaseModel):
    """Flexible request body; the service layer owns field validation."""

    model_config = ConfigDict(extra="allow")


def _data(body: FashionBody) -> Dict[str, Any]:
    return body.model_dump()


def _db():
    session = database.get_db_session()
    try:
        yield session
    finally:
        session.close()


# ── Outfits and wardrobe ───────────────────────────────────────────────


@router.post("/outfits", summary="Save a layered outfit preset")
def create_outfit(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "outfit": fashion_wardrobe.create_outfit(
        db, auth_user_id, name=data.get("name"), items=data.get("items"),
        tags=data.get("tags"), occasion=data.get("occasion", "everyday"),
        season=data.get("season", "all"),
    )}


@router.get("/outfits", summary="List, search, filter and sort saved outfits")
def list_outfits(
    q: str = Query(default="", max_length=80),
    occasion: Optional[str] = Query(default=None),
    season: Optional[str] = Query(default=None),
    tag: Optional[str] = Query(default=None),
    favorite: Optional[bool] = Query(default=None),
    archived: Optional[bool] = Query(default=False),
    sort: str = Query(default="recent"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, **fashion_wardrobe.list_outfits(
        db, auth_user_id, query=q, occasion=occasion, season=season, tag=tag,
        favorite=favorite, archived=archived, sort=sort, limit=limit, offset=offset,
    )}


@router.get("/outfits/recently-worn", summary="Recently worn outfits")
def recently_worn(
    limit: int = Query(default=10, ge=1, le=50),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "outfits": fashion_wardrobe.recently_worn(db, auth_user_id, limit)}


@router.get("/outfits/history", summary="Full outfit wear history")
def outfit_history(
    limit: int = Query(default=50, ge=1, le=200),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "history": fashion_wardrobe.outfit_history(db, auth_user_id, limit)}


@router.post("/outfits/compare", summary="Compare two to four outfits side by side")
def compare_outfits(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.compare_outfits(db, auth_user_id, data.get("outfit_ids") or [])}


@router.get("/outfits/{outfit_id}", summary="One saved outfit")
def get_outfit(outfit_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "outfit": fashion_wardrobe.get_outfit(db, auth_user_id, outfit_id)}


@router.patch("/outfits/{outfit_id}", summary="Rename, retag or restyle a saved outfit")
def update_outfit(outfit_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "outfit": fashion_wardrobe.update_outfit(db, auth_user_id, outfit_id, _data(body))}


@router.delete("/outfits/{outfit_id}", summary="Delete a saved outfit")
def delete_outfit(outfit_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_wardrobe.delete_outfit(db, auth_user_id, outfit_id)}


@router.post("/outfits/{outfit_id}/duplicate", summary="Duplicate an outfit")
def duplicate_outfit(outfit_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "outfit": fashion_wardrobe.duplicate_outfit(db, auth_user_id, outfit_id, data.get("name"))}


@router.post("/outfits/{outfit_id}/share", summary="Share an outfit as a copy to a friend")
def share_outfit(outfit_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.share_outfit(db, auth_user_id, outfit_id, data.get("recipient_id", ""))}


@router.post("/outfits/{outfit_id}/wear", summary="Record wearing an outfit")
def wear_outfit(outfit_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "outfit": fashion_wardrobe.record_outfit_wear(db, auth_user_id, outfit_id, data.get("occasion", ""))}


@router.get("/outfits/{outfit_id}/preview", summary="Preview fit, ownership and rating before wearing")
def preview_outfit(outfit_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_wardrobe.outfit_preview(db, auth_user_id, outfit_id)}


@router.get("/wardrobe/search", summary="Search and filter the unified wardrobe")
def search_wardrobe(
    q: str = Query(default="", max_length=80),
    category: Optional[str] = Query(default=None),
    colour: Optional[str] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    min_price: Optional[int] = Query(default=None, ge=0),
    max_price: Optional[int] = Query(default=None, ge=0),
    rarity: Optional[str] = Query(default=None),
    occasion: Optional[str] = Query(default=None),
    season: Optional[str] = Query(default=None),
    tag: Optional[str] = Query(default=None),
    favorite: Optional[bool] = Query(default=None),
    archived: Optional[bool] = Query(default=False),
    sort: str = Query(default="recent"),
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, **fashion_wardrobe.search_wardrobe(
        db, auth_user_id, query=q, category=category, colour=colour, brand=brand,
        min_price=min_price, max_price=max_price, rarity=rarity, occasion=occasion,
        season=season, tag=tag, favorite=favorite, archived=archived, sort=sort,
        limit=limit, offset=offset,
    )}


@router.get("/wardrobe/organise", summary="Automatic wardrobe organisation")
def organise_wardrobe(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_wardrobe.organise_wardrobe(db, auth_user_id)}


@router.patch("/wardrobe/items/{item_id}", summary="Favourite, archive or tag an owned piece")
def update_item_meta(item_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "item": fashion_wardrobe.update_item_meta(
        db, auth_user_id, item_id,
        favorite=data.get("favorite"), archived=data.get("archived"),
        tags=data.get("tags"), occasions=data.get("occasions"),
        seasons=data.get("seasons"), notes=data.get("notes"),
    )}


@router.get("/wardrobe/backup", summary="Export a wardrobe backup")
def backup_wardrobe(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "backup": fashion_wardrobe.backup_wardrobe(db, auth_user_id)}


@router.post("/wardrobe/restore", summary="Restore a wardrobe backup idempotently")
def restore_wardrobe(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.restore_wardrobe(db, auth_user_id, data.get("backup"))}


@router.get("/recommendations", summary="Outfit recommendations from your own wardrobe")
def recommendations(
    occasion: str = Query(default="everyday"),
    season: str = Query(default="all"),
    limit: int = Query(default=3, ge=1, le=10),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "suggestions": fashion_wardrobe.recommend_outfits(
        db, auth_user_id, occasion=occasion, season=season, limit=limit,
    )}


# ── Designs and customisation ────────────────────────────────────────


@router.post("/designs", summary="Save or update a customised garment design")
def save_design(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "design": fashion_wardrobe.save_design(
        db, auth_user_id, item_id=data.get("item_id"), fields=data.get("fields"),
        name=data.get("name", ""), design_id=data.get("design_id"),
    )}


@router.post("/designs/validate", summary="Validate customisation fields and compute cost")
def validate_design(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.validate_customisation(
        db, auth_user_id, str(data.get("item_id") or ""), data.get("fields"),
    )}


@router.get("/designs", summary="List your saved designs")
def list_designs(
    item_id: Optional[str] = Query(default=None),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "designs": fashion_wardrobe.list_designs(db, auth_user_id, item_id)}


@router.get("/designs/{design_id}", summary="One saved design")
def get_design(design_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "design": fashion_wardrobe.get_design(db, auth_user_id, design_id)}


@router.post("/designs/{design_id}/duplicate", summary="Duplicate a design")
def duplicate_design(design_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "design": fashion_wardrobe.duplicate_design(db, auth_user_id, design_id, data.get("name"))}


@router.post("/designs/{design_id}/share", summary="Share a design as a copy")
def share_design(design_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.share_design(db, auth_user_id, design_id, data.get("recipient_id", ""))}


@router.get("/designs/{design_id}/versions", summary="Design version history")
def design_versions(design_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "versions": fashion_wardrobe.design_versions(db, auth_user_id, design_id)}


@router.post("/designs/{design_id}/versions/{version}/restore", summary="Restore an earlier design version")
def restore_design(design_id: str, version: int, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "design": fashion_wardrobe.restore_design_version(db, auth_user_id, design_id, version)}


# ── Body, fit, beauty and ratings ─────────────────────────────────────


@router.get("/body", summary="Your body proportions and measurements")
def get_body(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "body": fashion_wardrobe.get_body_profile(db, auth_user_id)}


@router.put("/body", summary="Update body proportions, measurements or preset")
async def put_body(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    result = fashion_wardrobe.update_body_profile(
        db, auth_user_id, proportions=data.get("proportions"),
        measurements_cm=data.get("measurements_cm"),
        avatar_type=data.get("avatar_type"), preset=data.get("preset"),
    )
    # Best-effort cross-service sync (#45/#47): WYA owns wardrobe/profile context.
    # Failures are recorded as sync jobs for reconciliation; never block local save.
    try:
        from ..auth import get_wya_token
        from ..services.inventory_service import record_sync_job, resolve_sync_jobs
        from ..services.wya_service import get_wya_service

        token = get_wya_token(auth_user_id)
        payload = {
            "measurements_cm": result.get("measurements_cm"),
            "body_shape": result.get("shape"),
            "avatar_type": result.get("avatar_type"),
        }
        await get_wya_service().update_preferences(auth_user_id, token, {"body_profile": payload})
        resolve_sync_jobs(db, auth_user_id, service="wya", job_type="body_profile_sync")
        db.commit()
    except (HTTPException, RuntimeError, ValueError, OSError) as exc:
        try:
            from ..services.inventory_service import record_sync_job
            record_sync_job(db, auth_user_id, service="wya", job_type="body_profile_sync",
                            details={"error": str(exc)[:200], "error_type": type(exc).__name__}, status="failed")
            db.commit()
        except (RuntimeError, ValueError, OSError):
            db.rollback()
    except Exception as exc:  # noqa: BLE001 - downstream client errors vary; sync must not block local save
        try:
            from ..services.inventory_service import record_sync_job
            record_sync_job(db, auth_user_id, service="wya", job_type="body_profile_sync",
                            details={"error": str(exc)[:200], "error_type": type(exc).__name__}, status="failed")
            db.commit()
        except Exception:  # noqa: BLE001 - audit failure must not mask saved profile
            db.rollback()
    return {"success": True, "body": result}


@router.get("/body/presets", summary="Available body presets")
def body_presets() -> Dict[str, Any]:
    return {"success": True, "presets": fashion_wardrobe.body_presets()}


@router.post("/body/blend", summary="Blend two proportion documents")
def blend_body(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "proportions": fashion_wardrobe.blend_bodies(
        data.get("first") or {}, data.get("second") or {}, data.get("weight", 0.5),
    )}


@router.post("/fit", summary="Fit-quality report for a garment on your avatar")
def fit_garment(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.fit_quality(db, auth_user_id, data.get("garment") or {})}


@router.get("/beauty", summary="Your beauty and appearance profile")
def get_beauty(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "beauty": fashion_wardrobe.get_beauty_profile(db, auth_user_id)}


@router.patch("/beauty", summary="Update hair, makeup, nails, piercings or tattoos")
def patch_beauty(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "beauty": fashion_wardrobe.update_beauty_profile(db, auth_user_id, _data(body))}


@router.post("/beauty/presets", summary="Save the current beauty look")
def save_beauty_preset(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.save_beauty_preset(db, auth_user_id, data.get("name"))}


@router.post("/beauty/presets/apply", summary="Apply a saved beauty look")
def apply_beauty_preset(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "beauty": fashion_wardrobe.apply_beauty_preset(db, auth_user_id, data.get("name"))}


@router.post("/beauty/salon", summary="Book a salon or barber service")
def salon(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_wardrobe.salon_service(
        db, auth_user_id, data.get("service", "haircut"), data.get("style", ""), data.get("colour"),
    )}


@router.get("/beauty/portfolio", summary="Your appearance portfolio: looks, history and style menu")
def beauty_portfolio(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_wardrobe.beauty_portfolio(db, auth_user_id)}


@router.get("/beauty/hair-styles", summary="Available hairstyle collection")
def hair_styles() -> Dict[str, Any]:
    return {"success": True, "styles": fashion_wardrobe.hair_styles()}


@router.post("/rate", summary="Transparent multi-dimensional outfit rating")
def rate(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "rating": fashion_wardrobe.rate_outfit(data.get("items"), data.get("context"))}


# ── Catalogue and rarity ────────────────────────────────────────────


@router.get("/catalogue", summary="Browse the fashion catalogue")
def catalogue(
    q: str = Query(default="", max_length=80),
    category: Optional[str] = Query(default=None),
    gender: Optional[str] = Query(default=None),
    rarity: Optional[str] = Query(default=None),
    collection: Optional[str] = Query(default=None),
    brand_id: Optional[str] = Query(default=None),
    designer_id: Optional[str] = Query(default=None),
    season: Optional[str] = Query(default=None),
    occasion: Optional[str] = Query(default=None),
    min_price: Optional[int] = Query(default=None, ge=0),
    max_price: Optional[int] = Query(default=None, ge=0),
    sort: str = Query(default="curated"),
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.list_catalogue(
        db, query=q, category=category, gender=gender, rarity=rarity,
        collection=collection, brand_id=brand_id, designer_id=designer_id,
        season=season, occasion=occasion, min_price=min_price, max_price=max_price,
        sort=sort, limit=limit, offset=offset,
    )}


@router.post("/catalogue", summary="Register a new catalogue piece")
def register_catalogue(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "item": fashion_industry.register_catalogue_item(
        db, name=data.get("name"), category=data.get("category"),
        designer_id=data.get("designer_id") or auth_user_id, brand_id=data.get("brand_id"),
        subcategory=data.get("subcategory", ""), gender=data.get("gender", "unisex"),
        collection=data.get("collection", ""), rarity=data.get("rarity", "common"),
        price=data.get("price", 0), colors=data.get("colors"), materials=data.get("materials"),
        tags=data.get("tags"), season=data.get("season", "all"),
        occasion=data.get("occasion", "everyday"), limited=bool(data.get("limited", False)),
        edition_size=data.get("edition_size", 0), stock=data.get("stock", 0),
        metadata=data.get("metadata"),
    )}


@router.get("/catalogue/collections/{collection}", summary="Collection completion progress")
def catalogue_collection(collection: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.collection_progress(db, auth_user_id, collection)}


@router.get("/catalogue/{item_id}/preview", summary="Try a catalogue piece on before buying")
def catalogue_preview(item_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.preview_catalogue_item(db, auth_user_id, item_id)}


@router.get("/rarity", summary="Your rarity and collectible summary")
def rarity_summary(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.rarity_summary(db, auth_user_id)}


@router.get("/catalogue/{item_id}", summary="One catalogue piece with ownership and collection progress")
def catalogue_item(item_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "item": fashion_industry.get_catalogue_item(db, auth_user_id, item_id)}


# ── Brands, careers, contracts ──────────────────────────────────────


@router.get("/brands/{brand_id}/profile", summary="Brand identity, history, campaigns and reputation")
def brand_profile(brand_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.brand_profile(db, brand_id)}


@router.patch("/brands/{brand_id}/identity", summary="Update exclusivity, loyalty or reputation")
def brand_identity(brand_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "brand": fashion_industry.update_brand_identity(db, auth_user_id, brand_id, _data(body))}


@router.post("/brands/{brand_id}/campaigns", summary="Launch a brand campaign")
def brand_campaign(brand_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "campaign": fashion_industry.launch_campaign(
        db, auth_user_id, brand_id, title=data.get("title"), kind=data.get("kind", "launch"),
        budget=data.get("budget", 0), starts_day=data.get("starts_day", 0),
        ends_day=data.get("ends_day", 0), description=data.get("description", ""),
    )}


@router.get("/brands/{brand_id}/campaigns", summary="List brand campaigns")
def brand_campaigns(brand_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "campaigns": fashion_industry.list_campaigns(db, brand_id)}


@router.post("/brands/{brand_id}/acquire", summary="Acquire a label (settled through the ledger)")
def brand_acquire(brand_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "brand": fashion_industry.acquire_brand(db, auth_user_id, brand_id, data.get("price", 0))}


@router.get("/careers/{role}", summary="Your progress in one fashion career")
def career(role: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "career": fashion_industry.get_career(db, auth_user_id, role)}


@router.post("/careers/{role}/xp", summary="Award career XP")
def career_xp(role: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.award_career_xp(
        db, auth_user_id, role, data.get("amount", 0), data.get("reason", ""), data.get("achievement"),
    )}


@router.get("/careers/{role}/leaderboard", summary="Career leaderboard")
def career_board(role: str, limit: int = Query(default=10, ge=1, le=50), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "leaders": fashion_industry.career_leaderboard(db, role, limit)}


@router.post("/careers/{role}/portfolio", summary="Add a portfolio piece")
def career_portfolio(role: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "entry": fashion_industry.add_portfolio_entry(
        db, auth_user_id, role, title=data.get("title"), kind=data.get("kind", "work"),
        ref_id=data.get("ref_id", ""), description=data.get("description", ""),
    )}


@router.get("/progress", summary="Aggregate fashion XP, achievements and milestones")
def fashion_progress(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.get_progress(db, auth_user_id)}


@router.post("/achievements/evaluate", summary="Unlock every fashion achievement you now meet")
def evaluate_achievements(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.evaluate_fashion_achievements(db, auth_user_id)}


@router.post("/contracts", summary="Offer yourself a brief (or receive one)")
def offer_contract(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "contract": fashion_industry.offer_contract(
        db, auth_user_id, role=data.get("role", "designer"),
        counterpart_kind=data.get("counterpart_kind", "brand"),
        counterpart_id=data.get("counterpart_id", ""), kind=data.get("kind", "commission"),
        title=data.get("title", ""), brief=data.get("brief"), budget=data.get("budget", 0),
        deadline_day=data.get("deadline_day", 0),
    )}


@router.get("/contracts", summary="List your contracts")
def contracts(
    role: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "contracts": fashion_industry.list_contracts(db, auth_user_id, role=role, status=status, limit=limit)}


@router.post("/contracts/{contract_id}/accept", summary="Accept a contract")
def accept_contract(contract_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "contract": fashion_industry.accept_contract(db, auth_user_id, contract_id)}


@router.post("/contracts/{contract_id}/submit", summary="Submit contract work")
def submit_contract(contract_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "contract": fashion_industry.submit_contract(
        db, auth_user_id, contract_id, deliverable=data.get("deliverable"), day=data.get("day", 0),
    )}


@router.post("/contracts/{contract_id}/review", summary="Approve or request a revision")
def review_contract(contract_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "contract": fashion_industry.review_contract(
        db, auth_user_id, contract_id, approve=bool(data.get("approve", True)),
        feedback=data.get("feedback", ""), rating=data.get("rating", 0),
    )}


@router.post("/contracts/{contract_id}/claim", summary="Claim an approved contract's payment")
def claim_contract(contract_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.claim_contract_reward(db, auth_user_id, contract_id)}


# ── Studio and production ─────────────────────────────────────────


@router.get("/studio", summary="Your design studio")
def studio(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "studio": fashion_industry.get_studio(db, auth_user_id)}


@router.post("/studio/upgrade", summary="Upgrade the studio")
def studio_upgrade(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "studio": fashion_industry.upgrade_studio(db, auth_user_id)}


@router.post("/studio/materials", summary="Buy studio materials")
def studio_materials(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.buy_studio_material(db, auth_user_id, data.get("material"), data.get("quantity", 1))}


@router.post("/studio/employees", summary="Hire studio staff")
def studio_employees(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.hire_studio_employee(
        db, auth_user_id, name=data.get("name"), role=data.get("role", "tailor"), salary=data.get("salary", 0),
    )}


@router.post("/studio/production", summary="Start a manufacturing run")
def start_production(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "order": fashion_industry.start_production(
        db, auth_user_id, item_name=data.get("item_name"), category=data.get("category", "top"),
        quantity=data.get("quantity", 1), design_id=data.get("design_id", ""),
        collection_id=data.get("collection_id"), day=data.get("day", 0),
    )}


@router.get("/studio/production", summary="List production orders")
def production_orders(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "orders": fashion_industry.list_production_orders(db, auth_user_id)}


@router.post("/studio/production/{order_id}/advance", summary="Advance a production order")
def advance_production(order_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "order": fashion_industry.advance_production(db, auth_user_id, order_id, days=data.get("days", 1))}


@router.delete("/studio/production/{order_id}", summary="Cancel a production order")
def cancel_production(order_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "order": fashion_industry.cancel_production(db, auth_user_id, order_id)}


# ── Runway show sessions ─────────────────────────────────────────


@router.post("/shows", summary="Open a runway show session")
def open_show(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "show": fashion_industry.open_show_session(
        db, auth_user_id, title=data.get("title"), venue_id=data.get("venue_id", ""),
        stage=data.get("stage"), soundtrack=data.get("soundtrack", ""),
        lighting=data.get("lighting", "spotlight"), judges=data.get("judges"),
        schedule_day=data.get("schedule_day", 0), show_id=data.get("show_id"),
        kind=data.get("kind", "public"),
    )}


@router.get("/shows/{show_id}", summary="One show session")
def get_show(show_id: str, db=Depends(_db)) -> Dict[str, Any]:
    row = db.query(database.FashionShowSession).filter_by(show_id=show_id).first()
    if row is None:
        raise FashionSystemError(404, "Show session not found")
    return {"success": True, "show": fashion_industry._show_payload(row)}


@router.post("/shows/{show_id}/cast", summary="Cast models for a show")
def cast_show(show_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "show": fashion_industry.cast_show_models(db, auth_user_id, show_id, data.get("models") or [])}


@router.post("/shows/{show_id}/prepare", summary="Prepare a model's walk")
def prepare_show(show_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "show": fashion_industry.prepare_show_model(
        db, auth_user_id, show_id, data.get("model_user_id", ""), data.get("walk_style", "editorial"),
    )}


@router.post("/shows/{show_id}/join", summary="Join the audience")
def join_show(show_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "show": fashion_industry.join_show_audience(db, auth_user_id, show_id, data.get("seat", "general"))}


@router.post("/shows/{show_id}/react", summary="React from the audience")
def react_show(show_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "show": fashion_industry.react_to_show(db, auth_user_id, show_id, data.get("reaction", "applause"))}


@router.post("/shows/{show_id}/run", summary="Run the show and record a replay")
def run_show(show_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "show": fashion_industry.run_show(db, auth_user_id, show_id)}


@router.get("/shows/{show_id}/replay", summary="Show replay")
def show_replay(show_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.show_replay(db, show_id)}


# ── Competitions ─────────────────────────────────────────────────


@router.post("/competitions", summary="Create a fashion competition")
def create_competition(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "competition": fashion_industry.create_competition(
        db, auth_user_id, title=data.get("title"), kind=data.get("kind", "styling"),
        theme=data.get("theme", ""), criteria=data.get("criteria"),
        starts_day=data.get("starts_day", 0), ends_day=data.get("ends_day", 7),
        entry_fee=data.get("entry_fee", 0), rewards=data.get("rewards"),
        judges=data.get("judges"),
    )}


@router.get("/competitions", summary="List fashion competitions")
def list_competitions(
    status: Optional[str] = Query(default=None),
    kind: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "competitions": fashion_industry.list_competitions(db, status=status, kind=kind, limit=limit)}


@router.get("/competitions/{competition_id}", summary="Competition details and leaderboard")
def competition_detail(competition_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.competition_leaderboard(db, competition_id)}


@router.post("/competitions/{competition_id}/enter", summary="Enter a competition with a look")
def enter_competition(competition_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "entry": fashion_industry.enter_competition(
        db, auth_user_id, competition_id, look=data.get("look") or {}, day=data.get("day", 0),
    )}


@router.post("/competitions/{competition_id}/vote", summary="Vote for an entry")
def vote_competition(competition_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "entry": fashion_industry.vote_competition(
        db, auth_user_id, competition_id, data.get("entry_user_id", ""),
    )}


@router.post("/competitions/{competition_id}/judge", summary="Judge a competition")
def judge_competition(competition_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.judge_competition(db, auth_user_id, competition_id)}


@router.post("/competitions/{competition_id}/close", summary="Close a competition and record results")
def close_competition(competition_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.close_competition(db, auth_user_id, competition_id)}


# ── Boutiques ────────────────────────────────────────────────────


@router.post("/boutiques", summary="Open a boutique")
def open_boutique(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "boutique": fashion_industry.open_boutique(
        db, auth_user_id, name=data.get("name"), kind=data.get("kind", "clothing"),
        destination_id=data.get("destination_id", ""), interior=data.get("interior"),
        branch_of=data.get("branch_of"),
    )}


@router.get("/boutiques", summary="Browse boutiques")
def list_boutiques(
    owner_id: Optional[str] = Query(default=None),
    destination_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "boutiques": fashion_industry.list_boutiques(db, owner_id=owner_id, destination_id=destination_id, limit=limit)}


@router.get("/boutiques/mine", summary="Boutiques you own or partner in")
def my_boutiques(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.list_my_boutiques(db, auth_user_id)}


@router.get("/boutiques/{boutique_id}", summary="One boutique")
def get_boutique(boutique_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "boutique": fashion_industry.get_boutique(db, boutique_id)}


@router.post("/boutiques/{boutique_id}/stock", summary="Stock a piece")
def stock_boutique(boutique_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "boutique": fashion_industry.stock_boutique(
        db, auth_user_id, boutique_id, item_id=data.get("item_id"), name=data.get("name", ""),
        price=data.get("price", 0), qty=data.get("qty", 1),
    )}


@router.get("/supply-catalogue", summary="Wholesale supply catalogue for player boutiques")
def supply_catalogue() -> Dict[str, Any]:
    return {"success": True, "catalogue": fashion_industry.list_supply_catalogue()}


@router.post("/boutiques/{boutique_id}/supply-orders", summary="Order wholesale stock for a boutique")
def place_supply_order(boutique_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.place_supply_order(
        db, auth_user_id, boutique_id, sku=data.get("sku"), qty=data.get("qty", 1),
        idempotency_key=data.get("idempotency_key"),
    )}


@router.get("/boutiques/{boutique_id}/supply-orders", summary="List a boutique's supply orders")
def list_supply_orders(boutique_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "orders": fashion_industry.list_supply_orders(db, auth_user_id, boutique_id)}


@router.patch("/boutiques/{boutique_id}/pricing", summary="Set pricing multiplier and hours")
def boutique_pricing(boutique_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "boutique": fashion_industry.set_boutique_pricing(
        db, auth_user_id, boutique_id, data.get("multiplier", 1.0), data.get("hours"),
    )}


@router.post("/boutiques/{boutique_id}/staff", summary="Hire boutique staff")
def boutique_staff(boutique_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.hire_boutique_staff(
        db, auth_user_id, boutique_id, name=data.get("name"),
        role=data.get("role", "assistant"), salary=data.get("salary", 0),
    )}


@router.post("/boutiques/{boutique_id}/sales", summary="Buy from a boutique")
def boutique_sale(boutique_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.boutique_sale(
        db, auth_user_id, boutique_id, data.get("item_id"), data.get("qty", 1),
        idempotency_key=data.get("idempotency_key"),
        now_hour=game_clock.current_hour(db, auth_user_id),
    )}


@router.get("/boutiques/{boutique_id}/report", summary="Sales and profit report")
def boutique_report(boutique_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.boutique_report(db, boutique_id)}


@router.post("/boutiques/{boutique_id}/upgrade", summary="Upgrade a boutique")
def boutique_upgrade(boutique_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "boutique": fashion_industry.upgrade_boutique(db, auth_user_id, boutique_id)}


@router.post("/boutiques/{boutique_id}/close", summary="Close a boutique")
def boutique_close(boutique_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "boutique": fashion_industry.close_boutique(db, auth_user_id, boutique_id)}


@router.post("/boutiques/{boutique_id}/transfer", summary="Transfer a boutique to another player")
def boutique_transfer(boutique_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "boutique": fashion_industry.transfer_boutique(db, auth_user_id, boutique_id, data.get("recipient_id", ""))}


@router.post("/boutiques/{boutique_id}/partners", summary="Add or update a boutique partner and revenue share")
def boutique_add_partner(boutique_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "boutique": fashion_industry.add_boutique_partner(
        db, auth_user_id, boutique_id,
        partner_id=data.get("user_id", ""), share_percent=data.get("share_percent", 0),
    )}


@router.delete("/boutiques/{boutique_id}/partners/{partner_id}", summary="Remove a boutique partner")
def boutique_remove_partner(boutique_id: str, partner_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "boutique": fashion_industry.remove_boutique_partner(db, auth_user_id, boutique_id, partner_id)}


# ── Marketplace ─────────────────────────────────────────────────


@router.post("/market/gifts", summary="Gift an owned piece to another player")
def gift_item(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "gift": fashion_industry.gift_item(
        db, auth_user_id, recipient_id=data.get("recipient_id"),
        item_id=data.get("item_id"), message=data.get("message", ""),
    )}


@router.post("/market/listings", summary="List an item or design for resale")
def create_listing(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "listing": fashion_industry.create_listing(
        db, auth_user_id, kind=data.get("kind", "item"), ref_id=data.get("ref_id"),
        title=data.get("title", ""), description=data.get("description", ""),
        price=data.get("price", 0), condition=data.get("condition", "new"),
        rarity=data.get("rarity", "common"), permissions=data.get("permissions"),
        day=data.get("day", 0),
    )}


@router.get("/market/listings", summary="Browse marketplace listings")
def list_market(
    q: str = Query(default="", max_length=80),
    kind: Optional[str] = Query(default=None),
    rarity: Optional[str] = Query(default=None),
    condition: Optional[str] = Query(default=None),
    min_price: Optional[int] = Query(default=None, ge=0),
    max_price: Optional[int] = Query(default=None, ge=0),
    sort: str = Query(default="recent"),
    limit: int = Query(default=40, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.list_market(
        db, query=q, kind=kind, rarity=rarity, condition=condition,
        min_price=min_price, max_price=max_price, sort=sort, limit=limit, offset=offset,
    )}


@router.get("/market/listings/{listing_id}", summary="One listing")
def get_listing(listing_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "listing": fashion_industry.get_listing(db, listing_id)}


@router.post("/market/listings/{listing_id}/bids", summary="Place a bid or private offer")
def place_bid(listing_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.place_market_bid(
        db, auth_user_id, listing_id, data.get("amount", 0), data.get("kind", "bid"),
    )}


@router.post("/market/listings/{listing_id}/buy", summary="Buy a listing")
def buy_listing(listing_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.buy_listing(db, auth_user_id, listing_id)}


@router.post("/market/listings/{listing_id}/accept", summary="Accept an offer on your listing")
def accept_offer(listing_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.accept_market_offer(db, auth_user_id, listing_id, data.get("bidder_id", ""))}


@router.post("/market/listings/{listing_id}/cancel", summary="Cancel your listing")
def cancel_listing(listing_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "listing": fashion_industry.cancel_listing(db, auth_user_id, listing_id)}


@router.get("/market/prices/{ref_id}", summary="Price history for an item or design")
def market_prices(ref_id: str, kind: Optional[str] = Query(default=None), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.price_history(db, ref_id, kind)}


@router.post("/market/wishlist", summary="Watch an item with a price alert")
def add_wishlist(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.add_wishlist(
        db, auth_user_id, str(data.get("ref_id") or ""), data.get("kind", "item"), data.get("alert_price", 0),
    )}


@router.get("/market/wishlist", summary="Your wishlist and triggered alerts")
def wishlist(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.list_wishlist(db, auth_user_id)}


@router.delete("/market/wishlist/{ref_id}", summary="Remove a wishlist entry")
def remove_wishlist(ref_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.remove_wishlist(db, auth_user_id, ref_id)}


@router.post("/market/reports", summary="Report a counterfeit, stolen design or fraud")
def report_fashion(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.report_counterfeit(
        db, auth_user_id, target_kind=data.get("target_kind", "listing"),
        target_id=data.get("target_id"), reason=data.get("reason", "counterfeit"),
        details=data.get("details"),
    )}


@router.post("/market/disputes", summary="Request a refund for a marketplace purchase")
def request_refund(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "dispute": fashion_industry.request_refund(
        db, auth_user_id, data.get("listing_id", ""), data.get("reason", ""),
    )}


@router.post("/market/disputes/{report_id}/resolve", summary="Moderator resolution of a dispute (refund validated)")
def resolve_dispute(report_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "dispute": fashion_industry.resolve_dispute(
        db, auth_user_id, report_id, outcome=data.get("outcome", "upheld"),
        refund_amount=data.get("refund_amount", 0), notes=data.get("notes", ""),
    )}


@router.post("/market/reports/{report_id}/review", summary="Moderator asset review of a report")
def review_asset(report_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "report": fashion_industry.review_asset(
        db, auth_user_id, report_id, decision=data.get("decision", "approved"),
        notes=data.get("notes", ""),
    )}


@router.patch("/market/listings/{listing_id}/permissions", summary="Set resale, gift, trade or auction permissions")
def listing_permissions(listing_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "listing": fashion_industry.set_listing_permissions(
        db, auth_user_id, listing_id, _data(body),
    )}


# ── Economy ──────────────────────────────────────────────────────


@router.post("/economy/price", summary="Fashion pricing breakdown")
def economy_price(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.price_breakdown(
        data.get("base_price", 0), rarity=data.get("rarity", "common"),
        brand_tier=data.get("brand_tier", "contemporary"),
        limited=bool(data.get("limited", False)), demand=data.get("demand", 1.0),
    )}


@router.post("/economy/inflation-guard", summary="Flag manipulated prices")
def economy_inflation(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.inflation_guard(data.get("prices") or [])}


@router.post("/economy/royalty-split", summary="Split a sale between designer, brand and platform")
def economy_royalty(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_industry.royalty_split(data.get("price", 0))}


@router.get("/economy/commission", summary="Marketplace commission for a price")
def economy_commission(price: int = Query(default=0, ge=0)) -> Dict[str, Any]:
    return {"success": True, "price": price, "commission": fashion_industry.marketplace_commission(price)}


@router.get("/economy/salary", summary="Career salary for a role and rank")
def economy_salary(role: str = Query(default="designer"), rank: str = Query(default="aspirant")) -> Dict[str, Any]:
    return {"success": True, "role": role, "rank": rank, "salary": fashion_industry.salary_for(role, rank)}


@router.get("/economy/seasonal-price", summary="Apply the seasonal pricing curve")
def economy_seasonal_price(
    base_price: int = Query(default=0, ge=0),
    season: str = Query(default="all"),
) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.seasonal_price(base_price, season)}


# ── Social fashion network ──────────────────────────────────────


@router.get("/social/profile", summary="Your fashion profile")
def social_profile(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "profile": fashion_society.get_profile(db, auth_user_id)}


@router.patch("/social/profile", summary="Edit handle, bio, privacy or style identity")
def social_profile_update(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "profile": fashion_society.update_profile(db, auth_user_id, _data(body))}


@router.post("/social/follow/{user_id}", summary="Follow a player")
def social_follow(user_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.follow(db, auth_user_id, user_id)}


@router.delete("/social/follow/{user_id}", summary="Unfollow a player")
def social_unfollow(user_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.unfollow(db, auth_user_id, user_id)}


@router.post("/social/posts", summary="Share an outfit, design or editorial")
def social_post(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "post": fashion_society.create_post(
        db, auth_user_id, kind=data.get("kind", "outfit"), caption=data.get("caption", ""),
        look=data.get("look"), hashtags=data.get("hashtags"), visibility=data.get("visibility", "public"),
    )}


@router.get("/social/feed", summary="Fashion feed")
def social_feed(
    scope: str = Query(default="following"),
    hashtag: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, **fashion_society.feed(
        db, auth_user_id, scope=scope, hashtag=hashtag, limit=limit, offset=offset,
    )}


@router.get("/social/posts/{post_id}", summary="One post with comments")
def social_post_detail(post_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "post": fashion_society.get_post(db, auth_user_id, post_id)}


@router.post("/social/posts/{post_id}/like", summary="Like a post")
def social_like(post_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.like_post(db, auth_user_id, post_id)}


@router.delete("/social/posts/{post_id}/like", summary="Unlike a post")
def social_unlike(post_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.unlike_post(db, auth_user_id, post_id)}


@router.post("/social/posts/{post_id}/bookmark", summary="Bookmark a post")
def social_bookmark(post_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.bookmark_post(db, auth_user_id, post_id)}


@router.post("/social/posts/{post_id}/comments", summary="Comment on a post")
def social_comment(post_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.comment_post(db, auth_user_id, post_id, data.get("text"))}


@router.post("/social/posts/{post_id}/moderate", summary="Report, hide or restore a post")
def social_moderate(post_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.moderate_post(
        db, auth_user_id, post_id, data.get("action", "report"), data.get("reason", ""),
    )}


@router.get("/social/trending", summary="Trending outfits, hashtags and brands")
def social_trending(limit: int = Query(default=10, ge=1, le=30), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.trending_fashion(db, limit)}


@router.get("/social/discover", summary="Discover players by role")
def social_discover(
    kind: str = Query(default="designer"),
    limit: int = Query(default=10, ge=1, le=50),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "players": fashion_society.discover(db, auth_user_id, kind, limit)}


# ── Trends ──────────────────────────────────────────────────────


@router.get("/trends", summary="Current fashion trends")
def trends(status: Optional[str] = Query(default=None), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "trends": fashion_society.list_trends(db, status)}


@router.post("/trends/advance", summary="Advance the trend cycle one week")
def trends_advance(body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.advance_trends(db, data.get("week_index"))}


@router.get("/trends/forecast", summary="Forecast the next weeks")
def trends_forecast(weeks: int = Query(default=4, ge=1, le=12), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "forecast": fashion_society.trend_forecast(db, weeks)}


@router.get("/trends/report", summary="Weekly trend report")
def trends_report(db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.trend_report(db)}


@router.get("/trends/regions/{region}", summary="Regional fashion preferences")
def trends_region(region: str) -> Dict[str, Any]:
    return {"success": True, **fashion_society.region_preferences(region)}


@router.post("/trends", summary="Create a designer trend")
def trends_create(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "trend": fashion_society.create_trend(
        db, auth_user_id, name=data.get("name"), tags=data.get("tags"), regions=data.get("regions"),
    )}


@router.post("/trends/{trend_id}/boost", summary="Boost a trend you posted about")
def trends_boost(trend_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.boost_trend(db, auth_user_id, trend_id)}


# ── NPC fashion culture ─────────────────────────────────────────


@router.get("/npcs/community", summary="Fashion culture across NPCs")
def npc_community(db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.npc_community_snapshot(db)}


@router.get("/npcs/{npc_id}", summary="One NPC's fashion identity")
def npc_fashion(npc_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "npc": fashion_society.get_npc_fashion(db, npc_id)}


@router.post("/npcs/{npc_id}/day", summary="Simulate one day of an NPC's fashion life")
def npc_day(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.npc_fashion_day(
        db, npc_id, day=data.get("day", 0), weather=data.get("weather", "clear"),
    )}


@router.post("/npcs/{npc_id}/react", summary="Ask what an NPC thinks of your outfit")
def npc_react(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.npc_react_to_outfit(db, npc_id, data.get("items"))}


@router.post("/npcs/{npc_id}/recommend", summary="Ask an NPC to recommend a designer")
def npc_recommend(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.npc_recommend_designer(db, npc_id, data.get("designers") or [])}


@router.post("/npcs/{npc_id}/relationships", summary="Record an NPC relationship")
def npc_relationship(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.npc_relationship(
        db, npc_id, data.get("other_npc_id", ""), data.get("kind", "friend"),
    )}


# ── Events and calendar ─────────────────────────────────────────


@router.post("/events", summary="Host a fashion event")
def create_event(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "event": fashion_society.create_event(
        db, auth_user_id, kind=data.get("kind", "showcase"), title=data.get("title", ""),
        description=data.get("description", ""), venue_id=data.get("venue_id", ""),
        starts_day=data.get("starts_day", 0), ends_day=data.get("ends_day", 0),
        capacity=data.get("capacity", 50), rewards=data.get("rewards"),
        host_kind=data.get("host_kind", "player"),
    )}


@router.get("/events/calendar", summary="The living fashion calendar")
def event_calendar(
    from_day: int = Query(default=0, ge=0),
    to_day: int = Query(default=7, ge=0),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, **fashion_society.event_calendar(db, from_day, to_day)}


@router.get("/events/history", summary="Your event history")
def event_history(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "history": fashion_society.event_history(db, auth_user_id)}


@router.post("/events/{event_id}/invite", summary="Invite players to your event")
def event_invite(event_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "event": fashion_society.invite_to_event(db, auth_user_id, event_id, data.get("invitee_ids") or [])}


@router.post("/events/{event_id}/register", summary="Register for an event")
def event_register(event_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.register_for_event(db, auth_user_id, event_id)}


@router.post("/events/{event_id}/attend", summary="Check in to an event")
def event_attend(event_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.attend_event(db, auth_user_id, event_id, data.get("day", 0))}


@router.post("/events/{event_id}/close", summary="Close your event and record results")
def event_close(event_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "event": fashion_society.close_event(db, auth_user_id, event_id)}


# ── Locations ───────────────────────────────────────────────────


@router.get("/locations", summary="Fashion destinations and what to do there")
def locations(kind: Optional[str] = Query(default=None)) -> Dict[str, Any]:
    return {"success": True, "locations": fashion_society.list_fashion_locations(kind)}


@router.get("/locations/{location_id}", summary="One fashion destination")
def location(location_id: str) -> Dict[str, Any]:
    return {"success": True, "location": fashion_society.get_fashion_location(location_id)}


# ── AI assistance ───────────────────────────────────────────────


@router.get("/ai", summary="AI capability mode (honest provider status)")
def ai_status() -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_mode(), "features": list(fashion_society.AI_FEATURES)}


@router.post("/ai/suggest-outfit", summary="Outfit suggestions")
def ai_suggest(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.ai_suggest_outfit(db, auth_user_id, data.get("occasion", "everyday"), data.get("season", "all"))}


@router.post("/ai/colour", summary="Colour coordination")
def ai_colour(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_colour_coordination(_data(body).get("colours") or [])}


@router.post("/ai/style-analysis", summary="Style analysis")
def ai_style(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.ai_style_analysis(data.get("items"), data.get("context"))}


@router.post("/ai/design-inspiration", summary="Design inspiration")
def ai_inspiration(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.ai_design_inspiration(data.get("prompt", ""), data.get("palette"))}


@router.post("/ai/design-feedback", summary="Design feedback")
def ai_feedback(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_design_feedback(_data(body).get("fields") or {})}


@router.post("/ai/describe", summary="Describe an outfit")
def ai_describe(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_outfit_description(_data(body).get("items"))}


@router.get("/ai/lookbook", summary="Generate a lookbook from your outfits")
def ai_lookbook(
    limit: int = Query(default=5, ge=1, le=20),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_lookbook(db, auth_user_id, limit)}


@router.post("/ai/photo-composition", summary="Photo composition advice")
def ai_composition(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_photo_composition(_data(body).get("items"))}


@router.get("/ai/campaign/{brand_id}", summary="Campaign copy for a brand")
def ai_campaign(brand_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_campaign_copy(db, auth_user_id, brand_id)}


@router.post("/ai/accessibility", summary="Accessible outfit description")
def ai_accessibility(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_accessibility_description(_data(body).get("items"))}


@router.post("/ai/content-safety", summary="Check text for unsafe content")
def ai_safety(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_content_safety(_data(body).get("text"))}


@router.post("/ai/support", summary="Fashion customer support")
def ai_support(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_customer_support(_data(body).get("question"))}


@router.post("/ai/judging", summary="Advisory competition judging")
def ai_judging(body: FashionBody) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_competition_judging(_data(body).get("entries") or [])}


@router.post("/ai/collection-planning", summary="Plan a collection's looks")
def ai_collection(body: FashionBody) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_society.ai_collection_planning(
        data.get("prompt", ""), data.get("season", "spring"), data.get("pieces", 6),
    )}


@router.get("/ai/npc/{npc_id}", summary="Fashion recommendations for one NPC")
def ai_npc(npc_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.ai_npc_recommendations(db, npc_id)}


# ── Photography sessions ───────────────────────────────────────


@router.get("/photo-sessions", summary="Your photography sessions")
def photo_sessions(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "sessions": fashion_society.list_photo_sessions(db, auth_user_id)}


@router.post("/photo-sessions", summary="Open a photoshoot (model consent required)")
def open_photo_session(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.open_photo_session(
        db, auth_user_id, model_id=data.get("model_id", ""), studio_id=data.get("studio_id", ""),
        setup=data.get("setup"), consent=bool(data.get("consent", False)),
        contract_id=data.get("contract_id", ""),
    )}


@router.post("/photo-sessions/{session_id}/capture", summary="Capture a frame")
def capture_photo(session_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.capture_photo(
        db, auth_user_id, session_id, settings=data.get("settings"),
    )}


@router.post("/photo-sessions/{session_id}/publish", summary="Publish a photo editorial")
def publish_photo_editorial(session_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.publish_photo_editorial(
        db, auth_user_id, session_id, title=data.get("title", ""), note=data.get("note", ""),
    )}


# ── Multiplayer sessions ────────────────────────────────────────


@router.post("/sessions", summary="Start a multiplayer fashion session")
def create_session(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.create_session(
        db, auth_user_id, kind=data.get("kind", "styling"), state=data.get("state"),
        day=data.get("day", 0), expires_day=data.get("expires_day", 0),
    )}


@router.get("/sessions/{session_id}", summary="Latest session state (reconnect recovery)")
def get_session(session_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "session": fashion_society.session_state(db, session_id)}


@router.post("/sessions/{session_id}/join", summary="Join a session")
def join_session(session_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "session": fashion_society.join_session(db, auth_user_id, session_id)}


@router.patch("/sessions/{session_id}", summary="Save session state with revision checking")
def patch_session(session_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.update_session(
        db, auth_user_id, session_id, state=data.get("state") or {}, revision=data.get("revision", 0),
    )}


@router.post("/sessions/{session_id}/leave", summary="Leave a session")
def leave_session(session_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "session": fashion_society.leave_session(db, auth_user_id, session_id)}


@router.post("/sessions/{session_id}/close", summary="Close your session")
def close_session(session_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "session": fashion_society.close_session(db, auth_user_id, session_id)}


@router.post("/sessions/{session_id}/invite", summary="Invite a player to your session")
def invite_session(session_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.invite_to_session(
        db, auth_user_id, session_id, data.get("invitee_id", ""),
    )}


@router.post("/sessions/{session_id}/activity", summary="Log a group activity in a session")
def session_activity(session_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.session_activity(
        db, auth_user_id, session_id, data.get("activity", ""), data.get("payload"),
    )}


@router.post("/sessions/{session_id}/moderate", summary="Host moderation: mute, unmute, warn or kick")
def moderate_session(session_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_society.moderate_session(
        db, auth_user_id, session_id, data.get("target_user_id", ""), data.get("action", "mute"),
    )}


# ── Advanced differentiators ───────────────────────────────────


@router.get("/identity", summary="Your evolving personal fashion identity")
def fashion_identity(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.personal_style_identity(db, auth_user_id)}


@router.post("/editorial", summary="Publish a fashion editorial or digital magazine issue")
def editorial(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "post": fashion_society.publish_editorial(
        db, auth_user_id, title=data.get("title", ""), sections=data.get("sections"),
        cover=data.get("cover"), hashtags=data.get("hashtags"),
    )}


@router.get("/calendar", summary="Living fashion calendar for today")
def calendar(day: int = Query(default=0, ge=0), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.living_calendar(db, day)}


@router.get("/culture", summary="Emergent fashion culture snapshot")
def culture(db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.emergent_culture(db)}


@router.get("/industry-summary", summary="Your fashion industry footprint")
def industry_summary(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.collect_an_industry_summary(db, auth_user_id)}


# ── Browse pages (wardrobe / brand / designer / model / collection) ────


@router.get("/pages/brand/{brand_id}", summary="Brand page: identity, collections and catalogue")
def brand_page(brand_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "page": fashion_industry.brand_page(db, brand_id)}


@router.get("/pages/collection/{collection}", summary="Collection page with rarity and price range")
def collection_page(collection: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "page": fashion_industry.collection_page(db, collection)}


@router.get("/pages/designer/{user_id}", summary="Designer page: careers, labels and catalogue")
def designer_page(user_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "page": fashion_industry.designer_page(db, user_id)}


@router.get("/pages/model/{user_id}", summary="Model portfolio page")
def model_page(user_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "page": fashion_industry.model_portfolio(db, user_id)}
