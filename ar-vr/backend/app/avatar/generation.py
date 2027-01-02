"""Photo-derived parametric avatar generation.

Honest scope
------------
This module does not perform photogrammetry or a learned single-image human
reconstruction. It analyses the uploaded photograph (silhouette bounds, skin,
hair and clothing colour regions) and produces a deterministic *model spec*
that the frontend uses to build a genuine rigged 3D humanoid mesh. The mesh is
geometry -- not a photograph on a plane -- but unseen sides of the person are
plausible procedural geometry, not a biometric reconstruction.

The spec is versioned so the renderer can evolve without corrupting stored
avatars. Generation is deterministic for the same image and user.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import logging
import math
from typing import Any, Dict, Iterable, Optional, Tuple

logger = logging.getLogger(__name__)

SPEC_SCHEMA = "orvyne.avatar/1"
METHOD = "photo-derived-parametric-v1"
MODEL_FORMAT = "parametric-v1"
GENERATION_STATUS = "ready"

LIMITATIONS = [
    "Single-image generation cannot observe the back or sides of the person; missing geometry is plausible, not measured.",
    "Colours and proportions are derived from the photograph and lighting; they are not calibrated colour science.",
    "This is a stylised 3D humanoid mesh, not a photogrammetric or biometric reconstruction.",
    "Add more photographs or body measurements to refine proportions in a future revision.",
]

_HEX = "#%02x%02x%02x"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def decode_data_url(value: str) -> Tuple[bytes, str]:
    """Decode a validated base64 image data URL into bytes and mime type."""
    header, b64 = value.split(",", 1)
    mime = header[5:].split(";", 1)[0].lower().strip()
    raw = base64.b64decode(b64, validate=True)
    return raw, mime


def _fallback_palette(seed: str) -> Dict[str, str]:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    hue = digest[0] / 255
    skin = _hsv_hex((0.07 + hue * 0.03) % 1.0, 0.32 + digest[1] / 255 * 0.16, 0.72 + digest[2] / 255 * 0.16)
    hair = _hsv_hex((hue + 0.55) % 1.0, 0.45, 0.18 + digest[3] / 255 * 0.22)
    top = _hsv_hex((hue + 0.33) % 1.0, 0.42, 0.55 + digest[4] / 255 * 0.2)
    bottom = _hsv_hex((hue + 0.66) % 1.0, 0.35, 0.3 + digest[5] / 255 * 0.2)
    accent = _hsv_hex((hue + 0.12) % 1.0, 0.6, 0.7)
    return {"skin": skin, "hair": hair, "top": top, "bottom": bottom, "accent": accent}


def _hsv_hex(h: float, s: float, v: float) -> str:
    import colorsys
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, _clamp(s, 0, 1), _clamp(v, 0, 1))
    return _HEX % (round(r * 255), round(g * 255), round(b * 255))


def _is_skin(r: int, g: int, b: int) -> bool:
    """A deliberately conservative RGB skin heuristic (works across tones)."""
    if r < 45 or g < 25 or b < 15:
        return False
    mx, mn = max(r, g, b), min(r, g, b)
    if mx - mn < 12:
        return False
    r_ratio = r / (g + 1e-6)
    g_ratio = g / (b + 1e-6)
    return 0.9 <= r_ratio <= 2.3 and 0.7 <= g_ratio <= 1.8 and r >= g >= b * 0.75


def _median_rgb(pixels: Iterable[Tuple[int, int, int]]) -> Optional[Tuple[int, int, int]]:
    rows = list(pixels)
    if not rows:
        return None
    channels = [[p[i] for p in rows] for i in range(3)]
    channels = [sorted(c) for c in channels]
    mid = len(rows) // 2
    return tuple(c[mid] for c in channels)  # type: ignore[return-value]


def _average_rgb(pixels: Iterable[Tuple[int, int, int]]) -> Optional[Tuple[int, int, int]]:
    rows = list(pixels)
    if not rows:
        return None
    n = len(rows)
    return (sum(p[0] for p in rows) // n, sum(p[1] for p in rows) // n, sum(p[2] for p in rows) // n)


def _distance(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _collect_region(pixels: list[Tuple[int, int, int]], predicate) -> list[Tuple[int, int, int]]:
    return [p for p in pixels if predicate(p)]


def _analyse_with_pillow(raw: bytes, seed: str) -> Dict[str, Any]:
    from PIL import Image  # local import so a missing Pillow degrades honestly

    image = Image.open(io.BytesIO(raw))
    image.load()
    image = image.convert("RGB")
    width, height = image.size
    if width < 8 or height < 8:
        raise ValueError("image is too small to analyse")
    # Normalise to a small working image for speed and stable sampling.
    work = image.copy()
    work.thumbnail((220, 220))
    w, h = work.size
    pixels = list(work.getdata())

    def at(x: int, y: int) -> Tuple[int, int, int]:
        return pixels[max(0, min(h - 1, y)) * w + max(0, min(w - 1, x))]

    # Estimate background from the four corners; treat far pixels as subject.
    corners = [at(0, 0), at(w - 1, 0), at(0, h - 1), at(w - 1, h - 1)]
    bg = tuple(sum(c[i] for c in corners) // 4 for i in range(3))
    mask: list[bool] = []
    for y in range(h):
        for x in range(w):
            mask.append(_distance(at(x, y), bg) > 42)
    coverage = sum(mask) / len(mask)
    if coverage < 0.04 or coverage > 0.97:
        # Flat or very busy background: fall back to a centred-body crop.
        x0, x1 = int(w * 0.28), int(w * 0.72)
        y0, y1 = int(h * 0.02), int(h * 0.98)
    else:
        xs = [i % w for i, on in enumerate(mask) if on]
        ys = [i // w for i, on in enumerate(mask) if on]
        x0, x1 = min(xs), max(xs) + 1
        y0, y1 = min(ys), max(ys) + 1
    x0 = max(0, min(w - 2, x0))
    x1 = max(x0 + 2, min(w, x1))
    y0 = max(0, min(h - 2, y0))
    y1 = max(y0 + 2, min(h, y1))
    bw, bh = x1 - x0, y1 - y0

    def region(fx0: float, fx1: float, fy0: float, fy1: float) -> list[Tuple[int, int, int]]:
        rx0 = x0 + int(bw * fx0)
        rx1 = x0 + max(int(bw * fx0) + 1, int(bw * fx1))
        ry0 = y0 + int(bh * fy0)
        ry1 = y0 + max(int(bh * fy0) + 1, int(bh * fy1))
        out = []
        step = max(1, min(bw, bh) // 48)
        for yy in range(ry0, min(y1, ry1), step):
            for xx in range(rx0, min(x1, rx1), step):
                out.append(at(xx, yy))
        return out

    face_pixels = region(0.32, 0.68, 0.04, 0.24)
    hair_pixels = region(0.22, 0.78, 0.0, 0.11)
    torso_pixels = region(0.18, 0.82, 0.30, 0.56)
    leg_pixels = region(0.22, 0.78, 0.60, 0.88)
    shoe_pixels = region(0.18, 0.82, 0.90, 1.0)

    skin_px = _collect_region(face_pixels, lambda p: _is_skin(*p))
    skin = _median_rgb(skin_px) or _average_rgb(face_pixels) or (224, 184, 153)
    hair_px = _collect_region(hair_pixels, lambda p: not _is_skin(*p) and _distance(p, bg) > 36)
    hair = _median_rgb(hair_px) or _average_rgb(hair_pixels) or (60, 48, 42)
    top_px = _collect_region(torso_pixels, lambda p: not _is_skin(*p) and _distance(p, bg) > 36)
    top = _median_rgb(top_px) or _average_rgb(torso_pixels) or (90, 100, 130)
    leg_px = _collect_region(leg_pixels, lambda p: _distance(p, bg) > 36)
    bottom = _median_rgb(leg_px) or _average_rgb(leg_pixels) or (52, 58, 74)
    shoe_px = _collect_region(shoe_pixels, lambda p: _distance(p, bg) > 36)
    accent = _median_rgb(shoe_px) or (34, 36, 44)

    aspect = bw / max(1, bh)
    build = _clamp(1.75 * aspect, 0.82, 1.22)
    shoulder = _clamp(0.82 + aspect * 0.55, 0.82, 1.18)
    head_scale = _clamp(1.08 - aspect * 0.18, 0.92, 1.08)
    leg_length = _clamp(1.12 - aspect * 0.22, 0.9, 1.12)

    # Hair length is estimated from how far non-skin hair-coloured pixels reach
    # down the head region. It is a styling hint, not a segmentation.
    long_hair = region(0.18, 0.82, 0.11, 0.30)
    hair_like = _collect_region(long_hair, lambda p: not _is_skin(*p) and _distance(p, bg) > 36
                                and _distance(p, hair) < 90)
    hair_ratio = len(hair_like) / max(1, len(long_hair))
    style = "long" if hair_ratio > 0.55 else "medium" if hair_ratio > 0.28 else "short"

    return {
        "source": {
            "width": width,
            "height": height,
            "subject_box": [x0 / w, y0 / h, bw / w, bh / h],
            "aspect": round(aspect, 4),
        },
        "palette": {
            "skin": _HEX % skin,
            "hair": _HEX % hair,
            "top": _HEX % top,
            "bottom": _HEX % bottom,
            "accent": _HEX % accent,
        },
        "proportions": {
            "height_m": 1.72,
            "build": round(build, 4),
            "shoulder_width": round(shoulder, 4),
            "head_scale": round(head_scale, 4),
            "leg_length": round(leg_length, 4),
        },
        "hair": {"style": style, "color": _HEX % hair},
        "outfit": {"top": _HEX % top, "bottom": _HEX % bottom},
    }


DEFAULT_FACE: Dict[str, Any] = {
    "brow": "soft",
    "nose_scale": 1.0,
    "mouth": "soft",
    "eye_color": "#33241a",
    "blush": False,
}


def _fallback_spec(reason: str, seed: str) -> Dict[str, Any]:
    palette = _fallback_palette(seed)
    return {
        "source": {"width": 0, "height": 0, "subject_box": [0.25, 0.02, 0.5, 0.96], "aspect": 0.42},
        "palette": palette,
        "proportions": {
            "height_m": 1.72, "build": 1.0, "shoulder_width": 1.0,
            "head_scale": 1.0, "leg_length": 1.0,
        },
        "hair": {"style": "medium", "color": palette["hair"]},
        "face": dict(DEFAULT_FACE),
        "outfit": {"top": palette["top"], "bottom": palette["bottom"]},
        "fallback_reason": reason,
    }


def _determine_body_type(image_data_url: str) -> str:
    """Heuristically determine if the image is a full-body shot or bust/portrait."""
    try:
        raw, _mime = decode_data_url(image_data_url)
    except (ValueError, binascii.Error):
        return "bust"
    try:
        import io

        from PIL import Image
        image = Image.open(io.BytesIO(raw))
        image.load()
        image = image.convert("RGB")
        w, h = image.size
        if w < 8 or h < 8:
            return "bust"
        # Rule of thumb: if height > 1.3 * width, likely full-body; else bust/portrait
        aspect = h / max(1, w)
        if aspect > 1.3:
            return "fullbody"
        if aspect > 0.8:
            return "bust"
        return "bust"
    except Exception:
        logger.warning("unexpected error in %s", "_determine_body_type", exc_info=True)
        return "bust"


def generate_avatar_spec(image_data_url: str, seed: str = "") -> Dict[str, Any]:
    """Analyse a data-URL photograph and return a versioned avatar model spec."""
    try:
        raw, _mime = decode_data_url(image_data_url)
    except (ValueError, binascii.Error) as exc:
        raise ValueError(f"invalid image data: {exc}") from exc
    if not seed:
        seed = hashlib.sha256(raw).hexdigest()
    body_type = _determine_body_type(image_data_url)
    try:
        body = _analyse_with_pillow(raw, seed)
        method = METHOD
    except ImportError:
        body = _fallback_spec("Pillow is not installed; deterministic palette used", seed)
        method = "deterministic-fallback"
    except Exception as exc:  # corrupt image or unsupported mode
        logger.warning("unexpected error in %s", "generate_avatar_spec", exc_info=True)
        body = _fallback_spec(f"image analysis failed: {type(exc).__name__}", seed)
        method = "deterministic-fallback"

    spec_base: Dict[str, Any] = {
        "schema": SPEC_SCHEMA,
        "method": method,
        "generated_from": "photograph",
        "model_format": MODEL_FORMAT,
        "body": {
            "height_m": body["proportions"]["height_m"],
            "build": body["proportions"]["build"],
            "shoulder_width": body["proportions"]["shoulder_width"],
            "head_scale": body["proportions"]["head_scale"],
            "leg_length": body["proportions"]["leg_length"],
        },
        "palette": body["palette"],
        "hair": body["hair"],
        "face": dict(body.get("face") or DEFAULT_FACE),
        "outfit": body["outfit"],
        "source": body["source"],
        "limitations": list(LIMITATIONS),
    }
    if body_type == "fullbody":
        spec_base["body"]["fullbody"] = True
        spec_base["source"]["subject_box"] = body["source"].get("subject_box", [0.25, 0.02, 0.5, 0.96])
    if "fallback_reason" in body:
        spec_base["fallback_reason"] = body["fallback_reason"]
    spec_base["fingerprint"] = hashlib.sha256(
        (json.dumps(spec_base, sort_keys=True) + seed).encode("utf-8")
    ).hexdigest()[:24]
    return spec_base


def normalize_spec(value: Any) -> Optional[Dict[str, Any]]:
    """Parse a stored spec defensively; return None when it is unusable."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, dict) or value.get("schema") != SPEC_SCHEMA:
        return None
    if not isinstance(value.get("palette"), dict):
        return None
    return value


