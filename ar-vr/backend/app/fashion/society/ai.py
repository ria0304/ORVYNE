"""Deterministic, offline-safe AI fashion assistance."""
from __future__ import annotations

from typing import Any, Dict, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    OCCASIONS,
    SEASONS,
    FashionSystemError,
    bounded_int,
    clean_text,
    colour_list,
    enum_value,
    normalise_items,
    slugify,
)
from ..industry import brand_profile
from ..wardrobe import colour_harmony, rate_outfit, recommend_outfits
from .npc_culture import ensure_npc_profile
from .support import _digest

AI_FEATURES: Tuple[str, ...] = (
    "outfit_suggestions", "wardrobe_organisation", "colour_coordination",
    "style_analysis", "design_inspiration", "fashion_assistant",
    "personal_stylist", "trend_analysis", "collection_planning",
    "design_feedback", "customer_support", "npc_recommendations",
    "competition_judging", "outfit_descriptions", "lookbook",
    "photo_composition", "brand_campaign", "accessibility_description",
)


_BLOCKED_WORDS = ("counterfeit replica", "stolen design", "hate", "harass")


_FAQ: Dict[str, str] = {
    "fit": "Open the fitting room: body measurements and the garment size chart give your ease and a suggested size.",
    "own": "Purchases are recorded in your unified inventory; a piece you own can be worn, customised and resold.",
    "sell": "List an owned piece on the marketplace, or stock it in your boutique.",
    "runway": "Host a show from Runway Hall: cast models, prepare walks, open the audience, then run it.",
    "trend": "Trends move weekly. Post outfits with trend hashtags to boost one.",
    "npc": "NPCs have their own style identities, wardrobes and budgets and will shop and dress on their own.",
}


def ai_mode() -> Dict[str, Any]:
    """Report honestly whether a model provider is configured."""
    return {
        "provider": "local-deterministic",
        "live_model": False,
        "note": "Every AI feature has a deterministic local implementation; a configured provider may replace the prose.",
    }


def ai_suggest_outfit(db: Session, user_id: str, occasion: Any = "everyday", season: Any = "all") -> Dict[str, Any]:
    suggestions = recommend_outfits(
        db, user_id,
        occasion=enum_value(occasion, OCCASIONS, "occasion", "everyday"),
        season=enum_value(season, SEASONS, "season", "all"),
        limit=3,
    )
    return {"mode": ai_mode(), "suggestions": suggestions}


def ai_colour_coordination(colours: Any) -> Dict[str, Any]:
    cleaned = colour_list(colours)
    score, notes = colour_harmony(cleaned)
    return {"colours": cleaned, "harmony": score, "notes": notes, "mode": ai_mode()}


def ai_style_analysis(items: Any, context: Any = None) -> Dict[str, Any]:
    rating = rate_outfit(items, context if isinstance(context, dict) else {})
    strongest = max(rating["dimensions"], key=lambda dimension: dimension["score"])
    weakest = min(rating["dimensions"], key=lambda dimension: dimension["score"])
    return {
        "rating": rating,
        "summary": f"Strongest: {strongest['label']} ({strongest['score']:.2f}). Weakest: {weakest['label']} ({weakest['score']:.2f}).",
        "mode": ai_mode(),
    }


def ai_design_inspiration(prompt: Any, palette: Any = None) -> Dict[str, Any]:
    seed = _digest(clean_text(prompt, 200))
    words = ("deconstructed", "soft", "architectural", "fluid", "layered", "cropped", "tailored", "organic", "geometric", "romantic")
    materials = ("silk", "denim", "wool", "linen", "leather", "knit", "chiffon", "satin")
    chosen_words = [words[(seed >> index) % len(words)] for index in range(3)]
    chosen_materials = [materials[(seed >> (index + 8)) % len(materials)] for index in range(2)]
    return {
        "prompt": clean_text(prompt, 200),
        "keywords": chosen_words,
        "materials": chosen_materials,
        "palette": colour_list(palette) or ["#2b2b2b", "#f2ead8"],
        "silhouette": chosen_words[0],
        "mode": ai_mode(),
    }


def ai_design_feedback(fields: Any) -> Dict[str, Any]:
    document = fields if isinstance(fields, dict) else {}
    present = set(document)
    expected = {"color", "material", "pattern", "fit", "length"}
    missing = sorted(expected - present)
    advice = [f"Add a {key} choice to make the design read clearly." for key in missing]
    if "print" in present and "embroidery" in present:
        advice.append("Print and embroidery compete; keep one as the focal point.")
    if "logo" in present:
        advice.append("Check that the logo is licensed for this garment.")
    return {
        "fields": sorted(present), "missing": missing, "advice": advice,
        "completeness": round(len(present) / len(expected | present), 3) if present else 0.0,
        "mode": ai_mode(),
    }


def ai_outfit_description(items: Any) -> Dict[str, Any]:
    normalised = normalise_items(items)
    parts = []
    for item in normalised:
        bit = item["name"] or item["category"]
        if item.get("color"):
            bit = f"{item['color']} {bit}"
        if item.get("fabric"):
            bit += f" in {item['fabric']}"
        parts.append(bit)
    sentence = "A look with " + ", ".join(parts) + "." if parts else "An empty look."
    return {"description": sentence, "plain": sentence.replace("#", ""), "mode": ai_mode()}


