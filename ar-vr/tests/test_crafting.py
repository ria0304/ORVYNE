from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from app import auth, config, database
from app.main import app
from app.services import crafting_service
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'crafting.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    crafting_service._RATE_LIMITS.clear()
    crafting_service._LOCKS.clear()
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def place_player(client, user_id: str, x: float = 0.0, z: float = 0.0) -> None:
    response = client.put(
        "/api/navigation/state",
        headers=headers(user_id),
        json={"position": {"x": x, "y": 1.6, "z": z}},
    )
    assert response.status_code == 200, response.text


def sync_nodes(client, user_id: str, nodes: list[dict]) -> None:
    response = client.post("/api/crafting/nodes/sync", headers=headers(user_id), json={"nodes": nodes})
    assert response.status_code == 200, response.text


def sync_stations(client, user_id: str, stations: list[dict]) -> None:
    response = client.post("/api/crafting/stations/sync", headers=headers(user_id), json={"stations": stations})
    assert response.status_code == 200, response.text


def seed_progression(client, user_id: str, tag: str) -> None:
    nodes = [
        {"node_id": f"{tag}-wood", "resource_id": "wood", "position_x": 0, "position_y": 0, "position_z": 0},
        {"node_id": f"{tag}-fabric", "resource_id": "fabric", "position_x": 0, "position_y": 0, "position_z": 0},
        {"node_id": f"{tag}-herb", "resource_id": "herb", "position_x": 0, "position_y": 0, "position_z": 0},
        {"node_id": f"{tag}-stone", "resource_id": "stone", "position_x": 0, "position_y": 0, "position_z": 0},
    ]
    sync_nodes(client, user_id, nodes)
    for index, node in enumerate(nodes):
        response = client.post(
            "/api/crafting/collect",
            headers=headers(user_id),
            json={"node_id": node["node_id"], "request_id": f"{tag}-seed-{index}", "quantity": 3},
        )
        assert response.status_code == 200, response.text


def test_catalog_and_state_are_personal_and_additive(isolated_client):
    client = isolated_client
    user = "catalog-user"
    state = client.get("/api/crafting/state", headers=headers(user))
    assert state.status_code == 200, state.text
    body = state.json()
    assert body["progression"]["level"] == 1
    assert {resource["id"] for resource in body["catalog"]["resources"]} >= {"wood", "fabric", "crystal"}
    assert {recipe["id"] for recipe in body["catalog"]["recipes"]} >= {"woven-rug", "workbench"}
    assert body["catalog"]["recipes"][0]["inputs"]
    assert body["nodes"] == []
    assert body["jobs"] == []

    other = client.get("/api/crafting/state", headers=headers("other-user")).json()
    assert other["progression"] == body["progression"]


def test_unknown_inventory_items_are_preserved_by_crafting_state(isolated_client):
    client = isolated_client
    user = "inventory-user"
    saved = client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {
                    "id": "wya-garment",
                    "label": "WYA garment",
                    "icon": "👕",
                    "category": "clothing",
                    "quantity": 2,
                    "placeable": False,
                    "source": "wya",
                    "metadata": {"item_id": "garment-1"},
                }
            ],
            "storage": [],
        },
    )
    assert saved.status_code == 200, saved.text
    state = client.get("/api/crafting/state", headers=headers(user))
    assert state.status_code == 200, state.text
    assert state.json()["inventory"]["slots"][0]["id"] == "wya-garment"
    assert state.json()["inventory"]["slots"][0]["quantity"] == 2
    assert state.json()["inventory"]["slots"][0]["source"] == "wya"