def _canonical_color(value: Any, fallback: Any) -> str:
    candidate = value if isinstance(value, str) else fallback
    if isinstance(candidate, str) and len(candidate) == 7 and candidate.startswith("#"):
        try:
            int(candidate[1:], 16)
            return candidate.lower()
        except ValueError:
            pass
    return fallback if isinstance(fallback, str) else "#6c5ce7"


def _canonical_number(value: Any, fallback: Any, low: float, high: float) -> float:
    for candidate in (value, fallback):
        try:
            number = float(candidate)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            return _clamp(number, low, high)
    return _clamp(float(low + high) / 2.0, low, high)


def canonical_manual_spec(
    value: Any,
    existing: Any = None,
    seed: str = "",
) -> Optional[Dict[str, Any]]:
    """Canonicalise a client-edited avatar spec for storage.

    The server — not the client — owns ranges, colour validity, provenance
    fields and the fingerprint. An existing generated/GLB spec keeps its
    provenance, source measurements and uploaded GLB; a first manual edit
    starts from the neutral manual-parametric body. Returns None for a payload
    that is not an ``orvyne.avatar/1`` spec with the required sections.
    """
    if not isinstance(value, dict) or value.get("schema") != SPEC_SCHEMA:
        return None
    if not isinstance(value.get("palette"), dict) or not isinstance(value.get("body"), dict):
        return None
    if not isinstance(value.get("hair"), dict) or not isinstance(value.get("outfit"), dict):
        return None

    previous = normalize_spec(existing) if existing is not None else None
    prev_palette = previous.get("palette") if previous and isinstance(previous.get("palette"), dict) else {}
    prev_body = previous.get("body") if previous and isinstance(previous.get("body"), dict) else {}
    prev_hair = previous.get("hair") if previous and isinstance(previous.get("hair"), dict) else {}
    prev_outfit = previous.get("outfit") if previous and isinstance(previous.get("outfit"), dict) else {}

    palette = {
        "skin": _canonical_color(value["palette"].get("skin"), _canonical_color(prev_palette.get("skin"), "#e8b899")),
        "hair": _canonical_color(value["palette"].get("hair"), _canonical_color(prev_palette.get("hair"), "#3c302a")),
        "top": _canonical_color(value["palette"].get("top"), _canonical_color(prev_palette.get("top"), "#6c5ce7")),
        "bottom": _canonical_color(value["palette"].get("bottom"), _canonical_color(prev_palette.get("bottom"), "#23283a")),
        "accent": _canonical_color(value["palette"].get("accent"), _canonical_color(prev_palette.get("accent"), "#a29bfe")),
    }
    body = {
        "height_m": _canonical_number(value["body"].get("height_m"), prev_body.get("height_m", 1.72), 1.4, 2.1),
        "build": _canonical_number(value["body"].get("build"), prev_body.get("build", 1.0), 0.8, 1.25),
        "shoulder_width": _canonical_number(value["body"].get("shoulder_width"), prev_body.get("shoulder_width", 1.0), 0.8, 1.25),
        "head_scale": _canonical_number(value["body"].get("head_scale"), prev_body.get("head_scale", 1.0), 0.85, 1.2),
        "leg_length": _canonical_number(value["body"].get("leg_length"), prev_body.get("leg_length", 1.0), 0.85, 1.2),
    }
    if prev_body.get("fullbody") is True:
        body["fullbody"] = True

    hair_style = value["hair"].get("style") if value["hair"].get("style") in {"short", "medium", "long"} else (
        prev_hair.get("style") if prev_hair.get("style") in {"short", "medium", "long"} else "medium"
    )
    hair = {
        "style": hair_style,
        "color": _canonical_color(value["hair"].get("color"), _canonical_color(prev_hair.get("color"), palette["hair"])),
    }
    # Face (Priority 2): optional section; value wins, then previous spec,
    # then defaults — so legacy specs gain a canonical face on first save.
    prev_face = previous.get("face") if previous and isinstance(previous.get("face"), dict) else {}
    face_in = value.get("face") if isinstance(value.get("face"), dict) else {}
    face = {
        "brow": face_in.get("brow") if face_in.get("brow") in {"soft", "strong", "arched"} else (
            prev_face.get("brow") if prev_face.get("brow") in {"soft", "strong", "arched"} else "soft"
        ),
        "nose_scale": _canonical_number(
            face_in.get("nose_scale") if "nose_scale" in face_in else prev_face.get("nose_scale"),
            DEFAULT_FACE["nose_scale"], 0.8, 1.3,
        ),
        "mouth": face_in.get("mouth") if face_in.get("mouth") in {"soft", "full", "wide"} else (
            prev_face.get("mouth") if prev_face.get("mouth") in {"soft", "full", "wide"} else "soft"
        ),
        "eye_color": _canonical_color(
            face_in.get("eye_color"),
            _canonical_color(prev_face.get("eye_color"), DEFAULT_FACE["eye_color"]),
        ),
        "blush": face_in.get("blush") is True if "blush" in face_in else prev_face.get("blush") is True,
    }
    # Optional advanced face details stay absent unless a client set them.
    if "cheek_color" in face_in:
        face["cheek_color"] = _canonical_color(
            face_in.get("cheek_color"),
            _canonical_color(prev_face.get("cheek_color"), face["eye_color"]),
        )
    elif prev_face.get("cheek_color") is not None:
        face["cheek_color"] = _canonical_color(prev_face.get("cheek_color"), face["eye_color"])
    if "jaw_definition" in face_in:
        face["jaw_definition"] = face_in.get("jaw_definition") is True
    elif "jaw_definition" in prev_face:
        face["jaw_definition"] = prev_face.get("jaw_definition") is True
    if "jaw_color" in face_in:
        face["jaw_color"] = _canonical_color(
            face_in.get("jaw_color"),
            _canonical_color(prev_face.get("jaw_color"), face["eye_color"]),
        )
    elif prev_face.get("jaw_color") is not None:
        face["jaw_color"] = _canonical_color(prev_face.get("jaw_color"), face["eye_color"])
    outfit = {
        "top": _canonical_color(value["outfit"].get("top"), _canonical_color(prev_outfit.get("top"), palette["top"])),
        "bottom": _canonical_color(value["outfit"].get("bottom"), _canonical_color(prev_outfit.get("bottom"), palette["bottom"])),
    }

    method = previous.get("method") if previous and isinstance(previous.get("method"), str) else value.get("method")
    if not isinstance(method, str) or not method.strip() or len(method) > 80:
        method = "manual-parametric-v1"
    model_format = previous.get("model_format") if previous and isinstance(previous.get("model_format"), str) else value.get("model_format")
    if not isinstance(model_format, str) or not model_format.strip() or len(model_format) > 40:
        model_format = MODEL_FORMAT

    limitations_source = previous.get("limitations") if previous and isinstance(previous.get("limitations"), list) else value.get("limitations")
    limitations = [
        item[:240] for item in limitations_source[:20]
        if isinstance(item, str) and item.strip()
    ] if isinstance(limitations_source, list) else []

    spec: Dict[str, Any] = {
        "schema": SPEC_SCHEMA,
        "method": method.strip(),
        "model_format": model_format.strip(),
        "body": body,
        "palette": palette,
        "hair": hair,
        "face": face,
        "outfit": outfit,
        "limitations": limitations,
    }
    generated_from = previous.get("generated_from") if previous else value.get("generated_from")
    if generated_from in {"photograph", "glb", "manual"}:
        spec["generated_from"] = generated_from
    if previous and isinstance(previous.get("source"), dict):
        spec["source"] = previous["source"]
    if previous and isinstance(previous.get("fallback_reason"), str) and previous["fallback_reason"]:
        spec["fallback_reason"] = previous["fallback_reason"][:240]
    if previous and previous.get("glb_url"):
        try:
            spec["glb_url"] = validate_glb_url(previous["glb_url"])
        except ValueError:
            pass
    for keep_key in ("reconstruction", "fidelity", "estimated_regions", "measurements", "adjustments"):
        if previous and keep_key in previous:
            spec[keep_key] = previous[keep_key]
    if isinstance(value.get("adjustments"), dict):
        spec["adjustments"] = value["adjustments"]
    spec["fingerprint"] = hashlib.sha256(
        (json.dumps(spec, sort_keys=True) + str(seed)).encode("utf-8")
    ).hexdigest()[:24]
    return spec


