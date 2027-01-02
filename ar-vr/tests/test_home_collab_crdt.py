"""Three-way CRDT merge tests for collaborative home building.

Covers concurrent additions, edits, deletions (tombstones), multi-floor room
keys, repeated merges and the stale-revision HTTP merge path.
"""

from __future__ import annotations

from app import auth
from app.home import collab_crdt
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient


def _furniture(item_id: str, x: float = 1.0, kind: str = "sofa") -> dict:
    return {
        "id": item_id,
        "kind": kind,
        "room_id": "living",
        "floor_id": "floor-0",
        "x": x,
        "z": 1.0,
        "rotation": 0,
        "color": "#8f6448",
        "scale": 1.0,
    }


def _room(room_id: str, floor_id: str = "floor-0", label: str | None = None) -> dict:
    return {
        "id": room_id,
        "label": label or room_id.title(),
        "x": 0,
        "z": 0,
        "w": 4,
        "d": 4,
        "function": "lounge",
        "wallColor": "#5b4c63",
        "floor_id": floor_id,
    }


def _base_state() -> dict:
    return {
        "floors": [{"id": "floor-0", "label": "Ground", "elevation": 0.0, "height": 3.0}],
        "vertical_links": [],
        "rooms": [_room("living"), _room("bedroom")],
        "furniture": [_furniture("a"), _furniture("b")],
        "wall_colors": {"living": "#111111", "bedroom": "#222222"},
        "floor_style": "wood",
        "lighting": "warm",
        "room_functions": {"living": "lounge", "bedroom": "bedroom"},
        "room_lighting": {"living": "warm", "bedroom": "warm"},
        "palette": ["#111111", "#222222"],
    }


def _merge(base, local, remote, *, base_rev=5, local_rev=6, remote_rev=6, **kwargs):
    return collab_crdt.merge_home_states_three_way(
        base,
        local,
        remote,
        base_revision=base_rev,
        local_revision=local_rev,
        remote_revision=remote_rev,
        **kwargs,
    )


# ── Pure merge semantics ───────────────────────────────────────────────────


def test_concurrent_additions_and_non_overlapping_edits_merge():
    base = _base_state()
    local = _base_state()
    local["furniture"][0] = _furniture("a", x=4.0)  # local edits a
    local["furniture"].append(_furniture("local-added"))
    remote = _base_state()
    remote["furniture"].append(_furniture("remote-added"))
    remote["floor_style"] = "tile"
    remote["rooms"][1] = _room("bedroom", label="Remote Bedroom")

    merged, meta, conflicts = _merge(base, local, remote)

    assert conflicts == []
    by_id = {item["id"]: item for item in merged["furniture"]}
    assert set(by_id) == {"a", "b", "local-added", "remote-added"}
    assert by_id["a"]["x"] == 4.0
    assert merged["floor_style"] == "tile"
    assert next(r for r in merged["rooms"] if r["id"] == "bedroom")["label"] == "Remote Bedroom"
    assert meta["furniture"]["a"]["deleted"] is False
    assert meta["clock"] == 6


def test_stale_unchanged_state_does_not_resurrect_deletion():
    base = _base_state()
    stale_local = _base_state()
    stale_local["furniture"].append(_furniture("stale-added"))
    remote = _base_state()
    remote["furniture"] = [item for item in remote["furniture"] if item["id"] != "a"]
    remote["rooms"] = [room for room in remote["rooms"] if room["id"] != "bedroom"]

    merged, meta, conflicts = _merge(
        base, stale_local, remote, base_rev=5, local_rev=6, remote_rev=7
    )

    assert conflicts == []
    ids = {item["id"] for item in merged["furniture"]}
    assert "a" not in ids
    assert {"b", "stale-added"} <= ids
    assert {room["id"] for room in merged["rooms"]} == {"living"}
    assert meta["furniture"]["a"]["deleted"] is True
    assert meta["rooms"]["bedroom@floor-0"]["deleted"] is True

    # Re-merging the same stale state with the merged result keeps the deletion.
    merged_again, _, _ = _merge(
        base, stale_local, merged, base_rev=5, local_rev=6, remote_rev=8
    )
    assert "a" not in {item["id"] for item in merged_again["furniture"]}


def test_explicit_tombstones_are_idempotent_on_repeated_merge():
    base = _base_state()
    local = _base_state()
    local["furniture"] = [item for item in local["furniture"] if item["id"] != "a"]
    remote = _base_state()
    remote["furniture"].append(_furniture("remote-added"))

    first, meta, _ = _merge(base, local, remote, base_rev=5, local_rev=6, remote_rev=7)
    assert "a" not in {item["id"] for item in first["furniture"]}
    assert meta["furniture"]["a"]["deleted"] is True

    # Apply the same local deletion again on the merged remote state.
    second, _, _ = _merge(
        base, local, first, base_rev=5, local_rev=6, remote_rev=8,
        remote_meta=meta,
    )
    assert "a" not in {item["id"] for item in second["furniture"]}
    assert {"b", "remote-added"} <= {item["id"] for item in second["furniture"]}