def test_collection_is_server_validated_idempotent_and_persistent(isolated_client):
    client = isolated_client
    user = "collector"
    place_player(client, user)
    sync_nodes(
        client,
        user,
        [
            {
                "node_id": "kitchen-wood",
                "resource_id": "wood",
                "room_id": "kitchen",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )

    first = client.post(
        "/api/crafting/collect",
        headers=headers(user),
        json={"node_id": "kitchen-wood", "request_id": "collect-0001", "quantity": 3},
    )
    assert first.status_code == 200, first.text
    collected = first.json()
    assert collected["replayed"] is False
    assert collected["quantity"] == 2
    assert collected["item_id"] == "resource-wood"
    assert collected["inventory"]["slots"][0]["quantity"] == 2
    assert collected["progression"]["resources_collected"] == 2
    assert collected["progression"]["xp"] == 2
    assert collected["node"]["available"] is False

    replay = client.post(
        "/api/crafting/collect",
        headers=headers(user),
        json={"node_id": "kitchen-wood", "request_id": "collect-0001", "quantity": 3},
    )
    assert replay.status_code == 200, replay.text
    replayed = replay.json()
    assert replayed["replayed"] is True
    assert replayed["inventory"]["slots"][0]["quantity"] == 2
    assert replayed["node"]["node_id"] == "kitchen-wood"
    assert replayed["node"]["available"] is False

    cooldown = client.post(
        "/api/crafting/collect",
        headers=headers(user),
        json={"node_id": "kitchen-wood", "request_id": "collect-0002", "quantity": 1},
    )
    assert cooldown.status_code == 409

    far = client.post(
        "/api/crafting/collect",
        headers=headers(user),
        json={"node_id": "kitchen-wood", "request_id": "collect-far", "quantity": 1},
    )
    assert far.status_code == 409

    db = database.get_db_session()
    try:
        row = db.query(database.ResourceNodeState).filter_by(user_id=user).one()
        row.ready_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()

    after = client.post(
        "/api/crafting/collect",
        headers=headers(user),
        json={"node_id": "kitchen-wood", "request_id": "collect-0003", "quantity": 1},
    )
    assert after.status_code == 200, after.text
    assert after.json()["inventory"]["slots"][0]["quantity"] == 3

    reloaded = client.get("/api/crafting/state", headers=headers(user)).json()
    assert reloaded["progression"]["resources_collected"] == 3
    assert reloaded["nodes"][0]["generation"] == 2


def test_concurrent_duplicate_collection_applies_once(isolated_client):
    client = isolated_client
    user = "concurrent-collector"
    place_player(client, user)
    sync_nodes(
        client,
        user,
        [
            {
                "node_id": "stone-node",
                "resource_id": "stone",
                "room_id": "balcony",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )

    body = {"node_id": "stone-node", "request_id": "concurrent-collect", "quantity": 2}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post("/api/crafting/collect", headers=headers(user), json=body), range(2)))

    assert all(response.status_code == 200 for response in responses), [response.text for response in responses]
    state = client.get("/api/crafting/state", headers=headers(user)).json()
    assert state["progression"]["resources_collected"] == 2
    assert state["inventory"]["slots"][0]["quantity"] == 2
    assert sum(1 for node in state["nodes"] if node["generation"] == 1) == 1


def test_concurrent_duplicate_craft_start_applies_once(isolated_client):
    client = isolated_client
    user = "concurrent-crafter"
    place_player(client, user)
    seed_progression(client, user, "concurrent-crafter")
    sync_stations(
        client,
        user,
        [
            {
                "station_id": "concurrent-workbench",
                "station": "workbench",
                "room_id": "kitchen",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )
    saved = client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {"id": "resource-wood", "quantity": 6, "source": "gathered"},
                {"id": "resource-fabric", "quantity": 5, "source": "gathered"},
            ],
            "storage": [],
        },
    )
    assert saved.status_code == 200, saved.text

    body = {
        "recipe_id": "woven-rug",
        "station_id": "concurrent-workbench",
        "request_id": "concurrent-craft",
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda _: client.post("/api/crafting/craft", headers=headers(user), json=body),
                range(2),
            )
        )

    assert all(response.status_code == 200 for response in responses), [response.text for response in responses]
    assert responses[0].json()["job"]["job_id"] == responses[1].json()["job"]["job_id"]
    state = client.get("/api/crafting/state", headers=headers(user)).json()
    assert len(state["jobs"]) == 1
    slots = {entry["id"]: entry["quantity"] for entry in state["inventory"]["slots"] if entry}
    assert slots == {"resource-wood": 4, "resource-fabric": 2}


