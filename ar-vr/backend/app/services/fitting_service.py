"""Parametric garment fitting report (Priority 3, TryOn).

Deterministic, body-neutral sizing: the avatar spec (height/build) gives
estimated body circumferences, the garment size chart gives garment
circumferences, and their difference is the wearing ease. The fabric preset
table mirrors the frontend cloth solver presets so the reported drape
behaviour is the behaviour the live 3D cloth actually uses.

Honest scope: this is parametric fitting over the shared avatar — not a
physically accurate cloth simulation and not photoreal. The frontend cloth
relaxation (Verlet + bending + collision + self-collision) does the moving;
this service decides size, ease and fabric behaviour.
"""

from __future__ import annotations

from typing import Any

# Garment bust/waist/hip circumferences (cm) per labelled size.
SIZE_CHART_CM: dict[str, dict[str, float]] = {
    "XS": {"bust": 80.0, "waist": 66.0, "hip": 88.0},
    "S": {"bust": 88.0, "waist": 74.0, "hip": 96.0},
    "M": {"bust": 96.0, "waist": 82.0, "hip": 104.0},
    "L": {"bust": 104.0, "waist": 90.0, "hip": 112.0},
    "XL": {"bust": 114.0, "waist": 100.0, "hip": 122.0},
}

# Preferred ease bands (cm at the bust) per preference label.
EASE_PREFERENCES: dict[str, float] = {
    "close": 4.0,
    "regular": 9.0,
    "relaxed": 15.0,
    "oversized": 22.0,
}

