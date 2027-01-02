"""NPC-owned fashion businesses: boutiques, runway shows and collections.

NPCs are not just customers. An inhabitant can run a boutique, host a show
and publish a collection, using the same world tables as players (with an
``npc:<id>`` owner id). A deterministic daily step keeps those businesses
alive without needing a player online, and never creates currency out of
nothing: boutique revenue comes from simulated sales of stocked pieces.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    SEASONS,
    clean_text,
    enum_value,
    normalise_items,
    slugify,
    utcnow,
)
from ..industry import CATALOGUE_SEED
from .npc_culture import ensure_npc_profile
from .support import _day, _digest, _iso, _new_id

NPC_BUSINESS_KINDS = ("boutique", "show", "collection")


def _business_payload(row: database.NpcFashionBusiness) -> Dict[str, Any]:
    return {
        "business_id": row.business_id, "npc_id": row.npc_id, "kind": row.kind,
        "ref_id": row.ref_id, "name": row.name, "data": dict(row.data or {}),
        "status": row.status, "revenue": int(row.revenue or 0),
        "created_at": _iso(row.created_at),
    }


def _business_row(db: Session, npc_id: str, kind: str) -> Optional[database.NpcFashionBusiness]:
    return (
        db.query(database.NpcFashionBusiness)
        .filter_by(npc_id=npc_id, kind=kind)
        .order_by(database.NpcFashionBusiness.created_at.desc())
        .first()
    )


def npc_label(db: Session, npc_id: str) -> database.FashionBrand:
    """The NPC's own label, created once and shared by collections/shows."""
    profile = ensure_npc_profile(db, npc_id)
    owner = f"npc:{profile.npc_id}"
    brand = db.query(database.FashionBrand).filter_by(owner_id=owner).first()
    if brand is not None:
        return brand
    digest = _digest(owner)
    name = f"{profile.npc_id.replace('-', ' ').title()} Atelier"
    slug_base = slugify(name, 50)
    slug = f"{slug_base}-{digest % 9999:04d}"
    brand = database.FashionBrand(
        brand_id=f"npbrand-{digest % 10**12:012d}",
        owner_id=owner,
        name=name,
        slug=slug,
        tagline=f"{profile.style_identity.replace('_', ' ')} by {profile.role.replace('_', ' ')}",
        description=f"An independent label run by a {profile.role.replace('_', ' ')} NPC.",
        aesthetic=profile.style_identity,
        price_tier="contemporary",
        palette=list((profile.preferences or {}).get("colours") or []),
        visibility="public",
    )
    db.add(brand)
    db.flush()
    return brand