def test_concurrent_delete_and_edit_resolves_deterministically():
    base = _base_state()
    deleted = _base_state()
    deleted["furniture"] = [item for item in deleted["furniture"] if item["id"] != "a"]
    edited = _base_state()
    edited["furniture"][0] = _furniture("a", x=9.0)

    # Equal causal versions: deletion wins the deterministic tie.
    first, _, conflicts = _merge(base, deleted, edited, local_rev=6, remote_rev=6)
    second, _, _ = _merge(base, edited, deleted, local_rev=6, remote_rev=6)
    assert conflicts == []
    assert "a" not in {item["id"] for item in first["furniture"]}
    assert "a" not in {item["id"] for item in second["furniture"]}

    # A causally later edit is LWW and resurrects the edited item.
    later, _, _ = _merge(base, deleted, edited, local_rev=6, remote_rev=7)
    assert next(item for item in later["furniture"] if item["id"] == "a")["x"] == 9.0


def test_multi_floor_room_keys_merge_independently():
    base = _base_state()
    base["floors"].append({"id": "floor-1", "label": "Upper", "elevation": 3.0, "height": 3.0})
    base["rooms"].append(_room("living", floor_id="floor-1", label="Upstairs Living"))

    local = _base_state()
    local["floors"].append({"id": "floor-1", "label": "Upper", "elevation": 3.0, "height": 3.0})
    local["rooms"].append(_room("living", floor_id="floor-1", label="Loft Local"))
    remote = _base_state()
    remote["floors"].append({"id": "floor-1", "label": "Upper", "elevation": 3.0, "height": 3.0})
    remote["rooms"].append(_room("living", floor_id="floor-1", label="Loft Local"))

    merged, _, conflicts = _merge(base, local, remote)
    assert conflicts == []
    labels = {(r["id"], r["floor_id"]): r["label"] for r in merged["rooms"]}
    assert labels[("living", "floor-0")] == "Living"
    assert labels[("living", "floor-1")] == "Loft Local"


def test_scalar_conflict_is_reported_and_resolved_commutatively():
    base = _base_state()
    local = _base_state()
    local["floor_style"] = "tile"
    remote = _base_state()
    remote["floor_style"] = "carpet"

    one, _, conflicts_one = _merge(base, local, remote, local_rev=6, remote_rev=6)
    two, _, conflicts_two = _merge(base, remote, local, local_rev=6, remote_rev=6)

    assert "floor_style" in conflicts_one
    assert "floor_style" in conflicts_two
    assert one["floor_style"] == two["floor_style"] == "tile"


def test_map_values_merge_per_key_and_report_same_key_conflicts():
    base = _base_state()
    local = _base_state()
    local["wall_colors"]["living"] = "#aaaaaa"
    remote = _base_state()
    remote["wall_colors"]["bedroom"] = "#bbbbbb"

    merged, _, conflicts = _merge(base, local, remote)
    assert conflicts == []
    assert merged["wall_colors"] == {"living": "#aaaaaa", "bedroom": "#bbbbbb"}

    conflict_local = _base_state()
    conflict_local["wall_colors"]["living"] = "#cccccc"
    conflict_remote = _base_state()
    conflict_remote["wall_colors"]["living"] = "#dddddd"
    _, _, conflicts = _merge(base, conflict_local, conflict_remote)
    assert conflicts == ["wall_colors:living"]


def test_two_state_merge_treats_absence_from_newer_state_as_deletion():
    base = _base_state()
    other = _base_state()
    other["furniture"] = [item for item in other["furniture"] if item["id"] != "a"]
    other["rooms"] = [room for room in other["rooms"] if room["id"] != "bedroom"]
    other["floor_style"] = "tile"

    merged = collab_crdt.merge_home_states(
        base, other, base_revision=3, other_revision=4
    )

    assert {item["id"] for item in merged["furniture"]} == {"b"}
    assert {room["id"] for room in merged["rooms"]} == {"living"}
    assert merged["floor_style"] == "tile"
    assert merged["crdt_meta"]["furniture"]["a"]["deleted"] is True


# ── HTTP stale-revision merge path ─────────────────────────────────────────


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_stale_editor_merges_non_overlapping_save_through_route():
    client = TestClient(app)
    hdrs = _headers("crdt-route-merge")
    initial = client.get("/api/game/home/build", headers=hdrs).json()
    base_rev = initial["revision"]

    style = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": base_rev, "floor_style": "tile"},
    )
    assert style.status_code == 200, style.text
    assert style.json()["revision"] == base_rev + 1

    stale = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={
            "base_revision": base_rev,
            "furniture": [
                {"id": "stale-sofa", "kind": "sofa", "room_id": "living", "x": 2, "z": 2, "color": "#8d3f3a"}
            ],
        },
    )
    assert stale.status_code == 200, stale.text
    body = stale.json()
    assert body.get("merged") is True
    assert body["floorStyle"] == "tile"
    assert [item["id"] for item in body["furniture"]] == ["stale-sofa"]
    assert body["revision"] == base_rev + 2

    current = client.get("/api/game/home/build", headers=hdrs).json()
    assert current["floorStyle"] == "tile"
    assert [item["id"] for item in current["furniture"]] == ["stale-sofa"]


