"""Shared vocabulary and validation helpers for the Fashion System 2.0.

Every fashion service (``fashion_wardrobe``, ``fashion_industry``,
``fashion_society``) speaks the same small language: the same categories,
slots, occasions, seasons, rarities and career roles. Keeping it here means a
dress is a dress in the wardrobe, the catalogue, the runway and the boutique,
and every payload is validated against one source of truth.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

# ── Errors ───────────────────────────────────────────────────────────────


class FashionSystemError(Exception):
    """A user-correctable fashion error with an HTTP status and message."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# ── Vocabulary ───────────────────────────────────────────────────────────

CLOTHING_CATEGORIES: tuple[str, ...] = (
    "top", "bottom", "dress", "outerwear", "footwear", "accessory",
    "undergarment", "headwear", "jewellery", "bag", "eyewear", "gloves",
    "belt", "scarf",
)

ACCESSORY_CATEGORIES: tuple[str, ...] = (
    "accessory", "headwear", "jewellery", "bag", "eyewear", "gloves",
    "belt", "scarf", "footwear",
)

# Slot a category occupies when the item does not declare one.
CATEGORY_SLOT: Dict[str, str] = {
    "top": "top", "bottom": "bottom", "dress": "dress",
    "outerwear": "outer", "footwear": "shoes", "accessory": "accessory",
    "undergarment": "base", "headwear": "head", "jewellery": "jewellery",
    "bag": "bag", "eyewear": "eyes", "gloves": "hands", "belt": "waist",
    "scarf": "neck",
}

# Wear order, innermost first. Used for layering and clipping checks.
LAYER_ORDER: tuple[str, ...] = (
    "base", "top", "bottom", "dress", "outer", "waist", "neck", "hands",
    "head", "eyes", "jewellery", "bag", "shoes", "accessory",
)

# Slots that can hold a left and a right item at the same time.
PAIRED_SLOTS: tuple[str, ...] = ("ring", "earrings", "bracelet")

OCCASIONS: tuple[str, ...] = (
    "everyday", "work", "formal", "evening", "party", "wedding", "sport",
    "beach", "lounge", "sleep", "street", "date", "interview",
)

SEASONS: tuple[str, ...] = ("spring", "summer", "autumn", "winter", "all")

RARITIES: tuple[str, ...] = ("common", "uncommon", "rare", "epic", "legendary")
RARITY_WEIGHT: Dict[str, int] = {
    "common": 1, "uncommon": 2, "rare": 3, "epic": 4, "legendary": 5,
}
RARITY_PRICE_MULTIPLIER: Dict[str, float] = {
    "common": 1.0, "uncommon": 1.35, "rare": 1.9, "epic": 2.8, "legendary": 4.5,
}

GENDERS: tuple[str, ...] = ("women", "men", "unisex")

CONDITIONS: tuple[str, ...] = ("new", "like_new", "gently_used", "used", "vintage")

VISIBILITIES: tuple[str, ...] = ("public", "followers", "private")

CAREER_ROLES: tuple[str, ...] = (
    "designer", "model", "stylist", "photographer", "influencer", "makeup_artist",
)

CAREER_RANKS: tuple[str, ...] = ("aspirant", "professional", "elite", "icon")
CAREER_RANK_XP: Dict[str, int] = {
    "aspirant": 0, "professional": 100, "elite": 400, "icon": 1000,
}

CONTRACT_STATUSES: tuple[str, ...] = (
    "offered", "active", "submitted", "revision", "approved", "declined",
    "cancelled",
)

COMPETITION_KINDS: tuple[str, ...] = (
    "styling", "designer", "runway", "photography", "community", "daily",
    "weekly", "seasonal",
)

SHOW_KINDS: tuple[str, ...] = ("public", "private", "brand", "seasonal", "themed")

TREND_STATES: tuple[str, ...] = ("emerging", "rising", "peak", "declining", "retired")

STYLE_AESTHETICS: tuple[str, ...] = (
    "minimal", "romantic", "avant_garde", "streetwear", "classic", "bohemian",
    "glamour", "preppy", "athleisure", "vintage", "couture", "quiet_luxury",
)