def npc_open_boutique(db: Session, npc_id: str, name: Any = None) -> Dict[str, Any]:
    profile = ensure_npc_profile(db, npc_id)
    existing = _business_row(db, profile.npc_id, "boutique")
    if existing is not None:
        return _business_payload(existing)
    prices = {entry["item_id"]: int(entry.get("price", 0)) for entry in CATALOGUE_SEED}
    stock = [
        {
            "item_id": entry.get("item_id"),
            "name": entry.get("name"),
            "price": prices.get(entry.get("item_id"), 50),
            "qty": 1 + (_digest(f"{profile.npc_id}:{entry.get('item_id')}") % 3),
        }
        for entry in (profile.wardrobe or [])
        if entry.get("item_id")
    ]
    row = database.NpcFashionBusiness(
        business_id=_new_id("npbiz"),
        npc_id=profile.npc_id,
        kind="boutique",
        ref_id=_new_id("npbtq"),
        name=clean_text(name, 120) or f"{profile.npc_id.replace('-', ' ').title()} Boutique",
        data={
            "stock": stock,
            "price_multiplier": 1.0,
            "hours": {"open": 10, "close": 19},
            "reputation": 0,
        },
        revenue=0,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _business_payload(row)


def npc_host_show(db: Session, npc_id: str, day: Any = 0) -> Dict[str, Any]:
    profile = ensure_npc_profile(db, npc_id)
    brand = npc_label(db, profile.npc_id)
    today = _day(day)
    show_id = f"npcshow-{_digest(f'{profile.npc_id}:{today}') % 10**12:012d}"
    show = db.query(database.FashionRunwayShow).filter_by(show_id=show_id).first()
    if show is None:
        show = database.FashionRunwayShow(
            show_id=show_id,
            host_user_id=f"npc:{profile.npc_id}",
            brand_id=brand.brand_id,
            title=f"{brand.name} runway",
            theme=profile.style_identity,
            venue_id="runway-hall",
            status="open",
            max_entries=12,
            judging={},
        )
        db.add(show)
    existing = _business_row(db, profile.npc_id, "show")
    if existing is not None:
        db.commit()
        return _business_payload(existing)
    row = database.NpcFashionBusiness(
        business_id=_new_id("npbiz"),
        npc_id=profile.npc_id,
        kind="show",
        ref_id=show_id,
        name=f"{brand.name} Runway",
        data={"day": today, "status": "scheduled"},
        revenue=0,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _business_payload(row)


def npc_create_collection(db: Session, npc_id: str, season: Any = "spring") -> Dict[str, Any]:
    profile = ensure_npc_profile(db, npc_id)
    brand = npc_label(db, profile.npc_id)
    season_value = enum_value(season, SEASONS, "season", "spring")
    collection_id = f"npcol-{_digest(f'{profile.npc_id}:{season_value}') % 10**12:012d}"
    collection = db.query(database.FashionCollection).filter_by(collection_id=collection_id).first()
    if collection is None:
        looks = []
        wardrobe = list(profile.wardrobe or [])
        for index, entry in enumerate(wardrobe[:6]):
            items = normalise_items([{
                "item_id": entry.get("item_id"),
                "name": entry.get("name"),
                "category": entry.get("category", "accessory"),
                "color": entry.get("color", ""),
            }])
            looks.append({"title": f"Look {index + 1}", "items": items})
        collection = database.FashionCollection(
            collection_id=collection_id,
            brand_id=brand.brand_id,
            title=f"{brand.name} {season_value.title()}",
            season=season_value,
            year=2026,
            theme=profile.style_identity,
            description=f"A {season_value} collection by an NPC {profile.role.replace('_', ' ')}.",
            status="published",
            looks=looks,
            tags=[profile.style_identity, season_value],
        )
        db.add(collection)
    existing = _business_row(db, profile.npc_id, "collection")
    if existing is not None:
        db.commit()
        return _business_payload(existing)
    row = database.NpcFashionBusiness(
        business_id=_new_id("npbiz"),
        npc_id=profile.npc_id,
        kind="collection",
        ref_id=collection_id,
        name=collection.title,
        data={"season": season_value, "featured_look": 0},
        revenue=0,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _business_payload(row)


def npc_business_day(db: Session, npc_id: str, day: Any = 0) -> Dict[str, Any]:
    """Advance every NPC business one deterministic day."""
    profile = ensure_npc_profile(db, npc_id)
    today = _day(day)
    if _business_row(db, profile.npc_id, "boutique") is None:
        npc_open_boutique(db, profile.npc_id)
    rows = db.query(database.NpcFashionBusiness).filter_by(npc_id=profile.npc_id).all()
    activities: List[Dict[str, Any]] = []
    for row in rows:
        data = dict(row.data or {})
        digest = _digest(f"{row.business_id}:{today}")
        if row.kind == "boutique":
            stock = [entry for entry in (data.get("stock") or []) if int(entry.get("qty", 0)) > 0]
            sold = []
            for entry in stock[: 1 + digest % 3]:
                price = int(round(int(entry.get("price", 0)) * float(data.get("price_multiplier", 1.0))))
                entry["qty"] = int(entry.get("qty", 0)) - 1
                sold.append({"item_id": entry.get("item_id"), "price": price})
                row.revenue = int(row.revenue or 0) + price
                profile.budget = int(profile.budget or 0) + price
            data["stock"] = [entry for entry in stock if int(entry.get("qty", 0)) > 0]
            data["reputation"] = int(data.get("reputation", 0)) + len(sold)
            activities.append({"kind": "boutique_sales", "day": today, "sold": sold})
        elif row.kind == "show":
            show = db.query(database.FashionRunwayShow).filter_by(show_id=row.ref_id).first()
            if show is not None and show.status == "open" and today >= int(data.get("day", 0)):
                entrants = (
                    db.query(database.NpcFashionProfile)
                    .filter(database.NpcFashionProfile.npc_id != profile.npc_id)
                    .limit(3)
                    .all()
                )
                ranking = [
                    {
                        "npc_id": entry.npc_id,
                        "score": 50 + (_digest(f"{show.show_id}:{entry.npc_id}") % 50),
                    }
                    for entry in entrants
                ]
                ranking.sort(key=lambda entry: -entry["score"])
                show.status = "closed"
                show.judging = {"ranking": ranking, "winner": ranking[0]["npc_id"] if ranking else None, "judged_by": "npc-panel"}
                data["status"] = "completed"
                data["results"] = show.judging
                row.revenue = int(row.revenue or 0) + 25 * len(ranking)
                activities.append({"kind": "show", "day": today, "winner": show.judging["winner"]})
        elif row.kind == "collection":
            featured = (int(data.get("featured_look", 0)) + 1) % 6
            data["featured_look"] = featured
            activities.append({"kind": "collection_feature", "day": today, "look": featured})
        row.data = data
    history = list(profile.history or [])
    history.extend({"at": _iso(utcnow()), **activity} for activity in activities)
    profile.history = history[-60:]
    db.commit()
    return {"npc_id": profile.npc_id, "day": today, "activities": activities, "businesses": [_business_payload(row) for row in rows]}


def npc_business_snapshot(db: Session) -> Dict[str, Any]:
    rows = db.query(database.NpcFashionBusiness).all()
    by_kind: Dict[str, int] = {}
    for row in rows:
        by_kind[row.kind] = by_kind.get(row.kind, 0) + 1
    top = sorted(rows, key=lambda row: int(row.revenue or 0), reverse=True)[:5]
    return {
        "businesses": len(rows),
        "by_kind": by_kind,
        "revenue": sum(int(row.revenue or 0) for row in rows),
        "top": [
            {"npc_id": row.npc_id, "kind": row.kind, "name": row.name, "revenue": int(row.revenue or 0)}
            for row in top
        ],
    }
