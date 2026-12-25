"""Transparent multi-dimensional style ratings and recommendations."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import CATEGORY_SLOT, clamp, clean_text, normalise_items
from .search import search_wardrobe
from .support import ACCESSORY_SLOTS
from .trends import apply_trend_bonus

_OCCASION_RULES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "everyday": {"good": ("top", "bottom", "shoes", "outer"), "avoid": ("evening",)},
    "work": {"good": ("top", "bottom", "outer", "shoes"), "avoid": ("beach",)},
    "formal": {"good": ("dress", "shoes", "jewellery", "outer"), "avoid": ("sport",)},
    "evening": {"good": ("dress", "jewellery", "shoes"), "avoid": ("sport",)},
    "party": {"good": ("dress", "jewellery", "accessory"), "avoid": ()},
    "wedding": {"good": ("dress", "jewellery", "headwear"), "avoid": ("sport",)},
    "sport": {"good": ("top", "bottom", "footwear"), "avoid": ("jewellery",)},
    "beach": {"good": ("top", "bottom", "footwear"), "avoid": ("outerwear",)},
    "street": {"good": ("top", "bottom", "outerwear", "footwear"), "avoid": ()},
    "interview": {"good": ("top", "bottom", "outer", "shoes"), "avoid": ("beach",)},
}


_SEASON_RULES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "spring": {"good": ("outerwear", "top", "accessory"), "avoid": ("outerwear_heavy",)},
    "summer": {"good": ("dress", "top", "footwear", "eyewear"), "avoid": ("outerwear",)},
    "autumn": {"good": ("outerwear", "bottom", "boots"), "avoid": ()},
    "winter": {"good": ("outerwear", "boots", "scarf", "gloves"), "avoid": ("beach",)},
}


_IMPROVEMENTS: Dict[str, str] = {
    "completeness": "Add the missing core pieces (a dress or top+bottom, and shoes).",
    "colour_harmony": "Reduce the number of strong colour families, or repeat one colour.",
    "silhouette": "Balance volume: one structured piece with softer ones reads cleaner.",
    "proportion": "Balance upper and lower body pieces so the silhouette is not top- or bottom-heavy.",
    "accessory_coordination": "Aim for two to four accessories that share a metal or colour.",
    "material_coordination": "Keep fabrics to three families or fewer.",
    "occasion_suitability": "Match the pieces to the occasion (formal shoes for formal, sportswear for sport).",
    "seasonal_suitability": "Add or remove outerwear for the season.",
    "personal_style": "Bring in colours from your personal palette.",
    "theme_match": "Name or tag the pieces with the challenge theme so the look reads on-theme.",
    "originality": "Try a less obvious colour combination or an unexpected accessory.",
}


def _hsl(colour: str) -> Tuple[float, float, float]:
    text = str(colour or "").strip().lstrip("#")
    if len(text) != 6:
        return (0.0, 0.0, 0.5)
    try:
        r, g, b = (int(text[index:index + 2], 16) / 255.0 for index in (0, 2, 4))
    except ValueError:
        return (0.0, 0.0, 0.5)
    high, low = max(r, g, b), min(r, g, b)
    lightness = (high + low) / 2
    if high == low:
        return (0.0, 0.0, lightness)
    delta = high - low
    saturation = delta / (2 - high - low) if lightness > 0.5 else delta / (high + low)
    if high == r:
        hue = ((g - b) / delta) % 6
    elif high == g:
        hue = (b - r) / delta + 2
    else:
        hue = (r - g) / delta + 4
    return (hue * 60.0, saturation, lightness)


def _hue_distance(first: float, second: float) -> float:
    delta = abs(first - second) % 360
    return min(delta, 360 - delta)


def colour_harmony(colours: Sequence[str]) -> Tuple[float, List[str]]:
    parsed = [(colour, _hsl(colour)) for colour in colours if colour]
    chromatic = [(colour, hue, sat) for colour, (hue, sat, light) in parsed if sat >= 0.18 and 0.12 <= light <= 0.92]
    neutral_count = len(parsed) - len(chromatic)
    if not chromatic:
        return (0.7 if parsed else 0.5, ["A neutral palette: safe and clean."])
    families: List[List[Tuple[str, float, float]]] = []
    for entry in chromatic:
        for family in families:
            if _hue_distance(family[0][1], entry[1]) <= 30:
                family.append(entry)
                break
        else:
            families.append([entry])
    count = len(families)
    notes: List[str] = []
    if count == 1:
        score = 0.92
        notes.append("A monochromatic palette with one hue family.")
    elif count == 2:
        delta = _hue_distance(families[0][0][1], families[1][0][1])
        if delta <= 60:
            score = 0.95
            notes.append("Analogous colours: harmonious neighbours.")
        elif delta >= 150:
            score = 0.9
            notes.append("Complementary colours: deliberate contrast.")
        else:
            score = 0.72
            notes.append("Two hues that are neither analogous nor complementary.")
    elif count == 3:
        hues = sorted(family[0][1] for family in families)
        spread = [_hue_distance(hues[0], hues[1]), _hue_distance(hues[1], hues[2]), _hue_distance(hues[2], hues[0])]
        score = 0.82 if max(spread) - min(spread) <= 35 else 0.62
        notes.append("Three colour families." if score < 0.8 else "A balanced triadic palette.")
    else:
        score = max(0.3, 0.6 - 0.08 * (count - 3))
        notes.append(f"{count} competing hue families.")
    if neutral_count:
        score = min(1.0, score + 0.03 * min(neutral_count, 3))
        notes.append("Neutrals support the palette.")
    strong = [entry for entry in chromatic if entry[2] > 0.8]
    if len(strong) > 2:
        score -= 0.1
        notes.append("Several very saturated colours compete for attention.")
    return (round(clamp(score), 3), notes)


def _occasion_suitability(categories: Sequence[str], occasion: str) -> Tuple[float, List[str]]:
    key = str(occasion or "everyday").lower()
    rule = _OCCASION_RULES.get(key)
    if rule is None:
        return (0.6, ["No specific rules for that occasion; judged on coherence."])
    good = sum(1 for category in categories if category in rule["good"])
    avoid = sum(1 for category in categories if category in rule["avoid"])
    score = clamp(0.45 + 0.12 * good - 0.2 * avoid)
    notes = []
    if avoid:
        notes.append(f"{avoid} piece(s) fight a {key} occasion.")
    if good:
        notes.append(f"{good} piece(s) suit {key}.")
    return (round(score, 3), notes)


def _seasonal_suitability(categories: Sequence[str], season: str) -> Tuple[float, List[str]]:
    key = str(season or "all").lower()
    if key in ("all", ""):
        return (0.7, ["No season constraint."])
    rule = _SEASON_RULES.get(key)
    if rule is None:
        return (0.6, [])
    good = sum(1 for category in categories if category in rule["good"])
    avoid = sum(1 for category in categories if category in rule["avoid"])
    score = clamp(0.5 + 0.12 * good - 0.18 * avoid)
    return (round(score, 3), [f"{good} piece(s) suit {key}."] if good else [])


def _theme_match(items: Sequence[Dict[str, Any]], theme: str) -> Tuple[float, List[str]]:
    tokens = [token for token in str(theme or "").lower().split() if len(token) > 2]
    if not tokens:
        return (0.5, ["No theme given."])
    haystack = " ".join(
        f"{item.get('name', '')} {item.get('category', '')} {item.get('fabric', '')} {item.get('brand', '')}"
        for item in items
    ).lower()
    hits = sum(1 for token in tokens if token in haystack)
    return (round(clamp(hits / len(tokens)), 3), [f"{hits}/{len(tokens)} theme words matched."])


def _personal_style_match(items: Sequence[Dict[str, Any]], palette: Sequence[str]) -> Tuple[float, List[str]]:
    if not palette:
        return (0.5, ["No personal palette yet."])
    item_colours = [str(item["color"]) for item in items if item.get("color")]
    if not item_colours:
        return (0.4, ["No colours to compare with your palette."])
    palette_hues = [_hsl(colour)[0] for colour in palette]
    matches = 0.0
    for colour in item_colours:
        hue = _hsl(colour)[0]
        matches += max((1 - _hue_distance(hue, target) / 180 for target in palette_hues), default=0)
    return (round(clamp(matches / len(item_colours)), 3), [f"{len(palette)} palette colours considered."])


def rate_outfit(items: Any, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Score an outfit across eleven transparent dimensions.

    Price, rarity and popularity are intentionally not inputs: two looks with
    the same colours, structure and occasion fit score the same regardless of
    what they cost or who wore them.
    """
    normalised = normalise_items(items)
    ctx = context if isinstance(context, dict) else {}
    occasion = clean_text(ctx.get("occasion"), 24) or "everyday"
    season = clean_text(ctx.get("season"), 16) or "all"
    theme = clean_text(ctx.get("theme"), 120)
    raw_palette = ctx.get("personal_palette")
    palette = [colour for colour in raw_palette if isinstance(colour, str) and colour.startswith("#")] if isinstance(raw_palette, list) else []

    categories = [item["category"] for item in normalised]
    slots = [item["slot"] for item in normalised]
    colours = [item["color"] for item in normalised if item.get("color")]
    fabrics = [item["fabric"] for item in normalised if item.get("fabric")]

    has_core = "dress" in slots or ("top" in slots and "bottom" in slots)
    has_shoes = "shoes" in slots or "footwear" in categories
    completeness = 1.0 if has_core and has_shoes else (0.6 if has_core else 0.3)
    if len(normalised) > 16:
        completeness = max(0.2, completeness - 0.1)

    harmony, harmony_notes = colour_harmony(colours)

    outer_count = sum(1 for item in normalised if item["layer"] == "outer")
    silhouette = 0.7
    if has_core:
        silhouette = 0.85
    if outer_count == 1:
        silhouette = min(1.0, silhouette + 0.1)
    if outer_count > 1:
        silhouette -= 0.15 * (outer_count - 1)
    if any(item["slot"] == "dress" for item in normalised) and outer_count == 1:
        silhouette = min(1.0, silhouette + 0.03)
    silhouette = clamp(silhouette)

    upper = sum(1 for item in normalised if item["layer"] in ("top", "outer", "head", "neck"))
    lower = sum(1 for item in normalised if item["layer"] in ("bottom", "shoes"))
    proportion = 0.9 if "dress" in slots else clamp(1 - 0.12 * abs(upper - lower))

    accessory_items = [item for item in normalised if item["slot"] in ACCESSORY_SLOTS]
    count = len(accessory_items)
    accessory = 1.0 if 2 <= count <= 4 else (0.75 if count in (1, 5) else (0.5 if count == 0 else 0.4))
    if count >= 2:
        jewellery_colours = [item["color"] for item in accessory_items if item["color"]]
        if len({round(_hsl(colour)[0] / 30) for colour in jewellery_colours}) > 2:
            accessory -= 0.15
    accessory = clamp(accessory)

    distinct_fabrics = len(set(fabrics))
    material = {0: 0.85, 1: 0.9, 2: 1.0, 3: 0.8, 4: 0.6}.get(distinct_fabrics, 0.4)

    occasion_score, occasion_notes = _occasion_suitability(categories, occasion)
    season_score, season_notes = _seasonal_suitability(categories, season)
    personal, personal_notes = _personal_style_match(normalised, palette)
    theme_score, theme_notes = _theme_match(normalised, theme)

    distinct_colours = len(set(colours))
    accessory_types = len({item["slot"] for item in accessory_items})
    originality = clamp(0.35 + 0.08 * distinct_colours + 0.06 * accessory_types + 0.05 * int(outer_count > 0))

    dimensions: List[Dict[str, Any]] = [
        {"key": "completeness", "label": "Completeness", "score": round(completeness, 3), "weight": 0.18, "explanation": "Core outfit plus footwear." if has_core and has_shoes else "Missing core pieces or shoes."},
        {"key": "colour_harmony", "label": "Colour harmony", "score": harmony, "weight": 0.16, "explanation": " ".join(harmony_notes)},
        {"key": "silhouette", "label": "Silhouette", "score": round(silhouette, 3), "weight": 0.10, "explanation": "Volume and layering balance."},
        {"key": "proportion", "label": "Proportion", "score": round(proportion, 3), "weight": 0.08, "explanation": "Upper/lower body balance."},
        {"key": "accessory_coordination", "label": "Accessory coordination", "score": round(accessory, 3), "weight": 0.08, "explanation": f"{count} accessory piece(s)."},
        {"key": "material_coordination", "label": "Material coordination", "score": round(material, 3), "weight": 0.08, "explanation": f"{distinct_fabrics} fabric family/families."},
        {"key": "occasion_suitability", "label": "Occasion suitability", "score": occasion_score, "weight": 0.12, "explanation": " ".join(occasion_notes) or f"Judged for {occasion}."},
        {"key": "seasonal_suitability", "label": "Seasonal suitability", "score": season_score, "weight": 0.06, "explanation": " ".join(season_notes) or f"Judged for {season}."},
        {"key": "personal_style", "label": "Personal style match", "score": personal, "weight": 0.05, "explanation": " ".join(personal_notes)},
        {"key": "theme_match", "label": "Theme match", "score": theme_score, "weight": 0.05, "explanation": " ".join(theme_notes)},
        {"key": "originality", "label": "Originality", "score": round(originality, 3), "weight": 0.04, "explanation": "Variety of colours and accessory types, not price or popularity."},
    ]
    total = sum(dimension["score"] * dimension["weight"] for dimension in dimensions)
    trend_context = ctx.get("trend_context") if isinstance(ctx.get("trend_context"), dict) else None
    if trend_context:
        item_trends = trend_context.get("item_trends") if isinstance(trend_context.get("item_trends"), list) else []
        current = trend_context.get("current_trends") if isinstance(trend_context.get("current_trends"), dict) else None
        total = min(1.0, apply_trend_bonus(total * 10.0, item_trends, current) / 10.0)
    stars = 5 if total >= 0.9 else 4 if total >= 0.75 else 3 if total >= 0.6 else 2 if total >= 0.45 else 1
    improvements = [
        _IMPROVEMENTS[dimension["key"]]
        for dimension in sorted(dimensions, key=lambda entry: entry["score"])
        if dimension["score"] < 0.6
    ][:4]
    result = {
        "total": round(total, 3),
        "percent": round(total * 100),
        "stars": stars,
        "dimensions": dimensions,
        "colour_notes": harmony_notes,
        "improvements": improvements,
        "bias_guards": ["price is not an input", "rarity is not an input", "popularity is not an input"],
        "context": {"occasion": occasion, "season": season, "theme": theme},
        "item_count": len(normalised),
        "materials": sorted(set(fabrics)),
        "categories": sorted(set(categories)),
    }
    if trend_context:
        from .trends import trend_score
        item_trends = trend_context.get("item_trends") if isinstance(trend_context.get("item_trends"), list) else []
        current = trend_context.get("current_trends") if isinstance(trend_context.get("current_trends"), dict) else None
        result["trend_alignment"] = trend_score(item_trends, current or {})
    return result


