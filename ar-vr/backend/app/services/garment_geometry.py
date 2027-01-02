"""Category-specific procedural garment geometry for WYA wardrobe records.

WYA stays authoritative for garment records. This module only turns a record's
category, colour and silhouette hints into an identifiable GLB approximation.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, Optional, Tuple

import numpy as np
import trimesh
from trimesh.visual.material import PBRMaterial

PROCEDURAL = "procedural-3d-geometry"
TEMPLATE = "template-based-3d-approximation"
GENUINE = "genuine-source-3d-model"
UNAVAILABLE = "unavailable"

FIDELITY_LABELS = {
    PROCEDURAL: "Procedural 3D geometry",
    TEMPLATE: "Template-based 3D approximation",
    GENUINE: "Genuine source 3D model",
    "image-based-visual-representation": "Image-based visual representation",
    UNAVAILABLE: "Unavailable",
}

KINDS = ("top", "outer", "dress", "bottom", "skirt", "shoes", "bag", "accessory")

_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"(shoe|sneaker|boot|heel|sandal|loafer|flat)", "shoes"),
    (r"(bag|purse|backpack|clutch|tote)", "bag"),
    (r"(necklace|ring|earring|watch|bracelet|jewel|accessor|scarf|belt|hat|cap)", "accessory"),
    (r"(dress|gown|jumpsuit|romper)", "dress"),
    (r"skirt", "skirt"),
    (r"(pant|jean|trouser|chino|short|legging|bottom|jogger)", "bottom"),
    (r"(jacket|coat|blazer|outer|cardigan|hoodie|parka)", "outer"),
    (r"(shirt|t-?shirt|blouse|top|sweater|vest|tee|polo)", "top"),
)

_COLOR_WORDS = {
    "white": (0.95, 0.95, 0.93), "ivory": (0.94, 0.91, 0.82), "cream": (0.94, 0.89, 0.77),
    "beige": (0.85, 0.78, 0.64), "tan": (0.78, 0.64, 0.48), "khaki": (0.72, 0.66, 0.47),
    "brown": (0.48, 0.32, 0.19), "black": (0.14, 0.15, 0.17), "grey": (0.54, 0.56, 0.60),
    "gray": (0.54, 0.56, 0.60), "charcoal": (0.25, 0.27, 0.30), "silver": (0.72, 0.74, 0.77),
    "gold": (0.79, 0.64, 0.15), "red": (0.75, 0.22, 0.17), "burgundy": (0.43, 0.12, 0.18),
    "maroon": (0.43, 0.12, 0.18), "pink": (0.91, 0.54, 0.66), "coral": (0.94, 0.50, 0.44),
    "orange": (0.90, 0.49, 0.13), "mustard": (0.82, 0.64, 0.12), "yellow": (0.90, 0.76, 0.15),
    "green": (0.18, 0.55, 0.34), "olive": (0.42, 0.48, 0.23), "emerald": (0.12, 0.56, 0.37),
    "teal": (0.16, 0.54, 0.54), "blue": (0.23, 0.43, 0.83), "navy": (0.12, 0.18, 0.35),
    "denim": (0.29, 0.44, 0.65), "sky": (0.50, 0.70, 0.90), "purple": (0.49, 0.31, 0.71),
    "lavender": (0.72, 0.64, 0.87), "violet": (0.49, 0.31, 0.71),
}


def garment_kind(category: str = "") -> str:
    import re

    text = (category or "").lower()
    for pattern, kind in _PATTERNS:
        if re.search(pattern, text):
            return kind
    return "top"


def classify_category(category: str = "") -> str:
    import re

    text = (category or "").strip().lower()
    if not text:
        return TEMPLATE
    if any(re.search(pattern, text) for pattern, _ in _PATTERNS):
        return PROCEDURAL
    return TEMPLATE


def color_from_name(value: Any) -> Tuple[float, float, float]:
    if isinstance(value, (list, tuple)) and len(value) == 3:
        try:
            return tuple(max(0.0, min(1.0, float(v))) for v in value)
        except (TypeError, ValueError):
            pass
    text = str(value or "").strip().lower()
    if text.startswith("#") and len(text) == 7:
        try:
            return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))
        except ValueError:
            pass
    for word in text.replace("-", " ").replace("_", " ").split():
        if word in _COLOR_WORDS:
            return _COLOR_WORDS[word]
    return (0.60, 0.64, 0.70)


def source_fingerprint(item: Dict[str, Any]) -> str:
    fields = (
        "item_id", "id", "name", "category", "color", "colour", "fabric",
        "brand", "image_url", "model_url", "glb_url", "wear_count", "price",
    )
    payload = {key: item[key] for key in fields if key in item}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def source_model_url(item: Dict[str, Any]) -> Optional[str]:
    for key in ("model_url", "glb_url", "model3d_url"):
        value = item.get(key)
        if isinstance(value, str) and value.startswith(("http://", "https://", "/")):
            return value
    return None


FABRIC_MATERIALS: Dict[str, Dict[str, float]] = {
    "cotton": {"roughness": 0.75, "sheen": 0.05, "sheenTint": (0.8, 0.8, 0.8)},
    "linen": {"roughness": 0.78, "sheen": 0.03, "sheenTint": (0.9, 0.9, 0.9)},
    "silk": {"roughness": 0.45, "sheen": 0.6, "sheenTint": (0.95, 0.95, 0.95)},
    "satin": {"roughness": 0.35, "sheen": 0.8, "sheenTint": (0.98, 0.98, 0.98)},
    "wool": {"roughness": 0.65, "sheen": 0.08, "sheenTint": (0.85, 0.85, 0.85)},
    "denim": {"roughness": 0.6, "sheen": 0.04, "sheenTint": (0.85, 0.85, 0.85)},
    "leather": {"roughness": 0.55, "sheen": 0.2, "sheenTint": (0.8, 0.8, 0.8)},
    "polyester": {"roughness": 0.5, "sheen": 0.1, "sheenTint": (0.9, 0.9, 0.9)},
    "nylon": {"roughness": 0.48, "sheen": 0.1, "sheenTint": (0.9, 0.9, 0.9)},
    "silk-blend": {"roughness": 0.52, "sheen": 0.3, "sheenTint": (0.92, 0.92, 0.92)},
    "viscose": {"roughness": 0.62, "sheen": 0.06, "sheenTint": (0.9, 0.9, 0.9)},
    "rayon": {"roughness": 0.6, "sheen": 0.07, "sheenTint": (0.91, 0.91, 0.91)},
    "acetate": {"roughness": 0.58, "sheen": 0.09, "sheenTint": (0.9, 0.9, 0.9)},
    "suede": {"roughness": 0.8, "sheen": 0.02, "sheenTint": (0.85, 0.85, 0.85)},
    "velvet": {"roughness": 0.5, "sheen": 0.15, "sheenTint": (0.9, 0.95, 0.98)},
    "leatherette": {"roughness": 0.6, "sheen": 0.1, "sheenTint": (0.8, 0.8, 0.8)},
    "default": {"roughness": 0.75, "sheen": 0.0, "sheenTint": (0.85, 0.85, 0.85)},
}


def _fabric_material(fabric: Optional[str]) -> Dict[str, float]:
    key = (fabric or "").strip().lower().replace(" ", "-")
    return FABRIC_MATERIALS.get(key, FABRIC_MATERIALS["default"])


def _material(
    rgb: Tuple[float, float, float],
    fabric: Optional[str] = None,
    roughness: Optional[float] = None,
) -> PBRMaterial:
    fm = _fabric_material(fabric)
    return PBRMaterial(
        baseColorFactor=[rgb[0], rgb[1], rgb[2], 1.0],
        metallicFactor=0.0,
        roughnessFactor=fm["roughness"] if roughness is None else roughness,
        sheenFactor=fm["sheen"],
        sheenTint=fm["sheenTint"],
    )


def _place(geometry: trimesh.Trimesh, position: Tuple[float, float, float], rotation: Optional[np.ndarray] = None) -> trimesh.Trimesh:
    matrix = np.eye(4)
    if rotation is not None:
        matrix[:3, :3] = rotation
    matrix[:3, 3] = position
    result = geometry.copy()
    result.apply_transform(matrix)
    return result


def _rotate_x(radians: float) -> np.ndarray:
    c, s = math.cos(radians), math.sin(radians)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _geometry_for_kind(kind: str, rgb: Tuple[float, float, float], fabric: Optional[str] = None) -> Tuple[trimesh.Trimesh, ...]:
    cloth = _material(rgb, fabric)
    trim = _material(tuple(max(0.0, c * 0.45) for c in rgb), fabric=fabric, roughness=0.95)
    parts = []

    if kind in ("top", "outer"):
        width, length, thickness = (0.52, 0.72, 0.12) if kind == "outer" else (0.44, 0.58, 0.08)
        parts.append(_place(trimesh.creation.box((width, length, thickness)), (0, 0, 0)))
        stretch_map = {"cotton": 0.15, "polyester": 0.25, "silk": 0.4, "denim": 0.05, None: 0.1}
        sleeve_length = (0.58 if kind == "outer" else 0.24) * (1.0 + stretch_map.get(fabric, 0.1))
        for side in (-1, 1):
            parts.append(_place(
                trimesh.creation.box((0.13, sleeve_length, thickness)),
                (side * (width / 2 + 0.06), -length / 2 + 0.08, 0),
                _rotate_x(side * 0.12),
            ))
        if kind == "outer":
            parts.append(_place(trimesh.creation.box((0.20, 0.06, thickness + 0.02)), (0, length / 2, 0.01)))
            parts.append(_place(trimesh.creation.box((0.015, length, 0.015)), (0, 0, thickness / 2 + 0.01)))
    elif kind == "dress":
        parts.append(_place(trimesh.creation.box((0.34, 0.38, 0.08)), (0, 0.40, 0)))
        parts.append(_place(trimesh.creation.cone(0.34, 0.74, sections=24), (0, -0.20, 0), _rotate_x(math.pi)))
        for side in (-1, 1):
            parts.append(_place(trimesh.creation.box((0.11, 0.28, 0.07)), (side * 0.23, 0.50, 0)))
    elif kind == "skirt":
        parts.append(_place(trimesh.creation.cylinder(0.17, 0.08, sections=24), (0, 0.34, 0)))
        parts.append(_place(trimesh.creation.cone(0.32, 0.62, sections=24), (0, -0.06, 0), _rotate_x(math.pi)))
    elif kind == "bottom":
        parts.append(_place(trimesh.creation.box((0.40, 0.10, 0.14)), (0, 0.42, 0)))
        for side in (-1, 1):
            parts.append(_place(trimesh.creation.box((0.17, 0.84, 0.13)), (side * 0.10, -0.05, 0)))
    elif kind == "shoes":
        for side in (-1, 1):
            parts.append(_place(trimesh.creation.box((0.13, 0.12, 0.34)), (side * 0.11, 0.10, 0)))
            parts.append(_place(trimesh.creation.box((0.13, 0.05, 0.40)), (side * 0.11, 0.02, -0.03)))
            parts.append(_place(trimesh.creation.icosphere(subdivisions=1, radius=0.065), (side * 0.11, 0.13, -0.16)))
    elif kind == "bag":
        parts.append(_place(trimesh.creation.box((0.34, 0.26, 0.14)), (0, 0, 0)))
        parts.append(_place(trimesh.creation.torus(0.11, 0.012, major_sections=8, minor_sections=24), (0, 0.18, 0), _rotate_x(math.pi / 2)))
        parts.append(_place(trimesh.creation.box((0.36, 0.025, 0.15)), (0, 0.13, 0)))
    else:
        parts.append(_place(trimesh.creation.torus(0.15, 0.018, major_sections=8, minor_sections=32), (0, 0, 0), _rotate_x(math.pi / 2)))
        parts.append(_place(trimesh.creation.icosphere(subdivisions=2, radius=0.06), (0, -0.19, 0)))

    for part in parts:
        part.visual = trimesh.visual.ColorVisuals(part)
        material = trim if part is parts[-1] and kind in ("bag", "accessory") else cloth
        part.visual = trimesh.visual.TextureVisuals(material=material)
    return tuple(parts)


def build_garment_glb(item: Dict[str, Any]) -> Tuple[bytes, str, Dict[str, Any]]:
    kind = garment_kind(str(item.get("category") or ""))
    fidelity = classify_category(str(item.get("category") or ""))
    rgb = color_from_name(item.get("color") or item.get("colour"))
    fabric = item.get("fabric")
    scene = trimesh.Scene()
    for index, part in enumerate(_geometry_for_kind(kind, rgb, fabric)):
        scene.add_geometry(part, geom_name=f"{kind}-{index}", node_name=f"{kind}-{index}")
    bounds = scene.bounds
    size = np.array(bounds[1] - bounds[0], dtype=float)
    largest = max(float(size.max()), 0.001)
    scale = 1.0 / largest
    center = (np.array(bounds[0]) + np.array(bounds[1])) / 2
    for node in scene.graph.nodes_geometry:
        transform, _ = scene.graph.get(node)
        scaled = np.eye(4)
        scaled[:3, :3] = np.eye(3) * scale
        scaled[:3, 3] = -center * scale
        scene.graph.update(node, matrix=scaled @ transform)
    glb = scene.export(file_type="glb")
    if isinstance(glb, str):
        glb = glb.encode("utf-8")
    fabric_key = (fabric or "").strip().lower()
    stretch_map = {"cotton": 0.15, "linen": 0.12, "polyester": 0.25, "nylon": 0.30, "silk": 0.40, "satin": 0.35, "denim": 0.05}
    stretch = stretch_map.get(fabric_key, 0.10)
    detail = {
        "kind": kind,
        "color_rgb": [round(value, 3) for value in rgb],
        "fabric": fabric or "",
        "fabric_stretch": stretch,
        "physics_profile": {
            "stretch": stretch,
            "drape": round(0.2 + stretch * 0.8, 3),
            "stiffness": round(max(0.05, 1.0 - stretch), 3),
        },
        "geometry_parts": len(scene.geometry),
        "bounds_m": [round(float(value), 3) for value in size * scale],
        "source_image": item.get("image_url") if isinstance(item.get("image_url"), str) else None,
        "physically_accurate_fit": False,
    }
    return bytes(glb), fidelity, detail
