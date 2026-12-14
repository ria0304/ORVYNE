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


def body_measurements_cm(avatar: dict[str, Any] | None) -> dict[str, float]:
    """Estimated bust/waist/hip (cm) from the avatar spec's build signals.

    ``build`` comes from the stored model spec (0.82–1.22); the creator's
    preview ``build_scale`` is accepted too. Both are clamped generously and
    default to a mid build — this estimates fit, it never judges a body.
    """
    spec = avatar if isinstance(avatar, dict) else {}
    body = spec.get("body") if isinstance(spec.get("body"), dict) else {}
    build = _number(spec.get("build", body.get("build")), 1.0)
    if "build_scale" in spec:
        build = _number(spec.get("build_scale"), build)
    build = _clamp(build, 0.75, 1.35)
    return {
        "bust": round(88.0 * build, 1),
        "waist": round(74.0 * build, 1),
        "hip": round(96.0 * build, 1),
    }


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
    body = body_measurements_cm(avatar)
    chart = SIZE_CHART_CM[chosen]
    ease = {zone: round(chart[zone] - body[zone], 1) for zone in ("bust", "waist", "hip")}
    verdict = _verdict(ease["bust"])
    warnings: list[str] = []
    if ease["bust"] < 2.0:
        warnings.append("Less than 2 cm of ease at the bust — it will feel tight and may pull.")
    if ease["waist"] < 1.0 and category in ("top", "dress", "outer"):
        warnings.append("Very little waist ease — sitting and reaching will strain the seams.")
    if ease["bust"] > 20.0:
        warnings.append("A lot of extra cloth at the bust — expect a deliberately oversized silhouette.")
    # Size that best hits the preferred ease band.
    target_ease = EASE_PREFERENCES[pref_key]
    suggested = min(SIZE_CHART_CM, key=lambda s: abs((SIZE_CHART_CM[s]["bust"] - body["bust"]) - target_ease))
    preset = fabric_preset(str(garment.get("fabric") or ""))
    # Cloth ease offset the frontend applies to the garment radius (metres).
    ease_metres = round(_clamp(ease["bust"] / 100.0 * 0.16, -0.02, 0.06), 4)
    return {
        "success": True,
        "source": "local-deterministic",
        "pipeline": "parametric-fitting",
        "physically_accurate_fit": False,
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
        "note": "Parametric fit over your shared avatar (size/ease/fabric behaviour). The live drape is simulated on the avatar in 3D; this is not a photoreal cloth simulation.",
    }