def test_crafting_consumes_inputs_completes_refunds_and_is_idempotent(isolated_client):
    client = isolated_client
    user = "crafter"
    place_player(client, user)
    seed_progression(client, user, "crafter")
    sync_stations(
        client,
        user,
        [
            {
                "station_id": "kitchen-workbench",
                "station": "workbench",
                "room_id": "kitchen",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )
    inventory = client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {"id": "resource-wood", "quantity": 6, "source": "gathered"},
                {"id": "resource-fabric", "quantity": 5, "source": "gathered"},
            ],
            "storage": [],
        },
    )
    assert inventory.status_code == 200, inventory.text

    locked = client.post(
        "/api/crafting/craft",
        headers=headers(user),
        json={"recipe_id": "workbench", "station_id": "kitchen-workbench", "request_id": "craft-locked"},
    )
    assert locked.status_code == 409

    started = client.post(
        "/api/crafting/craft",
        headers=headers(user),
        json={"recipe_id": "woven-rug", "station_id": "kitchen-workbench", "request_id": "craft-0001"},
    )
    assert started.status_code == 200, started.text
    job = started.json()["job"]
    assert job["status"] == "running"
    assert job["seconds_remaining"] > 0

    replay_start = client.post(
        "/api/crafting/craft",
        headers=headers(user),
        json={"recipe_id": "woven-rug", "station_id": "kitchen-workbench", "request_id": "craft-0001"},
    )
    assert replay_start.json()["job"]["job_id"] == job["job_id"]

    state = client.get("/api/crafting/state", headers=headers(user)).json()
    slots = {entry["id"]: entry["quantity"] for entry in state["inventory"]["slots"] if entry}
    assert slots == {"resource-wood": 4, "resource-fabric": 2}

    early = client.post(
        "/api/crafting/craft/complete",
        headers=headers(user),
        json={"job_id": job["job_id"], "request_id": "complete-early"},
    )
    assert early.status_code == 409

    db = database.get_db_session()
    try:
        row = db.query(database.CraftingJob).filter_by(user_id=user, job_id=job["job_id"]).one()
        row.ready_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()

    completed = client.post(
        "/api/crafting/craft/complete",
        headers=headers(user),
        json={"job_id": job["job_id"], "request_id": "complete-0001"},
    )
    assert completed.status_code == 200, completed.text
    finished = completed.json()
    assert finished["job"]["status"] == "completed"
    assert finished["progression"]["items_crafted"] == 1
    assert any(entry and entry["id"] == "rug" for entry in finished["inventory"]["slots"])

    replay_complete = client.post(
        "/api/crafting/craft/complete",
        headers=headers(user),
        json={"job_id": job["job_id"], "request_id": "complete-0001"},
    )
    assert replay_complete.json()["replayed"] is True
    after_replay = client.get("/api/crafting/state", headers=headers(user)).json()
    assert after_replay["progression"]["items_crafted"] == 1
    assert sum(entry["quantity"] for entry in after_replay["inventory"]["slots"] if entry and entry["id"] == "rug") == 1


