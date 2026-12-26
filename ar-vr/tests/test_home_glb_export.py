"""Gateway-side BATISSE geometry → GLB export."""
import io

import pytest
import trimesh
from app.home import generation as home_generation
from app.home import glb_export as home_glb_export


def _starter() -> dict:
    return home_generation.starter_geometry("export-test-user")


def test_starter_geometry_exports_a_valid_glb():
    glb, report = home_glb_export.geometry_to_glb(_starter())
    assert glb[:4] == b"glTF"
    assert report["format"] == "glb"
    assert report["units"] == "m"
    assert report["floors"] == 1
    assert report["walls"] > 0
    assert report["floor_slabs"] == 3
    assert all(value >= 0 for value in report["bounds_m"])


def test_export_round_trips_through_trimesh():
    glb, _ = home_glb_export.geometry_to_glb(_starter())
    scene = trimesh.load(io.BytesIO(glb), file_type="glb")
    assert len(scene.geometry) > 0
    for mesh in scene.geometry.values():
        assert len(mesh.vertices) > 0
        assert len(mesh.faces) > 0


def test_non_metre_geometry_is_rejected():
    geometry = _starter()
    geometry["units"] = "px"
    with pytest.raises(home_glb_export.ExportError, match="metres"):
        home_glb_export.geometry_to_glb(geometry)


def test_empty_geometry_is_rejected():
    with pytest.raises(home_glb_export.ExportError):
        home_glb_export.geometry_to_glb({"units": "m", "floors": []})


def test_non_finite_points_are_rejected():
    geometry = _starter()
    geometry["floors"][0]["walls"][0]["start"] = [0, float("nan")]
    with pytest.raises(home_glb_export.ExportError, match="finite"):
        home_glb_export.geometry_to_glb(geometry)


def test_door_opening_leaves_a_gap_and_window_adds_sill_and_header():
    # One wall of 4 m with a door and a window.
    geometry = {
        "units": "m",
        "floors": [{
            "elevation": 0.0,
            "slab_thickness": 0.1,
            "rooms": [],
            "walls": [{"id": "w1", "start": [0, 0], "end": [4, 0], "height": 2.7, "thickness": 0.15, "exterior": False}],
            "openings": [
                {"id": "d1", "type": "door", "wall_id": "w1", "offset": 1.0, "width": 0.9, "height": 2.1, "sill_height": 0},
                {"id": "win1", "type": "window", "wall_id": "w1", "offset": 2.5, "width": 1.0, "height": 1.0, "sill_height": 0.9},
            ],
        }],
    }
    glb, report = home_glb_export.geometry_to_glb(geometry)
    assert glb[:4] == b"glTF"
    # Solid segments: [0,1], [1.9,2.5] (before window), [3.5,4] = 3
    # plus door header (above 2.1) and window sill + header = 3 more pieces
    assert report["walls"] == 6