MAX_GLB_URL_CHARS = 8 * 1024 * 1024
_GLB_DATA_PREFIXES = ("data:model/gltf-binary;base64,", "data:application/octet-stream;base64,")


def validate_glb_url(value: Any) -> str:
    """Accept only https, a same-origin path or a bounded base64 GLB data URL. Raises ValueError otherwise."""
    if not isinstance(value, str):
        raise ValueError("glb_url must be a string")
    url = value.strip()
    if not url or len(url) > MAX_GLB_URL_CHARS:
        raise ValueError("glb_url is empty or too large")
    if ".." in url or "\\" in url or any(ch.isspace() for ch in url):
        raise ValueError("glb_url must not contain path traversal or whitespace")
    lowered = url.lower()
    if lowered.startswith("https://") or (url.startswith("/") and not url.startswith("//")):
        return url
    if lowered.startswith(_GLB_DATA_PREFIXES):
        return url
    raise ValueError("glb_url must be https, a local path, or a base64 GLB data URL")


def _glb_only_spec(seed: str) -> Dict[str, Any]:
    """A complete, schema-valid spec for a user who uploaded a GLB but never a photo: neutral proportions, seeded palette."""
    fallback = _fallback_spec("uploaded GLB avatar; no photograph", seed)
    spec: Dict[str, Any] = {
        "schema": SPEC_SCHEMA,
        "method": "uploaded-glb",
        "generated_from": "glb",
        "model_format": "glb",
        "body": dict(fallback["proportions"]),
        "palette": fallback["palette"],
        "hair": fallback["hair"],
        "face": dict(fallback.get("face") or DEFAULT_FACE),
        "outfit": fallback["outfit"],
        "source": fallback["source"],
        "limitations": list(LIMITATIONS),
        "fallback_reason": fallback["fallback_reason"],
    }
    spec["fingerprint"] = hashlib.sha256((json.dumps(spec, sort_keys=True) + seed).encode("utf-8")).hexdigest()[:24]
    return spec


def with_glb_url(spec: Optional[Dict[str, Any]], glb_url: Optional[str], seed: str = "") -> Dict[str, Any]:
    """Return a spec carrying (or no longer carrying) an uploaded GLB body. Never invents a photo-derived body."""
    base = dict(spec) if isinstance(spec, dict) else _glb_only_spec(seed)
    if glb_url:
        base["glb_url"] = glb_url
    else:
        base.pop("glb_url", None)
    return base