# Everything that is a wearable item category.
WEARABLE_CATEGORIES: tuple[str, ...] = CLOTHING_CATEGORIES

# ── Limits ───────────────────────────────────────────────────────────────

MAX_OUTFITS = 500
MAX_OUTFIT_ITEMS = 24
MAX_TAGS = 12
MAX_DESIGNS = 200
MAX_DESIGN_VERSIONS = 40
MAX_POSTS_PER_DAY = 20
MAX_LISTINGS = 100
MAX_BOUTIQUES = 3
MAX_SESSIONS_PARTICIPANTS = 12

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


# ── Generic helpers ─────────────────────────────────────────────────────


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def clean_text(value: Any, limit: int, default: str = "") -> str:
    text = " ".join(str(value if value is not None else default).split())
    return text[:limit]


def slugify(text: Any, limit: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return slug[:limit] or "fashion"


def stable_id(prefix: str, *parts: Any) -> str:
    """Deterministic id for idempotent world objects."""
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).hexdigest()
    return f"{prefix}-{digest[:16]}"


def bounded_int(value: Any, default: int, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return max(low, min(value, high))


def bounded_float(value: Any, default: float, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    number = float(value)
    if number != number:  # NaN
        return default
    return max(low, min(number, high))


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(value, high))


def enum_value(value: Any, allowed: Iterable[str], field: str, default: str) -> str:
    text = str(value or default).strip().lower()
    allowed_tuple = tuple(allowed)
    if text not in allowed_tuple:
        raise FashionSystemError(422, f"{field} must be one of: {', '.join(allowed_tuple)}")
    return text


def optional_enum(value: Any, allowed: Iterable[str], field: str) -> Optional[str]:
    if value is None or value == "":
        return None
    return enum_value(value, allowed, field, "")


def hex_colour(value: Any, field: str = "colour") -> str:
    text = str(value or "").strip()
    if not _HEX_RE.match(text):
        raise FashionSystemError(422, f"{field} must be a #RRGGBB colour")
    return text.lower()


def colour_list(value: Any, field: str = "colours", limit: int = 8) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise FashionSystemError(422, f"{field} must be a list of #RRGGBB colours")
    if len(value) > limit:
        raise FashionSystemError(422, f"{field} accepts at most {limit} colours")
    seen: List[str] = []
    for entry in value:
        colour = hex_colour(entry, field)
        if colour not in seen:
            seen.append(colour)
    return seen


def text_list(value: Any, limit: int, item_limit: int = 40) -> List[str]:
    """A bounded list of unique short strings."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise FashionSystemError(422, "expected a list of strings")
    out: List[str] = []
    for entry in value[:limit]:
        text = clean_text(entry, item_limit)
        if text and text.lower() not in {item.lower() for item in out}:
            out.append(text)
    return out


def contains_data_uri(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower().startswith("data:")
    if isinstance(value, dict):
        return any(contains_data_uri(nested) for nested in value.values())
    if isinstance(value, list):
        return any(contains_data_uri(nested) for nested in value)
    return False


def json_size(value: Any) -> int:
    import json

    try:
        return len(json.dumps(value, default=str).encode("utf-8"))
    except (TypeError, ValueError):
        return 0


def bounded_json(value: Any, limit_bytes: int, field: str) -> Any:
    if contains_data_uri(value):
        raise FashionSystemError(422, f"{field} must not embed data URLs")
    if json_size(value) > limit_bytes:
        raise FashionSystemError(422, f"{field} is too large (max {limit_bytes} bytes)")
    return value


def normalise_item(raw: Any, path: str = "item") -> Dict[str, Any]:
    """One wearable reference: {item_id, name, category, slot, colour, layer}."""
    if not isinstance(raw, dict):
        raise FashionSystemError(422, f"{path} must be an object")
    if contains_data_uri(raw):
        raise FashionSystemError(422, f"{path} must not embed data URLs")
    item_id = clean_text(raw.get("item_id") or raw.get("id"), 255)
    if not item_id:
        raise FashionSystemError(422, f"{path} needs an item_id")
    category = clean_text(raw.get("category"), 32, "accessory").lower() or "accessory"
    slot = clean_text(raw.get("slot"), 24) or CATEGORY_SLOT.get(category, "accessory")
    colour = str(raw.get("color") or raw.get("colour") or "").strip()
    if colour and not _HEX_RE.match(colour):
        raise FashionSystemError(422, f"{path}.colour must be #RRGGBB")
    side = clean_text(raw.get("side"), 8).lower()
    if side not in ("", "left", "right", "both"):
        raise FashionSystemError(422, f"{path}.side must be left, right or both")
    return {
        "item_id": item_id,
        "name": clean_text(raw.get("name"), 120),
        "category": category,
        "slot": slot,
        "layer": clean_text(raw.get("layer"), 16) or _default_layer(slot),
        "color": colour.lower(),
        "fabric": clean_text(raw.get("fabric") or raw.get("material"), 40),
        "brand": clean_text(raw.get("brand"), 80),
        "design_id": clean_text(raw.get("design_id"), 64) or None,
        "side": side,
    }


def _default_layer(slot: str) -> str:
    if slot in ("ring", "earrings", "bracelet", "necklace", "watch"):
        return "jewellery"
    if slot in ("top", "bottom", "dress", "outer", "base", "shoes", "bag"):
        return slot
    return "accessory"


def normalise_items(raw: Any, path: str = "items") -> List[Dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise FashionSystemError(422, f"{path} must be a list")
    if len(raw) > MAX_OUTFIT_ITEMS:
        raise FashionSystemError(422, f"{path} accepts at most {MAX_OUTFIT_ITEMS} items")
    return [normalise_item(entry, f"{path}[{index}]") for index, entry in enumerate(raw)]


def badge_for_rarity(rarity: str) -> str:
    return {
        "common": "○", "uncommon": "◔", "rare": "◆", "epic": "✦", "legendary": "★",
    }.get(rarity, "○")


def rank_for_xp(xp: int) -> str:
    rank = "aspirant"
    for name in ("professional", "elite", "icon"):
        if int(xp or 0) >= CAREER_RANK_XP[name]:
            rank = name
    return rank


def average(values: Sequence[float]) -> float:
    clean = [float(value) for value in values if value is not None]
    return sum(clean) / len(clean) if clean else 0.0


__all__ = [
    "ACCESSORY_CATEGORIES",
    "CAREER_RANKS",
    "CAREER_RANK_XP",
    "CAREER_ROLES",
    "CATEGORY_SLOT",
    "CLOTHING_CATEGORIES",
    "COMPETITION_KINDS",
    "CONDITIONS",
    "CONTRACT_STATUSES",
    "GENDERS",
    "LAYER_ORDER",
    "MAX_BOUTIQUES",
    "MAX_DESIGNS",
    "MAX_DESIGN_VERSIONS",
    "MAX_LISTINGS",
    "MAX_OUTFITS",
    "MAX_OUTFIT_ITEMS",
    "MAX_POSTS_PER_DAY",
    "MAX_SESSIONS_PARTICIPANTS",
    "MAX_TAGS",
    "OCCASIONS",
    "PAIRED_SLOTS",
    "RARITIES",
    "RARITY_PRICE_MULTIPLIER",
    "RARITY_WEIGHT",
    "SEASONS",
    "SHOW_KINDS",
    "STYLE_AESTHETICS",
    "TREND_STATES",
    "VISIBILITIES",
    "WEARABLE_CATEGORIES",
    "FashionSystemError",
    "average",
    "badge_for_rarity",
    "bounded_float",
    "bounded_int",
    "bounded_json",
    "clamp",
    "clean_text",
    "colour_list",
    "contains_data_uri",
    "enum_value",
    "hex_colour",
    "json_size",
    "normalise_item",
    "normalise_items",
    "optional_enum",
    "rank_for_xp",
    "slugify",
    "stable_id",
    "text_list",
    "utcnow",
]
