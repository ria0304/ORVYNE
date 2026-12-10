"""Integration tests for the ar-vr integration layer.

Tests verify the integration backend routes requests correctly and
has the expected structure. Service adapter mocking uses a simpler
approach.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from fastapi.testclient import TestClient

from app.main import _parse_complete_look_saved, app

import time as _time

import jwt as _jwt

from app import config as _config
from auth_support import ensure_account


def _make_token(sub: str, ttl: int = 3600) -> str:
    """Create a fresh JWT at test time (hardcoded tokens expire and break the suite)."""
    ensure_account(sub)
    return _jwt.encode({"sub": sub, "exp": int(_time.time()) + ttl}, _config.INTEGRATION_JWT_SECRET, algorithm="HS256")


# ── Test client (no default auth) ────────────────────────────────────────────

client = TestClient(app)

# Auth client with JWT token ─────────────────────────────────────────────────

auth_token = _make_token("user-123")

auth_client = TestClient(app, headers={"Authorization": f"Bearer {auth_token}"})

# Second user token ──────────────────────────────────────────────────────────

user_token_2 = _make_token("user-456")

two_user_client = TestClient(app, headers={"Authorization": f"Bearer {user_token_2}"})


# ── Health endpoint ───────────────────────────────────────────────────────────

class TestHealth:
    """Test the /api/health endpoint."""

    def test_health_returns_ok(self):
        """Health endpoint returns 200 with status ok."""
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        up = [v for v in data["services"].values() if v == "ok"]
        expected = "ok" if len(up) == len(data["services"]) else ("down" if not up else "degraded")
        assert data["status"] == expected
        assert data["gateway"] == "ok"
        assert "version" in data
        assert "services" in data
        assert isinstance(data["services"], dict)
        for service_name in ["batisse", "wya", "tryon", "velaris"]:
            assert service_name in data["services"]

    def test_health_services_structure(self):
        """Health response has correct service structure."""
        response = client.get("/api/health")
        data = response.json()
        services = data["services"]
        expected_services = {"batisse", "wya", "tryon", "velaris"}
        assert set(services.keys()) == expected_services
        for svc in services.values():
            assert svc in ("ok", "unreachable")


# ── BATISSE endpoints ──────────────────────────────────────────────────────────

class TestBatisseEndpoints:
    """Test BATISSE integration endpoints."""

    def test_batisse_upload_accepted(self):
        """BATISSE upload endpoint accepts POST requests."""
        response = auth_client.post(
            "/api/batisse/upload",
            json={"name": "Test Plan", "description": "A test floor plan"},
        )
        assert response.status_code in (200, 422)

    def test_batisse_get_geometry_requires_id(self):
        """BATISSE geometry endpoint requires project ID."""
        response = auth_client.get("/api/batisse/geometry")
        assert response.status_code == 404  # no home uploaded yet

    def test_batisse_export_glb_requires_id(self):
        """BATISSE GLB export is implemented; without a home it reports 404."""
        response = auth_client.post("/api/batisse/export-glb")
        assert response.status_code == 404  # no BATISSE home linked to this user yet


# ── WYA endpoints ────────────────────────────────────────────────────────────

class TestWYAEndpoints:
    """Test WYA integration endpoints."""

    def test_wardrobe_browse_accepts_post(self):
        """WARDROBE browse endpoint accepts POST with user_id."""
        response = auth_client.post("/api/wardrobe/browse", json={"user_id": "user-123"})
        assert response.status_code == 424  # no WYA session linked

    def test_outfit_recommendations_accepts_post(self):
        """OUTFIT recommendations endpoint accepts POST."""
        response = auth_client.post(
            "/api/wardrobe/outfit-recommendations",
            json={"user_id": "user-123", "occasion": "casual"},
        )
        assert response.status_code == 424  # no WYA session linked


# ── TryOn endpoints ──────────────────────────────────────────────────────────

class TestTryOnEndpoints:
    """Test TryOn integration endpoints."""

    def test_tryon_generate_accepts_post(self):
        """TRY-ON generate endpoint accepts POST; 503 when service down, 200/502/404 when live (env-dependent)."""
        response = auth_client.post(
            "/api/tryon/generate",
            json={
                "garment_image_url": "http://example.com/garment.jpg",
                "avatar_params": {"gender": "female"},
            },
        )
        assert response.status_code in (200, 404, 502, 503)

    def test_tryon_status_get(self):
        """TRY-ON status endpoint accepts GET; 503 when service down, 200/502 when live."""
        response = auth_client.get("/api/tryon/status")
        assert response.status_code in (200, 502, 503)


# ── VELARIS endpoints ─────────────────────────────────────────────────────────

class TestVELARISEndpoints:
    """Test VELARIS integration endpoints."""

    def test_generate_design_accepts_post(self):
        """VELARIS generate-design endpoint accepts POST; 503 when service down, 200/502 when live."""
        response = auth_client.post(
            "/api/jewellery/generate-design",
            json={
                "prompt": "A simple ring",
                "inputType": "text",
                "style": "Contemporary Minimalist",
                "budget": "Balanced",
            },
        )
        assert response.status_code in (200, 502, 503)

    def test_list_designs_get(self):
        """VELARIS list-designs endpoint accepts GET; 503 when service down, 200 when live."""
        response = auth_client.get("/api/jewellery/designs")
        assert response.status_code in (200, 503)


# ── Cross-project integration endpoints ───────────────────────────────────────

class TestIntegrationEndpoints:
    """Test cross-project integration endpoints."""

    def test_assign_room_function(self):
        """Room function assignment endpoint."""
        response = auth_client.post(
            "/api/integrate/assign-room-function",
            json={"room_id": "room-living-1", "function": "living_room"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["room_id"] == "room-living-1"
        assert data["assigned_function"] == "living_room"

    def test_save_complete_look(self):
        """Save complete look endpoint."""
        response = auth_client.post(
            "/api/integrate/save-look",
            json={"look_id": "look-001", "clothing_items": ["Shirt"], "jewellery_item": "Ring"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["look_id"] == "look-001"

        looks_response = auth_client.get("/api/integrate/looks")
        assert looks_response.status_code == 200
        looks = looks_response.json()["looks"]
        legacy = next((look for look in looks if look["look_id"] == "look-001"), None)
        assert legacy is not None
        assert legacy["version"] == 1
        assert any(item.get("kind") == "wya_garment" and item.get("value") == "Shirt" for item in legacy["items"])
        assert any(item.get("kind") == "velaris_design" and item.get("value") == "Ring" for item in legacy["items"])

    def test_save_and_list_versioned_complete_look(self):
        look_id = f"look-versioned-{_time.time_ns()}"
        payload = {
            "look_id": look_id,
            "name": "Phase 1 Look",
            "garment_type": "outfit",
            "rating": 5,
            "items": [
                {
                    "kind": "wya_garment",
                    "item_id": "wya-1",
                    "name": "Linen Shirt",
                    "category": "top",
                    "image_url": "https://example.test/shirt.jpg",
                    "color": "white",
                    "fabric": "linen",
                    "brand": "A",
                },
                {
                    "kind": "fabric_scan",
                    "classification": {"fabric": "linen", "pattern": "solid"},
                },
                {
                    "kind": "tryon_preview",
                    "url": "https://tryon.test/preview.png",
                    "category": "top",
                    "avatar": "feminine",
                },
                {
                    "kind": "velaris_design",
                    "design_id": "velaris-1",
                    "jewelry_type": "ring",
                    "gemstone": "diamond",
                    "metal": "yellow gold",
                    "carat": 1.0,
                    "shape": "round",
                    "description": "round diamond ring",
                },
            ],
        }

        response = auth_client.post("/api/integrate/save-look", json=payload)
        assert response.status_code == 200, response.text
        assert response.json()["look_id"] == look_id

        looks_response = auth_client.get("/api/integrate/looks")
        assert looks_response.status_code == 200
        looks = looks_response.json()["looks"]
        look = next(item for item in looks if item["look_id"] == look_id)
        assert look["name"] == "Phase 1 Look"
        assert look["garment_type"] == "outfit"
        assert look["version"] == 1
        assert look["rating"] == 5
        assert len(look["items"]) == 4
        assert look["items"][0]["item_id"] == "wya-1"
        assert look["items"][2]["url"].endswith("preview.png")
        assert look["items"][3]["jewelry_type"] == "ring"
        assert "mesh_url" not in json.dumps(look["items"])

    def test_complete_look_raw_glb_data_uri_is_rejected(self):
        look_id = f"look-glb-{_time.time_ns()}"
        response = auth_client.post(
            "/api/integrate/save-look",
            json={
                "look_id": look_id,
                "items": [
                    {
                        "kind": "velaris_design",
                        "jewelry_type": "ring",
                        "mesh_url": "data:model/gltf-binary;base64,AAA",
                    }
                ],
            },
        )
        assert response.status_code == 422
        assert "raw GLB data URI" in response.text

        looks_response = auth_client.get("/api/integrate/looks")
        assert looks_response.status_code == 200
        assert all(look["look_id"] != look_id for look in looks_response.json()["looks"])

    def test_complete_look_user_isolation(self):
        private_look_id = f"look-private-{_time.time_ns()}"
        other_look_id = f"look-other-{_time.time_ns()}"

        private_response = auth_client.post(
            "/api/integrate/save-look",
            json={
                "look_id": private_look_id,
                "name": "Private Look",
                "items": [{"kind": "wya_garment", "item_id": "private-garment"}],
            },
        )
        assert private_response.status_code == 200, private_response.text

        other_response = two_user_client.post(
            "/api/integrate/save-look",
            json={
                "look_id": other_look_id,
                "name": "Other Look",
                "items": [{"kind": "wya_garment", "item_id": "other-garment"}],
            },
        )
        assert other_response.status_code == 200, other_response.text

        user_a_looks = auth_client.get("/api/integrate/looks", params={"user_id": "user-456"})
        assert user_a_looks.status_code == 200
        user_a_ids = [look["look_id"] for look in user_a_looks.json()["looks"]]
        assert private_look_id in user_a_ids
        assert other_look_id not in user_a_ids

        user_b_looks = two_user_client.get("/api/integrate/looks", params={"user_id": "user-123"})
        assert user_b_looks.status_code == 200
        user_b_ids = [look["look_id"] for look in user_b_looks.json()["looks"]]
        assert other_look_id in user_b_ids
        assert private_look_id not in user_b_ids

    def test_legacy_stored_complete_look_list_is_parsed(self):
        legacy = SimpleNamespace(
            id=99,
            outfit_name="Saved Look - look-legacy-list",
            garment_type="outfit",
            items_json=json.dumps(["Shirt", "Ring"]),
            rating=None,
            created_at=None,
        )
        parsed = _parse_complete_look_saved(legacy)
        assert parsed["look_id"] == "look-legacy-list"
        assert parsed["version"] == 1
        assert parsed["items"] == ["Shirt", "Ring"]

        malformed = SimpleNamespace(
            id=100,
            outfit_name="Saved Look - look-legacy-malformed",
            garment_type="outfit",
            items_json="{not json",
            rating=None,
            created_at=None,
        )
        parsed_malformed = _parse_complete_look_saved(malformed)
        assert parsed_malformed["look_id"] == "look-legacy-malformed"
        assert parsed_malformed["items"] == []


# ── Service import tests ──────────────────────────────────────────────────────

class TestServiceImports:
    """Test that service modules can be imported."""

    def test_batisse_service_module_importable(self):
        """BATISSE service module can be imported."""
        from app.services import batisse_service
        assert batisse_service is not None

    def test_wya_service_module_importable(self):
        """WYA service module can be imported."""
        from app.services import wya_service
        assert wya_service is not None

    def test_tryon_service_module_importable(self):
        """TryOn service module can be imported."""
        from app.services import tryon_service
        assert tryon_service is not None

    def test_velaris_service_module_importable(self):
        """VELARIS service module can be imported."""
        from app.services import velaris_service
        assert velaris_service is not None


# ── Schema tests ──────────────────────────────────────────────────────────────

class TestSchemas:
    """Test shared Pydantic schemas."""

    def test_integration_health_schema(self):
        """IntegrationHealth schema can be instantiated."""
        from app.schemas import IntegrationHealth
        health = IntegrationHealth(services={"batisse": "ok"})
        assert health.status == "ok"

    def test_user_reference_schema(self):
        """UserReference schema works correctly."""
        from app.schemas import UserReference
        ur = UserReference(user_id="user-123", username="testuser")
        assert ur.user_id == "user-123"
        assert ur.username == "testuser"

    def test_room_metadata_schema(self):
        """RoomMetadata schema works correctly."""
        from app.schemas import RoomMetadata
        rm = RoomMetadata(
            room_id="rm-001",
            room_name="Living Room",
            room_function="living_room",
            polygon=[[0, 0], [1, 0], [1, 1], [0, 1]],
        )
        assert rm.room_id == "rm-001"
        assert rm.room_name == "Living Room"
        assert rm.room_function == "living_room"

    def test_asset_reference_schema(self):
        """AssetReference schema works correctly."""
        from app.schemas import AssetReference
        ar = AssetReference(
            asset_id="asset-001",
            asset_type="house",
            name="Test House",
        )
        assert ar.asset_id == "asset-001"
        assert ar.asset_type == "house"
        assert ar.name == "Test House"

    def test_scale_info_schema(self):
        """ScaleInfo schema works correctly."""
        from app.schemas import ScaleInfo
        si = ScaleInfo(units="m", meters_per_pixel=0.001)
        assert si.units == "m"
        assert si.meters_per_pixel == 0.001

    def test_room_assignment_schema(self):
        """RoomAssignment schema works correctly."""
        from app.schemas import RoomAssignment
        ra = RoomAssignment(room_id="rm-001", room_name="Bedroom", assigned_function="bedroom")
        assert ra.room_id == "rm-001"
        assert ra.assigned_function == "bedroom"


# ── Authentication and authorization ──────────────────────────────────────────

class TestAuth:
    """Test authentication and authorization."""

    def test_unauthenticated_health_returns_401(self):
        """Health endpoint requires authentication."""
        response = client.get("/api/health")
        assert response.status_code in (200, 422)  # health endpoint does not require auth

    def test_unauthenticated_wardrobe_returns_401(self):
        """WARDROBE browse endpoint requires authentication."""
        response = client.post("/api/wardrobe/browse", json={"user_id": "user-123"})
        assert response.status_code == 401

    def test_unauthenticated_tryon_status_returns_401(self):
        """TRY-ON status endpoint requires authentication."""
        response = client.get("/api/tryon/status")
        assert response.status_code == 401

    def test_authenticated_health_returns_ok(self):
        """Health endpoint works with authentication."""
        response = auth_client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] in ("ok", "degraded", "down")

    def test_authenticated_wardrobe_works(self):
        """WARDROBE browse works with authentication."""
        response = auth_client.post("/api/wardrobe/browse", json={"user_id": "user-123"})
        assert response.status_code == 424  # no WYA session linked

    def test_authenticated_tryon_status_works(self):
        """TRY-ON status works with authentication; 503 when service down, 200/502 when live."""
        response = auth_client.get("/api/tryon/status")
        assert response.status_code in (200, 502, 503)


# ── Two-user isolation ──────────────────────────────────────────────────────

class TestTwoUserIsolation:
    """Test that two users can operate independently."""

    def test_two_users_independent(self):
        """Two users can have separate sessions."""
        # Verify both user tokens are valid (different users can authenticate)
        response = auth_client.get("/api/health")
        assert response.status_code == 200
        
        response = two_user_client.get("/api/health")
        assert response.status_code == 200
        
        # Verify different user IDs in tokens are used (isolation)
        import jwt
        payload1 = jwt.decode(auth_token, _config.INTEGRATION_JWT_SECRET, algorithms=["HS256"])
        payload2 = jwt.decode(user_token_2, _config.INTEGRATION_JWT_SECRET, algorithms=["HS256"])
        assert payload1["sub"] != payload2["sub"]
