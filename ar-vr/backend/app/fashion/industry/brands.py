"""Brand lifecycle: identity, campaigns and acquisition."""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ... import database, mall
from ..common import FashionSystemError, bounded_int, clean_text, enum_value, utcnow
from .support import _day, _iso, _new_id

BRAND_TIERS = ("high_street", "contemporary", "luxury", "couture")


CAMPAIGN_KINDS = ("launch", "seasonal", "collab", "editorial", "influencer")


def _brand_row(db: Session, brand_id: str) -> database.FashionBrand:
    row = db.query(database.FashionBrand).filter_by(brand_id=clean_text(brand_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Fashion label not found")
    return row


def _require_brand_manager(db: Session, user_id: str, brand: database.FashionBrand) -> None:
    if brand.owner_id == user_id:
        return
    member = db.query(database.FashionBrandMember).filter_by(brand_id=brand.brand_id, user_id=user_id).first()
    if member is None or member.role not in ("owner", "manager"):
        raise FashionSystemError(403, "Only the label's owner or a manager can do that.")


def _brand_profile(db: Session, brand_id: str) -> database.FashionBrandProfile:
    row = db.query(database.FashionBrandProfile).filter_by(brand_id=brand_id).first()
    if row is None:
        row = database.FashionBrandProfile(brand_id=brand_id)
        db.add(row)
        db.flush()
    return row


def brand_profile(db: Session, brand_id: str) -> Dict[str, Any]:
    brand = _brand_row(db, brand_id)
    profile = db.query(database.FashionBrandProfile).filter_by(brand_id=brand.brand_id).first()
    collections = db.query(database.FashionCollection).filter_by(brand_id=brand.brand_id).count()
    published = (
        db.query(database.FashionCollection)
        .filter_by(brand_id=brand.brand_id, status="published")
        .count()
    )
    return {
        "brand": {
            "brand_id": brand.brand_id, "name": brand.name, "tagline": brand.tagline,
            "description": brand.description, "aesthetic": brand.aesthetic,
            "price_tier": brand.price_tier, "palette": list(brand.palette or []),
            "logo": dict(brand.logo or {}), "visibility": brand.visibility,
            "reputation": int(brand.reputation or 0), "followers": int(brand.followers or 0),
            "status": brand.status, "owner_id": brand.owner_id,
        },
        "history": list(profile.history or []) if profile else [],
        "campaigns": list(profile.campaigns or []) if profile else [],
        "exclusivity": profile.exclusivity if profile else "open",
        "loyalty": dict(profile.loyalty or {}) if profile else {},
        "reputation_dimensions": dict(profile.reputation or {}) if profile else {},
        "acquired_from": profile.acquired_from if profile else None,
        "collections": collections,
        "published_collections": published,
        "rarity_of_house": (
            "legendary" if published >= 12 else "epic" if published >= 6
            else "rare" if published >= 3 else "uncommon" if published >= 1 else "common"
        ),
    }


def update_brand_identity(db: Session, user_id: str, brand_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    brand = _brand_row(db, brand_id)
    _require_brand_manager(db, user_id, brand)
    profile = _brand_profile(db, brand.brand_id)
    changed: List[str] = []
    if "exclusivity" in patch and patch["exclusivity"] is not None:
        profile.exclusivity = enum_value(
            patch["exclusivity"], ("open", "invitation", "limited", "members"), "exclusivity", "open",
        )
        changed.append("exclusivity")
    if "loyalty" in patch and isinstance(patch["loyalty"], dict):
        loyalty = dict(profile.loyalty or {})
        for key in ("programme", "tiers", "benefits"):
            if key in patch["loyalty"]:
                loyalty[key] = patch["loyalty"][key]
        profile.loyalty = loyalty
        changed.append("loyalty")
    if "reputation" in patch and isinstance(patch["reputation"], dict):
        dimensions = dict(profile.reputation or {})
        for key in ("craft", "buzz", "consistency", "ethics", "accessibility"):
            if key in patch["reputation"]:
                dimensions[key] = bounded_int(patch["reputation"][key], 0, 0, 100)
        profile.reputation = dimensions
        changed.append("reputation")
    if changed:
        history = list(profile.history or [])
        history.append({"at": _iso(utcnow()), "by": user_id, "changed": changed})
        profile.history = history[-100:]
        db.commit()
    return brand_profile(db, brand.brand_id)


def launch_campaign(
    db: Session,
    user_id: str,
    brand_id: str,
    *,
    title: Any,
    kind: Any = "launch",
    budget: Any = 0,
    starts_day: Any = 0,
    ends_day: Any = 0,
    description: Any = "",
) -> Dict[str, Any]:
    brand = _brand_row(db, brand_id)
    _require_brand_manager(db, user_id, brand)
    profile = _brand_profile(db, brand.brand_id)
    campaign = {
        "campaign_id": _new_id("camp"),
        "title": clean_text(title, 120) or "Untitled campaign",
        "kind": enum_value(kind, CAMPAIGN_KINDS, "kind", "launch"),
        "budget": bounded_int(budget, 0, 0, 1_000_000),
        "starts_day": _day(starts_day),
        "ends_day": _day(ends_day),
        "description": clean_text(description, 500),
        "status": "planned",
        "created_by": user_id,
        "created_at": _iso(utcnow()),
    }
    campaigns = list(profile.campaigns or [])
    if len(campaigns) >= 50:
        raise FashionSystemError(409, "This label already has 50 campaigns; finish or archive one.")
    campaigns.append(campaign)
    profile.campaigns = campaigns
    history = list(profile.history or [])
    history.append({"at": _iso(utcnow()), "by": user_id, "changed": ["campaign"], "campaign_id": campaign["campaign_id"]})
    profile.history = history[-100:]
    db.commit()
    return campaign


def list_campaigns(db: Session, brand_id: str) -> List[Dict[str, Any]]:
    _brand_row(db, brand_id)
    profile = db.query(database.FashionBrandProfile).filter_by(brand_id=brand_id).first()
    return list(profile.campaigns or []) if profile else []


def acquire_brand(db: Session, buyer_id: str, brand_id: str, price: Any = 0) -> Dict[str, Any]:
    """Transfer a label to a new owner, settling the price through the ledger."""
    brand = _brand_row(db, brand_id)
    if brand.owner_id == buyer_id:
        raise FashionSystemError(422, "You already own this label.")
    amount = bounded_int(price, 0, 0, 10_000_000)
    profile = _brand_profile(db, brand.brand_id)
    previous = brand.owner_id
    if amount > 0:
        try:
            mall.transfer_credits(
                db,
                sender_id=buyer_id,
                receiver_id=previous,
                amount=amount,
                kind="fashion_brand_acquisition",
                description=f"Acquired {brand.name}",
                idempotency_key=f"fashion-brand-acquire:{brand.brand_id}:{buyer_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    brand.owner_id = buyer_id
    profile.acquired_from = previous
    profile.acquired_at = utcnow()
    history = list(profile.history or [])
    history.append({"at": _iso(utcnow()), "kind": "acquisition", "from": previous, "to": buyer_id, "price": amount})
    profile.history = history[-100:]
    db.commit()
    return brand_profile(db, brand.brand_id)
