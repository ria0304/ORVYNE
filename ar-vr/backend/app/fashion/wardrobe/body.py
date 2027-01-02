"""Body proportions, measurements, presets and fit quality."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ... import database
from ...services import fitting_service
from ..common import FashionSystemError, bounded_float, clamp, clean_text
from .support import _iso

PROPORTION_RANGES: Dict[str, Tuple[float, float]] = {
    "height_cm": (120.0, 230.0),
    "shoulder_width": (0.70, 1.40),
    "torso_length": (0.75, 1.30),
    "arm_length": (0.75, 1.30),
    "leg_length": (0.75, 1.35),
    "waist": (0.65, 1.45),
    "hips": (0.70, 1.55),
    "bust": (0.70, 1.55),
    "build": (0.60, 1.60),
}


BODY_PRESETS: Dict[str, Dict[str, float]] = {
    "petite": {"height_cm": 155.0, "shoulder_width": 0.86, "torso_length": 0.92, "arm_length": 0.9, "leg_length": 0.9, "waist": 0.9, "hips": 0.95, "bust": 0.9, "build": 0.85},
    "athletic": {"height_cm": 172.0, "shoulder_width": 1.18, "torso_length": 1.0, "arm_length": 1.04, "leg_length": 1.05, "waist": 0.9, "hips": 1.0, "bust": 1.05, "build": 1.15},
    "curvy": {"height_cm": 168.0, "shoulder_width": 1.0, "torso_length": 1.0, "arm_length": 1.0, "leg_length": 1.0, "waist": 1.1, "hips": 1.3, "bust": 1.25, "build": 1.3},
    "tall": {"height_cm": 192.0, "shoulder_width": 1.1, "torso_length": 1.08, "arm_length": 1.1, "leg_length": 1.18, "waist": 0.98, "hips": 1.0, "bust": 1.0, "build": 1.0},
    "willow": {"height_cm": 176.0, "shoulder_width": 0.9, "torso_length": 1.05, "arm_length": 1.08, "leg_length": 1.12, "waist": 0.85, "hips": 0.9, "bust": 0.9, "build": 0.75},
    "broad": {"height_cm": 178.0, "shoulder_width": 1.32, "torso_length": 1.02, "arm_length": 1.02, "leg_length": 1.0, "waist": 1.15, "hips": 1.1, "bust": 1.15, "build": 1.4},
}


_BASE_PROPORTIONS = {
    "height_cm": 170.0, "shoulder_width": 1.0, "torso_length": 1.0,
    "arm_length": 1.0, "leg_length": 1.0, "waist": 1.0, "hips": 1.0,
    "bust": 1.0, "build": 1.0,
}


def body_presets() -> List[Dict[str, Any]]:
    return [
        {"name": name, "proportions": dict(values)}
        for name, values in BODY_PRESETS.items()
    ]


def _clean_proportions(raw: Any, base: Dict[str, Any]) -> Dict[str, float]:
    merged = {key: float(base.get(key, _BASE_PROPORTIONS[key])) for key in PROPORTION_RANGES}
    if raw is None:
        return merged
    if not isinstance(raw, dict):
        raise FashionSystemError(422, "proportions must be an object")
    for key, (low, high) in PROPORTION_RANGES.items():
        if key in raw:
            merged[key] = bounded_float(raw[key], merged[key], low, high)
    return merged



# Calibration reference: a 170 cm adult with the shared avatar's neutral body
# proportions (mirrored by the frontend lib/bodyMeasurements.ts). Tape
# measurements are normalised against these height-scaled references and
# mapped through the same body-preset anchors users can select directly.
CALIBRATION_REFERENCE_CM: Dict[str, float] = {
    "height": 170.0,
    "bust": 86.0,
    "waist": 68.0,
    "hip": 92.0,
    "shoulder": 38.0,
    "inseam": 78.0,
}

_MEASUREMENT_ANCHORS: Tuple[Tuple[str, Dict[str, float]], ...] = (
    ("default", {"bust": 1.0, "waist": 1.0, "hips": 1.0, "shoulder_width": 1.0, "build": 1.0, "leg_length": 1.0}),
    ("petite", {"bust": 0.9, "waist": 0.9, "hips": 0.95, "shoulder_width": 0.86, "build": 0.85, "leg_length": 0.9}),
    ("athletic", {"bust": 1.05, "waist": 0.9, "hips": 1.0, "shoulder_width": 1.18, "build": 1.15, "leg_length": 1.05}),
    ("curvy", {"bust": 1.25, "waist": 1.1, "hips": 1.3, "shoulder_width": 1.0, "build": 1.3, "leg_length": 1.0}),
    ("tall", {"bust": 1.0, "waist": 0.98, "hips": 1.0, "shoulder_width": 1.1, "build": 1.0, "leg_length": 1.18}),
    ("willow", {"bust": 0.9, "waist": 0.85, "hips": 0.9, "shoulder_width": 0.9, "build": 0.75, "leg_length": 1.12}),
    ("broad", {"bust": 1.15, "waist": 1.15, "hips": 1.1, "shoulder_width": 1.32, "build": 1.4, "leg_length": 1.0}),
)


def _anchor_torso(anchor: Dict[str, float]) -> Dict[str, float]:
    """Measured circumferences (height-scaled) implied by one anchor."""
    return {
        "bust": anchor["bust"] * (0.85 + 0.15 * anchor["build"]),
        "waist": anchor["waist"],
        "hip": anchor["hips"],
    }


def _measured_torso(measurements: Dict[str, Any], scale: float) -> Dict[str, float]:
    measured: Dict[str, float] = {}
    for key, ref_key in (("bust", "bust"), ("waist", "waist"), ("hip", "hip")):
        raw = measurements.get(key)
        try:
            value = float(raw) if raw is not None else 0.0
        except (TypeError, ValueError):
            value = 0.0
        if value > 0:
            measured[key] = value / (CALIBRATION_REFERENCE_CM[ref_key] * scale)
    return measured


def proportions_from_measurements(
    measurements: Dict[str, Any], base: Optional[Dict[str, Any]] = None
) -> Dict[str, float]:
    """Calibrate body proportions from tape measurements.

    Uses inverse-distance interpolation over the body-preset anchors, so the
    same measurements produce the same proportions whether they were entered
    in the avatar creator (frontend) or saved on the body profile (backend).
    Supplied height updates the height proportion; missing torso values keep
    the base proportions.
    """
    merged = _clean_proportions(base, _BASE_PROPORTIONS)
    if not isinstance(measurements, dict):
        return merged

    def positive(key: str) -> Optional[float]:
        raw = measurements.get(key)
        try:
            value = float(raw) if raw is not None else 0.0
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    height = positive("height_cm")
    if height is not None:
        merged["height_cm"] = clamp(height, *PROPORTION_RANGES["height_cm"])
    scale = merged["height_cm"] / CALIBRATION_REFERENCE_CM["height"]

    measured = _measured_torso(measurements, scale)
    if measured:
        ranked = sorted(
            (
                (
                    math.sqrt(
                        sum((measured[dim] - _anchor_torso(anchor)[dim]) ** 2 for dim in measured)
                    ),
                    anchor,
                )
                for _, anchor in _MEASUREMENT_ANCHORS
            ),
            key=lambda item: item[0],
        )
        if ranked[0][0] < 1e-9:
            blended = dict(ranked[0][1])
        else:
            nearest = ranked[:3]
            weights = [1.0 / (distance * distance + 1e-9) for distance, _ in nearest]
            total = sum(weights)
            blended = {
                key: sum(anchor[key] * weight for (_, anchor), weight in zip(nearest, weights)) / total
                for key in ("bust", "waist", "hips", "shoulder_width", "build", "leg_length")
            }
        for key in ("bust", "waist", "hips", "shoulder_width", "build", "leg_length"):
            merged[key] = clamp(blended[key], *PROPORTION_RANGES[key])

    shoulder = positive("shoulder")
    if shoulder is not None:
        merged["shoulder_width"] = clamp(
            shoulder / (CALIBRATION_REFERENCE_CM["shoulder"] * scale),
            *PROPORTION_RANGES["shoulder_width"],
        )
    inseam = positive("inseam")
    if inseam is not None:
        merged["leg_length"] = clamp(
            inseam / (CALIBRATION_REFERENCE_CM["inseam"] * scale),
            *PROPORTION_RANGES["leg_length"],
        )
    return merged

def derive_measurements(proportions: Dict[str, Any]) -> Dict[str, float]:
    clean = _clean_proportions(proportions, _BASE_PROPORTIONS)
    scale = clean["height_cm"] / 170.0
    bust = clamp(86.0 * clean["bust"] * scale * (0.85 + 0.15 * clean["build"]), 40.0, 220.0)
    waist = clamp(68.0 * clean["waist"] * scale, 40.0, 220.0)
    hip = clamp(92.0 * clean["hips"] * scale, 40.0, 220.0)
    return {
        "height_cm": round(clean["height_cm"], 1),
        "bust": round(bust, 1),
        "waist": round(waist, 1),
        "hip": round(hip, 1),
        "shoulder": round(clamp(38.0 * clean["shoulder_width"] * scale, 25.0, 80.0), 1),
        "inseam": round(clamp(78.0 * clean["leg_length"] * scale, 40.0, 120.0), 1),
        "torso": round(clamp(62.0 * clean["torso_length"] * scale, 35.0, 100.0), 1),
        "arm": round(clamp(60.0 * clean["arm_length"] * scale, 35.0, 100.0), 1),
    }


def classify_shape(measurements: Dict[str, float]) -> str:
    bust = measurements["bust"]
    waist = measurements["waist"]
    hip = measurements["hip"]
    if abs(bust - hip) <= 5 and (bust - waist) >= 18:
        return "hourglass"
    if hip > bust + 5:
        return "pear"
    if bust > hip + 5:
        return "inverted_triangle"
    if waist >= min(bust, hip) - 4:
        return "apple"
    return "rectangle"


def _body_payload(row: database.FashionBodyProfile) -> Dict[str, Any]:
    return {
        "proportions": dict(row.proportions or {}),
        "measurements_cm": dict(row.measurements_cm or {}),
        "shape": row.shape,
        "avatar_type": row.avatar_type,
        "preset": row.preset,
        "version": int(row.version or 1),
        "updated_at": _iso(row.updated_at),
    }


def get_body_profile(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionBodyProfile).filter_by(user_id=user_id).first()
    if row is None:
        proportions = dict(_BASE_PROPORTIONS)
        measurements = derive_measurements(proportions)
        return {
            "proportions": proportions,
            "measurements_cm": measurements,
            "shape": classify_shape(measurements),
            "avatar_type": "human",
            "preset": "default",
            "version": 1,
            "updated_at": None,
        }
    return _body_payload(row)


def update_body_profile(
    db: Session,
    user_id: str,
    *,
    proportions: Any = None,
    measurements_cm: Any = None,
    avatar_type: Any = None,
    preset: Any = None,
) -> Dict[str, Any]:
    row = db.query(database.FashionBodyProfile).filter_by(user_id=user_id).first()
    current = dict(row.proportions or {}) if row is not None else dict(_BASE_PROPORTIONS)
    if preset:
        preset_name = clean_text(preset, 40).lower()
        if preset_name not in BODY_PRESETS:
            raise FashionSystemError(422, f"Unknown body preset: {preset_name}")
        current.update(BODY_PRESETS[preset_name])
    merged = _clean_proportions(proportions, current)
    if isinstance(measurements_cm, dict):
        merged = proportions_from_measurements(measurements_cm, merged)
    measurements = derive_measurements(merged)
    if isinstance(measurements_cm, dict):
        for zone, low, high in (
            ("bust", 40.0, 220.0), ("waist", 40.0, 220.0), ("hip", 40.0, 220.0),
            ("shoulder", 25.0, 80.0), ("inseam", 40.0, 120.0),
        ):
            if zone in measurements_cm:
                measurements[zone] = round(bounded_float(measurements_cm[zone], measurements[zone], low, high), 1)
    shape = classify_shape(measurements)
    if row is None:
        row = database.FashionBodyProfile(user_id=user_id)
        db.add(row)
    row.proportions = merged
    row.measurements_cm = measurements
    row.shape = shape
    if avatar_type:
        row.avatar_type = clean_text(avatar_type, 24) or "human"
    if preset:
        row.preset = clean_text(preset, 40).lower()
    row.version = int(row.version or 0) + 1
    db.commit()
    db.refresh(row)
    return _body_payload(row)


def blend_bodies(first: Any, second: Any, weight: float = 0.5) -> Dict[str, float]:
    """Blend two proportion documents (0 = first, 1 = second)."""
    ratio = clamp(float(weight), 0.0, 1.0)
    a = _clean_proportions(first, _BASE_PROPORTIONS)
    b = _clean_proportions(second, _BASE_PROPORTIONS)
    return {
        key: round(a[key] * (1 - ratio) + b[key] * ratio, 2)
        for key in PROPORTION_RANGES
    }


def fit_quality(
    db: Session,
    user_id: str,
    garment: Any,
    profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not isinstance(garment, dict):
        raise FashionSystemError(422, "garment must be an object")
    body = profile or get_body_profile(db, user_id)
    report = fitting_service.fit_report(
        garment,
        {"measurements_cm": body.get("measurements_cm") or {}},
    )
    verdict_scores = {"tight": 40, "close": 65, "regular": 100, "relaxed": 85, "oversized": 60}
    score = verdict_scores.get(report["verdict"], 70)
    score -= 5 * len(report.get("warnings") or [])
    shoulder_ratio = float((body.get("proportions") or {}).get("shoulder_width", 1.0))
    penetration = "high" if report["verdict"] == "tight" else ("medium" if report["verdict"] == "close" else "low")
    accessory_clip = "low"
    if garment.get("collar") in ("high", "turtleneck") and garment.get("necklace"):
        accessory_clip = "high"
    elif shoulder_ratio > 1.2 and garment.get("category") in ("outerwear", "top"):
        accessory_clip = "medium"
    if garment.get("hat") and garment.get("hair_style"):
        accessory_clip = "medium"
    return {
        "score": max(0, min(100, score)),
        "verdict": report["verdict"],
        "zone_verdicts": report["zone_verdicts"],
        "ease_cm": report["ease_cm"],
        "suggested_size": report["suggested_size"],
        "warnings": list(report.get("warnings") or []),
        "penetration_risk": penetration,
        "accessory_clip_risk": accessory_clip,
        "hair_clip_risk": "medium" if garment.get("hat") else "low",
        "fabric": report.get("fabric") or {},
        "cloth": report.get("cloth") or {},
        "body_shape": body.get("shape"),
        "measurement_source": report["measurements"]["body_source"],
        "physically_accurate": False,
        "note": "Estimate from parametric fitting; cloth movement is simulated by the 3D client.",
    }
