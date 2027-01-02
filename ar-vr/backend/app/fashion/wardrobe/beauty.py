"""Beauty profiles, presets, salon services and portfolios."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import FashionSystemError, clean_text, enum_value, hex_colour, text_list, utcnow
from .support import _iso

_BEAUTY_SECTIONS: Dict[str, Tuple[str, ...]] = {
    "hair": ("style", "color", "highlights", "length"),
    "makeup": ("eyeshadow", "lipstick", "blush", "eyeliner", "foundation"),
    "nails": ("polish", "art", "shape"),
    "accessories": ("glasses", "sunglasses", "contacts", "jewellery"),
}


_BEAUTY_HEX = {"hair": ("color", "highlights"), "makeup": ("eyeshadow", "lipstick", "blush"), "nails": ("polish",)}


HAIR_STYLES: Tuple[str, ...] = (
    "bob", "pixie", "long_waves", "curls", "braids", "updo", "shag",
    "buzz", "ponytail", "locs", "sleek", "vintage_set",
)


def hair_styles() -> List[Dict[str, str]]:
    return [{"id": style, "label": style.replace("_", " ").title()} for style in HAIR_STYLES]


def _clean_beauty_section(section: str, raw: Any) -> Dict[str, str]:
    allowed = _BEAUTY_SECTIONS[section]
    if not isinstance(raw, dict):
        return {}
    cleaned: Dict[str, str] = {}
    for key, value in raw.items():
        if key not in allowed:
            continue
        if key in _BEAUTY_HEX.get(section, ()):
            text = str(value or "").strip()
            if text:
                cleaned[key] = hex_colour(text, f"{section}.{key}")
        else:
            text = clean_text(value, 60)
            if text:
                cleaned[key] = text
    return cleaned


def _clean_text_entries(raw: Any, limit: int, item_limit: int) -> List[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise FashionSystemError(422, "expected a list")
    return text_list(raw, limit, item_limit)


def _beauty_payload(row: Optional[database.FashionBeautyProfile]) -> Dict[str, Any]:
    if row is None:
        return {
            "hair": {}, "makeup": {}, "nails": {}, "piercings": [], "tattoos": [],
            "accessories": {}, "presets": [], "history": [],
        }
    return {
        "hair": dict(row.hair or {}), "makeup": dict(row.makeup or {}),
        "nails": dict(row.nails or {}), "piercings": list(row.piercings or []),
        "tattoos": list(row.tattoos or []), "accessories": dict(row.accessories or {}),
        "presets": list(row.presets or []), "history": list(row.history or []),
    }


def get_beauty_profile(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    return _beauty_payload(row)


def update_beauty_profile(db: Session, user_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(patch, dict):
        raise FashionSystemError(422, "beauty update must be an object")
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    if row is None:
        row = database.FashionBeautyProfile(user_id=user_id)
        db.add(row)
        db.flush()
    changed: List[str] = []
    for section in _BEAUTY_SECTIONS:
        if section in patch and patch[section] is not None:
            current = dict(getattr(row, section) or {})
            candidate = {**current, **_clean_beauty_section(section, patch[section])}
            if section == "accessories" and candidate.get("glasses") and candidate.get("sunglasses"):
                raise FashionSystemError(422, "Choose glasses or sunglasses, not both.")
            setattr(row, section, candidate)
            changed.append(section)
    if "piercings" in patch and patch["piercings"] is not None:
        row.piercings = _clean_text_entries(patch["piercings"], 10, 40)
        changed.append("piercings")
    if "tattoos" in patch and patch["tattoos"] is not None:
        row.tattoos = _clean_text_entries(patch["tattoos"], 20, 80)
        changed.append("tattoos")
    if changed:
        history = list(row.history or [])
        history.append({"at": _iso(utcnow()), "changed": changed})
        row.history = history[-50:]
        db.commit()
        db.refresh(row)
    return _beauty_payload(row)


def save_beauty_preset(db: Session, user_id: str, name: Any) -> Dict[str, Any]:
    label = clean_text(name, 40)
    if not label:
        raise FashionSystemError(422, "Name the beauty look first.")
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    if row is None:
        raise FashionSystemError(404, "No beauty look to save yet.")
    preset = {
        "name": label, "hair": dict(row.hair or {}), "makeup": dict(row.makeup or {}),
        "nails": dict(row.nails or {}), "accessories": dict(row.accessories or {}),
    }
    presets = [entry for entry in (row.presets or []) if entry.get("name") != label]
    presets.append(preset)
    row.presets = presets[-30:]
    db.commit()
    return {"presets": list(row.presets or [])}


def apply_beauty_preset(db: Session, user_id: str, name: Any) -> Dict[str, Any]:
    label = clean_text(name, 40)
    row = db.query(database.FashionBeautyProfile).filter_by(user_id=user_id).first()
    preset = next((entry for entry in (row.presets or []) if entry.get("name") == label), None) if row else None
    if preset is None:
        raise FashionSystemError(404, "That saved look does not exist.")
    return update_beauty_profile(db, user_id, {
        "hair": preset.get("hair"), "makeup": preset.get("makeup"),
        "nails": preset.get("nails"), "accessories": preset.get("accessories"),
    })


def salon_service(db: Session, user_id: str, service: Any, style: Any, colour: Any = None) -> Dict[str, Any]:
    """Apply a salon/barber service and remember it (no currency is created)."""
    kind = enum_value(service, ("haircut", "hair_colour", "highlights", "makeup", "nails", "piercing", "tattoo"), "service", "haircut")
    patch: Dict[str, Any] = {}
    if kind in ("haircut", "hair_colour", "highlights"):
        hair = {"style": clean_text(style, 60)}
        if colour:
            hair["color"] = hex_colour(colour, "colour")
        patch["hair"] = hair
    elif kind == "makeup":
        patch["makeup"] = {"lipstick": hex_colour(colour, "colour")} if colour else {"eyeliner": clean_text(style, 60)}
    elif kind == "nails":
        nails = {"art": clean_text(style, 60)}
        if colour:
            nails["polish"] = hex_colour(colour, "colour")
        patch["nails"] = nails
    elif kind == "piercing":
        patch["piercings"] = [clean_text(style, 40) or "ear"]
    elif kind == "tattoo":
        patch["tattoos"] = [clean_text(style, 80) or "small motif"]
    result = update_beauty_profile(db, user_id, patch)
    return {"service": kind, "profile": result, "suggested_price": 20 + min(80, len(str(style or "")) * 2)}


def beauty_portfolio(db: Session, user_id: str) -> Dict[str, Any]:
    """Every saved look plus the current appearance, history and style menu."""
    profile = get_beauty_profile(db, user_id)
    return {
        "current": {
            "hair": profile["hair"], "makeup": profile["makeup"],
            "nails": profile["nails"], "piercings": profile["piercings"],
            "tattoos": profile["tattoos"], "accessories": profile["accessories"],
        },
        "saved_looks": profile["presets"],
        "history": profile["history"],
        "hair_styles": hair_styles(),
    }
