"""Style judging for ORVYNE missions (Pack 3, F3.3).

Deterministic and body-neutral: it reads only garment categories and
colours from the submitted look. `score_outfit` keeps the original
first-slice signature `(items, theme)` — `theme_tags` and
`previous_signatures` are optional so existing callers/tests keep working.
The judge reports `source: "local-deterministic"` (never claims a WYA score
it did not receive).

Colour harmony here is outfit colour-family cohesion (the same idea the
frontend room-harmony types summarise for rooms); theme match compares each
item's colour families against the mission's `theme_tags`.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Optional, Set

WARM_WORDS = {
    "amber", "beige", "bronze", "brown", "burgundy", "camel", "caramel", "champagne",
    "coral", "cream", "gold", "ivory", "mustard", "orange", "peach", "pink", "red",
    "rose", "rust", "sand", "terracotta", "tan", "warm", "yellow",
}
NEUTRAL_WORDS = {"black", "charcoal", "grey", "gray", "silver", "white", "slate", "stone"}
COOL_WORDS = {
    "blue", "cool", "emerald", "green", "jade", "lavender", "lilac", "mint",
    "navy", "plum", "purple", "sapphire", "teal", "violet",
}
PALE_WORDS = {"pale", "pastel", "snow", "winter", "white", "ivory", "cream"}
BRIGHT_WORDS = {"bright", "electric", "neon", "vivid"}
DARK_WORDS = {"dark", "ink", "midnight", "noir", "onyx"}


def colour_key(value: Any) -> str:
    return str(value or "").strip().lower().lstrip("#")


def _rgb(value: Any) -> Optional[tuple[int, int, int]]:
    text = colour_key(value)
    if len(text) == 6 and all(ch in "0123456789abcdef" for ch in text):
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    if len(text) == 3 and all(ch in "0123456789abcdef" for ch in text):
        return tuple(int(ch * 2, 16) for ch in text)  # type: ignore[return-value]
    return None


def classify_colour(value: Any) -> Set[str]:
    """Colour hue group for one garment colour (hex or word).
    
    Each colour gets exactly one hue group: warm, cool, or neutral.
    pale/bright/dark are ignored.
    """
    text = colour_key(value)
    if not text:
        return set()
    rgb = _rgb(text)
    if rgb is not None:
        r, g, b = rgb
        # Determine dominant hue group from RGB values
        if r - b >= 18 and r >= g - 10:
            return {"warm"}
        if b - r >= 18 and b >= g - 10:
            return {"cool"}
        if g - r >= 18 and g >= b - 15:
            return {"cool"}
        if max(r, g, b) - min(r, g, b) <= 30:
            return {"neutral"}
        # Default based on lightness: warmer if red dominates, cooler if blue dominates
        if r > b:
            return {"warm"}
        return {"cool"}
    words = set(text.replace("-", " ").replace("_", " ").split())
    if words & WARM_WORDS:
        return {"warm"}
    if words & COOL_WORDS:
        return {"cool"}
    if words & NEUTRAL_WORDS:
        return {"neutral"}
    # Default: warm if more warm words, else cool, else neutral
    warm_count = sum(1 for w in words if w in WARM_WORDS)
    cool_count = sum(1 for w in words if w in COOL_WORDS)
    if warm_count > cool_count:
        return {"warm"}
    if cool_count > warm_count:
        return {"cool"}
    return {"neutral"}


def _is_warm(value: Any) -> Optional[bool]:
    tags = classify_colour(value)
    if "warm" in tags:
        return True
    if "neutral" in tags and "warm" not in tags:
        return None
    return False


def category_of(item: Dict[str, Any]) -> str:
    return str(item.get("category") or item.get("slot") or item.get("kind") or "").strip().lower()


def item_key(item: Dict[str, Any]) -> str:
    return f"{str(item.get('slot') or '').strip().lower()}:{category_of(item)}:{colour_key(item.get('color'))}"


def look_signature(items: Iterable[Dict[str, Any]]) -> str:
    keys = sorted(item_key(item) for item in items if isinstance(item, dict))
    return hashlib.sha1(",".join(keys).encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def tags_from_theme(theme: str) -> List[str]:
    text = str(theme or "").lower()
    if "winter" in text or "white" in text or "pale" in text:
        return ["pale", "neutral"]
    if "jewel" in text:
        return ["bright"]
    if "bright" in text:
        return ["bright", "warm"]
    if "monochrome" in text or "portrait" in text or "gallery" in text or "evening" in text:
        return ["neutral", "dark"]
    if "signature" in text:
        return ["warm", "cool", "neutral", "bright", "pale", "dark"]
    if "warm" in text or "harvest" in text:
        return ["warm", "neutral"]
    return ["warm", "neutral", "cool", "bright"]


def hue_group(value: Any) -> str:
    """Exactly one hue group (warm, cool or neutral) for a colour."""
    tags = classify_colour(value)
    if "warm" in tags:
        return "warm"
    if "cool" in tags:
        return "cool"
    return "neutral"


def harmony_score(colours: List[str]) -> int:
    """Colour harmony from the number of distinct hue groups."""
    groups = {hue_group(c) for c in colours if colour_key(c)}
    count = len(groups)
    if count <= 1:
        return 92
    if count == 2:
        return 74
    if count == 3:
        return 50
    return 40


def score_outfit(
    items: Iterable[Dict[str, Any]],
    theme: str,
    theme_tags: Optional[Iterable[str]] = None,
    previous_signatures: Optional[Iterable[str]] = None,
    previous_item_keys: Optional[Iterable[Iterable[str]]] = None,
) -> Dict[str, Any]:
    """Deterministic, body-neutral style score.

    Scored axes and weights: theme 0.35, harmony 0.25, occasion 0.20,
    originality 0.20. Stars: 3 at total >= 78, 2 at total >= 55.
    """
    rows = [item for item in items if isinstance(item, dict)]
    categories = [category_of(item) for item in rows]
    colours = [str(item["color"]) for item in rows if colour_key(item.get("color"))]

    tags = list(theme_tags) if theme_tags else tags_from_theme(theme)
    if colours:
        matched = sum(1 for c in colours if classify_colour(c) & set(tags))
        matched_ratio = matched / len(colours)
    else:
        matched_ratio = 0.0
    theme_score = round(100 * (0.75 * matched_ratio + 0.25 * (1 if matched_ratio > 0 else 0)))

    harmony = harmony_score(colours)

    has_top = any(c in {"top", "shirt", "blouse", "sweater", "outer", "jacket", "coat"} for c in categories)
    has_bottom = any(c in {"bottom", "pants", "trousers", "skirt", "jeans"} for c in categories)
    has_dress = any(c in {"dress", "gown", "jumpsuit"} for c in categories)
    has_shoes = any(c in {"shoes", "boots", "heels", "sneakers"} for c in categories)
    occasion = 35
    occasion += 30 if (has_dress or (has_top and has_bottom)) else 0
    occasion += 20 if has_shoes else 0
    occasion += 15 if any(c in {"outer", "bag", "necklace", "earrings", "ring", "bracelet", "accessory", "jewellery"} for c in categories) else 0
    occasion = min(100, occasion)

    distinct = len(set(categories))
    originality = min(100, 35 + distinct * 12 + max(0, len(rows) - 2) * 4)
    # Originality vs the player's own history: an exact re-submission or a
    # near-identical combination scores low; a genuinely new mix keeps its score.
    signature = look_signature(rows)
    previous = [str(s) for s in (previous_signatures or [])]
    if signature in previous:
        originality = min(originality, 35)
    elif previous_item_keys:
        mine = {item_key(item) for item in rows}
        best = max((_jaccard(mine, set(keys)) for keys in previous_item_keys), default=0.0)
        if best >= 0.8:
            originality = min(originality, 60)

    total = round(theme_score * 0.35 + harmony * 0.25 + occasion * 0.20 + originality * 0.20)
    stars = 3 if total >= 78 else 2 if total >= 55 else 1
    return {
        "total": total,
        "stars": stars,
        "breakdown": {
            "theme": theme_score,
            "harmony": harmony,
            "occasion": occasion,
            "originality": originality,
        },
        "theme": theme,
        "theme_tags": tags,
        "judge": "local-deterministic",
        "source": "local-deterministic",
        "body_neutral": True,
        "signature": signature,
    }
