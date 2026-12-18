"""Local image-feature jewellery classifiers (Priority 3 follow-up).

Real pixel analysis with Pillow + NumPy only — no keyword guessing when an
image is supplied. Used by the gateway in this order:

1. the standalone VELARIS CNNs (trained checkpoints, when the service and
   weights are available) — ``source: "velaris-cnn"``;
2. this module's feature classifiers — ``source: "local-cv-features"``;
3. keyword fallback on text only (filename/description), clearly labelled.

Foreground is separated from the background estimate (image corners), then
shape features (aspect, enclosed-hole ratio, component count/centroid,
extent) score ring/necklace/bracelet/earrings; colour features (saturated
hue clusters, bright low-saturation sparkle, warm-metal fraction) drive
gemstone detection and the traditional/modern style estimate. Every result
carries its measured features so callers can see *why*, and confidence is
the normalised top score — honest, calibrated-down, never a trained-CNN
claim.
"""

from __future__ import annotations

import base64
import io
import logging
from collections import deque
from typing import Any

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

MAX_EDGE = 256
GEM_MAX_EDGE = 512


def decode_image(data: Any, max_edge: int = MAX_EDGE) -> Image.Image | None:
    if not isinstance(data, str) or not data.strip():
        return None
    text = data.strip()
    if text.startswith("data:"):
        if "," not in text:
            return None
        text = text.split(",", 1)[1]
    try:
        raw = base64.b64decode(text, validate=False)
        image = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:
        logger.warning("unexpected error in %s", "decode_image", exc_info=True)
        return None
    image.thumbnail((max_edge, max_edge))
    return image


