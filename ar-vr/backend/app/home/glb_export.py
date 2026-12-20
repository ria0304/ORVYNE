"""Gateway-side GLB export for a BATISSE floor-plan geometry.

BATISSE remains the authority for detection and geometry. Its viewer exports
GLB in the browser, and its backend has no export route, so the gateway builds
a clean, validated GLB from the geometry JSON it already receives
(``GET /api/batisse/geometry``). No BATISSE code or database is touched.

Plan coordinates are metres on the (x, y) plane. In 3D they map to
``(x, height, y)``: plan y becomes world z, and height is world y. Walls are
solid boxes split around door and window openings. Floor slabs are extruded
room polygons.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Tuple

import numpy as np
import trimesh

logger = logging.getLogger(__name__)


class ExportError(ValueError):
    """Raised when the geometry cannot be exported honestly."""


def _point(value: Any) -> Tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        raise ExportError("geometry point must be [x, y]")
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError) as exc:
        raise ExportError("geometry point is not numeric") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ExportError("geometry point is not finite")
    return x, y


def _box(length: float, height: float, thickness: float) -> trimesh.Trimesh:
    """A box centred at the origin: length on x, height on y, thickness on z."""
    return trimesh.creation.box(extents=(max(length, 1e-3), max(height, 1e-3), max(thickness, 1e-3)))


def _wall_piece(
    start: Tuple[float, float], end: Tuple[float, float],
    along0: float, along1: float, base: float, height: float, thickness: float,
) -> trimesh.Trimesh | None:
    """A sub-box of a wall between two distances along it, from base to base+height."""
    dx, dz = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dz)
    if length <= 1e-6 or along1 - along0 <= 1e-4 or height <= 1e-4:
        return None
    ux, uz = dx / length, dz / length
    mid = (along0 + along1) / 2
    cx = start[0] + ux * mid
    cz = start[1] + uz * mid
    piece = _box(along1 - along0, height, thickness)
    # Rotate around Y so the box's local x axis follows the wall direction.
    angle = math.atan2(-uz, ux)
    rotation = trimesh.transformations.rotation_matrix(angle, (0, 1, 0))
    piece.apply_transform(rotation)
    piece.apply_translation((cx, base + height / 2, cz))
    return piece


def _wall_with_openings(
    wall: Dict[str, Any], openings: List[Dict[str, Any]], elevation: float,
) -> List[trimesh.Trimesh]:
    start = _point(wall.get("start"))
    end = _point(wall.get("end"))
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    if length <= 1e-6:
        return []
    height = float(wall.get("height") or 2.7)
    thickness = float(wall.get("thickness") or 0.15)
    if not (math.isfinite(height) and math.isfinite(thickness)) or height <= 0 or thickness <= 0:
        return []

    # Collect opening spans as (along0, along1, kind, sill, opening_height).
    spans = []
    for opening in openings:
        try:
            offset = float(opening.get("offset") or 0.0)
            width = float(opening.get("width") or 0.0)
            sill = float(opening.get("sill_height") or 0.0)
            oheight = float(opening.get("height") or 2.1)
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (offset, width, sill, oheight)) or width <= 0:
            continue
        kind = str(opening.get("type") or "door").lower()
        a, b = max(0.0, offset), min(length, offset + width)
        if b - a <= 1e-3:
            continue
        spans.append((a, b, kind, max(0.0, sill), max(0.0, oheight)))

    spans.sort(key=lambda item: item[0])
    pieces: List[trimesh.Trimesh] = []
    cursor = 0.0
    for a, b, kind, sill, oheight in spans:
        if a > cursor:
            piece = _wall_piece(start, end, cursor, a, elevation, height, thickness)
            if piece is not None:
                pieces.append(piece)
        if kind == "window" and sill > 0:
            below = _wall_piece(start, end, a, b, elevation, min(sill, height), thickness)
            if below is not None:
                pieces.append(below)
        header_base = min(height, sill + oheight)
        if header_base < height:
            above = _wall_piece(start, end, a, b, elevation + header_base, height - header_base, thickness)
            if above is not None:
                pieces.append(above)
        cursor = max(cursor, b)
    if cursor < length:
        piece = _wall_piece(start, end, cursor, length, elevation, height, thickness)
        if piece is not None:
            pieces.append(piece)
    return pieces


def _point_in_triangle(p: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> bool:
    def sign(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1, d2, d3 = sign(p, a, b), sign(p, b, c), sign(p, c, a)
    has_neg = d1 < 0 or d2 < 0 or d3 < 0
    has_pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (has_neg and has_pos)


def _triangulate(points: List[Tuple[float, float]]) -> List[Tuple[int, int, int]]:
    """Ear-clipping triangulation of a simple polygon (no external engine)."""
    n = len(points)
    if n < 3:
        return []
    area = sum(points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1] for i in range(n))
    pts = list(points) if area > 0 else list(reversed(points))
    idx = list(range(len(pts)))
    triangles: List[Tuple[int, int, int]] = []
    guard = 0
    while len(idx) > 3 and guard < 4096:
        guard += 1
        ear = False
        for i in range(len(idx)):
            i0, i1, i2 = idx[i - 1], idx[i], idx[(i + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-12:
                continue
            if any(_point_in_triangle(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            triangles.append((i0, i1, i2))
            idx.pop(i)
            ear = True
            break
        if not ear:
            break
    if len(idx) == 3:
        triangles.append((idx[0], idx[1], idx[2]))
    return triangles


def _floor_slabs(room: Dict[str, Any], elevation: float, thickness: float) -> List[trimesh.Trimesh]:
    polygon = room.get("polygon")
    if not isinstance(polygon, list) or len(polygon) < 3:
        return []
    points = [_point(p) for p in polygon]
    triangles = _triangulate(points)
    if not triangles:
        return []
    n = len(points)
    h = max(thickness, 0.02)
    vertices = [(x, elevation, z) for x, z in points] + [(x, elevation + h, z) for x, z in points]
    faces: List[Tuple[int, int, int]] = []
    for a, b, c in triangles:
        faces.append((a, c, b))
        faces.append((n + a, n + b, n + c))
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j))
        faces.append((i, n + j, n + i))
    slab = trimesh.Trimesh(vertices=np.array(vertices, dtype=float), faces=np.array(faces), process=True)
    if len(slab.faces) == 0:
        return []
    try:
        trimesh.repair.fix_normals(slab)
    except Exception:
        logger.warning("unexpected error in %s", "_floor_slabs", exc_info=True)
        pass
    return [slab]


def _paint(mesh: trimesh.Trimesh, rgba: Tuple[int, int, int, int]) -> trimesh.Trimesh:
    mesh.visual.face_colors = np.tile(np.array(rgba, dtype=np.uint8), (len(mesh.faces), 1))
    return mesh


WALL_COLOR = (236, 231, 222, 255)
EXTERIOR_WALL_COLOR = (214, 205, 190, 255)
FLOOR_COLOR = (168, 150, 120, 255)


def geometry_to_glb(geometry: Dict[str, Any]) -> Tuple[bytes, Dict[str, Any]]:
    """Build a validated GLB from a BATISSE FloorPlanGeometry dict.

    Returns ``(glb_bytes, report)``. Raises :class:`ExportError` when the
    geometry is not in metres or contains nothing buildable.
    """
    if not isinstance(geometry, dict):
        raise ExportError("geometry is not an object")
    if str(geometry.get("units") or "").lower() != "m":
        raise ExportError("geometry must be in metres; set the plan scale first")
    floors = geometry.get("floors")
    if not isinstance(floors, list) or not floors:
        raise ExportError("geometry has no floors")

    scene = trimesh.Scene()
    wall_count = 0
    slab_count = 0
    for floor_index, floor in enumerate(floors):
        if not isinstance(floor, dict):
            continue
        elevation = float(floor.get("elevation") or 0.0)
        slab_thickness = float(floor.get("slab_thickness") or 0.15)
        rooms = floor.get("rooms") or []
        walls = floor.get("walls") or []
        openings = floor.get("openings") or []
        by_wall: Dict[str, List[Dict[str, Any]]] = {}
        for opening in openings:
            if isinstance(opening, dict) and opening.get("wall_id"):
                by_wall.setdefault(str(opening["wall_id"]), []).append(opening)

        for room_index, room in enumerate(rooms):
            if not isinstance(room, dict):
                continue
            for slab_index, slab in enumerate(_floor_slabs(room, elevation, slab_thickness)):
                _paint(slab, FLOOR_COLOR)
                scene.add_geometry(slab, geom_name=f"floor-{floor_index}-{room_index}-{slab_index}",
                                   node_name=f"floor-{floor_index}-{room_index}-{slab_index}")
                slab_count += 1

        for wall_index, wall in enumerate(walls):
            if not isinstance(wall, dict):
                continue
            wall_id = str(wall.get("id") or f"wall-{wall_index}")
            pieces = _wall_with_openings(wall, by_wall.get(wall_id, []), elevation)
            color = EXTERIOR_WALL_COLOR if wall.get("exterior") else WALL_COLOR
            for piece_index, piece in enumerate(pieces):
                _paint(piece, color)
                name = f"wall-{floor_index}-{wall_index}-{piece_index}"
                scene.add_geometry(piece, geom_name=name, node_name=name)
                wall_count += 1

    if not scene.geometry:
        raise ExportError("geometry produced no buildable 3D content")

    # Validate before exporting: every mesh needs finite, non-empty vertices/faces.
    for mesh in scene.geometry.values():
        if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            raise ExportError("exported mesh contains empty geometry")
        if not np.isfinite(np.asarray(mesh.vertices, dtype=float)).all():
            raise ExportError("exported mesh contains non-finite vertices")

    glb = scene.export(file_type="glb")
    if isinstance(glb, str):
        glb = glb.encode("utf-8")
    glb = bytes(glb)
    if len(glb) < 20 or glb[:4] != b"glTF":
        raise ExportError("GLB export did not produce a valid binary glTF header")

    bounds = scene.bounds
    size = (np.array(bounds[1]) - np.array(bounds[0])).tolist()
    report = {
        "format": "glb",
        "size_bytes": len(glb),
        "walls": wall_count,
        "floor_slabs": slab_count,
        "floors": len(floors),
        "bounds_m": [round(float(v), 3) for v in size],
        "units": "m",
        "source": "gateway-geometry-to-glb",
        "note": "Generated from BATISSE geometry; openings are split into wall segments with sills/headers.",
    }
    return glb, report
