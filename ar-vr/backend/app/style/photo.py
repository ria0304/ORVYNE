"""Photo-to-Style Match endpoints; photo colours extracted in memory, never stored (routes unchanged)."""

from __future__ import annotations

import io
import math
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .. import image_inputs
from ..auth import get_current_user
from ..game.scoring import classify_colour, colour_key
from .core import STARTER_PIECES, _slot_of, _slug

router = APIRouter(prefix="/api/style", tags=["style-photo-match"])

# 8 · Photo-to-Style Match (local extraction, image never stored)
# --------------------------------------------------------------------------

def _rgb_of(hex_value: str) -> Optional[tuple[int, int, int]]:
    text = colour_key(hex_value)
    if len(text) == 6 and all(ch in "0123456789abcdef" for ch in text):
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    if len(text) == 3 and all(ch in "0123456789abcdef" for ch in text):
        return tuple(int(ch * 2, 16) for ch in text)  # type: ignore[return-value]
    return None


def _hex_of(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(v))) for v in rgb))


def _dominant_colours(pil_image: Any, limit: int = 6) -> List[tuple[int, tuple[int, int, int]]]:
    """(count, rgb) histogram via adaptive quantise — fully local, no uploads."""
    small = pil_image.copy()
    small.thumbnail((160, 160))
    quantized = small.quantize(colors=8, method=2)  # MEDIANCUT
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors(100000) or [], reverse=True)
    rows = []
    for count, index in counts[:limit]:
        base = int(index) * 3
        if base + 2 < len(palette):
            rows.append((int(count), (palette[base], palette[base + 1], palette[base + 2])))
    return rows


class PhotoMatchBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    image_data_url: str = Field(default="", max_length=12_000_000)
    wardrobe_items: List[Dict[str, Any]] = Field(default_factory=list, max_length=60)