def test_cancelling_running_job_refunds_inputs(isolated_client):
    client = isolated_client
    user = "canceller"
    place_player(client, user)
    seed_progression(client, user, "canceller")
    sync_stations(
        client,
        user,
        [
            {
                "station_id": "home-workshop",
                "station": "decorative workshop",
                "room_id": "living",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )
    inventory = client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {"id": "resource-wood", "quantity": 4, "source": "gathered"},
                {"id": "resource-clay", "quantity": 2, "source": "gathered"},
            ],
            "storage": [],
        },
    )
    assert inventory.status_code == 200, inventory.text
    started = client.post(
        "/api/crafting/craft",
        headers=headers(user),
        json={"recipe_id": "garden-planter", "station_id": "home-workshop", "request_id": "craft-cancel"},
    )
    assert started.status_code == 200, started.text
    cancelled = client.post(
        "/api/crafting/craft/cancel",
        headers=headers(user),
        json={"job_id": started.json()["job"]["job_id"], "request_id": "cancel-0001"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["refunded"] is True
    state = client.get("/api/crafting/state", headers=headers(user)).json()
    slots = {entry["id"]: entry["quantity"] for entry in state["inventory"]["slots"] if entry}
    assert slots == {"resource-wood": 4, "resource-clay": 2}


def test_cancel_refuses_partial_refund_when_inventory_is_full(isolated_client):
    client = isolated_client
    user = "full-refund"
    place_player(client, user)
    seed_progression(client, user, "full-refund")
    sync_stations(
        client,
        user,
        [
            {
                "station_id": "refund-workshop",
                "station": "decorative workshop",
                "room_id": "living",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {"id": "resource-wood", "quantity": 4, "source": "gathered"},
                {"id": "resource-clay", "quantity": 2, "source": "gathered"},
            ],
            "storage": [],
        },
    ).status_code == 200
    started = client.post(
        "/api/crafting/craft",
        headers=headers(user),
        json={"recipe_id": "garden-planter", "station_id": "refund-workshop", "request_id": "full-refund-start"},
    )
    assert started.status_code == 200, started.text
    job_id = started.json()["job"]["job_id"]
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {"id": "resource-wood" if index % 2 == 0 else "resource-clay", "quantity": 99, "source": "gathered"}
                for index in range(9)
            ],
            "storage": [
                {"id": "resource-wood" if index % 2 == 0 else "resource-clay", "quantity": 99, "source": "gathered"}
                for index in range(24)
            ],
        },
    ).status_code == 200
    blocked = client.post(
        "/api/crafting/craft/cancel",
        headers=headers(user),
        json={"job_id": job_id, "request_id": "full-refund-cancel"},
    )
    assert blocked.status_code == 409
    state = client.get("/api/crafting/state", headers=headers(user)).json()
    assert next(job for job in state["jobs"] if job["job_id"] == job_id)["status"] == "running"
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={"slots": [], "storage": []},
    ).status_code == 200
    cancelled = client.post(
        "/api/crafting/craft/cancel",
        headers=headers(user),
        json={"job_id": job_id, "request_id": "full-refund-cancel"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["refunded"] is True


def test_cancel_refuses_refund_when_one_slot_cannot_hold_every_input_type(isolated_client):
    client = isolated_client
    user = "shared-slot-refund"
    place_player(client, user)
    seed_progression(client, user, "shared-slot-refund")
    sync_stations(
        client,
        user,
        [
            {
                "station_id": "shared-workshop",
                "station": "decorative workshop",
                "room_id": "living",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {"id": "resource-wood", "quantity": 4, "source": "gathered"},
                {"id": "resource-clay", "quantity": 2, "source": "gathered"},
            ],
            "storage": [],
        },
    ).status_code == 200
    started = client.post(
        "/api/crafting/craft",
        headers=headers(user),
        json={"recipe_id": "garden-planter", "station_id": "shared-workshop", "request_id": "shared-start"},
    )
    assert started.status_code == 200, started.text
    job_id = started.json()["job"]["job_id"]
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [{"id": f"slot-filler-{index}", "quantity": 1, "source": "batisse"} for index in range(8)],
            "storage": [{"id": f"storage-filler-{index}", "quantity": 1, "source": "batisse"} for index in range(24)],
        },
    ).status_code == 200
    blocked = client.post(
        "/api/crafting/craft/cancel",
        headers=headers(user),
        json={"job_id": job_id, "request_id": "shared-cancel"},
    )
    assert blocked.status_code == 409
    state = client.get("/api/crafting/state", headers=headers(user)).json()
    assert next(job for job in state["jobs"] if job["job_id"] == job_id)["status"] == "running"


