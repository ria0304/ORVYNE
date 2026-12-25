"""Fashion trend forecasting and trend-aware styling."""
from __future__ import annotations
from typing import Any, Dict, List, Optional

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

# Current active trends per category
active_trends: Dict[str, List[str]] = {
    category: trends["current"] if hasattr(trends, "current") else trends[list(trends.keys())[0]]
    for category, trends in TREND_CYCLES.items()
}

def get_trend(category: str, season: str = "current") -> List[str]:
    """Get the current trend suggestions for a garment category and season."""
    season_trends = TREND_CYCLES.get(category, {}).get(season, [])
    if season_trends:
        return season_trends
    # Fallback to any available trend for this category
    for s, t in TREND_CYCLES.get(category, {}).items():
        if t:
            return t
    return []

def trend_score(item_trends: List[str], current_trends: List[str]) -> float:
    """Calculate how well item trends match current fashion trends.
    
    Returns a score from 0.0 to 1.0 where 1.0 means the item is fully in trend.
    """
    if not current_trends or not item_trends:
        return 0.5  # neutral score when no trend data available
    
    matches = sum(1 for item_trend in item_trends 
                  for current_trend in current_trends 
                  if item_trend in current_trend or current_trend in item_trend)
    
    if not matches:
        return 0.1  # slightly out of trend
    
    # Score based on proportion of matching trends
    score = min(1.0, matches / max(1, len(current_trends)))
    return round(score, 2)

def apply_trend_bonus(
    base_rating: float,
    item_trends: List[str],
    current_trends: Optional[Dict[str, List[str]]] = None,
) -> float:
    """Apply trend alignment bonus to an outfit rating.
    
    Trend-aligned outfits receive a small boost (up to 1.0 points)
    to encourage fashion-forward styling.
    """
    if current_trends is None:
        current_trends = active_trends
    
    category = item_trends[0].split("_")[0] if item_trends else "top"
    item_trend_list = get_trend(category) if not item_trends else item_trends
    matching = trend_score(item_trend_list, current_trends.get(category, []))
    
    # Bonus scales from 0.0 to 1.0 based on match quality
    bonus = matching * 1.0
    return round(min(base_rating + bonus, 10.0), 1)