def ai_lookbook(db: Session, user_id: str, limit: int = 5) -> Dict[str, Any]:
    outfits = (
        db.query(database.FashionOutfitPreset)
        .filter_by(user_id=user_id, archived=False)
        .order_by(database.FashionOutfitPreset.updated_at.desc())
        .limit(max(1, min(limit, 20)))
        .all()
    )
    pages = []
    for row in outfits:
        rating = rate_outfit(row.items)
        pages.append({
            "outfit_id": row.outfit_id, "title": row.name, "occasion": row.occasion,
            "items": list(row.items or []), "rating": rating["total"], "stars": rating["stars"],
            "caption": f"{row.name} for {row.occasion}: {rating['stars']} stars.",
        })
    return {"title": "Your lookbook", "pages": pages, "mode": ai_mode()}


def ai_photo_composition(items: Any) -> Dict[str, Any]:
    normalised = normalise_items(items)
    has_full = any(item["category"] in ("dress", "bottom") for item in normalised)
    return {
        "framing": "full-body" if has_full else "three-quarter",
        "rule_of_thirds": True,
        "suggested_backdrop": "neutral studio" if len(normalised) <= 4 else "editorial set",
        "lighting": "soft key with rim light",
        "tip": "Leave headroom for tall hats and heel room for long hems.",
        "mode": ai_mode(),
    }


def ai_campaign_copy(db: Session, user_id: str, brand_id: str) -> Dict[str, Any]:
    profile = brand_profile(db, brand_id)
    brand = profile["brand"]
    aesthetic = brand.get("aesthetic") or "modern"
    return {
        "headline": f"{brand['name']}: {aesthetic} for every entrance.",
        "tagline": brand.get("tagline") or "Made to be noticed.",
        "body": (
            f"{brand['name']} presents its latest chapter. {brand.get('description') or ''} "
            "Shot on the runway, styled for the street."
        ).strip(),
        "hashtags": [f"#{slugify(brand['name'], 24)}", "#ORVYNEfashion", f"#{slugify(aesthetic, 20)}"],
        "mode": ai_mode(),
    }


def ai_accessibility_description(items: Any) -> Dict[str, Any]:
    normalised = normalise_items(items)
    described = [
        f"{item['category']} in {item['color'] or 'an unspecified colour'}" for item in normalised
    ]
    text = "Outfit: " + "; ".join(described) + "." if described else "Outfit: no items."
    return {"alt_text": text[:1000], "item_count": len(normalised), "mode": ai_mode()}


def ai_content_safety(text: Any) -> Dict[str, Any]:
    body = clean_text(text, 2000).lower()
    hits = [word for word in _BLOCKED_WORDS if word in body]
    return {"allowed": not hits, "flags": hits, "mode": ai_mode()}


def ai_customer_support(question: Any) -> Dict[str, Any]:
    body = clean_text(question, 300).lower()
    for key, answer in _FAQ.items():
        if key in body:
            return {"answer": answer, "matched": key, "mode": ai_mode()}
    return {
        "answer": "I can help with fitting, ownership, selling, runway shows, trends and NPCs. Try one of those words.",
        "matched": None, "topics": list(_FAQ), "mode": ai_mode(),
    }


def ai_competition_judging(entries: Any) -> Dict[str, Any]:
    if not isinstance(entries, list):
        raise FashionSystemError(422, "entries must be a list")
    ranked = []
    for entry in entries[:50]:
        if not isinstance(entry, dict):
            continue
        rating = rate_outfit(entry.get("items") or [])
        ranked.append({"user_id": clean_text(entry.get("user_id"), 64), "score": rating["total"], "stars": rating["stars"]})
    ranked.sort(key=lambda item: -item["score"])
    return {
        "advisory": True,
        "ranking": ranked,
        "note": "Advisory only: a human judge or panel decides the final result.",
        "mode": ai_mode(),
    }


def ai_collection_planning(prompt: Any, season: Any = "spring", pieces: Any = 6) -> Dict[str, Any]:
    season_value = enum_value(season, SEASONS, "season", "spring")
    count = bounded_int(pieces, 6, 1, 12)
    text = clean_text(prompt, 200)
    seed = _digest(f"{text}:{season_value}:{count}")
    categories = ("outerwear", "top", "bottom", "dress", "footwear", "accessory", "jewellery", "bag")
    materials = ("silk", "wool", "linen", "denim", "leather", "knit", "satin", "cotton")
    palette = ("#101010", "#f2ead8", "#7a1f2b", "#7d8c6b", "#b08d57", "#5b7fa3")
    looks = [
        {
            "look": index + 1,
            "category": categories[(seed >> index) % len(categories)],
            "material": materials[(seed >> (index + 4)) % len(materials)],
            "colour": palette[(seed >> (index + 8)) % len(palette)],
            "hero": index == 0,
        }
        for index in range(count)
    ]
    return {
        "prompt": text, "season": season_value, "looks": looks,
        "palette": list(dict.fromkeys(look["colour"] for look in looks)),
        "narrative": f"A {season_value} collection in {count} looks, opening with a hero {looks[0]['category']}.",
        "mode": ai_mode(),
    }


def ai_npc_recommendations(db: Session, npc_id: str) -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    db.commit()
    preferences = dict(row.preferences or {})
    trend = db.query(database.FashionTrend).order_by(database.FashionTrend.influence.desc()).first()
    return {
        "npc_id": row.npc_id, "style_identity": row.style_identity, "role": row.role,
        "recommended_categories": list(preferences.get("categories") or []),
        "palette": list(preferences.get("colours") or []),
        "trend": trend.name if trend is not None else None,
        "budget": int(row.budget or 0),
        "note": f"{row.role.replace('_', ' ').title()} with a {row.style_identity.replace('_', ' ')} point of view.",
        "mode": ai_mode(),
    }