def recommend_outfits(
    db: Session,
    user_id: str,
    *,
    occasion: str = "everyday",
    season: str = "all",
    limit: int = 3,
) -> List[Dict[str, Any]]:
    owned = search_wardrobe(db, user_id, archived=False, limit=200)["items"]
    if not owned:
        return []
    by_slot: Dict[str, List[Dict[str, Any]]] = {}
    for entry in owned:
        slot = CATEGORY_SLOT.get(entry["category"], "accessory")
        by_slot.setdefault(slot, []).append(entry)

    def _pick(slot: str, index: int = 0) -> Optional[Dict[str, Any]]:
        entries = by_slot.get(slot) or []
        return entries[index % len(entries)] if entries else None

    templates: List[List[Optional[Dict[str, Any]]]] = [
        [_pick("dress", 0), _pick("shoes", 0), _pick("jewellery", 0), _pick("bag", 0)],
        [_pick("top", 0), _pick("bottom", 0), _pick("shoes", 0), _pick("accessory", 0)],
        [_pick("top", 1), _pick("bottom", 1), _pick("outer", 0), _pick("shoes", 1)],
        [_pick("dress", 1), _pick("outer", 0), _pick("shoes", 0)],
        [_pick("top", 0), _pick("bottom", 0), _pick("jewellery", 0)],
    ]
    style = db.query(database.StyleProfiles).filter_by(user_id=user_id).first()
    palette = []
    if style is not None and style.season_scores:
        from ...style.core import SEASON_PALETTES  # local import avoids a cycle

        season_key = style.colour_season
        palette = list(SEASON_PALETTES.get(season_key, []) or [])[:6] if season_key else []

    results: List[Dict[str, Any]] = []
    seen = set()
    for template in templates:
        entries = [entry for entry in template if entry is not None]
        if not entries:
            continue
        key = tuple(entry["item_id"] for entry in entries)
        if key in seen:
            continue
        seen.add(key)
        items = [
            {
                "item_id": entry["item_id"], "name": entry["name"],
                "category": entry["category"],
                "slot": CATEGORY_SLOT.get(entry["category"], "accessory"),
                "color": entry["colour"], "fabric": "",
            }
            for entry in entries
        ]
        from .trends import get_trend
        current_trends = {}
        item_trends = []
        for entry in entries:
            cat = str(entry.get("category") or "top")
            item_trends.append(cat)
            if cat not in current_trends:
                current_trends[cat] = get_trend(cat, "spring" if season == "all" else season)
        rating = rate_outfit(items, {
            "occasion": occasion,
            "season": season,
            "personal_palette": palette,
            "trend_context": {"item_trends": item_trends, "current_trends": current_trends},
        })
        results.append({
            "items": items,
            "rating": rating,
            "explanation": (
                f"{rating['stars']}-star {occasion} look: "
                f"colour harmony {rating['dimensions'][1]['score']:.2f}, "
                f"occasion fit {rating['dimensions'][6]['score']:.2f}."
            ),
        })
    results.sort(key=lambda entry: entry["rating"]["total"], reverse=True)
    return results[:max(1, min(limit, 10))]