def _rgb_to_hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorised RGB (0..255) -> H (0..360), S (0..1), V (0..1)."""
    arr = rgb.astype(np.float64) / 255.0
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    mx = arr.max(axis=-1)
    mn = arr.min(axis=-1)
    diff = mx - mn
    hue = np.zeros_like(mx)
    mask = diff > 1e-9
    idx = mask & (mx == r)
    hue[idx] = (60.0 * ((g - b) / np.where(mask, diff, 1))[idx]) % 360.0
    idx = mask & (mx == g)
    hue[idx] = 60.0 * ((b - r) / np.where(mask, diff, 1))[idx] + 120.0
    idx = mask & (mx == b)
    hue[idx] = 60.0 * ((r - g) / np.where(mask, diff, 1))[idx] + 240.0
    saturation = np.where(mx > 1e-9, diff / np.where(mx > 1e-9, mx, 1), 0.0)
    return hue, saturation, mx


def _foreground_mask(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    corners = np.array([
        rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1],
    ], dtype=np.float64)
    background = np.median(corners, axis=0)
    distance = np.sqrt(((rgb.astype(np.float64) - background) ** 2).sum(axis=-1))
    # Scale-aware threshold: studio shots have near-flat backgrounds.
    return distance > 28.0


def _components(mask: np.ndarray) -> list[dict[str, Any]]:
    """4-connected components on a small mask, largest first (BFS)."""
    h, w = mask.shape
    seen = np.zeros_like(mask)
    found: list[dict[str, Any]] = []
    for y in range(h):
        for x in range(w):
            if not mask[y, x] or seen[y, x]:
                continue
            queue = deque([(y, x)])
            seen[y, x] = True
            pixels: list[tuple[int, int]] = []
            min_x = max_x = x
            min_y = max_y = y
            while queue:
                cy, cx = queue.popleft()
                pixels.append((cy, cx))
                min_x, max_x = min(min_x, cx), max(max_x, cx)
                min_y, max_y = min(min_y, cy), max(max_y, cy)
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        queue.append((ny, nx))
            arr = np.array(pixels)
            found.append({
                "size": len(pixels),
                "box": [int(min_x), int(min_y), int(max_x), int(max_y)],
                "centroid": [float(arr[:, 1].mean()), float(arr[:, 0].mean())],
            })
    found.sort(key=lambda c: -c["size"])
    return found


def _hole_ratio(mask: np.ndarray) -> float:
    """Background pixels enclosed by foreground / bbox area (ring opening)."""
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return 0.0
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    crop = mask[y0:y1 + 1, x0:x1 + 1]
    h, w = crop.shape
    outside = np.zeros_like(crop)
    queue: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not crop[y, x] and not outside[y, x]:
                outside[y, x] = True
                queue.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if not crop[y, x] and not outside[y, x]:
                outside[y, x] = True
                queue.append((y, x))
    while queue:
        cy, cx = queue.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and not crop[ny, nx] and not outside[ny, nx]:
                outside[ny, nx] = True
                queue.append((ny, nx))
    enclosed = int((~crop & ~outside).sum())
    return enclosed / max(1, h * w)


def _softmax(scores: dict[str, float]) -> dict[str, float]:
    keys = list(scores)
    values = np.array([scores[k] for k in keys], dtype=np.float64)
    values = values - values.max()
    exp = np.exp(values)
    probs = exp / exp.sum()
    return {k: float(p) for k, p in zip(keys, probs)}


def _shape_features(image: Image.Image) -> dict[str, Any] | None:
    rgb = np.asarray(image)
    mask = _foreground_mask(rgb)
    total = mask.size
    if total == 0 or int(mask.sum()) < max(20, total * 0.002):
        return None
    ys, xs = np.where(mask)
    height = max(1, int(ys.max()) - int(ys.min()) + 1)
    width = max(1, int(xs.max()) - int(xs.min()) + 1)
    small = mask[::4, ::4]
    components = [c for c in _components(small) if c["size"] >= 3]
    return {
        "image_size": [int(image.size[0]), int(image.size[1])],
        "foreground_ratio": round(float(mask.mean()), 4),
        "bbox_aspect": round(width / height, 3),
        "extent": round(float(mask.sum()) / (width * height), 3),
        "hole_ratio": round(_hole_ratio(small), 4),
        "component_count": len(components),
        "centroid_x": round(float(xs.mean()) / max(1, image.size[0]), 3),
        "centroid_y": round(float(ys.mean()) / max(1, image.size[1]), 3),
        "rgb": rgb,
        "mask": mask,
        "components": components,
    }


def classify_type_from_image(image_data: Any) -> dict[str, Any] | None:
    image = decode_image(image_data)
    if image is None:
        return None
    feats = _shape_features(image)
    if feats is None:
        return None
    aspect = feats["bbox_aspect"]
    hole = feats["hole_ratio"]
    count = feats["component_count"]
    top_heavy = feats["centroid_y"] < 0.46
    scores = {
        "ring": 0.0,
        "necklace": 0.0,
        "bracelet": 0.0,
        "earrings": 0.0,
    }
    if hole > 0.10 and 0.6 <= aspect <= 1.5 and count <= 2:
        scores["ring"] += 2.2 * min(1.0, hole * 3.0)
    if hole > 0.08 and aspect > 1.5:
        scores["bracelet"] += 2.0 * min(1.0, hole * 3.0)
    if hole > 0.08 and aspect < 0.7:
        scores["bracelet"] += 1.0
    if top_heavy and feats["extent"] < 0.55:
        scores["necklace"] += 1.2
    # A sagging chain: wide, sparse (low extent), no enclosed hole.
    if aspect > 1.6 and feats["extent"] < 0.42 and hole < 0.10:
        scores["necklace"] += 1.8
    if aspect > 1.8 and count <= 3 and hole < 0.10:
        scores["necklace"] += 0.8
    # Earrings are several *small* separate pieces; a broken chain arc has
    # few but large fragments, so gate on the largest component's share.
    components = feats.get("components") or []
    total_small = sum(int(c["size"]) for c in components) or 1
    largest_share = (max((int(c["size"]) for c in components), default=0) / total_small)
    if count >= 2 and largest_share < 0.62:
        scores["earrings"] += 1.4 + 0.3 * min(count, 6)
    if count == 1 and hole <= 0.05 and aspect > 1.2:
        scores["bracelet"] += 0.7
    if count == 1 and 0.6 <= aspect <= 1.4 and hole <= 0.05:
        scores["ring"] += 0.5
    probs = _softmax(scores)
    predicted = max(probs, key=probs.get)
    public = {k: v for k, v in feats.items() if k not in ("rgb", "mask", "components")}
    return {
        "type": predicted,
        "confidence": round(probs[predicted], 3),
        "probabilities": {k: round(v, 3) for k, v in probs.items()},
        "method": "local_cv_features",
        "source": "local-cv-features",
        "features": public,
        "note": "Classified from image shape features (foreground aspect, enclosed hole, components). Trained VELARIS CNN stays preferred when available.",
    }


def classify_style_from_image(image_data: Any) -> dict[str, Any] | None:
    image = decode_image(image_data)
    if image is None:
        return None
    rgb = np.asarray(image)
    mask = _foreground_mask(rgb)
    if int(mask.sum()) < 20:
        return None
    hue, saturation, value = _rgb_to_hsv(rgb)
    fg = mask
    warm_gold = fg & (hue >= 25) & (hue <= 75) & (saturation > 0.25) & (value > 0.35)
    cool_metal = fg & (saturation < 0.22) & (value > 0.45)
    small = mask[::4, ::4]
    components = [c for c in _components(small) if c["size"] >= 3]
    # Boundary roughness proxy: foreground fraction that borders background.
    eroded = small.copy()
    eroded[1:-1, 1:-1] = small[1:-1, 1:-1] & small[:-2, 1:-1] & small[2:, 1:-1] & small[1:-1, :-2] & small[1:-1, 2:]
    boundary_ratio = float((small & ~eroded).sum()) / max(1.0, float(small.sum()))
    warm_frac = float(warm_gold.sum()) / max(1.0, float(fg.sum()))
    cool_frac = float(cool_metal.sum()) / max(1.0, float(fg.sum()))
    traditional_score = (
        2.2 * warm_frac
        + 1.5 * max(0.0, boundary_ratio - 0.25)
        + 0.12 * min(len(components), 10)
        - 1.6 * cool_frac
        + 0.8 * float(saturation[fg].mean())
    )
    prob_traditional = float(1.0 / (1.0 + np.exp(-traditional_score)))
    style = "Traditional" if prob_traditional >= 0.5 else "Modern"
    confidence = max(prob_traditional, 1.0 - prob_traditional)
    return {
        "style": style,
        "confidence": round(confidence, 3),
        "probabilities": {
            "Traditional": round(prob_traditional, 3),
            "Modern": round(1.0 - prob_traditional, 3),
        },
        "method": "local_cv_features",
        "source": "local-cv-features",
        "features": {
            "warm_gold_fraction": round(warm_frac, 4),
            "cool_metal_fraction": round(cool_frac, 4),
            "boundary_ratio": round(boundary_ratio, 4),
            "component_count": len(components),
        },
        "note": "Style estimated from colour/ornateness features (warm gold, boundary detail, components vs cool minimal metal). Weak-feature estimate, not the trained style CNN.",
    }


def detect_gemstones_from_image(image_data: Any) -> dict[str, Any] | None:
    image = decode_image(image_data, max_edge=GEM_MAX_EDGE)
    if image is None:
        return None
    rgb = np.asarray(image)
    hue, saturation, value = _rgb_to_hsv(rgb)
    mask = _foreground_mask(rgb)
    detections: list[dict[str, Any]] = []

    saturated = mask & (saturation > 0.45) & (value > 0.18)
    if int(saturated.sum()) >= 40:
        # Label pixels by hue first, then take components per label — a ruby
        # touching a gold band stays its own detection instead of being
        # swallowed by the band's hue. Components must also be reasonably
        # compact (gems are blobs; chains/bands are sparse within their box),
        # which keeps warm gold metal from reading as citrine.
        for label in ("Ruby", "Sapphire", "Emerald", "Amethyst", "Citrine"):
            if label == "Ruby":
                label_mask = saturated & ((hue >= 345.0) | (hue <= 15.0))
            elif label == "Sapphire":
                label_mask = saturated & (hue >= 200.0) & (hue <= 250.0)
            elif label == "Emerald":
                label_mask = saturated & (hue >= 120.0) & (hue <= 175.0)
            elif label == "Amethyst":
                label_mask = saturated & (hue >= 260.0) & (hue <= 305.0)
            else:  # Citrine
                label_mask = saturated & (hue >= 35.0) & (hue <= 55.0)
            if label_mask is None or int(label_mask.sum()) < 25:
                continue
            small = label_mask[::2, ::2]
            for comp in _components(small):
                if comp["size"] < 6:
                    continue
                x0, y0, x1, y1 = comp["box"]
                box_area = max(1, (x1 - x0 + 1) * (y1 - y0 + 1))
                extent = comp["size"] / box_area
                if extent < 0.42:
                    continue
                region_sat = saturation[y0 * 2:y1 * 2 + 2, x0 * 2:x1 * 2 + 2]
                mean_sat = float(region_sat.mean()) if region_sat.size else 0.0
                area_ratio = comp["size"] / max(1.0, float(small.size))
                detections.append({
                    "label": label,
                    "confidence": round(float(min(0.95, 0.45 + min(0.5, area_ratio * 40.0) + mean_sat * 0.2)), 3),
                    "box": [x0 * 2, y0 * 2, x1 * 2, y1 * 2],
                    "backend": "cv-color",
                })

    # Bright, near-white sparkle inside/near foreground = diamond-like;
    # broad milky low-saturation region = pearl-like.
    bright = mask & (value > 0.92) & (saturation < 0.18)
    if int(bright.sum()) >= 25:
        small = bright[::2, ::2]
        for comp in _components(small):
            if comp["size"] < 8:
                continue
            x0, y0, x1, y1 = comp["box"]
            w_box, h_box = (x1 - x0) * 2, (y1 - y0) * 2
            if w_box < 6 or h_box < 6:
                continue
            label = "Pearl" if comp["size"] > 220 else "Diamond"
            detections.append({
                "label": label,
                "confidence": 0.55 if label == "Diamond" else 0.5,
                "box": [x0 * 2, y0 * 2, x1 * 2, y1 * 2],
                "backend": "cv-color",
            })

    detections.sort(key=lambda d: -d["confidence"])
    return {
        "available": True,
        "detections": detections[:12],
        "method": "local_cv_color",
        "source": "local-cv-features",
        "image_size": [int(image.size[0]), int(image.size[1])],
        "note": (
            "Colour-blob detection on the image (saturated hue clusters + bright sparkle). "
            "Boxes are in the decoded image's pixel space (max edge 512)."
        ),
    }
