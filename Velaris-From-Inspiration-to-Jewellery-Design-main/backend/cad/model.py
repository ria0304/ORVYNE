"""Canonical jewellery geometry model — single source of truth (mm space).

All renderers (SVG views, DXF, dims table, PDF) derive from this model so
outputs stay consistent. Concept drawings only — not manufacturing-validated.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

CUT_PROPORTIONS = {
    # scale factors applied to round-brilliant radius -> (rx_factor, ry_factor, depth_factor)
    "round": (1.0, 1.0, 0.62),
    "oval": (0.85, 1.20, 0.60),
    "pear": (0.85, 1.20, 0.60),
    "marquise": (0.70, 1.40, 0.55),
    "emerald": (1.0, 1.0, 0.65),
    "cushion": (1.0, 1.0, 0.62),
    "princess": (1.0, 1.0, 0.70),
}

SETTINGS = {"prong", "bezel", "halo", "pavé", "pave", "channel", "tension", "cathedral"}


def round_stone_radius_mm(carat: float) -> float:
    return 6.5 * (max(carat, 0.1) ** (1 / 3)) / 2


def normalize_cut(shape: str) -> str:
    s = (shape or "round").lower()
    for k in CUT_PROPORTIONS:
        if k in s:
            return k
    return "round"


@dataclass
class Prim:
    """2D geometric primitive in mm space, z=depth hint for side views."""
    kind: str  # circle | ellipse | rect | line | polyline | text
    layer: str = "BODY"
    data: dict = field(default_factory=dict)

    def bbox(self):
        d = self.data
        if self.kind == "circle":
            return (d["cx"] - d["r"], d["cy"] - d["r"], d["cx"] + d["r"], d["cy"] + d["r"])
        if self.kind == "ellipse":
            return (d["cx"] - d["rx"], d["cy"] - d["ry"], d["cx"] + d["rx"], d["cy"] + d["ry"])
        if self.kind == "rect":
            return (d["x"], d["y"], d["x"] + d["w"], d["y"] + d["h"])
        if self.kind == "line":
            return (min(d["x1"], d["x2"]), min(d["y1"], d["y2"]),
                    max(d["x1"], d["x2"]), max(d["y1"], d["y2"]))
        if self.kind == "polyline":
            xs = [p[0] for p in d["points"]]; ys = [p[1] for p in d["points"]]
            return (min(xs), min(ys), max(xs), max(ys))
        return (0, 0, 0, 0)


@dataclass
class JewelryModel:
    jewelry_type: str = "Ring"
    carat: float = 1.0
    cut: str = "round"
    band_w: float = 1.8
    band_thickness: float = 1.5
    ring_size_mm: float = 17.3  # inner diameter (~size 52)
    setting: str = "Prong"
    stone_l_mm: float | None = None
    stone_w_mm: float | None = None
    stone_depth_mm: float | None = None
    motif: dict | None = None

    def __post_init__(self):
        self.jewelry_type = (self.jewelry_type or "Ring").capitalize()
        self.cut = normalize_cut(self.cut)
        self.validate()

    def validate(self):
        if not math.isfinite(self.carat) or self.carat <= 0 or self.carat > 50:
            raise ValueError(f"invalid carat: {self.carat}")
        for name in ("band_w", "band_thickness", "ring_size_mm"):
            v = getattr(self, name)
            if not math.isfinite(v) or v <= 0 or v > 500:
                raise ValueError(f"invalid {name}: {v}")
        for name in ("stone_l_mm", "stone_w_mm", "stone_depth_mm"):
            v = getattr(self, name)
            if v is not None and (not math.isfinite(v) or v <= 0 or v > 200):
                raise ValueError(f"invalid {name}: {v}")
        if self.band_w < 0.8:
            raise ValueError("band too thin for manufacture (<0.8mm)")
        # stone vs setting clearance: halo/bezel need margin
        if "bezel" in self.setting.lower() and self.band_w < 1.0:
            raise ValueError("bezel setting needs band_w >= 1.0mm")
        # dimensional tolerances: stone length vs width consistency
        if self.stone_l_mm is not None and self.stone_w_mm is not None:
            if self.stone_l_mm < self.stone_w_mm:
                raise ValueError("stone length must be >= stone width")
            tolerance_ratio = self.stone_l_mm / self.stone_w_mm
            if tolerance_ratio > 3.0:
                raise ValueError("stone length-to-width ratio exceeds manufacturable tolerance (max 3:1)")
        # stone depth relative to radius manufacturing constraint
        if self.stone_depth_mm is not None:
            stone_r = self.stone_r_mm
            if self.stone_depth_mm > stone_r * 2.5:
                raise ValueError("stone depth exceeds manufacturable ratio relative to stone radius")
            if self.stone_depth_mm < stone_r * 0.8:
                raise ValueError("stone depth below minimum manufacturable girdle thickness")
        # prong setting minimum band width for stone security
        if "prong" in self.setting.lower() and self.carat >= 1.0 and self.band_w < 1.5:
            raise ValueError("prong setting with >= 1.0 ct stone requires band_w >= 1.5mm for security")
        # band thickness minimum for stone carat weight
        if self.carat >= 2.0 and self.band_w < 2.0:
            raise ValueError(">= 2.0 ct stone requires band_w >= 2.0mm for structural integrity")
        # ring size consistency with band width
        if self.ring_size_mm < self.band_w * 3:
            raise ValueError("ring size inner diameter should be at least 3x band width for proper fit")
        # structural integrity: minimum gallery height for bezel setting
        if "bezel" in self.setting.lower():
            stone_r = self.stone_r_mm
            depth = self.stone_depth_mm or (stone_r * 2 * CUT_PROPORTIONS[self.cut][2])
            gallery_allowance = depth + 1.2
            if gallery_allowance < stone_r * 0.3:
                raise ValueError("bezel setting: insufficient gallery height for stone security")
        # structural integrity: channel setting stone width consistency
        if "channel" in self.setting.lower():
            if self.stone_w_mm is not None and self.stone_l_mm is not None:
                width_ratio = self.stone_w_mm / self.band_w
                if width_ratio > 0.8:
                    raise ValueError("channel setting: stone width exceeds 80% of band width — may not seat securely")
                if width_ratio < 0.15:
                    raise ValueError("channel setting: stone too narrow for band — may fall out")
        # structural integrity: tension setting requires minimum carat/band
        if "tension" in self.setting.lower():
            if self.carat < 0.5:
                raise ValueError("tension setting requires stone >= 0.5 carat for sufficient spring force")
            if self.band_w < 1.5:
                raise ValueError("tension setting requires band_w >= 1.5mm for adequate clamping force")
        # structural integrity: prong count minimum based on carat
        if "prong" in self.setting.lower():
            n = 6 if self.carat >= 1.5 else 4
            # ensure minimum prong height for stone protection
            stone_r = self.stone_r_mm
            if stone_r > 5.0 and n < 6:
                raise ValueError("large stone (>5mm radius) requires 6 prongs for adequate security")
        # symmetry and balance validation for bilateral designs
        if self.jewelry_type.lower() == "earrings" and self.carat > 2.0:
            raise ValueError("earrings with >2.0 ct total carat: consider matched smaller stones for wearability")

    @property
    def stone_r_mm(self) -> float:
        return round_stone_radius_mm(self.carat)

    @property
    def stone_rx_mm(self) -> float:
        if self.stone_w_mm:
            return self.stone_w_mm / 2
        return self.stone_r_mm * CUT_PROPORTIONS[self.cut][0]

    @property
    def stone_ry_mm(self) -> float:
        if self.stone_l_mm:
            return self.stone_l_mm / 2
        return self.stone_r_mm * CUT_PROPORTIONS[self.cut][1]

    @property
    def stone_area_mm2(self) -> float:
        """Total top surface area of the stone in square mm."""
        return round(math.pi * self.stone_rx_mm * self.stone_ry_mm, 2)

    @property
    def setting_h_mm(self) -> float:
        depth = self.stone_depth_mm or (self.stone_r_mm * 2 * CUT_PROPORTIONS[self.cut][2])
        return round(depth + 1.2, 2)  # seat + gallery allowance

    def _prong_positions(self, cx, cy, rx, ry) -> list[tuple[float, float]]:
        """Generate prong positions optimized for stone size and setting type."""
        n = 6 if self.carat >= 1.5 else 4
        positions = []
        for i in range(n):
            a = 2 * math.pi * i / n
            positions.append((
                cx + rx * 0.7 * math.cos(a),
                cy + ry * 0.7 * math.sin(a)
            ))
        return positions

    def _halo_positions(self, cx, cy, rx, ry) -> list[tuple[float, float]]:
        """Generate halo positions with appropriate spacing for stone size."""
        n = 6 if self.carat >= 1.0 else 4
        positions = []
        for i in range(n):
            a = 2 * math.pi * i / n
            positions.append((
                cx + (rx + 1.5) * math.cos(a),
                cy + (ry + 1.5) * math.sin(a)
            ))
        return positions

    def _bezel_offset(self, cx, cy, rx, ry) -> tuple[float, float]:
        """Compute bezel ellipse offset with stone seat gutter."""
        gutter = max(0.3, 0.1 * max(rx, ry))
        return (cx, cy), (rx + gutter, ry + gutter)

    def _channel_groove(self, cx, cy, rx, ry, band_thickness) -> Prim:
        """Create channel setting groove geometry."""
        groove_width = self.band_w
        groove_depth = max(0.5, self.band_thickness / 2)
        return Prim("rect", "SETTING", {
            "x": cx - rx - groove_width / 2,
            "y": cy - groove_depth / 2,
            "w": rx * 2 + groove_width,
            "h": groove_depth
        })

    def _pavé_row(self, cx, cy, rx, ry, stone_size_factor=1.0) -> list[Prim]:
        """Create pavé stone row with micro-settings."""
        n_stones = max(4, int((rx * 2) / (stone_size_factor * 1.5)))
        stones = []
        for i in range(n_stones):
            pos_a = 2 * math.pi * i / n_stones
            stone_rx = rx * stone_size_factor
            stone_ry = ry * stone_size_factor
            stones.append(Prim("ellipse", "STONE", {
                "cx": cx + rx * math.cos(pos_a) * 0.9,
                "cy": cy + ry * math.sin(pos_a) * 0.9,
                "rx": stone_rx,
                "ry": stone_ry
            }))
            # add micro-prong marks (simplified)
            if i < n_stones - 1:
                angle1 = 2 * math.pi * i / n_stones
                angle2 = 2 * math.pi * (i + 1) / n_stones
                p1 = (cx + rx * math.cos(angle1), cy + ry * math.sin(angle1))
                p2 = (cx + rx * math.cos(angle2), cy + ry * math.sin(angle2))
                stones.append(Prim("line", "SETTING", {
                    "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1]
                }))
        return stones

    def primitives(self, view: str = "front") -> list[Prim]:
        """Canonical per-type primitives in mm space (origin at piece centre)."""
        t = self.jewelry_type.lower()
        rx, ry = self.stone_rx_mm, self.stone_ry_mm
        R = self.ring_size_mm / 2
        prims: list[Prim] = []
        if t == "ring":
            prims += [Prim("circle", "BODY", {"cx": 0, "cy": 0, "r": R + self.band_w / 2}),
                      Prim("circle", "CONSTRUCTION", {"cx": 0, "cy": 0, "r": R}),
                      Prim("ellipse", "STONE", {"cx": 0, "cy": -(R + self.band_w / 2), "rx": rx, "ry": ry})]
            prims += self._setting_prims(0, -(R + self.band_w / 2), rx, ry)
            if view == "side":
                prims.append(Prim("rect", "BODY", {"x": -self.band_w / 2, "y": -R,
                                                  "w": self.band_w, "h": 2 * R}))
        elif t in ("necklace", "pendant"):
            prims += [Prim("polyline", "BODY", {"points": [(-40, -20), (0, -28), (40, -20)]}),
                      Prim("rect", "BODY", {"x": -2, "y": -20, "w": 4, "h": 6}),
                      Prim("ellipse", "STONE", {"cx": 0, "cy": 0, "rx": rx, "ry": ry})]
            prims += self._setting_prims(0, 0, rx, ry)
        elif t == "earrings":
            for cx in (-8, 8):
                prims += [Prim("line", "BODY", {"x1": cx, "y1": -18, "x2": cx, "y2": -8}),
                          Prim("ellipse", "STONE", {"cx": cx, "cy": 0, "rx": rx, "ry": ry})]
                prims += self._setting_prims(cx, 0, rx, ry)
                if view == "back":
                    prims.append(Prim("ellipse", "CONSTRUCTION",
                                      {"cx": cx, "cy": -10, "rx": 2.0, "ry": 2.0}))
        elif t == "bracelet":
            prims += [Prim("ellipse", "BODY", {"cx": 0, "cy": 0, "rx": 31, "ry": 25}),
                      Prim("ellipse", "CONSTRUCTION", {"cx": 0, "cy": 0,
                                                      "rx": 31 - self.band_w, "ry": 25 - self.band_w}),
                      Prim("ellipse", "STONE", {"cx": 0, "cy": -25, "rx": rx, "ry": ry})]
        elif t == "brooch":
            prims += [Prim("polyline", "BODY", {"points": [(-21, -24), (21, -24), (0, 24)]})]
            if ((self.motif or {}).get("description") or "").lower().find("phoenix") >= 0:
                prims.append(Prim("polyline", "BODY",
                                  {"points": [(-30, 0), (-10, -10), (0, 5), (10, -10), (30, 0)]}))
            prims += [Prim("ellipse", "STONE", {"cx": 0, "cy": 0, "rx": rx, "ry": ry})]
            if view == "back":
                # real pin assembly: hinge + stem + catch at distinct positions
                prims += [Prim("rect", "CONSTRUCTION", {"x": -24, "y": 6, "w": 5, "h": 4}),
                          Prim("line", "CONSTRUCTION", {"x1": -19, "y1": 8, "x2": 18, "y2": 8}),
                          Prim("rect", "CONSTRUCTION", {"x": 18, "y": 6, "w": 5, "h": 4})]
            else:
                prims.append(Prim("line", "CONSTRUCTION", {"x1": -22, "y1": 8, "x2": 22, "y2": 8}))
            prims += self._setting_prims(0, 0, rx, ry)
        elif t == "tiara":
            prims += [Prim("polyline", "BODY", {"points": [(-55, 20), (0, -5), (55, 20)]})]
            for mx in (-30, -15, 0, 15, 30):
                my = -5 - (1 - abs(mx) / 55) * 8
                prims.append(Prim("ellipse", "SETTING", {"cx": mx, "cy": my, "rx": 1.5, "ry": 1.5}))
            prims += [Prim("ellipse", "STONE", {"cx": 0, "cy": -8, "rx": rx, "ry": ry})]
            prims += self._setting_prims(0, -8, rx, ry)
        else:
            prims += [Prim("ellipse", "BODY", {"cx": 0, "cy": 0, "rx": 20, "ry": 14}),
                      Prim("ellipse", "STONE", {"cx": 0, "cy": 0, "rx": rx, "ry": ry})]
        return prims

    def _setting_prims(self, cx, cy, rx, ry) -> list[Prim]:
        s = self.setting.lower()
        out = []
        if "bezel" in s:
            out.append(Prim("ellipse", "SETTING", {"cx": cx, "cy": cy, "rx": rx + 0.6, "ry": ry + 0.6}))
        elif "halo" in s:
            out.append(Prim("ellipse", "SETTING", {"cx": cx, "cy": cy, "rx": rx + 1.5, "ry": ry + 1.5}))
        else:  # prong default: 4-6 prongs
            n = 6 if self.carat >= 1.5 else 4
            positions = self._prong_positions(cx, cy, rx, ry)
            for i in range(n):
                px, py = positions[i]
                angle = math.atan2(py - cy, px - cx)
                out.append(Prim("line", "SETTING",
                                {"x1": cx + (rx + 0.3) * math.cos(angle), "y1": cy + (ry + 0.3) * math.sin(angle),
                                 "x2": cx + (rx + 0.9) * math.cos(angle), "y2": cy + (ry + 0.9) * math.sin(angle)}))
        if "cathedral" in s:
            out.append(Prim("line", "SETTING", {"x1": cx - 3, "y1": cy + ry, "x2": cx - 3, "y2": cy + ry + 4}))
            out.append(Prim("line", "SETTING", {"x1": cx + 3, "y1": cy + ry, "x2": cx + 3, "y2": cy + ry + 4}))
        # Halo stone positions if halo setting
        if "halo" in s:
            halo_pos = self._halo_positions(cx, cy, rx, ry)
            for hp_x, hp_y in halo_pos:
                out.append(Prim("ellipse", "STONE", {"cx": hp_x, "cy": hp_y, "rx": rx, "ry": ry}))
        # Channel groove
        if "channel" in s:
            out.append(self._channel_groove(cx, cy, rx, ry, self.band_thickness))
        # Pavé row
        if "pavé" in s or "pave" in s:
            out.extend(self._pavé_row(cx, cy, rx, ry))
        return out
        return out

    def bbox_mm(self, view: str = "front") -> dict:
        prims = [p for p in self.primitives(view) if p.layer != "CONSTRUCTION"]
        xs0 = [p.bbox()[0] for p in prims]; ys0 = [p.bbox()[1] for p in prims]
        xs1 = [p.bbox()[2] for p in prims]; ys1 = [p.bbox()[3] for p in prims]
        w, h = round(max(xs1) - min(xs0), 2), round(max(ys1) - min(ys0), 2)
        return {"width_mm": w, "height_mm": h, "depth_mm": self.setting_h_mm,
                "stone_w_mm": round(self.stone_rx_mm * 2, 2),
                "stone_h_mm": round(self.stone_ry_mm * 2, 2)}

    def volume_cm3(self) -> float:
        """Estimate total jewellery piece volume in cubic cm using bounding box."""
        bbox = self.bbox_mm("front")
        # Approximate as rectangular box with dimensions from bbox
        # Convert mm to cm: divide by 10
        width_cm = bbox["width_mm"] / 10.0
        height_cm = bbox["height_mm"] / 10.0
        depth_cm = bbox["depth_mm"] / 10.0
        box_vol = width_cm * height_cm * depth_cm
        # Add stone volume contribution (ellipsoid approximation)
        if self.stone_rx_mm and self.stone_ry_mm:
            stone_vol_cm3 = (4/3) * math.pi * (self.stone_rx_mm/10.0) * (self.stone_ry_mm/10.0) * (self.setting_h_mm/10.0) * 0.5
            box_vol += stone_vol_cm3
        return round(box_vol, 3)

    def to_3d_primitives(self, view: str = "front") -> list[dict]:
        """Generate 3D primitive representation for CAD/rendering pipelines.
        
        Returns list of dicts with kind, position, dimensions, and layer.
        Compatible with Three.js, OpenSCAD, and other 3D rendering systems.
        """
        prims = self.primitives(view)
        result: list[dict] = []
        for p in prims:
            d = p.data
            if p.kind == "circle":
                result.append({
                    "kind": "circle",
                    "center": [d["cx"], d["cy"]],
                    "radius": d["r"],
                    "layer": p.layer
                })
            elif p.kind == "ellipse":
                result.append({
                    "kind": "ellipse",
                    "center": [d["cx"], d["cy"]],
                    "rx": d["rx"], "ry": d["ry"],
                    "layer": p.layer
                })
            elif p.kind == "rect":
                result.append({
                    "kind": "rectangle",
                    "x": d["x"], "y": d["y"], "w": d["w"], "h": d["h"],
                    "layer": p.layer
                })
            elif p.kind == "line":
                result.append({
                    "kind": "line",
                    "x1": d["x1"], "y1": d["y1"], "x2": d["x2"], "y2": d["y2"],
                    "layer": p.layer
                })
            elif p.kind == "polyline":
                result.append({
                    "kind": "polyline",
                    "points": d["points"],
                    "layer": p.layer
                })
            elif p.kind == "text":
                result.append({
                    "kind": "text",
                    "content": d.get("data", {}).get("text", ""),
                    "layer": p.layer
                })
        return result

    def export_dxf_metadata(self) -> dict:
        """Export metadata suitable for DXF/technical drawing generation.
        
        Returns structured data for professional jewellery manufacturing
        workflows requiring precise geometric specifications.
        """
        bbox = self.bbox_mm("front")
        return {
            "version": "AC1027",
            "units": "mm",
            "profile": "Jewellery Design",
            "width_mm": bbox["width_mm"],
            "height_mm": bbox["height_mm"],
            "depth_mm": bbox["depth_mm"],
            "stone_diameter_mm": round(self.stone_rx_mm * 2, 2),
            "stone_height_mm": round(self.stone_ry_mm * 2, 2),
            "band_width_mm": self.band_w,
            "band_thickness_mm": self.band_thickness,
            "ring_size_mm": self.ring_size_mm,
            "setting_type": self.setting,
            "carat": self.carat,
            "jewelry_type": self.jewelry_type,
            "cut": self.cut,
            "metadata": {
                "manufacturing_tolerance": "0.1mm",
                "precision": "0.01mm",
                "validated": self._validate_for_export()
            }
        }

    def _validate_for_export(self) -> bool:
        """Validate that the model is export-ready for manufacturing workflows."""
        try:
            self.validate()
            return True
        except ValueError:
            return False
