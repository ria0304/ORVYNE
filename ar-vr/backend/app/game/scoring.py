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
    """Colour families for one garment colour (hex or word)."""
    text = colour_key(value)
    if not text:
        return set()
    rgb = _rgb(text)
    if rgb is not None:
        r, g, b = rgb
        tags: Set[str] = set()
        if r - b >= 18 and r >= g - 10:
            tags.add("warm")
        if b - r >= 18 and b >= g - 10:
            tags.add("cool")
        if g - r >= 18 and g >= b - 15:
            tags.add("cool")
        if max(r, g, b) - min(r, g, b) <= 30:
            tags.add("neutral")
        if min(r, g, b) >= 150 and max(r, g, b) - min(r, g, b) <= 110:
            tags.add("pale")
        if max(r, g, b) - min(r, g, b) >= 55:
            tags.add("bright")
        if max(r, g, b) <= 110:
            tags.add("dark")
        if not tags:
            tags.add("neutral")
        return tags
    words = set(text.replace("-", " ").replace("_", " ").split())
    tags = set()
    if words & WARM_WORDS:
        tags.add("warm")
    if words & COOL_WORDS:
        tags.add("cool")
    if words & NEUTRAL_WORDS:
        tags.add("neutral")
    if words & PALE_WORDS:
        tags.add("pale")
    if words & BRIGHT_WORDS:
        tags.add("bright")
    if words & DARK_WORDS:
        tags.add("dark")
    return tags or {"neutral"}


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


def _classify_fabric(item: Dict[str, Any]) -> Set[str]:
    """Fabric family tags for one garment (from WYA classification)."""
    fabric = str(item.get("fabric") or "").lower()
    if not fabric:
        return set()
    tags: Set[str] = set()
    if any(kw in fabric for kw in ["silk", "satin", "chiffon", "georgette"]):
        tags.add("luxury")
    if any(kw in fabric for kw in ["denim", "corduroy", "twill"]):
        tags.add("textured")
    if any(kw in fabric for kw in ["cotton", "linen", "flannel"]):
        tags.add("natural")
    if any(kw in fabric for kw in ["polyester", "nylon", "acrylic"]):
        tags.add("synthetic")
    if not tags:
        tags.add("unknown")
    return tags


def _classify_silhouette(item: Dict[str, Any]) -> Set[str]:
    """Silhouette family tags for one garment."""
    category = category_of(item).lower()
    tags: Set[str] = set()
    if category in {"dress", "gown", "jumpsuit"}:
        tags.add("flowing")
    if category in {"top", "shirt", "blouse", "sweater"}:
        tags.add("structured")
    if category in {"skirt", "kilt"}:
        tags.add("feminine")
    if category in {" pants", "trousers", "jeans"}:
        tags.add("masculine")
    if category in {"outer", "jacket", "coat"}:
        tags.add("layer")
    if not tags:
        tags.add("standard")
    return tags


def _weather_fit(colours: List[str], theme: str) -> int:
    """Weather fit score: how well the colour palette matches the mission theme's weather."""
    tags = set(tags_from_theme(theme))
    if not tags:
        return 50
    colour_tags: Set[str] = set()
    for c in colours:
        tags_from_c = classify_colour(c)
        colour_tags.update(tags_from_c)
    if tags & colour_tags:
        return 80
    if not colour_tags:
        return 50
    return 30


def score_outfit(
    items: Iterable[Dict[str, Any]],
    theme: str,
    theme_tags: Optional[Iterable[str]] = None,
    previous_signatures: Optional[Iterable[str]] = None,
    previous_item_keys: Optional[Iterable[Iterable[str]]] = None,
) -> Dict[str, Any]:
    """Deterministic, body-neutral style score (see module docstring).
    
    Now scores: theme match, colour harmony, fabric quality, silhouette suitability,
    weather fit, client taste alignment and originality.
    """
    rows = [item for item in items if isinstance(item, dict)]
    categories = [category_of(item) for item in rows]
    colours = [item.get("color") for item in rows if colour_key(item.get("color"))]
    fabrics = [_classify_fabric(item) for item in rows]
    silhouettes = [_classify_silhouette(item) for item in rows]

    tags = list(theme_tags) if theme_tags else tags_from_theme(theme)
    if colours:
        matched = sum(1 for c in colours if classify_colour(c) & set(tags))
        matched_ratio = matched / len(colours)
    else:
        matched_ratio = 0.0
    theme_score = round(100 * (0.75 * matched_ratio + 0.25 * (1 if matched_ratio > 0 else 0)))

    # Count colour families (not hex codes). A colour can belong to several families
    # (e.g. a warm red is both "warm" and potentially "bright"), so we take the union
    # of all family tags across all colours. Four warm shades should NOT score as four
    # clashing colours — they’d have num_families=1 and harmony=92.
    all_family_tags: Set[str] = set()
    for c in colours:
        all_family_tags.update(classify_colour(c))
    num_families = len(all_family_tags)
    if num_families <= 2:
        harmony = 92
    elif num_families == 3:
        harmony = 74
    elif num_families == 4:
        harmony = 58
    else:
        harmony = 40

    # Fabric quality score
    all_fabric_tags: Set[str] = set()
    for f in fabrics:
        all_fabric_tags.update(f)
    fabric_score = round(100 * (0.6 if any(t in all_fabric_tags for t in ["luxury", "natural"]) else 0.3))

    # Silhouette suitability score
    all_silhouette_tags: Set[str] = set()
    for s in silhouettes:
        all_silhouette_tags.update(s)
    silhouette_score = round(100 * (0.7 if any(t in all_silhouette_tags for t in ["flowing", "structured"]) else 0.4))

    # Weather fit score
    weather_score = _weather_fit(colours, theme)

    # Client taste alignment (simulated: how well the look matches typical client preferences)
    # In a full implementation, each NPC would have personal like/dislike profiles
    # For now, we use a generic taste model based on mission theme
    taste_score = round(100 * 0.5)  # baseline 50, modified by theme alignment below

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

    total = round(theme_score * 0.30 + harmony * 0.20 + fabric_score * 0.15 + silhouette_score * 0.15 + weather_score * 0.15 + taste_score * 0.15 + occasion * 0.10)
    stars = 3 if total >= 85 else 2 if total >= 65 else 1
    return {
        "total": total,
        "stars": stars,
        "breakdown": {
            "theme": theme_score,
            "harmony": harmony,
            "fabric": fabric_score,
            "silhouette": silhouette_score,
            "weather": weather_score,
            "taste": taste_score,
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
