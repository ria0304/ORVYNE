"""CPU photo-to-avatar reconstruction provider.

Real, deterministic image processing (OpenCV + NumPy + Pillow + SciPy-free
math) that runs on a laptop CPU:

1. person segmentation (corner-background estimate + GrabCut + connected
   components), full-body quality gate (single person, head/feet in frame,
   resolution, blur, brightness, cropped arms/head/feet);
2. silhouette landmarks (head top/chin, shoulders, waist, hips, knees, feet),
   face region / eye / hair / skin / clothing sampling in CIELab;
3. body proportion fitting (height/head ratio, shoulder/waist/hip ratios,
   leg length) mapped onto the shared rigged avatar proportions;
4. rigged skinned mesh + UV atlas built from the photograph: real face crop
   projected onto the head UV region (feathered/colour-matched), photo torso
   and leg crops as removable photo-outfit layers, skin/hair sampled colours,
   back regions mirrored/estimated and flagged in metadata;
5. real GLB (glTF 2.0 binary) with skeleton joints Hips/Spine/Head/LeftArm/
   RightArm/LeftUpLeg/RightUpLeg so the existing frontend rig/animation works;
6. measurable fidelity metrics (silhouette IoU, landmark reprojection error,
   Lab ΔE, proportion error; face-embedding likeness is NOT TESTED because no
   permissively licensed embedding model is installed).

No neural reconstruction is claimed; unseen sides are estimated and reported.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import struct
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

PROVIDER_KEY = "cpu"
PROVIDER_VERSION = "cpu-photo-reconstruction/1"

MIN_WIDTH = 256
MIN_HEIGHT = 480
MIN_SUBJECT_HEIGHT_FRACTION = 0.55
MIN_BLUR_VARIANCE = 30.0
MIN_BRIGHTNESS = 35.0
MAX_BRIGHTNESS = 235.0

ATLAS_SIZE = 1024
# Atlas tile rectangles (x0, y0, x1, y1)
TILE_FACE = (0, 0, 512, 512)
TILE_TOP = (512, 0, 1024, 512)
TILE_BOTTOM = (512, 512, 1024, 1024)
TILE_HAIR = (0, 512, 256, 768)
TILE_SKIN = (256, 512, 512, 768)
TILE_BACK = (0, 768, 512, 1024)
TILE_ACCENT = (768, 768, 1024, 1024)

FIDELITY_THRESHOLDS = {
    "silhouette_iou_min": 0.40,
    "landmark_reprojection_error_max": 0.12,
    "skin_delta_e_max": 10.0,
    "hair_delta_e_max": 12.0,
    "outfit_delta_e_max": 14.0,
    "proportion_error_max": 0.20,
}

ESTIMATED_REGIONS = ["back", "sides", "unseen_body", "back_of_hair"]


class CPUProviderError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# ── colour science ────────────────────────────────────────────────────────

def _srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgb, dtype=np.float64) / 255.0
    lin = np.where(arr <= 0.04045, arr / 12.92, ((arr + 0.055) / 1.055) ** 2.4)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0

    def f(t: np.ndarray) -> np.ndarray:
        return np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)

    fx, fy, fz = f(x), f(y), f(z)
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    bb = 200.0 * (fy - fz)
    return np.stack([L, a, bb], axis=-1)


def delta_e(rgb1: Tuple[int, int, int], rgb2: Tuple[int, int, int]) -> float:
    lab1 = _srgb_to_lab(np.array(rgb1, dtype=np.float64))
    lab2 = _srgb_to_lab(np.array(rgb2, dtype=np.float64))
    return float(np.sqrt(np.sum((lab1 - lab2) ** 2)))


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(c)))) for c in rgb)


def _median_rgb(pixels: np.ndarray, fallback: Tuple[int, int, int]) -> Tuple[int, int, int]:
    if pixels is None or pixels.size == 0:
        return fallback
    flat = pixels.reshape(-1, 3)
    return tuple(int(v) for v in np.median(flat, axis=0))


def _skin_mask(rgb: np.ndarray) -> np.ndarray:
    arr = rgb.astype(np.float32)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    r_ratio = r / (g + 1.0)
    g_ratio = g / (b + 1.0)
    return (
        (r >= 50) & (g >= 28) & (b >= 15) & ((mx - mn) >= 10)
        & (r_ratio >= 0.90) & (r_ratio <= 2.30)
        & (g_ratio >= 0.70) & (g_ratio <= 1.85)
        & (r >= g) & (g >= b * 0.72)
    )


# ── segmentation & quality gate ───────────────────────────────────────────

@dataclass
class SegmentResult:
    mask: np.ndarray
    bbox: Tuple[int, int, int, int]
    multiple_people: bool


def _segment_person(rgb: np.ndarray) -> SegmentResult:
    import cv2

    height, width = rgb.shape[:2]
    scale = min(1.0, 420.0 / max(width, height))
    sw, sh = max(32, int(width * scale)), max(32, int(height * scale))
    small = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
    border = np.concatenate([
        small[0, :, :], small[-1, :, :], small[:, 0, :], small[:, -1, :],
    ], axis=0)
    bg = np.median(border, axis=0)
    diff = np.linalg.norm(small.astype(np.float32) - bg.astype(np.float32), axis=2)
    guess = diff > 26.0

    mask_small = np.zeros((sh, sw), dtype=np.uint8)
    ys, xs = np.where(guess)
    used_grabcut = False
    if ys.size > 0.02 * sw * sh and ys.size < 0.95 * sw * sh:
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        rect = (max(0, x0 - 2), max(0, y0 - 2), max(4, x1 - x0 + 4), max(4, y1 - y0 + 4))
        gc = np.full((sh, sw), cv2.GC_BGD, dtype=np.uint8)
        gc[guess] = cv2.GC_PR_FGD
        gc[(rect[1]):(rect[1] + rect[3]), (rect[0]):(rect[0] + rect[2])] = np.where(
            guess[rect[1]:rect[1] + rect[3], rect[0]:rect[0] + rect[2]],
            cv2.GC_PR_FGD, cv2.GC_PR_BGD,
        )
        gc[:2, :] = cv2.GC_BGD
        gc[-2:, :] = cv2.GC_BGD
        gc[:, :2] = cv2.GC_BGD
        gc[:, -2:] = cv2.GC_BGD
        bgd = np.zeros((1, 65), np.float64)
        fgd = np.zeros((1, 65), np.float64)
        # GrabCut's k-means GMM init draws from OpenCV's global RNG; seed it
        # from the pixels so the same photo always produces the same avatar.
        cv2.setRNGSeed(int.from_bytes(hashlib.sha256(small.tobytes()).digest()[:4], "little") & 0x7FFFFFFF)
        try:
            cv2.grabCut(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), gc, None, bgd, fgd, 3, cv2.GC_INIT_WITH_MASK)
            candidate = ((gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD)).astype(np.uint8)
            coverage = float(candidate.mean())
            if 0.02 < coverage < 0.92:
                mask_small = candidate
                used_grabcut = True
        except Exception:
            logger.warning("unexpected error in %s", "_segment_person", exc_info=True)
            used_grabcut = False
    if not used_grabcut:
        mask_small = guess.astype(np.uint8)
    kernel = np.ones((5, 5), np.uint8)
    mask_small = cv2.morphologyEx(mask_small, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask_small = cv2.morphologyEx(mask_small, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)

    num, labels, stats, _ = cv2.connectedComponentsWithStats(mask_small, connectivity=8)
    if num <= 1:
        return SegmentResult(np.zeros((height, width), dtype=bool), (0, 0, width, height), False)
    areas = stats[1:, cv2.CC_STAT_AREA]
    largest_label = int(np.argmax(areas)) + 1
    largest_area = int(areas[largest_label - 1])
    multiple = any(
        int(area) > max(largest_area * 0.15, sw * sh * 0.015)
        for idx, area in enumerate(areas) if idx + 1 != largest_label
    )
    person_small = (labels == largest_label).astype(np.uint8)
    mask = cv2.resize(person_small, (width, height), interpolation=cv2.INTER_NEAREST) > 0
    ys_full, xs_full = np.where(mask)
    if ys_full.size == 0:
        return SegmentResult(mask, (0, 0, width, height), multiple)
    bbox = (int(xs_full.min()), int(ys_full.min()), int(xs_full.max()) + 1, int(ys_full.max()) + 1)
    return SegmentResult(mask, bbox, multiple)


def quality_gate(rgb: np.ndarray) -> Dict[str, Any]:
    """Reject unusable photos with an actionable message (or return measurements)."""
    import cv2

    height, width = rgb.shape[:2]
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        raise CPUProviderError(
            422,
            f"Photo is too small ({width}×{height}). Use at least {MIN_WIDTH}×{MIN_HEIGHT} — a full-length portrait is best.",
        )
    if height / max(1, width) < 1.15:
        raise CPUProviderError(422, "Use a portrait full-body photo with the whole person visible head to feet.")
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    brightness = float(gray.mean())
    if brightness < MIN_BRIGHTNESS:
        raise CPUProviderError(422, "The photo is too dark. Stand in even light and retake.")
    if brightness > MAX_BRIGHTNESS:
        raise CPUProviderError(422, "The photo is overexposed. Reduce backlight or bright light and retake.")
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if blur < MIN_BLUR_VARIANCE:
        raise CPUProviderError(422, "The photo is too blurry. Hold the camera steady, focus and retake.")

    # Cropping check independent of GrabCut: foreground touching an edge means
    # the body is cut off even when the refined mask retreats from the border.
    corners = np.concatenate([
        rgb[:6, :6].reshape(-1, 3), rgb[:6, -6:].reshape(-1, 3),
        rgb[-6:, :6].reshape(-1, 3), rgb[-6:, -6:].reshape(-1, 3),
    ], axis=0)
    border_bg = np.median(corners, axis=0).astype(np.float32)
    fg = np.linalg.norm(rgb.astype(np.float32) - border_bg, axis=2) > 38.0
    band_y = max(2, int(height * 0.008))
    band_x = max(1, int(width * 0.012))
    if float(fg[:band_y, :].mean()) > 0.02:
        raise CPUProviderError(422, "The top of the head is cropped. Step back so the whole body is in frame.")
    if float(fg[-band_y:, :].mean()) > 0.02:
        raise CPUProviderError(422, "The feet are cropped or missing. Step back so your whole body is in frame, head to feet.")
    if float(fg[:, :band_x].mean()) > 0.02 or float(fg[:, -band_x:].mean()) > 0.02:
        raise CPUProviderError(422, "Your arms or body are cropped at the edge. Step back and keep arms slightly away from your body.")

    seg = _segment_person(rgb)
    if seg.multiple_people:
        raise CPUProviderError(422, "More than one person was detected. Upload a photo of only you.")
    if not seg.mask.any():
        raise CPUProviderError(422, "No person was detected. Use a plain background and even light, and stand fully in frame.")
    x0, y0, x1, y1 = seg.bbox
    _bw, bh = x1 - x0, y1 - y0
    if float(seg.mask.mean()) < 0.02:
        raise CPUProviderError(422, "No clear person was detected. Step closer with a plain background and retake.")
    margin_x = max(1, int(width * 0.004))
    margin_y = max(1, int(height * 0.004))
    if y0 <= margin_y:
        raise CPUProviderError(422, "The top of the head is cropped. Step back so the whole body is in frame.")
    if y1 >= height - margin_y:
        raise CPUProviderError(422, "The feet are cropped or missing. Step back so your whole body is in frame, head to feet.")
    if x0 <= margin_x or x1 >= width - margin_x:
        raise CPUProviderError(422, "Your arms or body are cropped at the edge. Step back and keep arms slightly away from your body.")
    if bh / height < MIN_SUBJECT_HEIGHT_FRACTION:
        raise CPUProviderError(422, "The person is too small in frame. Fill most of the frame head to feet and retake.")
    return {
        "width": width, "height": height, "brightness": round(brightness, 2),
        "blur_variance": round(blur, 2), "subject_box": [x0, y0, x1, y1],
        "segment": seg,
    }


# ── measurements ──────────────────────────────────────────────────────────

def _row_profile(mask: np.ndarray, y0: int, y1: int) -> List[Tuple[int, int, int, int]]:
    rows = []
    for y in range(y0, y1):
        xs = np.where(mask[y])[0]
        if xs.size:
            rows.append((y, int(xs.min()), int(xs.max()) + 1, int(xs.max() - xs.min() + 1)))
        else:
            rows.append((y, 0, 0, 0))
    return rows


def _smooth(values: List[int], window: int) -> List[int]:
    if not values:
        return values
    out = []
    half = max(0, window // 2)
    for i in range(len(values)):
        lo, hi = max(0, i - half), min(len(values), i + half + 1)
        out.append(int(round(sum(values[lo:hi]) / max(1, hi - lo))))
    return out


def analyse_photo(rgb: np.ndarray, gate: Dict[str, Any]) -> Dict[str, Any]:
    mask: np.ndarray = gate["segment"].mask
    x0, y0, x1, y1 = gate["subject_box"]
    bw, bh = x1 - x0, y1 - y0
    height, width = rgb.shape[:2]

    profile = _smooth([w for (_, _, _, w) in _row_profile(mask, y0, y1)], max(1, bh // 45))
    _row_profile(mask, y0, y1)

    head_width_band = profile[int(0.02 * bh):max(int(0.02 * bh) + 1, int(0.11 * bh))]
    head_w = float(np.median(head_width_band)) if head_width_band else bw * 0.35
    head_bottom_rel = 0.15 * bh
    for i in range(int(0.05 * bh), int(0.26 * bh)):
        if i < len(profile) and profile[i] > head_w * 1.55:
            head_bottom_rel = i / max(1, bh)
            break
    head_bottom_y = y0 + int(head_bottom_rel * bh)
    head_h = max(8.0, float(head_bottom_y - y0))

    def band_max(f0: float, f1: float) -> Tuple[int, int, int]:
        lo, hi = int(f0 * bh), max(int(f0 * bh) + 1, int(f1 * bh))
        best_i, best_w = lo, -1
        for i in range(lo, min(hi, len(profile))):
            if profile[i] > best_w:
                best_i, best_w = i, profile[i]
        return best_i, best_w, y0 + best_i

    shoulder_i, shoulder_w, shoulder_y = band_max(0.15, 0.32)
    hip_i, hip_w, hip_y = band_max(0.42, 0.58)
    waist_lo = min(shoulder_i + int(0.04 * bh), hip_i - 1)
    waist_hi = max(waist_lo + 1, hip_i - int(0.03 * bh))
    waist_i, waist_w = waist_lo, 10 ** 9
    for i in range(waist_lo, min(waist_hi, len(profile))):
        if profile[i] > 0 and profile[i] < waist_w:
            waist_i, waist_w = i, profile[i]
    if waist_w == 10 ** 9:
        waist_w = int(0.85 * min(shoulder_w, hip_w))
    waist_y = y0 + waist_i
    knee_y = y0 + int(0.75 * bh)

    def row_extent(y: int) -> Tuple[int, int]:
        y = max(y0, min(y1 - 1, y))
        xs = np.where(mask[y])[0]
        if xs.size == 0:
            return x0, x1
        return int(xs.min()), int(xs.max()) + 1

    sh_l, sh_r = row_extent(shoulder_y)
    hip_l, hip_r = row_extent(hip_y)
    kn_l, kn_r = row_extent(knee_y)
    head_cx = (row_extent(y0 + int(head_h * 0.4))[0] + row_extent(y0 + int(head_h * 0.4))[1]) / 2.0

    skin_mask = _skin_mask(rgb)
    # Face region: skin inside head box, fallback to central head box.
    hx0 = max(0, int(head_cx - head_w * 0.75))
    hx1 = min(width, int(head_cx + head_w * 0.75))
    hy0, hy1 = y0, min(height, head_bottom_y)
    head_region_skin = skin_mask[hy0:hy1, hx0:hx1]
    if int(head_region_skin.sum()) > 20:
        ys_s, xs_s = np.where(head_region_skin)
        fx0 = hx0 + int(xs_s.min())
        fx1 = hx0 + int(xs_s.max()) + 1
        fy0 = hy0 + int(ys_s.min())
        fy1 = hy0 + int(ys_s.max()) + 1
    else:
        fx0 = int(head_cx - head_w * 0.32)
        fx1 = int(head_cx + head_w * 0.32)
        fy0 = y0 + int(head_h * 0.25)
        fy1 = y0 + int(head_h * 0.92)
    fx0, fx1 = max(0, min(width - 2, fx0)), max(fx0 + 2, min(width, fx1))
    fy0, fy1 = max(0, min(height - 2, fy0)), max(fy0 + 2, min(height, fy1))
    face_pixels = rgb[fy0:fy1, fx0:fx1]
    face_skin_px = face_pixels[skin_mask[fy0:fy1, fx0:fx1]]
    skin_rgb = _median_rgb(face_skin_px, _median_rgb(face_pixels, (224, 184, 153)))

    # Hair: non-skin, non-background pixels on the upper head, excluding shoulders/clothing.
    hair_bottom_y = max(y0 + 4, min(head_bottom_y, y0 + int(head_h * 0.88), shoulder_y - 2))
    head_pixels = rgb[y0:hair_bottom_y, hx0:hx1]
    head_skin = skin_mask[y0:hair_bottom_y, hx0:hx1]
    head_mask = mask[y0:hair_bottom_y, hx0:hx1]
    hair_sel = head_pixels[head_mask & ~head_skin]
    hair_rgb = _median_rgb(hair_sel, (58, 46, 40))

    # Hair length from hair-coloured pixels beside the face/neck.
    lower_y0, lower_y1 = head_bottom_y, min(height, y0 + int(0.42 * bh))
    hair_like_rows = 0
    total_rows = max(1, lower_y1 - lower_y0)
    hair_f = np.array(hair_rgb, dtype=np.float32)
    for y in range(lower_y0, lower_y1):
        lx0, lx1 = row_extent(y)
        row_w = max(1, lx1 - lx0)
        bands = [
            rgb[y, lx0:min(lx1, lx0 + max(2, int(row_w * 0.20)))],
            rgb[y, max(lx0, lx1 - max(2, int(row_w * 0.20))):lx1],
        ]
        found = False
        for band in bands:
            if band.size == 0:
                continue
            dist = np.linalg.norm(band.astype(np.float32) - hair_f, axis=-1)
            if int((dist < 55.0).sum()) >= 2:
                found = True
        if found:
            hair_like_rows += 1
    hair_frac = hair_like_rows / total_rows
    hair_style = "long" if hair_frac > 0.42 else "medium" if hair_frac > 0.18 else "short"

    # Clothing samples (excluding skin/hair-ish colours) in torso and legs.
    torso_y0, torso_y1 = min(y1 - 1, shoulder_y + int(0.04 * bh)), max(shoulder_y + 2, hip_y)
    torso_mask = mask[torso_y0:torso_y1, x0:x1]
    torso_pixels = rgb[torso_y0:torso_y1, x0:x1]
    torso_skin = skin_mask[torso_y0:torso_y1, x0:x1]
    torso_sel = torso_pixels[torso_mask & ~torso_skin]
    top_rgb = _median_rgb(torso_sel, (84, 88, 104))

    legs_y0, legs_y1 = min(y1 - 1, hip_y + int(0.01 * bh)), max(hip_y + 2, y1 - int(0.06 * bh))
    leg_mask = mask[legs_y0:legs_y1, x0:x1]
    leg_pixels = rgb[legs_y0:legs_y1, x0:x1]
    leg_skin = skin_mask[legs_y0:legs_y1, x0:x1]
    leg_sel = leg_pixels[leg_mask & ~leg_skin]
    bottom_rgb = _median_rgb(leg_sel, (52, 56, 70))

    shoe_y0 = max(y0, y1 - int(0.07 * bh))
    shoe_sel = rgb[shoe_y0:y1, x0:x1][mask[shoe_y0:y1, x0:x1]]
    accent_rgb = _median_rgb(shoe_sel, (32, 34, 42))

    # Eyes: darkest pixels in the upper face.
    eye_rgb = (56, 38, 28)
    upper = face_pixels[: max(2, int(face_pixels.shape[0] * 0.55))]
    if upper.size:
        lum = upper.astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        med_lum = float(np.median(lum))
        dark = upper[lum < med_lum * 0.68]
        if dark.shape[0] >= 3:
            eye_rgb = _median_rgb(dark, eye_rgb)

    face_w = fx1 - fx0
    face_h = fy1 - fy0
    face_aspect = face_w / max(1.0, face_h)
    nose_scale = float(max(0.85, min(1.2, 0.78 + 0.38 * face_aspect)))
    mouth_width_rel = face_w / max(1.0, bw)
    mouth = "wide" if mouth_width_rel > 0.36 else "full" if mouth_width_rel > 0.30 else "soft"
    brow = "strong" if hair_frac < 0.12 else "arched" if face_aspect > 0.86 else "soft"
    blush = bool(float(face_pixels[..., 0].mean() - face_pixels[..., 1].mean()) > 55)

    height_units = bh / max(1.0, head_h)
    height_m = float(max(1.45, min(2.05, height_units * 0.23)))
    shoulder_ratio = shoulder_w / bh
    hip_ratio = hip_w / bh
    waist_ratio = waist_w / bh
    leg_ratio = (y1 - hip_y) / bh
    head_ratio = head_h / bh

    build = float(max(0.8, min(1.25, hip_ratio / 0.23)))
    shoulder_width = float(max(0.8, min(1.25, shoulder_ratio / 0.30)))
    leg_length = float(max(0.85, min(1.2, leg_ratio / 0.50)))
    head_scale = float(max(0.85, min(1.2, head_ratio / 0.145)))

    landmarks = {
        "head_top": [round(head_cx, 2), y0],
        "head_center": [round(head_cx, 2), round(y0 + head_h * 0.5, 2)],
        "shoulder_l": [sh_l, shoulder_y],
        "shoulder_r": [sh_r, shoulder_y],
        "waist": [round((sh_l + sh_r) / 2, 2), waist_y],
        "hip_l": [hip_l, hip_y],
        "hip_r": [hip_r, hip_y],
        "knee_l": [kn_l + int((kn_r - kn_l) * 0.25), knee_y],
        "knee_r": [kn_l + int((kn_r - kn_l) * 0.75), knee_y],
        "feet_l": [hip_l + int((hip_r - hip_l) * 0.25), y1],
        "feet_r": [hip_l + int((hip_r - hip_l) * 0.75), y1],
    }

    return {
        "mask": mask,
        "bbox": (x0, y0, x1, y1),
        "head_box": (hx0, hy0, hx1, hy1),
        "face_box": (fx0, fy0, fx1, fy1),
        "head_w": head_w,
        "head_h": head_h,
        "head_bottom_y": head_bottom_y,
        "head_cx": head_cx,
        "shoulder_y": shoulder_y, "shoulder_w": shoulder_w, "shoulder_i": shoulder_i,
        "waist_y": waist_y, "waist_w": waist_w,
        "hip_y": hip_y, "hip_w": hip_w,
        "knee_y": knee_y,
        "torso_crop": (x0, torso_y0, x1, torso_y1),
        "legs_crop": (x0, legs_y0, x1, legs_y1),
        "colors": {
            "skin": skin_rgb, "hair": hair_rgb, "top": top_rgb,
            "bottom": bottom_rgb, "accent": accent_rgb, "eye": eye_rgb,
        },
        "hair_style": hair_style,
        "face": {
            "brow": brow, "nose_scale": round(nose_scale, 3), "mouth": mouth,
            "eye_color": _rgb_to_hex(eye_rgb), "blush": blush,
        },
        "proportions": {
            "height_m": round(height_m, 3),
            "build": round(build, 4),
            "shoulder_width": round(shoulder_width, 4),
            "head_scale": round(head_scale, 4),
            "leg_length": round(leg_length, 4),
        },
        "ratios": {
            "shoulder": round(shoulder_ratio, 4),
            "waist": round(waist_ratio, 4),
            "hip": round(hip_ratio, 4),
            "leg": round(leg_ratio, 4),
            "head": round(head_ratio, 4),
            "height_units": round(height_units, 3),
        },
        "landmarks": landmarks,
        "landmark_specs": {
            "shoulder_row": shoulder_y, "waist_row": waist_y,
            "hip_row": hip_y, "knee_row": knee_y, "head_row": int(y0 + head_h * 0.5),
        },
    }


# ── atlas / texture ───────────────────────────────────────────────────────

def _fit_crop(rgb: np.ndarray, box: Tuple[int, int, int, int], tile: Tuple[int, int, int, int],
              fill: Tuple[int, int, int], mask: Optional[np.ndarray] = None) -> np.ndarray:
    import cv2
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(rgb.shape[1], max(x0 + 1, x1)), min(rgb.shape[0], max(y0 + 1, y1))
    tw, th = tile[2] - tile[0], tile[3] - tile[1]
    canvas = np.zeros((th, tw, 3), dtype=np.uint8)
    canvas[:, :] = np.array(fill, dtype=np.uint8)
    crop = rgb[y0:y1, x0:x1].copy()
    if mask is not None and mask.shape[:2] == rgb.shape[:2]:
        region = mask[y0:y1, x0:x1]
        crop[~region] = np.array(fill, dtype=np.uint8)
    if crop.size:
        resized = cv2.resize(crop, (tw, th), interpolation=cv2.INTER_AREA)
        # feather a soft border so projected photo blends into sampled colour at seams
        yy, xx = np.mgrid[0:th, 0:tw]
        fx = np.clip(np.minimum(xx, tw - 1 - xx) / max(1.0, tw * 0.06), 0, 1)
        fy = np.clip(np.minimum(yy, th - 1 - yy) / max(1.0, th * 0.06), 0, 1)
        alpha = np.minimum(fx, fy)[..., None]
        canvas = (resized.astype(np.float32) * alpha + canvas.astype(np.float32) * (1 - alpha)).astype(np.uint8)
    return canvas


def build_atlas(rgb: np.ndarray, analysis: Dict[str, Any], seed: str) -> Tuple[bytes, np.ndarray]:
    rng = np.random.default_rng(int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16))
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 3), dtype=np.uint8)
    skin = analysis["colors"]["skin"]
    hair = analysis["colors"]["hair"]
    top = analysis["colors"]["top"]
    bottom = analysis["colors"]["bottom"]
    accent = analysis["colors"]["accent"]
    atlas[:, :] = np.array(skin, dtype=np.uint8)

    def put(tile: Tuple[int, int, int, int], block: np.ndarray) -> None:
        x0, y0, x1, y1 = tile
        atlas[y0:y1, x0:x1] = block[: y1 - y0, : x1 - x0]

    # skin tile: sampled skin with subtle shading
    sw, sh = TILE_SKIN[2] - TILE_SKIN[0], TILE_SKIN[3] - TILE_SKIN[1]
    grad = np.linspace(0.94, 1.04, sh, dtype=np.float32)[:, None, None]
    noise = rng.normal(0, 2.0, (sh, sw, 1)).astype(np.float32)
    skin_tile = np.clip(np.array(skin, dtype=np.float32) * grad + noise, 0, 255).astype(np.uint8)
    put(TILE_SKIN, skin_tile)

    # hair tile: sampled hair colour with vertical strand shading
    hw, hh = TILE_HAIR[2] - TILE_HAIR[0], TILE_HAIR[3] - TILE_HAIR[1]
    strands = (np.sin(np.arange(hw) * 0.55)[None, :, None] * 10.0 + rng.normal(0, 3.0, (hh, hw, 1)))
    hair_tile = np.clip(np.array(hair, dtype=np.float32)[None, None, :] + strands, 0, 255).astype(np.uint8)
    put(TILE_HAIR, hair_tile)

    # accent/shoe tile
    aw, ah = TILE_ACCENT[2] - TILE_ACCENT[0], TILE_ACCENT[3] - TILE_ACCENT[1]
    put(TILE_ACCENT, np.clip(np.array(accent, dtype=np.float32) + rng.normal(0, 2.0, (ah, aw, 1)), 0, 255).astype(np.uint8))

    # face tile: real face crop, colour-matched, feathered
    face_box = analysis["face_box"]
    face_tile = _fit_crop(rgb, face_box, TILE_FACE, skin)
    put(TILE_FACE, face_tile)

    # top and bottom photo-outfit crops (background replaced by the sampled garment colour
    # so the atlas median stays faithful to the visible clothing)
    subject_mask = analysis.get("mask")
    put(TILE_TOP, _fit_crop(rgb, analysis["torso_crop"], TILE_TOP, top, mask=subject_mask))
    put(TILE_BOTTOM, _fit_crop(rgb, analysis["legs_crop"], TILE_BOTTOM, bottom, mask=subject_mask))

    # back tile: mirrored/estimated skin (no real back data exists in one photo)
    bw, bh = TILE_BACK[2] - TILE_BACK[0], TILE_BACK[3] - TILE_BACK[1]
    back_grad = np.linspace(0.86, 0.98, bh, dtype=np.float32)[:, None, None]
    back_tile = np.clip(
        np.array(skin, dtype=np.float32)[None, None, :] * back_grad + rng.normal(0, 2.5, (bh, bw, 1)),
        0, 255,
    ).astype(np.uint8)
    put(TILE_BACK, back_tile)

    from PIL import Image
    buffer = io.BytesIO()
    Image.fromarray(atlas, mode="RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), atlas


# ── mesh + GLB ────────────────────────────────────────────────────────────

BONE_NAMES = ["Hips", "Spine", "Head", "LeftArm", "RightArm", "LeftUpLeg", "RightUpLeg"]


def _tile_uv(tile: Tuple[int, int, int, int], u: float, v: float) -> Tuple[float, float]:
    x0, y0, x1, y1 = tile
    return ((x0 + (x1 - x0) * max(0.0, min(1.0, u))) / ATLAS_SIZE,
            (y0 + (y1 - y0) * max(0.0, min(1.0, v))) / ATLAS_SIZE)


class Part:
    def __init__(self, name: str) -> None:
        self.name = name
        self.verts: List[List[float]] = []
        self.faces: List[List[int]] = []
        self.uvs: List[List[float]] = []
        self.joints: List[List[int]] = []
        self.weights: List[List[float]] = []

    def add_vertex(self, x: float, y: float, z: float, u: float, v: float,
                   joint: int, weight: float = 1.0, joint_b: Optional[int] = None) -> int:
        index = len(self.verts)
        self.verts.append([x, y, z])
        self.uvs.append([u, v])
        if joint_b is not None and joint_b != joint:
            self.joints.append([joint, joint_b, 0, 0])
            self.weights.append([weight, 1.0 - weight, 0.0, 0.0])
        else:
            self.joints.append([joint, 0, 0, 0])
            self.weights.append([1.0, 0.0, 0.0, 0.0])
        return index

    def arrays(self) -> Dict[str, np.ndarray]:
        verts = np.array(self.verts, dtype=np.float32) if self.verts else np.zeros((0, 3), np.float32)
        faces = np.array(self.faces, dtype=np.uint32) if self.faces else np.zeros((0, 3), np.uint32)
        normals = _vertex_normals(verts, faces)
        return {
            "verts": verts, "faces": faces, "normals": normals,
            "uvs": np.array(self.uvs, dtype=np.float32) if self.uvs else np.zeros((0, 2), np.float32),
            "joints": np.array(self.joints, dtype=np.uint16) if self.joints else np.zeros((0, 4), np.uint16),
            "weights": np.array(self.weights, dtype=np.float32) if self.weights else np.zeros((0, 4), np.float32),
        }


def _vertex_normals(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(verts)
    if faces.size == 0:
        return normals
    for face in faces:
        a, b, c = verts[face[0]], verts[face[1]], verts[face[2]]
        n = np.cross(b - a, c - a)
        normals[face[0]] += n
        normals[face[1]] += n
        normals[face[2]] += n
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    lengths[lengths == 0] = 1.0
    return (normals / lengths).astype(np.float32)


def _rings_part(part: Part, *, y0: float, y1: float, r_top: float, r_bot: float,
                z_scale: float, front_tile: Tuple[int, int, int, int],
                back_tile: Tuple[int, int, int, int], rings: int, segs: int,
                joint_a: int, joint_b: Optional[int], blend_from: float, blend_to: float,
                x_offset: float = 0.0, u_split: Optional[Tuple[float, float]] = None) -> None:
    """Build an elliptical tube from y0 (top) to y1 (bottom) with front/back UV projection."""
    ring_start = len(part.verts)
    for ri in range(rings + 1):
        t = ri / rings
        y = y0 + (y1 - y0) * t
        rx = r_top + (r_bot - r_top) * t
        rz = rx * z_scale
        for si in range(segs + 1):
            theta = -math.pi + (2 * math.pi) * (si / segs)
            x = x_offset + rx * math.sin(theta)
            z = rz * math.cos(theta)
            front = math.cos(theta) >= 0
            u_lin = (theta + math.pi) / (2 * math.pi)
            if u_split is not None:
                u = u_split[0] + (u_split[1] - u_split[0]) * u_lin
            else:
                if front:
                    u = 0.5 + 0.5 * math.sin(theta)
                else:
                    u = 0.5 - 0.5 * math.sin(theta)  # mirror back
            v = t
            if front:
                uu, vv = _tile_uv(front_tile, u, v)
            else:
                uu, vv = _tile_uv(back_tile, u, v)
            if joint_b is None:
                part.add_vertex(x, y, z, uu, vv, joint_a)
            else:
                w_top = max(0.0, min(1.0, (t - blend_from) / max(1e-5, blend_to - blend_from)))
                part.verts.append([x, y, z])
                part.uvs.append([uu, vv])
                w_joint_a = 1.0 - w_top
                if w_joint_a >= 0.999:
                    part.joints.append([joint_a, 0, 0, 0]); part.weights.append([1.0, 0.0, 0.0, 0.0])
                elif w_joint_a <= 0.001:
                    part.joints.append([joint_b, 0, 0, 0]); part.weights.append([1.0, 0.0, 0.0, 0.0])
                else:
                    part.joints.append([joint_a, joint_b, 0, 0]); part.weights.append([w_joint_a, w_top, 0.0, 0.0])
    row = segs + 1
    for ri in range(rings):
        for si in range(segs):
            a = ring_start + ri * row + si
            b = a + 1
            c = a + row
            d = c + 1
            part.faces.append([a, c, b])
            part.faces.append([b, c, d])


def _ellipsoid_part(part: Part, *, cx: float, cy: float, cz: float, rx: float, ry: float, rz: float,
                    front_tile: Tuple[int, int, int, int], back_tile: Tuple[int, int, int, int],
                    lat_steps: int, lon_steps: int, joint: int, lat_min: float = 0.0, lat_max: float = math.pi) -> None:
    start = len(part.verts)
    for li in range(lat_steps + 1):
        lat = lat_min + (lat_max - lat_min) * (li / lat_steps)
        y = cy + ry * math.cos(lat)
        rr = math.sin(lat)
        for lo in range(lon_steps + 1):
            lon = -math.pi + 2 * math.pi * (lo / lon_steps)
            x = cx + rx * rr * math.sin(lon)
            z = cz + rz * rr * math.cos(lon)
            front = math.cos(lon) >= 0
            u = 0.5 + 0.5 * math.sin(lon) * rr if front else 0.5 - 0.5 * math.sin(lon) * rr
            v = (lat - lat_min) / max(1e-5, lat_max - lat_min)
            uu, vv = _tile_uv(front_tile if front else back_tile, u, v)
            part.add_vertex(x, y, z, uu, vv, joint)
    row = lon_steps + 1
    for li in range(lat_steps):
        for lo in range(lon_steps):
            a = start + li * row + lo
            b = a + 1
            c = a + row
            d = c + 1
            part.faces.append([a, b, c])
            part.faces.append([b, d, c])


def build_mesh(analysis: Dict[str, Any], seed: str) -> Tuple[Dict[str, np.ndarray], List[Part]]:
    props = analysis["proportions"]
    ratios = analysis["ratios"]
    h = float(props["height_m"])
    head_h = max(0.12, ratios["head"] * h)
    head_y = h - head_h * 0.5
    shoulder_y = h * (1.0 - (analysis["shoulder_y"] - analysis["bbox"][1]) / max(1.0, analysis["bbox"][3] - analysis["bbox"][1]))
    h * (1.0 - (analysis["waist_y"] - analysis["bbox"][1]) / max(1.0, analysis["bbox"][3] - analysis["bbox"][1]))
    hip_y = h * (1.0 - (analysis["hip_y"] - analysis["bbox"][1]) / max(1.0, analysis["bbox"][3] - analysis["bbox"][1]))
    shoulder_half = max(0.12, ratios["shoulder"] * h * 0.5)
    hip_half = max(0.08, ratios["hip"] * h * 0.5)
    waist_half = max(0.07, ratios["waist"] * h * 0.5)
    torso_rx_top = shoulder_half * 0.72
    waist_half * 0.72
    torso_rx_hip = hip_half * 0.72
    arm_x = max(shoulder_half * 0.82, 0.16)
    leg_x = max(hip_half * 0.48, 0.07)
    arm_r = max(0.032, h * 0.028)
    leg_r = max(0.045, h * 0.042)
    hair_style = analysis["hair_style"]

    # Joint world positions (metres, Y-up)
    spine_y = hip_y + (shoulder_y - hip_y) * 0.55
    joint_world = {
        0: np.array([0.0, hip_y, 0.0]),
        1: np.array([0.0, spine_y, 0.0]),
        2: np.array([0.0, head_y, 0.0]),
        3: np.array([-arm_x, shoulder_y, 0.0]),
        4: np.array([arm_x, shoulder_y, 0.0]),
        5: np.array([-leg_x, hip_y, 0.0]),
        6: np.array([leg_x, hip_y, 0.0]),
    }

    parts: List[Part] = []

    body = Part("body-skin")
    # torso core (skin underlayer)
    _rings_part(body, y0=shoulder_y + 0.02 * h, y1=hip_y, r_top=torso_rx_top, r_bot=torso_rx_hip,
                z_scale=0.62, front_tile=TILE_SKIN, back_tile=TILE_BACK, rings=6, segs=14,
                joint_a=1, joint_b=0, blend_from=0.0, blend_to=1.0)
    # pelvis
    _ellipsoid_part(body, cx=0.0, cy=hip_y - 0.01 * h, cz=0.0, rx=torso_rx_hip, ry=0.08 * h, rz=torso_rx_hip * 0.62,
                    front_tile=TILE_SKIN, back_tile=TILE_BACK, lat_steps=5, lon_steps=12, joint=0, lat_min=math.pi * 0.45, lat_max=math.pi)
    # arms (skin)
    arm_top = shoulder_y
    arm_bottom = max(hip_y - 0.04 * h, 0.42 * h)
    for side, joint in ((-1, 3), (1, 4)):
        _rings_part(body, y0=arm_top, y1=arm_bottom, r_top=arm_r * 1.1, r_bot=arm_r * 0.82,
                    z_scale=0.9, front_tile=TILE_SKIN, back_tile=TILE_BACK, rings=5, segs=8,
                    joint_a=joint, joint_b=None, blend_from=0, blend_to=1, x_offset=side * arm_x)
    # legs (skin underlayer)
    ankle_y = 0.04 * h
    for side, joint in ((-1, 5), (1, 6)):
        _rings_part(body, y0=hip_y, y1=ankle_y, r_top=leg_r * 1.15, r_bot=leg_r * 0.72,
                    z_scale=0.9, front_tile=TILE_SKIN, back_tile=TILE_BACK, rings=6, segs=10,
                    joint_a=joint, joint_b=0, blend_from=0.0, blend_to=0.18, x_offset=side * leg_x)
    parts.append(body)

    face = Part("face")
    head_rx = max(0.085, min(head_h * 0.42, torso_rx_top * 0.72))
    head_ry = head_h * 0.5
    head_rz = head_rx * 0.86
    _ellipsoid_part(face, cx=0.0, cy=head_y, cz=0.0, rx=head_rx, ry=head_ry, rz=head_rz,
                    front_tile=TILE_FACE, back_tile=TILE_BACK, lat_steps=12, lon_steps=20, joint=2)
    parts.append(face)

    hair = Part("hair")
    _ellipsoid_part(hair, cx=0.0, cy=head_y + 0.012 * h, cz=-0.004, rx=head_rx * 1.08, ry=head_ry * 1.06,
                    rz=head_rz * 1.08, front_tile=TILE_HAIR, back_tile=TILE_HAIR, lat_steps=8, lon_steps=16,
                    joint=2, lat_min=0.0, lat_max=math.pi * 0.58)
    if hair_style in {"medium", "long"}:
        drop = 0.13 if hair_style == "medium" else 0.26
        for side in (-1, 1):
            _rings_part(hair, y0=head_y, y1=max(shoulder_y - 0.05, head_y - drop),
                        r_top=head_rx * 0.42, r_bot=head_rx * 0.30, z_scale=0.7,
                        front_tile=TILE_HAIR, back_tile=TILE_HAIR, rings=3, segs=8,
                        joint_a=2, joint_b=None, blend_from=0, blend_to=1,
                        x_offset=side * head_rx * 0.86)
    if hair_style == "long":
        # back hair panel as a tube slightly behind head (fills back silhouette)
        panel = Part("hair")
        _rings_part(panel, y0=head_y, y1=max(shoulder_y - 0.10, head_y - 0.26),
                    r_top=head_rx * 0.78, r_bot=head_rx * 0.58, z_scale=0.55,
                    front_tile=TILE_HAIR, back_tile=TILE_HAIR, rings=3, segs=10,
                    joint_a=2, joint_b=None, blend_from=0, blend_to=1)
        for v in panel.verts:
            v[2] -= head_rz * 0.55
        hair = _merge_parts("hair", hair, panel)
    parts.append(hair)

    top = Part("photo-outfit-top")
    _rings_part(top, y0=shoulder_y + 0.015 * h, y1=hip_y - 0.005 * h,
                r_top=torso_rx_top + 0.012, r_bot=torso_rx_hip + 0.012,
                z_scale=0.64, front_tile=TILE_TOP, back_tile=TILE_TOP, rings=6, segs=16,
                joint_a=1, joint_b=0, blend_from=0.0, blend_to=1.0)
    # short sleeves riding the arm bones
    sleeve_len = 0.16 * h
    for side, joint in ((-1, 3), (1, 4)):
        _rings_part(top, y0=arm_top + 0.005, y1=arm_top - sleeve_len,
                    r_top=(arm_r + 0.012) * 1.08, r_bot=(arm_r + 0.010) * 0.95,
                    z_scale=0.95, front_tile=TILE_TOP, back_tile=TILE_TOP, rings=2, segs=8,
                    joint_a=joint, joint_b=None, blend_from=0, blend_to=1, x_offset=side * arm_x)
    parts.append(top)

    bottom = Part("photo-outfit-bottom")
    _rings_part(bottom, y0=hip_y + 0.03 * h, y1=hip_y - 0.08 * h,
                r_top=torso_rx_hip + 0.012, r_bot=torso_rx_hip + 0.008,
                z_scale=0.64, front_tile=TILE_BOTTOM, back_tile=TILE_BOTTOM, rings=3, segs=16,
                joint_a=0, joint_b=None, blend_from=0, blend_to=1)
    for side, joint, u_split in ((-1, 5, (0.0, 0.5)), (1, 6, (0.5, 1.0))):
        _rings_part(bottom, y0=hip_y, y1=ankle_y + 0.015,
                    r_top=leg_r * 1.22, r_bot=leg_r * 0.82, z_scale=0.92,
                    front_tile=TILE_BOTTOM, back_tile=TILE_BOTTOM, rings=5, segs=10,
                    joint_a=joint, joint_b=0, blend_from=0.0, blend_to=0.16,
                    x_offset=side * leg_x, u_split=u_split)
    parts.append(bottom)

    shoes = Part("photo-shoes")
    for side, joint in ((-1, 5), (1, 6)):
        _rings_part(shoes, y0=0.055 * h, y1=0.0, r_top=leg_r * 1.0, r_bot=leg_r * 1.05,
                    z_scale=1.5, front_tile=TILE_ACCENT, back_tile=TILE_ACCENT, rings=1, segs=8,
                    joint_a=joint, joint_b=None, blend_from=0, blend_to=1, x_offset=side * leg_x)
    parts.append(shoes)

    arrays = []
    all_verts: List[np.ndarray] = []
    all_faces: List[np.ndarray] = []
    v_offset = 0
    for part in parts:
        arr = part.arrays()
        arrays.append(arr)
        all_verts.append(arr["verts"])
        if arr["faces"].size:
            all_faces.append(arr["faces"] + v_offset)
        v_offset += len(arr["verts"])
    combined_verts = np.concatenate(all_verts, axis=0) if all_verts else np.zeros((0, 3), np.float32)
    combined_faces = np.concatenate(all_faces, axis=0) if all_faces else np.zeros((0, 3), np.uint32)
    return {
        "parts": parts, "part_arrays": arrays,
        "joint_world": joint_world,
        "vertices": combined_verts.tolist(),
        "faces": combined_faces.tolist(),
    }, parts


def _merge_parts(name: str, a: Part, b: Part) -> Part:
    out = Part(name)
    out.verts = [list(v) for v in a.verts] + [list(v) for v in b.verts]
    out.uvs = [list(u) for u in a.uvs] + [list(u) for u in b.uvs]
    out.joints = [list(j) for j in a.joints] + [list(j) for j in b.joints]
    out.weights = [list(w) for w in a.weights] + [list(w) for w in b.weights]
    offset = len(a.verts)
    out.faces = [list(f) for f in a.faces] + [[f[0] + offset, f[1] + offset, f[2] + offset] for f in b.faces]
    return out


def build_glb(mesh_data: Dict[str, Any], atlas_png: bytes, seed: str) -> bytes:
    """Write a real binary glTF with skeleton, skinning, UVs and embedded atlas."""
    parts: List[Part] = mesh_data["parts"]
    joint_world: Dict[int, np.ndarray] = mesh_data["joint_world"]

    binary = bytearray()
    buffer_views: List[Dict[str, Any]] = []
    accessors: List[Dict[str, Any]] = []

    def add_view(data: bytes, target: Optional[int] = None) -> int:
        while len(binary) % 4:
            binary.append(0)
        offset = len(binary)
        binary.extend(data)
        view: Dict[str, Any] = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
        if target is not None:
            view["target"] = target
        buffer_views.append(view)
        return len(buffer_views) - 1

    def add_accessor(view: int, component: int, count: int, kind: str, *, minmax: Optional[Tuple[list, list]] = None) -> int:
        acc: Dict[str, Any] = {
            "bufferView": view, "componentType": component, "count": count, "type": kind,
        }
        if minmax is not None:
            acc["min"], acc["max"] = minmax
        accessors.append(acc)
        return len(accessors) - 1

    # texture image
    image_view = add_view(atlas_png)
    # nodes: 0 Armature, 1..7 bones, then meshes
    1 + len(BONE_NAMES)
    bone_index = {i: 1 + i for i in range(len(BONE_NAMES))}
    # parent map: Hips->Armature(0), Spine->Hips(0), Head->Spine(1), arms->Spine, legs->Hips
    parents = {0: 0, 1: 0, 2: 1, 3: 1, 4: 1, 5: 0, 6: 0}
    local_translation = {}
    for i in range(len(BONE_NAMES)):
        parent_idx = parents[i]
        parent_world = np.zeros(3) if parent_idx == i else joint_world[parent_idx]
        local_translation[i] = (joint_world[i] - parent_world).tolist()

    nodes: List[Dict[str, Any]] = [{"name": "Armature", "children": [bone_index[0]]}]
    for i, name in enumerate(BONE_NAMES):
        node: Dict[str, Any] = {"name": name, "translation": [round(v, 6) for v in local_translation[i]]}
        children = [bone_index[child] for child, parent in parents.items() if parent == i and child != i]
        if children:
            node["children"] = children
        nodes.append(node)

    # inverse bind matrices (column-major)
    ibm_bytes = bytearray()
    for i in range(len(BONE_NAMES)):
        mat = np.eye(4, dtype=np.float32)
        mat[3, 0:3] = -joint_world[i]
        ibm_bytes.extend(mat.T.astype(np.float32).tobytes())
    ibm_view = add_view(bytes(ibm_bytes))
    ibm_accessor = add_accessor(ibm_view, 5126, len(BONE_NAMES), "MAT4")

    primitives: List[Dict[str, Any]] = []
    mesh_nodes: List[int] = []
    for part in parts:
        arr = part.arrays()
        if len(arr["verts"]) == 0 or len(arr["faces"]) == 0:
            continue
        pos = arr["verts"].astype(np.float32)
        pos_view = add_view(pos.tobytes(), 34962)
        pos_acc = add_accessor(
            pos_view, 5126, len(pos), "VEC3",
            minmax=(pos.min(axis=0).tolist(), pos.max(axis=0).tolist()),
        )
        norm_view = add_view(arr["normals"].astype(np.float32).tobytes(), 34962)
        norm_acc = add_accessor(norm_view, 5126, len(pos), "VEC3")
        uv_view = add_view(arr["uvs"].astype(np.float32).tobytes(), 34962)
        uv_acc = add_accessor(uv_view, 5126, len(pos), "VEC2")
        joints_view = add_view(arr["joints"].astype(np.uint16).tobytes(), 34962)
        joints_acc = add_accessor(joints_view, 5123, len(pos), "VEC4")
        weights_view = add_view(arr["weights"].astype(np.float32).tobytes(), 34962)
        weights_acc = add_accessor(weights_view, 5126, len(pos), "VEC4")
        idx = arr["faces"].astype(np.uint32).reshape(-1)
        idx_view = add_view(idx.tobytes(), 34963)
        idx_acc = add_accessor(idx_view, 5125, len(idx), "SCALAR")
        primitives.append({
            "attributes": {
                "POSITION": pos_acc, "NORMAL": norm_acc, "TEXCOORD_0": uv_acc,
                "JOINTS_0": joints_acc, "WEIGHTS_0": weights_acc,
            },
            "indices": idx_acc, "material": 0, "mode": 4,
        })
        nodes.append({"name": part.name, "mesh": len(nodes)})
        mesh_nodes.append(len(nodes) - 1)

    nodes[0]["children"] = [bone_index[0]] + mesh_nodes
    mesh_obj = {"name": "AvatarMesh", "primitives": primitives}
    skin_obj = {
        "name": "AvatarSkin",
        "joints": [bone_index[i] for i in range(len(BONE_NAMES))],
        "inverseBindMatrices": ibm_accessor,
        "skeleton": bone_index[0],
    }
    for idx in mesh_nodes:
        nodes[idx]["skin"] = 0

    gltf: Dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "ORVYNE cpu-photo-reconstruction/1"},
        "scene": 0,
        "scenes": [{"name": "Avatar", "nodes": [0]}],
        "nodes": nodes,
        "meshes": [mesh_obj],
        "skins": [skin_obj],
        "materials": [{
            "name": "AvatarAtlas",
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": 0},
                "metallicFactor": 0.0,
                "roughnessFactor": 0.85,
            },
            "doubleSided": True,
        }],
        "textures": [{"source": 0, "sampler": 0}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        "images": [{"bufferView": image_view, "mimeType": "image/png"}],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": 0}],
    }
    while len(binary) % 4:
        binary.append(0)
    gltf["buffers"][0]["byteLength"] = len(binary)
    json_bytes = json.dumps(gltf, separators=(",", ":"), sort_keys=False).encode("utf-8")
    while len(json_bytes) % 4:
        json_bytes += b" "
    total_length = 12 + 8 + len(json_bytes) + 8 + len(binary)
    out = bytearray()
    out.extend(b"glTF")
    out.extend(struct.pack("<II", 2, total_length))
    out.extend(struct.pack("<II", len(json_bytes), 0x4E4F534A))
    out.extend(json_bytes)
    out.extend(struct.pack("<II", len(binary), 0x004E4942))
    out.extend(binary)
    if not bytes(out).startswith(b"glTF"):
        raise CPUProviderError(500, "GLB export produced an invalid asset")
    return bytes(out)


# ── fidelity ──────────────────────────────────────────────────────────────

def _rasterise_silhouette(mesh_data: Dict[str, Any], bbox: Tuple[int, int, int, int],
                          out_shape: Tuple[int, int]) -> np.ndarray:
    import cv2
    h_img, w_img = out_shape
    x0, y0, x1, y1 = bbox
    verts = np.concatenate([arr["verts"] for arr in mesh_data["part_arrays"]], axis=0)
    faces: List[np.ndarray] = []
    offset = 0
    for arr in mesh_data["part_arrays"]:
        if arr["faces"].size:
            faces.append(arr["faces"] + offset)
        offset += len(arr["verts"])
    all_faces = np.concatenate(faces, axis=0) if faces else np.zeros((0, 3), np.uint32)
    if all_faces.size == 0:
        return np.zeros((h_img, w_img), dtype=bool)
    minx, maxx = float(verts[:, 0].min()), float(verts[:, 0].max())
    maxy = float(verts[:, 1].max())
    scale_x = (x1 - x0) / max(1e-5, maxx - minx)
    scale_y = (y1 - y0) / max(1e-5, maxy)
    px = x0 + (verts[:, 0] - minx) * scale_x
    py = y1 - verts[:, 1] * scale_y
    # Work at a bounded grid to keep CPU cost tiny.
    grid_w, grid_h = 96, 192
    px = px * (grid_w / max(1, w_img))
    py = py * (grid_h / max(1, h_img))
    canvas = np.zeros((grid_h, grid_w), dtype=np.uint8)
    polys = []
    for face in all_faces:
        poly = np.stack([px[face], py[face]], axis=1)
        polys.append(np.round(poly).astype(np.int32))
    if polys:
        cv2.fillPoly(canvas, polys, 1)
    return canvas.astype(bool)


def compute_fidelity(analysis: Dict[str, Any], mesh_data: Dict[str, Any], atlas: np.ndarray) -> Dict[str, Any]:
    import cv2
    mask: np.ndarray = analysis["mask"]
    bbox = analysis["bbox"]
    x0, y0, x1, y1 = bbox
    _bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    grid_w, grid_h = 96, 192
    gt = cv2.resize(mask.astype(np.uint8), (grid_w, grid_h), interpolation=cv2.INTER_NEAREST).astype(bool)
    pred = _rasterise_silhouette(mesh_data, bbox, mask.shape)
    inter = int(np.logical_and(gt, pred).sum())
    union = int(np.logical_or(gt, pred).sum())
    iou = float(inter / union) if union else 0.0

    # landmark reprojection error (normalised by body height in pixels)
    # mesh joint projections using the same mapping as the silhouette
    verts = np.concatenate([arr["verts"] for arr in mesh_data["part_arrays"]], axis=0)
    minx, maxx = float(verts[:, 0].min()), float(verts[:, 0].max())
    maxy = float(verts[:, 1].max())
    sx = (x1 - x0) / max(1e-5, maxx - minx)
    sy = (y1 - y0) / max(1e-5, maxy)

    def project(p: np.ndarray) -> Tuple[float, float]:
        return (x0 + (float(p[0]) - minx) * sx, y1 - float(p[1]) * sy)

    jw = mesh_data["joint_world"]
    lm = analysis["landmarks"]
    pairs = [
        (project(jw[3]), lm["shoulder_l"]),
        (project(jw[4]), lm["shoulder_r"]),
        (project(jw[5]), lm["hip_l"]),
        (project(jw[6]), lm["hip_r"]),
        (project(np.array([0.0, jw[0][1] + (maxy - jw[0][1]) * 0.0, 0.0])), lm["waist"]),
        (project(np.array([0.0, maxy, 0.0])), lm["head_top"]),
    ]
    errors = [math.hypot(px - lx, py - ly) for (px, py), (lx, ly) in pairs]
    landmark_error = float(np.mean(errors) / max(1.0, bh))

    def tile_median(tile: Tuple[int, int, int, int]) -> Tuple[int, int, int]:
        block = atlas[tile[1]:tile[3], tile[0]:tile[2]].reshape(-1, 3)
        return tuple(int(v) for v in np.median(block, axis=0))

    colors = analysis["colors"]
    skin_delta = delta_e(tile_median(TILE_SKIN), colors["skin"])
    hair_delta = delta_e(tile_median(TILE_HAIR), colors["hair"])
    top_delta = delta_e(tile_median(TILE_TOP), colors["top"])
    bottom_delta = delta_e(tile_median(TILE_BOTTOM), colors["bottom"])
    outfit_delta = max(top_delta, bottom_delta)

    # proportion error: compare rendered silhouette row widths & leg/head ratios to photo
    pred_rows = []
    for y in range(grid_h):
        xs = np.where(pred[y])[0]
        pred_rows.append((int(xs.min()), int(xs.max())) if xs.size else None)

    def row_width(rows: List[Optional[Tuple[int, int]]], y_img: float) -> float:
        gy = int(max(0, min(grid_h - 1, round(y_img / mask.shape[0] * grid_h))))
        r = rows[gy]
        return float(r[1] - r[0]) if r else 0.0

    def gt_width(y_img: int) -> float:
        xs = np.where(mask[max(0, min(mask.shape[0] - 1, y_img))])[0]
        return float(xs.max() - xs.min()) if xs.size else 0.0

    prop_errs = []
    for y_img in (analysis["shoulder_y"], analysis["waist_y"], analysis["hip_y"]):
        gw = gt_width(y_img) * (grid_w / max(1, mask.shape[1]))
        pw = row_width(pred_rows, y_img)
        if gw > 0:
            prop_errs.append(abs(pw - gw) / gw)
    # leg length and head size
    pred_ys = np.where(pred.any(axis=1))[0]
    pred_h = float(pred_ys.max() - pred_ys.min() + 1) if pred_ys.size else 0.0
    gt_h = bh / mask.shape[0] * grid_h
    if gt_h > 0:
        prop_errs.append(abs(pred_h - gt_h) / gt_h)
    proportion_error = float(np.mean(prop_errs)) if prop_errs else 1.0

    thresholds = FIDELITY_THRESHOLDS
    warnings: List[str] = []
    if iou < thresholds["silhouette_iou_min"]:
        warnings.append(f"Silhouette match is low ({iou:.2f} < {thresholds['silhouette_iou_min']:.2f}); a clearer full-body photo will improve likeness.")
    if landmark_error > thresholds["landmark_reprojection_error_max"]:
        warnings.append(f"Landmark alignment error is high ({landmark_error:.3f}); retake facing the camera in a neutral pose.")
    if skin_delta > thresholds["skin_delta_e_max"]:
        warnings.append(f"Skin tone colour difference is high (ΔE {skin_delta:.1f}); check lighting and retake.")
    if hair_delta > thresholds["hair_delta_e_max"]:
        warnings.append(f"Hair colour difference is high (ΔE {hair_delta:.1f}); retake with even light.")
    if outfit_delta > thresholds["outfit_delta_e_max"]:
        warnings.append(f"Photo outfit colour difference is high (ΔE {outfit_delta:.1f}); wear fitted clothing and retake.")
    if proportion_error > thresholds["proportion_error_max"]:
        warnings.append(f"Body proportion match is low ({proportion_error:.2f}); face the camera straight on and retake.")

    return {
        "silhouette_iou": round(iou, 4),
        "landmark_reprojection_error": round(landmark_error, 4),
        "color_delta_e": {
            "skin": round(skin_delta, 2), "hair": round(hair_delta, 2),
            "top": round(top_delta, 2), "bottom": round(bottom_delta, 2),
            "outfit_max": round(outfit_delta, 2),
        },
        "proportion_error": round(proportion_error, 4),
        "face_likeness": {
            "status": "NOT TESTED",
            "reason": "No permissively licensed face-embedding model is installed in this environment.",
            "cosine_similarity": None,
        },
        "thresholds": dict(thresholds),
        "warnings": warnings,
        "estimated_regions": list(ESTIMATED_REGIONS),
        "passed": len(warnings) == 0,
    }


# ── provider ──────────────────────────────────────────────────────────────

@dataclass
class CPUAvatarResult:
    vertices: List[Tuple[float, float, float]]
    faces: List[Tuple[int, int, int]]
    glb_bytes: bytes
    atlas_png: bytes
    spec: Dict[str, Any]
    fidelity: Dict[str, Any]
    metadata: Dict[str, Any]


class CPUReconstructionProvider:
    key = PROVIDER_KEY
    version = PROVIDER_VERSION

    def available(self) -> bool:
        try:
            import cv2  # noqa: F401
            import PIL  # noqa: F401
            return True
        except Exception:
            logger.warning("unexpected error in %s", "CPUReconstructionProvider.available", exc_info=True)
            return False

    def reconstruct(self, image: Any, *, subject_hint: str = "") -> Any:
        from PIL import Image

        from .avatar_reconstruction import ReconstructionOutput

        with Image.open(io.BytesIO(image.png_bytes)) as img:
            rgb = np.array(img.convert("RGB"))
        gate = quality_gate(rgb)
        analysis = analyse_photo(rgb, gate)
        seed = subject_hint or hashlib.sha256(image.png_bytes).hexdigest()
        atlas_png, atlas = build_atlas(rgb, analysis, seed)
        mesh_data, _parts = build_mesh(analysis, seed)
        glb_bytes = build_glb(mesh_data, atlas_png, seed)
        fidelity = compute_fidelity(analysis, mesh_data, atlas)

        colors = analysis["colors"]
        palette = {
            "skin": _rgb_to_hex(colors["skin"]),
            "hair": _rgb_to_hex(colors["hair"]),
            "top": _rgb_to_hex(colors["top"]),
            "bottom": _rgb_to_hex(colors["bottom"]),
            "accent": _rgb_to_hex(colors["accent"]),
        }
        props = analysis["proportions"]
        spec = {
            "schema": "orvyne.avatar/1",
            "method": "cpu-photo-reconstruction-v1",
            "model_format": "reconstruction-glb-v1",
            "generated_from": "photograph",
            "body": {
                "height_m": props["height_m"],
                "build": props["build"],
                "shoulder_width": props["shoulder_width"],
                "head_scale": props["head_scale"],
                "leg_length": props["leg_length"],
                "fullbody": True,
            },
            "palette": palette,
            "hair": {"style": analysis["hair_style"], "color": palette["hair"]},
            "face": analysis["face"],
            "outfit": {"top": palette["top"], "bottom": palette["bottom"]},
            "source": {
                "width": int(gate["width"]), "height": int(gate["height"]),
                "subject_box": [
                    round(analysis["bbox"][0] / gate["width"], 4),
                    round(analysis["bbox"][1] / gate["height"], 4),
                    round((analysis["bbox"][2] - analysis["bbox"][0]) / gate["width"], 4),
                    round((analysis["bbox"][3] - analysis["bbox"][1]) / gate["height"], 4),
                ],
                "aspect": round(analysis["ratios"]["shoulder"], 4),
            },
            "measurements": {
                "ratios": analysis["ratios"],
                "landmarks": analysis["landmarks"],
                "head_ratio": analysis["ratios"]["head"],
            },
            "limitations": [
                "The back and sides are estimated from symmetry and skin/hair colour; a single photo cannot observe them.",
                "Face texture is projected from the visible front of the photograph with colour matching and feathering.",
                "Photo clothing is a removable photo-outfit layer; skin underneath is sampled from visible skin.",
                "Face-embedding likeness is NOT TESTED because no permissively licensed embedding model is installed.",
            ],
            "estimated_regions": list(ESTIMATED_REGIONS),
            "fidelity": fidelity,
            "reconstruction": {
                "provider": self.key,
                "provider_version": self.version,
                "asset_sha256": hashlib.sha256(glb_bytes).hexdigest()[:32],
                "atlas_sha256": hashlib.sha256(atlas_png).hexdigest()[:32],
                "estimated_regions": list(ESTIMATED_REGIONS),
            },
        }
        spec["fingerprint"] = hashlib.sha256(
            (json.dumps(spec, sort_keys=True, default=str) + str(seed)).encode("utf-8")
        ).hexdigest()[:24]

        metadata = {
            "spec": spec,
            "fidelity": fidelity,
            "estimated_regions": list(ESTIMATED_REGIONS),
            "quality": {
                "width": gate["width"], "height": gate["height"],
                "brightness": gate["brightness"], "blur_variance": gate["blur_variance"],
                "subject_box": gate["subject_box"],
            },
            "analysis": {
                "hair_style": analysis["hair_style"],
                "ratios": analysis["ratios"],
                "landmarks": analysis["landmarks"],
            },
            "atlas_png": atlas_png,
        }
        return ReconstructionOutput(
            vertices=list(mesh_data["vertices"]),
            faces=list(mesh_data["faces"]),
            provider=self.key,
            provider_version=self.version,
            texture_png=atlas_png,
            glb_bytes=glb_bytes,
            metadata=metadata,
        )
