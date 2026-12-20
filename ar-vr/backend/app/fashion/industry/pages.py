"""UI-facing brand, collection and designer pages."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ... import database
from ..common import clean_text
from .brands import brand_profile
from .careers import _career_payload
from .catalogue import _catalogue_payload, ensure_catalogue
from .support import _iso


def brand_page(db: Session, brand_id: str) -> Dict[str, Any]:
    """Everything a brand page needs: identity, collections and catalogue."""
    profile = brand_profile(db, brand_id)
    collections = (
        db.query(database.FashionCollection)
        .filter_by(brand_id=profile["brand"]["brand_id"])
        .order_by(database.FashionCollection.year.desc())
        .all()
    )
    pieces = (
        db.query(database.FashionCatalogueItem)
        .filter_by(brand_id=profile["brand"]["brand_id"])
        .all()
    )
    return {
        **profile,
        "collection_documents": [
            {
                "collection_id": row.collection_id, "title": row.title, "season": row.season,
                "year": row.year, "theme": row.theme, "status": row.status,
                "looks": len(row.looks or []), "published_at": _iso(row.published_at),
            }
            for row in collections
        ],
        "catalogue_items": [_catalogue_payload(row) for row in pieces],
        "sections": ["story", "collections", "catalogue", "campaigns", "team"],
    }


def collection_page(db: Session, collection: str) -> Dict[str, Any]:
    """A catalogue collection page with rarity and price analysis."""
    ensure_catalogue(db)
    label = clean_text(collection, 80)
    rows = (
        db.query(database.FashionCatalogueItem)
        .filter_by(collection=label, status="published")
        .order_by(database.FashionCatalogueItem.price.asc())
        .all()
    )
    rarities: Dict[str, int] = {}
    for row in rows:
        rarities[row.rarity] = rarities.get(row.rarity, 0) + 1
    prices = [int(row.price or 0) for row in rows]
    return {
        "collection": label,
        "items": [_catalogue_payload(row) for row in rows],
        "rarities": rarities,
        "price_range": {"min": min(prices) if prices else 0, "max": max(prices) if prices else 0},
        "limited_editions": sum(1 for row in rows if row.limited),
    }


def designer_page(db: Session, user_id: str) -> Dict[str, Any]:
    """A designer's public page: careers, portfolio, label and catalogue."""
    careers = db.query(database.FashionCareer).filter_by(user_id=user_id).all()
    brands = db.query(database.FashionBrand).filter_by(owner_id=user_id).all()
    pieces = db.query(database.FashionCatalogueItem).filter_by(designer_id=user_id).all()
    profile = db.query(database.FashionProfile).filter_by(user_id=user_id).first()
    return {
        "user_id": user_id,
        "handle": profile.handle if profile is not None else "",
        "followers": int(profile.followers or 0) if profile is not None else 0,
        "careers": [_career_payload(row) for row in careers],
        "brands": [
            {"brand_id": brand.brand_id, "name": brand.name, "reputation": int(brand.reputation or 0)}
            for brand in brands
        ],
        "catalogue_items": [_catalogue_payload(row) for row in pieces],
        "sections": ["about", "portfolio", "labels", "catalogue"],
    }


def model_portfolio(db: Session, user_id: str) -> Dict[str, Any]:
    """A model's portfolio: career record, runway awards and show appearances."""
    career = db.query(database.FashionCareer).filter_by(user_id=user_id, role="model").first()
    sessions = db.query(database.FashionShowSession).all()
    awards = []
    for session in sessions:
        for award in session.awards or []:
            if award.get("user_id") == user_id:
                awards.append({
                    "show_id": session.show_id, "place": award.get("place"),
                    "score": award.get("score"), "walk_style": award.get("walk_style"),
                })
    return {
        "user_id": user_id,
        "career": _career_payload(career) if career is not None else None,
        "awards": awards,
        "appearances": len(awards),
        "sections": ["book", "runway", "editorial", "campaigns"],
    }
