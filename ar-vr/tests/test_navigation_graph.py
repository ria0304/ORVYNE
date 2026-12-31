"""Unified world navigation graph, shared obstacles and route recalculation."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from app.npc import navigation as npc_navigation
from app.npc import world as npc_world
from app.world import framework, navigation_graph
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'navigation.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def _headers(user_id: str = "nav-user") -> dict[str, str]:
    ensure_account(user_id)
    headers = {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}
    # Grant admin permissions for navigation obstacle operations
    if user_id == "nav-user":
        db = database.get_db_session()
        try:
            db.query(database.Permission).filter(
                database.Permission.grantee_user_id == user_id,
                database.Permission.role == "administrator",
            ).delete()
            db.add(database.Permission(
                grantee_user_id=user_id,
                resource_type="navigation_obstacle",
                resource_id="*",
                role="administrator",
            ))
            db.commit()
        finally:
            db.close()
    return headers


def test_city_graph_mirrors_real_street_plan_and_site_entrances(db_session):
    plan = navigation_graph.build_city_plan(db_session)
    assert len([node for node in plan.nodes.values() if node.node_id.startswith("grid:")]) == 81
    assert len(plan.segments) == 144 + len(navigation_graph.SITE_ENTRANCES)
    assert set(navigation_graph.SITE_ENTRANCES).issubset(plan.entrances)
    assert plan.nodes[plan.entrances["orvyne-museum"]].x == -8.7
    assert plan.nodes[plan.entrances["orvyne-museum"]].z == -16.5
    assert plan.adjacency["grid:0,0"]

    first = navigation_graph.sync_navigation_graph(db_session, day=3)
    db_session.commit()
    second = navigation_graph.sync_navigation_graph(db_session, day=3)
    assert first["changed"] is True
    assert first["revision"] == 1
    assert second["changed"] is False
    assert second["revision"] == 1
    assert db_session.query(database.NavigationNode).filter_by(revision=1).count() == first["node_count"]
    assert db_session.query(database.NavigationEdge).filter_by(revision=1).count() == first["edge_count"]


def test_route_between_destination_doors_follows_streets(db_session):
    navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    route = navigation_graph.plan_world_route(db_session, "food-markets", "art-galleries")
    assert route["reachable"] is True
    assert route["route"][0] == "door:food-markets"
    assert route["route"][-1] == "door:art-galleries"
    assert route["distance"] > 60
    assert route["minutes"] > 0
    assert all(leg["edge_id"] for leg in route["legs"])
    assert route["coordinates"][-1] == {"x": -18.0, "z": -89.4}

    same = navigation_graph.plan_world_route(db_session, "food-markets", "art-galleries")
    assert same["route"] == route["route"]
    assert same["revision"] == route["revision"]


def test_shared_obstacle_blocks_and_recalculates_route_across_gateways(db_session):
    base = navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    baseline = navigation_graph.plan_world_route(db_session, "orvyne-museum", "cultural-festivals")
    assert baseline["reachable"] is True

    blocked_edge = baseline["legs"][2]["edge_id"]
    blocked_segment = db_session.query(database.NavigationEdge).filter_by(edge_id=blocked_edge, revision=base["revision"]).one()
    a = db_session.query(database.NavigationNode).filter_by(node_id=blocked_segment.from_node).one()
    b = db_session.query(database.NavigationNode).filter_by(node_id=blocked_segment.to_node).one()
    mid_x, mid_z = (a.x + b.x) / 2, (a.z + b.z) / 2

    navigation_graph.upsert_obstacle(
        db_session, "road-closure-1", x=mid_x, z=mid_z, kind="construction",
        radius=4.0, durable=True, description="road works", source="gateway-a",
    )
    db_session.commit()

    changed = navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    assert changed["revision"] == base["revision"] + 1
    assert changed["blocked_edge_count"] >= 1

    reroute = navigation_graph.plan_world_route(db_session, "orvyne-museum", "cultural-festivals")
    assert reroute["reachable"] is True
    assert reroute["revision"] == changed["revision"]
    assert blocked_edge not in [leg["edge_id"] for leg in reroute["legs"]]

    assert navigation_graph.remove_obstacle(db_session, "road-closure-1")
    db_session.commit()
    restored = navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    assert restored["revision"] == changed["revision"] + 1
    assert restored["blocked_edge_count"] == 0
    again = navigation_graph.plan_world_route(db_session, "orvyne-museum", "cultural-festivals")
    assert again["route"] == baseline["route"]


def test_obstacle_ttl_and_manifest_are_shared(db_session):
    navigation_graph.sync_navigation_graph(db_session)
    navigation_graph.upsert_obstacle(
        db_session, "cone-9", x=0.0, z=0.0, kind="temporary", radius=2.0, last_seen=0.0,
    )
    db_session.commit()
    manifest = navigation_graph.navigation_manifest(db_session)
    assert manifest["obstacles"] == []
    assert navigation_graph.clear_stale_obstacles(db_session) == 1
    db_session.commit()
    assert navigation_graph.active_obstacles(db_session) == []

    navigation_graph.upsert_obstacle(
        db_session, "cone-10", x=1.0, z=1.0, kind="road_work", radius=2.0, durable=False,
    )
    db_session.commit()
    assert [item["id"] for item in navigation_graph.active_obstacles(db_session, x=1.0, z=1.0, radius=5.0)] == ["cone-10"]
    snapshot = navigation_graph.gateway_snapshot(db_session)
    assert snapshot["node_count"] == len(snapshot["nodes"])
    assert snapshot["edge_count"] == len(snapshot["edges"])


def test_real_building_geometry_and_construction_change_graph(db_session):
    base = navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    district = database.CityDistrict(
        district_id="district:custom-quarter", destination_id="custom-quarter",
        name="Custom Quarter", district_type="mixed",
        district_metadata={"x": 12.0, "z": -60.0},
    )
    db_session.add(district)
    db_session.add(database.CityBuilding(
        building_id="building:custom-workshop", district_id="district:custom-quarter",
        destination_id="custom-quarter", name="Custom Workshop", building_type="commercial",
        building_metadata={"x": 12.0, "z": -60.0},
    ))
    db_session.add(database.CityDevelopmentProject(
        project_id="city:closed-street", district_id="district:custom-quarter",
        destination_id="custom-quarter", name="Closed Street",
        status="active", project_metadata={"x": 48.0, "z": -24.0},
    ))
    db_session.commit()

    updated = navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    assert updated["revision"] == base["revision"] + 1
    entrances = navigation_graph.build_city_plan(db_session).entrances
    assert entrances["building:custom-workshop"] == "door:building:custom-workshop"
    assert "city:closed-street" not in entrances
    route = navigation_graph.plan_world_route(db_session, "food-markets", "building:custom-workshop")
    assert route["reachable"] is True
    assert route["route"][-1] == "door:building:custom-workshop"


def test_npc_routing_uses_world_graph_and_recovers_from_shared_obstacles(db_session):
    navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    route = npc_world.plan_route("food-markets", "art-galleries", db=db_session)
    assert route["reachable"] is True
    assert route["world_graph"] is True
    assert route["legs"][0]["feature"] == "door"

    alternatives = npc_world.route_alternatives("food-markets", "art-galleries", db=db_session)
    assert isinstance(alternatives, list)

    state = type("State", (), {})()
    state.memories = []
    state.emotions = {}
    state.personality = {}
    state.mood = "neutral"
    state.current_place = route["route"][2]
    state.movement = {"journey": {
        "origin": "food-markets", "destination": "art-galleries",
        "mode": "walk", "path": route["route"], "legs": route["legs"],
        "minutes": route["minutes"], "elapsed": 0.0, "blocked": [],
    }}
    navigation_graph.upsert_obstacle(
        db_session, "npc-road-work", x=0.0, z=-48.0, kind="road_work",
        radius=8.0, durable=True, details={"edge_ids": [route["legs"][3]["edge_id"]]},
    )
    db_session.commit()
    navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    recovered = npc_navigation.avoid_obstacle(state, place=route["route"][3], now=10.0, db=db_session)
    assert recovered["rerouted"] is True
    assert recovered["route"][0] == state.current_place


def test_api_exposes_graph_manifest_and_recalculates_routes(isolated_client):
    headers = _headers()
    graph = isolated_client.get("/api/navigation/graph", headers=headers)
    assert graph.status_code == 200, graph.text
    assert graph.json()["revision"] == 1
    assert graph.json()["node_count"] >= 81 + 24

    geometry = isolated_client.get("/api/navigation/graph", params={"include_geometry": "true"}, headers=headers)
    assert geometry.status_code == 200
    assert geometry.json()["edges"]

    route = isolated_client.get(
        "/api/navigation/route",
        params={"start": "food-markets", "destination": "art-galleries"},
        headers=headers,
    )
    assert route.status_code == 200, route.text
    assert route.json()["reachable"] is True

    added = isolated_client.post(
        "/api/navigation/obstacle/add",
        params={"obstacle_id": "api-blocker", "x": 0.0, "z": -48.0, "kind": "construction", "radius": 6.0},
        headers=headers,
    )
    assert added.status_code == 200, added.text
    assert added.json()["revision"] > graph.json()["revision"]
    nearby = isolated_client.get(
        "/api/navigation/obstacles/in-range",
        params={"x": 0.0, "z": -48.0, "radius": 10.0}, headers=headers,
    )
    assert [item["id"] for item in nearby.json()["obstacles"]] == ["api-blocker"]
    removed = isolated_client.post("/api/navigation/obstacle/remove", params={"obstacle_id": "api-blocker"}, headers=headers)
    assert removed.status_code == 200
    assert removed.json()["revision"] > added.json()["revision"]


def test_framework_day_syncs_navigation_graph(db_session):
    result = framework.run_day(db_session, 12)
    steps = [item["step"] for item in result["steps"]]
    assert steps == [
        "living.events", "living.environment", "living.economy", "city.development",
        "npc.families", "npc.society", "npc.migration", "npc.population.spatial",
        "world.civilization", "world.society",
    ]
    city_step = next(item for item in result["steps"] if item["step"] == "city.development")
    assert city_step["result"]["navigation_revision"] == 1
    assert db_session.query(database.NavigationGraphState).filter_by(scope="city", revision=1).count() == 1


def test_every_destination_routes_both_directions_with_directional_legs(db_session):
    navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    navigation_graph.clear_route_cache()

    destination_ids = sorted(navigation_graph.SITE_ENTRANCES)
    assert len(destination_ids) >= 20

    def assert_directional_legs(route, start, goal):
        assert route["reachable"] is True, (start, goal, route.get("reason"))
        assert route["route"][0] == f"door:{start}"
        assert route["route"][-1] == f"door:{goal}"
        assert len(route["legs"]) == len(route["route"]) - 1
        for leg, node_a, node_b in zip(route["legs"], route["route"], route["route"][1:]):
            # Legs must describe the actual direction of travel.
            assert leg["from"] == node_a
            assert leg["to"] == node_b
            assert leg["distance"] > 0

    # Every unordered pair is routed in BOTH directions (all ordered pairs).
    for index, start in enumerate(destination_ids):
        for goal in destination_ids[index + 1:]:
            forward = navigation_graph.plan_world_route(db_session, start, goal)
            assert_directional_legs(forward, start, goal)
            reverse = navigation_graph.plan_world_route(db_session, goal, start)
            assert_directional_legs(reverse, goal, start)
            # The graph is undirected with symmetric weights.
            assert abs(forward["distance"] - reverse["distance"]) <= 0.05
            assert abs(forward["minutes"] - reverse["minutes"]) <= 0.05


def test_coordinate_snap_is_counted_once(db_session):
    navigation_graph.sync_navigation_graph(db_session)
    db_session.commit()
    navigation_graph.clear_route_cache()

    hub = db_session.query(database.NavigationNode).filter_by(node_id="grid:0,0").one()
    destination = "art-galleries"
    from_node = navigation_graph.plan_world_route(db_session, "grid:0,0", destination)
    assert from_node["reachable"] is True

    # A point 6 m east of the hub snaps back to the same hub.
    offset = navigation_graph.plan_world_route(
        db_session, (hub.x + 6.0, hub.z), destination,
    )
    assert offset["reachable"] is True
    snap_minutes = 6.0 / navigation_graph.WALK_METRES_PER_MINUTE
    assert offset["minutes"] == pytest.approx(from_node["minutes"] + snap_minutes, abs=0.05)
    assert offset["distance"] == pytest.approx(from_node["distance"] + 6.0, abs=0.05)