# Fabric behaviour presets — mirrored in frontend `fabricPresetFor`.
FABRIC_PRESETS: dict[str, dict[str, Any]] = {
    "silk": {"label": "fluid, liquid drape", "bendingStiffness": 0.08, "anisotropy": 0.35, "damping": 0.10},
    "satin": {"label": "fluid with body", "bendingStiffness": 0.14, "anisotropy": 0.3, "damping": 0.10},
    "chiffon": {"label": "sheer, floats", "bendingStiffness": 0.05, "anisotropy": 0.2, "damping": 0.16},
    "linen": {"label": "dry, crisp folds", "bendingStiffness": 0.35, "anisotropy": 0.25, "damping": 0.08},
    "cotton": {"label": "soft, casual drape", "bendingStiffness": 0.2, "anisotropy": 0.2, "damping": 0.12},
    "knit": {"label": "stretchy, follows the body", "bendingStiffness": 0.12, "anisotropy": 0.1, "damping": 0.18},
    "velvet": {"label": "heavy, slow fall", "bendingStiffness": 0.3, "anisotropy": 0.15, "damping": 0.14},
    "denim": {"label": "stiff, holds its shape", "bendingStiffness": 0.5, "anisotropy": 0.15, "damping": 0.05},
    "leather": {"label": "rigid, barely drapes", "bendingStiffness": 0.7, "anisotropy": 0.1, "damping": 0.04},
    "wool": {"label": "structured, warm fall", "bendingStiffness": 0.32, "anisotropy": 0.2, "damping": 0.12},
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _number(value: Any, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if number == number and abs(number) != float("inf") else fallback


def _explicit_measurements(source: Any) -> dict[str, float] | None:
    """Pull bust/waist/hip (cm) out of a measurements-shaped dict, if complete."""
    if not isinstance(source, dict):
        return None
    values: dict[str, float] = {}
    for zone in ("bust", "waist", "hip"):
        for key in (f"{zone}_cm", zone):
            if key in source:
                values[zone] = round(_clamp(_number(source.get(key), -1.0), 40.0, 220.0), 1)
                break
    return values if len(values) == 3 and all(v > 0 for v in values.values()) else None


def body_measurements_cm(avatar: dict[str, Any] | None) -> dict[str, float]:
    """Bust/waist/hip (cm) from the avatar's own measurements when present.

    Explicit measurements (``measurements_cm`` on the avatar or its body
    spec) win; otherwise the values are ESTIMATED from the build signals
    (``build`` 0.82–1.22 in the stored model spec, creator ``build_scale``
    accepted too), clamped generously — this estimates fit, it never
    judges a body. Callers learn which source was used via
    ``body_measurements_with_source``.
    """
    spec = avatar if isinstance(avatar, dict) else {}
    body, _source = body_measurements_with_source(spec)
    return body


def body_measurements_with_source(avatar: dict[str, Any] | None) -> tuple[dict[str, float], str]:
    spec = avatar if isinstance(avatar, dict) else {}
    body_spec = spec.get("body") if isinstance(spec.get("body"), dict) else {}
    for candidate in (spec.get("measurements_cm"), body_spec.get("measurements_cm"),
                      spec.get("measurements"), body_spec.get("measurements")):
        explicit = _explicit_measurements(candidate)
        if explicit is not None:
            return explicit, "avatar-measurements"
    build = _number(spec.get("build", body_spec.get("build")), 1.0)
    if "build_scale" in spec:
        build = _number(spec.get("build_scale"), build)
    build = _clamp(build, 0.75, 1.35)
    return {
        "bust": round(88.0 * build, 1),
        "waist": round(74.0 * build, 1),
        "hip": round(96.0 * build, 1),
    }, "build-estimate"


def fabric_preset(fabric: str | None) -> dict[str, Any]:
    key = str(fabric or "").strip().lower()
    for name, preset in FABRIC_PRESETS.items():
        if name in key:
            return {"fabric": name, **preset}
    return {"fabric": "cotton", **FABRIC_PRESETS["cotton"]}


def _verdict(ease_bust_cm: float) -> str:
    if ease_bust_cm < 2.0:
        return "tight"
    if ease_bust_cm < 6.0:
        return "close"
    if ease_bust_cm <= 12.0:
        return "regular"
    if ease_bust_cm <= 18.0:
        return "relaxed"
    return "oversized"


def fit_report(
    garment: dict[str, Any] | None,
    avatar: dict[str, Any] | None = None,
    size: str | None = None,
    ease_pref: str | None = None,
) -> dict[str, Any]:
    garment = garment if isinstance(garment, dict) else {}
    category = str(garment.get("category") or garment.get("slot") or "top").strip().lower() or "top"
    chosen = str(size or garment.get("size") or "M").strip().upper()
    if chosen not in SIZE_CHART_CM:
        chosen = "M"
    pref_key = str(ease_pref or "regular").strip().lower()
    if pref_key not in EASE_PREFERENCES:
        pref_key = "regular"
    body, body_source = body_measurements_with_source(avatar)
    # The garment's own measurements (when the catalogue carries them) beat
    # the generic size chart; the report says which source was used.
    garment_explicit = None
    for candidate in (garment.get("measurements_cm"), garment.get("measurements")):
        garment_explicit = _explicit_measurements(candidate)
        if garment_explicit is not None:
            break
    if garment_explicit is None:
        flat = {zone: garment.get(f"{zone}_cm") for zone in ("bust", "waist", "hip")}
        if all(isinstance(v, (int, float)) for v in flat.values()):
            garment_explicit = _explicit_measurements(flat)
    chart = garment_explicit if garment_explicit is not None else SIZE_CHART_CM[chosen]
    garment_source = "garment-measurements" if garment_explicit is not None else "size-chart"
    ease = {zone: round(chart[zone] - body[zone], 1) for zone in ("bust", "waist", "hip")}
    zone_verdicts = {zone: _verdict(ease[zone]) for zone in ("bust", "waist", "hip")}
    # Fit is judged on the zones the category actually loads: bust for tops,
    # waist+hip for bottoms/skirts. The overall verdict is the worst of those.
    if category in ("bottom", "skirt", "trousers", "jeans"):
        primary_zones = ["waist", "hip"]
    elif category in ("shoes", "footwear"):
        primary_zones = []
    else:
        primary_zones = ["bust", "waist"]
    severity = {"tight": 0, "close": 1, "regular": 2, "relaxed": 3, "oversized": 4}
    verdict = min((zone_verdicts[z] for z in primary_zones), key=lambda v: severity[v], default="regular")
    warnings: list[str] = []
    if ease["bust"] < 2.0 and "bust" in primary_zones:
        warnings.append("Less than 2 cm of ease at the bust — it will feel tight and may pull.")
    if ease["waist"] < 1.0 and category in ("top", "dress", "outer"):
        warnings.append("Very little waist ease — sitting and reaching will strain the seams.")
    if ease["waist"] < 1.0 and category in ("bottom", "skirt", "trousers", "jeans"):
        warnings.append("Less than 1 cm of waist ease — it will dig in when you sit.")
    if ease["hip"] < 2.0 and category in ("bottom", "skirt", "trousers", "jeans"):
        warnings.append("Less than 2 cm of hip ease — expect pulling across the hips.")
    if ease["bust"] > 20.0 and "bust" in primary_zones:
        warnings.append("A lot of extra cloth at the bust — expect a deliberately oversized silhouette.")
    # Size that best hits the preferred ease band on the primary zone.
    target_ease = EASE_PREFERENCES[pref_key]
    primary_zone = primary_zones[0] if primary_zones else "bust"
    suggested = min(SIZE_CHART_CM, key=lambda s: abs((SIZE_CHART_CM[s][primary_zone] - body[primary_zone]) - target_ease))
    preset = fabric_preset(str(garment.get("fabric") or ""))
    # Cloth ease offset the frontend applies to the garment radius (metres),
    # from the primary fit zone rather than always the bust.
    ease_metres = round(_clamp(ease[primary_zone] / 100.0 * 0.16, -0.02, 0.06), 4)
    # Consistency check: verify avatar and garment measurements align
    consistency = _check_measurement_consistency(body, chart, garment_explicit is not None)
    return {
        "success": True,
        "source": "local-deterministic",
        "pipeline": "parametric-fitting",
        "physically_accurate_fit": False,
        "estimate": True,
        "measurements": {"body_source": body_source, "garment_source": garment_source},
        "primary_zones": primary_zones,
        "zone_verdicts": zone_verdicts,
        "category": category,
        "size": chosen,
        "ease_preference": pref_key,
        "body_cm": body,
        "garment_cm": dict(chart),
        "ease_cm": ease,
        "ease_metres": ease_metres,
        "verdict": verdict,
        "suggested_size": suggested,
        "warnings": warnings,
        "fabric": preset,
        "cloth": {
            "bendingStiffness": preset["bendingStiffness"],
            "anisotropy": preset["anisotropy"],
            "damping": preset["damping"],
            "quality": "balanced",
        },
        "sizes": list(SIZE_CHART_CM.keys()),
        "note": "Estimate: parametric fit over your shared avatar (size/ease/fabric behaviour) from the garment's own measurements when available, otherwise the size chart. The live drape is simulated on the avatar in 3D; this is not a photoreal cloth simulation or a measured fitting.",
        "consistency": consistency,
    }


def _check_measurement_consistency(body: dict[str, float], garment_chart: dict[str, float], has_explicit: bool) -> dict[str, Any]:
    """Check consistency between avatar body measurements and garment size chart."""
    differences = {}
    for zone in ("bust", "waist", "hip"):
        diff = round(garment_chart[zone] - body[zone], 1)
        differences[zone] = {
            "diff_cm": diff,
            "status": "ok" if diff >= 0 and diff <= 20 else "warning" if diff > 0 else "tight",
        }
    overall = "consistent" if all(d["status"] == "ok" for d in differences.values()) else "needs_attention"
    return {
        "overall": overall,
        "differences": differences,
        "has_explicit_measurements": has_explicit,
    }