@router.post("/photo-match", summary="Match a real outfit photo against my in-game wardrobe (local)")
def photo_match(body: PhotoMatchBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if not body.image_data_url:
        raise HTTPException(status_code=422, detail="Send an outfit photo (data URL) to match")
    try:
        raw, _mime = image_inputs.decode_image_data_url(body.image_data_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as probe:
            image = probe.convert("RGB")
            width, height = image.size
            histogram = _dominant_colours(image)
            total_px = sum(count for count, _rgb in histogram) or 1
            colours = [{
                "hex": _hex_of(rgb), "families": sorted(classify_colour(_hex_of(rgb))),
                "share": round(count / total_px * 100, 1),
            } for count, rgb in histogram]

            third = max(1, height // 3)
            bands: Dict[str, Optional[str]] = {}
            for name, box in {
                "upper": (0, 0, width, third),
                "middle": (0, third, width, 2 * third),
                "lower": (0, 2 * third, width, height),
            }.items():
                band_rows = _dominant_colours(image.crop(box), limit=1)
                bands[name] = _hex_of(band_rows[0][1]) if band_rows else None

            thumb = image.copy()
            thumb.thumbnail((96, 96))
            pixels = list(thumb.get_flattened_data()) if hasattr(thumb, "get_flattened_data") else list(thumb.getdata())
            luminances = [0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in pixels] or [128.0]
            mean_lum = sum(luminances) / len(luminances)
            dark_share = round(sum(1 for v in luminances if v < 60) / len(luminances) * 100, 1)
            pale_share = round(sum(1 for v in luminances if v > 200) / len(luminances) * 100, 1)
            contrast = "high" if (max(luminances) - min(luminances)) > 140 else "soft"
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Photo could not be read: {str(exc)[:120]}") from exc

    return _match_from_extracted(
        colours, bands, contrast, dark_share, pale_share, mean_lum, width, height,
        body.wardrobe_items,
        "Processed locally in memory on the gateway and never stored — the photo is not saved.",
    )


class PhotoTagsBody(BaseModel):
    """On-device extraction tags (R2 D7): colour data only, never the photo."""
    model_config = ConfigDict(extra="ignore")
    colours: List[Dict[str, Any]] = Field(default_factory=list, max_length=12)
    bands: Dict[str, Any] = Field(default_factory=dict)
    contrast: str = Field(default="soft", max_length=16)
    dark_share: float = 0.0
    pale_share: float = 0.0
    mean_luminance: float = 128.0
    wardrobe_items: List[Dict[str, Any]] = Field(default_factory=list, max_length=60)


@router.post("/photo-match/tags", summary="Match on-device photo colour tags (no image uploaded)")
def photo_match_tags(body: PhotoTagsBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """R2 D7 local-only path: the browser extracts palette/bands on-device
    and sends only hex tags + shares. No photo bytes reach the server."""
    colours = []
    for entry in body.colours:
        hex_value = str(entry.get("hex") or "")
        if _rgb_of(hex_value) is None:
            raise HTTPException(status_code=422, detail=f"Invalid colour hex: {hex_value[:24]}")
        try:
            share = float(entry.get("share", 0))
        except (TypeError, ValueError) as __exc_1:
            raise HTTPException(status_code=422, detail="Colour share must be a number") from __exc_1
        colours.append({
            "hex": hex_value, "families": sorted(classify_colour(hex_value)),
            "share": round(max(0.0, min(100.0, share)), 1),
        })
    if not colours:
        raise HTTPException(status_code=422, detail="Send at least one extracted colour")
    bands: Dict[str, Optional[str]] = {}
    for name in ("upper", "middle", "lower"):
        raw = body.bands.get(name) if isinstance(body.bands, dict) else None
        bands[name] = raw if raw and _rgb_of(str(raw)) else None
    contrast = body.contrast if body.contrast in ("high", "soft") else "soft"
    return _match_from_extracted(
        colours, bands, contrast,
        max(0.0, min(100.0, float(body.dark_share))), max(0.0, min(100.0, float(body.pale_share))),
        float(body.mean_luminance), 0, 0, body.wardrobe_items,
        "Extracted on your device — only colour tags were sent for matching. No photo left your browser and nothing was stored.",
    )


def _match_from_extracted(colours, bands, contrast, dark_share, pale_share, mean_lum, width, height, supplied_items, privacy_text):
    """Shared matching core for /photo-match (image) and /photo-match/tags (on-device tags)."""
    # Candidate pool: the caller's wardrobe when supplied, else the starter
    # capsule the game guarantees every player owns.
    supplied = [i for i in (supplied_items or []) if isinstance(i, dict)]
    pool_source = "wardrobe" if supplied else "starter-capsule"
    pool_raw = supplied if supplied else STARTER_PIECES
    pool: List[Dict[str, Any]] = []
    for item in pool_raw:
        slot = _slot_of(item)
        rgb = _rgb_of(str(item.get("color") or ""))
        if slot and rgb:
            pool.append({**item, "slot": slot, "_rgb": rgb})

    def _distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
        return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))

    def _palette_fit(item_rgb: tuple[int, int, int]) -> float:
        if not colours:
            return 0.0
        total = sum(float(c.get("share") or 0) for c in colours) or 1.0
        score = 0.0
        for c in colours:
            c_rgb = _rgb_of(str(c.get("hex") or ""))
            if c_rgb is None:
                continue
            weight = float(c.get("share") or 0) / total
            score += weight * max(0.0, 1.0 - (_distance(item_rgb, c_rgb) / 441.7))
        return score

    targets: Dict[str, Optional[tuple[int, int, int]]] = {
        "top": _rgb_of(bands.get("upper") or ""),
        "dress": _rgb_of(colours[0]["hex"]) if colours else None,
        "outer": _rgb_of(bands.get("upper") or ""),
        "bottom": _rgb_of(bands.get("lower") or bands.get("middle") or ""),
        "shoes": _rgb_of(bands.get("lower") or ""),
        "bag": _rgb_of(colours[1]["hex"]) if len(colours) > 1 else (_rgb_of(colours[0]["hex"]) if colours else None),
        "necklace": _rgb_of(colours[0]["hex"]) if colours else None,
        "earrings": _rgb_of(colours[0]["hex"]) if colours else None,
        "ring": _rgb_of(colours[0]["hex"]) if colours else None,
        "bracelet": _rgb_of(colours[0]["hex"]) if colours else None,
    }
    picked: List[Dict[str, Any]] = []
    used_ids: set[str] = set()
    for slot in ("top", "dress", "outer", "bottom", "shoes", "bag", "necklace"):
        target = targets.get(slot)
        if target is None:
            continue
        candidates = [p for p in pool if p["slot"] == slot and str(p.get("item_id")) not in used_ids]
        if slot == "dress" and any(p["slot"] in {"top", "bottom"} for p in picked):
            continue
        if slot in {"top", "bottom"} and any(p["slot"] == "dress" for p in picked):
            continue
        if not candidates:
            continue
        def _candidate_score(item: Dict[str, Any], target: Any = target) -> float:
            dist = 1.0 - (_distance(item["_rgb"], target) / 441.7)
            palette = _palette_fit(item["_rgb"])
            return (0.7 * dist) + (0.3 * palette)
        best = max(candidates, key=_candidate_score)
        score = max(0, round(100 * _candidate_score(best)))
        if score < 18:
            continue
        used_ids.add(str(best.get("item_id")))
        picked.append({
            "slot": slot, "category": str(best.get("category") or slot),
            "item_id": str(best.get("item_id") or _slug(str(best.get("name") or slot))),
            "name": str(best.get("name") or slot), "color": str(best.get("color") or ""),
            "match": score,
        })
    match_score = round(sum(p["match"] for p in picked) / len(picked)) if picked else 0
    if dark_share >= 45:
        mood = "deep and moody"
    elif pale_share >= 40:
        mood = "light and airy"
    else:
        mood = "balanced and wearable"
    upper = _rgb_of(bands.get("upper") or "")
    lower = _rgb_of(bands.get("lower") or "")
    silhouette = "colour-blocked" if upper and lower and _distance(upper, lower) > 160 else "tonal"
    style_notes = [f"{mood} mood", f"{silhouette} silhouette", f"{contrast} contrast"]
    if mean_lum > 170:
        style_notes.append("bright overall palette")
    elif mean_lum < 70:
        style_notes.append("low-light dramatic palette")
    return {
        "success": True,
        "privacy": privacy_text,
        "image": {"width": width, "height": height},
        "extracted": {
            "colours": colours, "bands": bands,
            "mean_luminance": round(mean_lum),
            "dark_share": dark_share, "pale_share": pale_share, "contrast": contrast,
            "mood": mood, "silhouette": silhouette,
        },
        "pool_source": pool_source,
        "suggested_look": {
            "id": "photo-recreation", "name": "Photo Recreation",
            "note": f"Recreated from your photo — {mood}, {silhouette} lines.",
            "items": [{k: v for k, v in p.items() if k != "match"} for p in picked],
        },
        "match_score": match_score,
        "items": picked,
        "style_notes": style_notes,
        "luna_line": (
            f"I read {mood} energy and a {silhouette} silhouette, {contrast} contrast. "
            f"Closest wardrobe recreation scores {match_score}/100 — want to wear it?"
        ),
    }