def test_stale_editor_cannot_resurrect_remote_deletion_through_route():
    client = TestClient(app)
    hdrs = _headers("crdt-route-delete")
    initial = client.get("/api/game/home/build", headers=hdrs).json()
    base_rev = initial["revision"]

    placed = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={
            "base_revision": base_rev,
            "furniture": [
                {"id": "sofa-a", "kind": "sofa", "room_id": "living", "x": 2, "z": 2, "color": "#8d3f3a"},
                {"id": "lamp-a", "kind": "lamp", "room_id": "living", "x": 4, "z": 2, "color": "#f5d67b"},
            ],
        },
    )
    assert placed.status_code == 200, placed.text
    rev2 = placed.json()["revision"]
    sofa = next(item for item in placed.json()["furniture"] if item["id"] == "sofa-a")
    lamp = next(item for item in placed.json()["furniture"] if item["id"] == "lamp-a")

    # Editor A (at rev2) deletes the sofa; the lamp stays.
    deleted = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": rev2, "furniture": [lamp]},
    )
    assert deleted.status_code == 200, deleted.text
    assert [item["id"] for item in deleted.json()["furniture"]] == ["lamp-a"]

    # Editor B is still at rev2: they add a table and still send the sofa.
    stale = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={
            "base_revision": rev2,
            "furniture": [
                sofa,
                lamp,
                {"id": "table-b", "kind": "table", "room_id": "living", "x": 1, "z": 3, "color": "#7a5230"},
            ],
        },
    )
    assert stale.status_code == 200, stale.text
    ids = {item["id"] for item in stale.json()["furniture"]}
    assert ids == {"lamp-a", "table-b"}, "deleted sofa was resurrected"

    # Editor C at rev2 edits the lamp while also carrying the deleted sofa:
    # the remote deletion must still win, while the lamp edit survives.
    edited_lamp = {**lamp, "x": 6.0}
    merged_edit = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": rev2, "furniture": [sofa, edited_lamp]},
    )
    assert merged_edit.status_code == 200, merged_edit.text
    items = {item["id"]: item for item in merged_edit.json()["furniture"]}
    assert "sofa-a" not in items
    assert items["lamp-a"]["x"] == 6.0

    current = client.get("/api/game/home/build", headers=hdrs).json()
    assert "sofa-a" not in {item["id"] for item in current["furniture"]}
    assert next(item for item in current["furniture"] if item["id"] == "lamp-a")["x"] == 6.0


def test_stale_editor_can_delete_item_without_clobbering_remote_edits():
    client = TestClient(app)
    hdrs = _headers("crdt-route-local-delete")
    initial = client.get("/api/game/home/build", headers=hdrs).json()
    base_rev = initial["revision"]

    placed = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={
            "base_revision": base_rev,
            "furniture": [
                {"id": "sofa-a", "kind": "sofa", "room_id": "living", "x": 2, "z": 2, "color": "#8d3f3a"},
                {"id": "lamp-a", "kind": "lamp", "room_id": "living", "x": 4, "z": 2, "color": "#f5d67b"},
            ],
        },
    )
    assert placed.status_code == 200, placed.text
    rev2 = placed.json()["revision"]
    sofa = next(item for item in placed.json()["furniture"] if item["id"] == "sofa-a")
    lamp = next(item for item in placed.json()["furniture"] if item["id"] == "lamp-a")

    # Remote edits the lamp.
    remote_edit = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": rev2, "furniture": [sofa, {**lamp, "x": 7.5}]},
    )
    assert remote_edit.status_code == 200, remote_edit.text

    # Stale editor (at rev2) deletes the sofa while leaving the lamp alone.
    stale_delete = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": rev2, "furniture": [lamp]},
    )
    assert stale_delete.status_code == 200, stale_delete.text
    items = {item["id"]: item for item in stale_delete.json()["furniture"]}
    assert "sofa-a" not in items
    assert items["lamp-a"]["x"] == 7.5


def test_true_same_field_conflict_still_returns_409_after_merge():
    client = TestClient(app)
    hdrs = _headers("crdt-route-conflict")
    initial = client.get("/api/game/home/build", headers=hdrs).json()
    base_rev = initial["revision"]

    first = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": base_rev, "floor_style": "tile"},
    )
    assert first.status_code == 200, first.text

    conflicting = client.put(
        "/api/game/home/build",
        headers=hdrs,
        json={"base_revision": base_rev, "floor_style": "carpet"},
    )
    assert conflicting.status_code == 409

    current = client.get("/api/game/home/build", headers=hdrs).json()
    assert current["floorStyle"] == "tile"
