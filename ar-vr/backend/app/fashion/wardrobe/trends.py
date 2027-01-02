"""Fashion trend forecasting and trend-aware styling."""
from __future__ import annotations

from typing import Dict, List, Optional

# Trend cycles by category and season
TREND_CYCLES: Dict[str, Dict[str, List[str]]] = {
    "top": {
        "spring": ["oversized collars", "pastel stripes", "cropped lengths"],
        "summer": ["bright colors", " lightweight fabrics", "cut-out details"],
        "autumn": ["layering pieces", "tweed textures", "earth tones"],
        "winter": ["heavy knits", "layering", "rich dark colors"],
    },
    "outer": {
        "spring": ["light trenches", "translucent raincoats"],
        "summer": ["linen blazers", "vests"],
        "autumn": ["leather jackets", "wool coats"],
        "winter": ["parkas", "down-filled coats"],
    },
    "dress": {
        "spring": ["midi lengths", "floral prints"],
        "summer": ["mini lengths", "bright solids"],
        "autumn": ["midi with sleeves", "rich textures"],
        "winter": ["maxi lengths", "layered dresses"],
    },
    "bottom": {
        "spring": ["wide-leg trousers", "cropped pants"],
        "summer": ["shorts", "flowing palazzo"],
        "autumn": ["corduroy", "darker denim"],
        "winter": ["thermal-lined", "skinny fits"],
    },
    "skirt": {
        "spring": ["midi A-line", "pleated"],
        "summer": ["mini flowy"],
        "autumn": ["midi wrap", "layered looks"],
        "winter": ["maxi with tights"],
    },
    "shoes": {
        "spring": ["kitten heels", "white sneakers"],
        "summer": ["sandals", "espadrilles"],
        "autumn": ["ankle boots", "loafers"],
        "winter": ["boots", "heeled booties"],
    },
    "bag": {
        "spring": ["woven totes", "clear bags"],
        "summer": ["straw bags", "mini backpacks"],
        "autumn": ["leather satchels", "structured purses"],
        "winter": ["clutch", "fur-lined bags"],
    },
    "accessory": {
        "spring": ["chain links", "pearl accents"],
        "summer": ["shell jewelry", "braided belts"],
        "autumn": ["leather cuffs", "cameo brooches"],
        "winter": ["metal statement pieces", "scarf pins"],
    },
}

# Current active trends per category (default season snapshot)
active_trends: Dict[str, List[str]] = {
    category: seasons.get("spring", next(iter(seasons.values()), []))
    for category, seasons in TREND_CYCLES.items()
}


def get_trend(category: str, season: str = "current") -> List[str]:
    """Get trend suggestions for a garment category and season."""
    seasons = TREND_CYCLES.get(category, {})
    if season in {"current", "all", ""}:
        return list(active_trends.get(category, next(iter(seasons.values()), [])))
    season_trends = seasons.get(season, [])
    if season_trends:
        return list(season_trends)
    return list(active_trends.get(category, next(iter(seasons.values()), [])))


def trend_score(item_categories: List[str], current_trends: Dict[str, List[str]] | List[str]) -> float:
    """Score how well an outfit's categories align with current trends.

    `item_categories` are garment categories (top/dress/etc). `current_trends`
    may be a dict keyed by category or a flat list for one category.
    """
    if not item_categories:
        return 0.5
    if isinstance(current_trends, list):
        # flat list means trends for a single category context
        return 0.7 if current_trends else 0.5
    matched = 0
    total = 0
    for category in item_categories:
        total += 1
        trends = current_trends.get(category) or get_trend(category)
        if trends:
            matched += 1
    return round(matched / max(1, total), 2)


def apply_trend_bonus(
    base_rating: float,
    item_categories: List[str],
    current_trends: Optional[Dict[str, List[str]]] = None,
) -> float:
    """Apply a small trend-alignment bonus to an outfit rating (0-10 scale)."""
    trends = current_trends or active_trends
    alignment = trend_score(item_categories, trends)
    bonus = alignment * 0.6  # capped bonus; keeps core fit/style dominant
    return round(min(base_rating + bonus, 10.0), 1)