def test_complete_refuses_partial_output_when_inventory_is_full(isolated_client):
    client = isolated_client
    user = "full-output"
    place_player(client, user)
    seed_progression(client, user, "full-output")
    sync_stations(
        client,
        user,
        [
            {
                "station_id": "output-workbench",
                "station": "workbench",
                "room_id": "kitchen",
                "position_x": 0,
                "position_y": 0,
                "position_z": 0,
            }
        ],
    )
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [
                {"id": "resource-wood", "quantity": 6, "source": "gathered"},
                {"id": "resource-fabric", "quantity": 5, "source": "gathered"},
            ],
            "storage": [],
        },
    ).status_code == 200
    started = client.post(
        "/api/crafting/craft",
        headers=headers(user),
        json={"recipe_id": "woven-rug", "station_id": "output-workbench", "request_id": "full-output-start"},
    )
    assert started.status_code == 200, started.text
    job_id = started.json()["job"]["job_id"]
    db = database.get_db_session()
    try:
        row = db.query(database.CraftingJob).filter_by(user_id=user, job_id=job_id).one()
        row.ready_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={
            "slots": [{"id": "rug", "quantity": 20, "source": "batisse"} for _ in range(9)],
            "storage": [{"id": "rug", "quantity": 20, "source": "batisse"} for _ in range(24)],
        },
    ).status_code == 200
    blocked = client.post(
        "/api/crafting/craft/complete",
        headers=headers(user),
        json={"job_id": job_id, "request_id": "full-output-complete"},
    )
    assert blocked.status_code == 409
    state = client.get("/api/crafting/state", headers=headers(user)).json()
    assert next(job for job in state["jobs"] if job["job_id"] == job_id)["status"] == "running"
    assert client.put(
        "/api/inventory/state",
        headers=headers(user),
        json={"slots": [], "storage": []},
    ).status_code == 200
    completed = client.post(
        "/api/crafting/craft/complete",
        headers=headers(user),
        json={"job_id": job_id, "request_id": "full-output-complete"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["job"]["status"] == "completed"


def test_invalid_resources_stations_and_distances_are_rejected(isolated_client):
    client = isolated_client
    user = "validator"
    place_player(client, user, x=20, z=20)
    invalid_resource = client.post(
        "/api/crafting/nodes/sync",
        headers=headers(user),
        json={"nodes": [{"node_id": "bad", "resource_id": "dragon-fire", "position_x": 0, "position_z": 0}]},
    )
    assert invalid_resource.status_code == 422
    sync_nodes(
        client,
        user,
        [{"node_id": "far-node", "resource_id": "wood", "position_x": 0, "position_y": 0, "position_z": 0}],
    )
    far = client.post(
        "/api/crafting/collect",
        headers=headers(user),
        json={"node_id": "far-node", "request_id": "far-collect", "quantity": 1},
    )
    assert far.status_code == 409
    invalid_station = client.post(
        "/api/crafting/stations/sync",
        headers=headers(user),
        json={"stations": [{"station_id": "bad-station", "station": "magic-portal", "position_x": 0, "position_z": 0}]},
    )
    assert invalid_station.status_code == 422


def _unified_totals(client, user_id: str) -> dict:
    resp = client.get("/api/inventory", headers=headers(user_id))
    assert resp.status_code == 200, resp.text
    totals: dict[str, int] = {}
    sources: dict[str, str] = {}
    for row in resp.json()["items"]:
        totals[row["item_id"]] = totals.get(row["item_id"], 0) + int(row["quantity"] or 0)
        sources[row["item_id"]] = row["source"]
    return {"totals": totals, "sources": sources}


def test_crafting_mirrors_gather_consume_and_output(isolated_client):
    client = isolated_client
    user = "craft-mirror-user"
    place_player(client, user)
    seed_progression(client, user, "mirror")
    sync_nodes(client, user, [
        {"node_id": "mirror-fabric-2", "resource_id": "fabric", "position_x": 0, "position_y": 0, "position_z": 0},
    ])
    extra = client.post(
        "/api/crafting/collect", headers=headers(user),
        json={"node_id": "mirror-fabric-2", "request_id": "mirror-fabric-extra", "quantity": 3},
    )
    assert extra.status_code == 200, extra.text

    gathered = _unified_totals(client, user)
    assert gathered["totals"]["resource-wood"] == 2
    assert gathered["totals"]["resource-fabric"] == 4
    assert gathered["sources"]["resource-wood"] == "gathered"

    sync_stations(client, user, [
        {"station_id": "mirror-bench", "station": "workbench", "room_id": "kitchen",
         "position_x": 0, "position_y": 0, "position_z": 0},
    ])
    started = client.post(
        "/api/crafting/craft", headers=headers(user),
        json={"recipe_id": "woven-rug", "station_id": "mirror-bench", "request_id": "mirror-craft-1"},
    )
    assert started.status_code == 200, started.text
    job = started.json()["job"]

    after_start = _unified_totals(client, user)
    assert after_start["totals"].get("resource-wood", 0) == 0
    assert after_start["totals"]["resource-fabric"] == 1

    db = database.get_db_session()
    try:
        row = db.query(database.CraftingJob).filter_by(user_id=user, job_id=job["job_id"]).one()
        row.ready_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()

    completed = client.post(
        "/api/crafting/craft/complete", headers=headers(user),
        json={"job_id": job["job_id"], "request_id": "mirror-complete-1"},
    )
    assert completed.status_code == 200, completed.text
    after_complete = _unified_totals(client, user)
    assert after_complete["totals"]["rug"] == 1
    assert after_complete["sources"]["rug"] == "craft"
    assert after_complete["totals"]["resource-fabric"] == 1

    replay = client.post(
        "/api/crafting/craft/complete", headers=headers(user),
        json={"job_id": job["job_id"], "request_id": "mirror-complete-1"},
    )
    assert replay.json()["replayed"] is True
    assert _unified_totals(client, user)["totals"]["rug"] == 1
