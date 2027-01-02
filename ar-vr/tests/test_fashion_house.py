import pytest
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'fashion-house.db'}",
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


def headers_for(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def create_brand(client, user_id, name="Atelier Nyx", **overrides):
    payload = {
        "name": name,
        "tagline": "Quiet structure",
        "description": "Tailoring for the night.",
        "aesthetic": "minimal tailoring",
        "price_tier": "luxury",
        "palette": ["#101010", "#d8b98a"],
        "logo": {"text": "AN", "color": "#d8b98a", "shape": "monogram"},
        **overrides,
    }
    response = client.post("/api/fashion/brands", headers=headers_for(user_id), json=payload)
    assert response.status_code == 200, response.text
    return response.json()["brand"]


def test_fashion_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/fashion/brands").status_code == 401
    assert isolated_client.post("/api/fashion/brands", json={"name": "No auth"}).status_code == 401
    assert isolated_client.get("/api/fashion/collections/col_missing").status_code == 401


def test_create_brand_assigns_slug_owner_and_limits(isolated_client):
    first = create_brand(isolated_client, "brand-owner")
    assert first["owner_id"] == "brand-owner"
    assert first["my_role"] == "owner"
    assert first["slug"] == "atelier-nyx"
    assert first["members"] == [{"user_id": "brand-owner", "role": "owner"}]

    second = create_brand(isolated_client, "brand-owner", name="Atelier Nyx")
    assert second["slug"] == "atelier-nyx-2"

    third = create_brand(isolated_client, "brand-owner", name="Third Label")
    assert third["brand_id"] != first["brand_id"]

    fourth = isolated_client.post(
        "/api/fashion/brands", headers=headers_for("brand-owner"), json={"name": "Fourth Label"},
    )
    assert fourth.status_code == 409


def test_brand_visibility_and_ownership(isolated_client):
    owner = "visibility-owner"
    public = create_brand(isolated_client, owner, name="Public Label")
    private = create_brand(isolated_client, owner, name="Private Label", visibility="private")

    mine = isolated_client.get("/api/fashion/brands?mine=true", headers=headers_for(owner)).json()
    assert {brand["brand_id"] for brand in mine["brands"]} == {public["brand_id"], private["brand_id"]}

    stranger = "visibility-stranger"
    discovery = isolated_client.get("/api/fashion/brands", headers=headers_for(stranger)).json()
    assert [brand["brand_id"] for brand in discovery["brands"]] == [public["brand_id"]]
    assert isolated_client.get(f"/api/fashion/brands/{private['brand_id']}", headers=headers_for(stranger)).status_code == 404

    forbidden = isolated_client.patch(
        f"/api/fashion/brands/{public['brand_id']}",
        headers=headers_for(stranger),
        json={"tagline": "stolen"},
    )
    assert forbidden.status_code == 403

    updated = isolated_client.patch(
        f"/api/fashion/brands/{public['brand_id']}",
        headers=headers_for(owner),
        json={"tagline": "new line", "palette": ["#ffffff"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["brand"]["tagline"] == "new line"
    assert updated.json()["brand"]["palette"] == ["#ffffff"]

    bad_palette = isolated_client.patch(
        f"/api/fashion/brands/{public['brand_id']}",
        headers=headers_for(owner),
        json={"palette": ["not-a-colour"]},
    )
    assert bad_palette.status_code == 422


def test_following_is_idempotent_and_counted(isolated_client):
    brand = create_brand(isolated_client, "follow-owner", name="Followed House")
    fan = "follow-fan"
    first = isolated_client.post(f"/api/fashion/brands/{brand['brand_id']}/follow", headers=headers_for(fan))
    assert first.status_code == 200, first.text
    assert first.json()["brand"]["followers"] == 1
    assert first.json()["brand"]["following"] is True

    again = isolated_client.post(f"/api/fashion/brands/{brand['brand_id']}/follow", headers=headers_for(fan))
    assert again.json()["brand"]["followers"] == 1

    gone = isolated_client.delete(f"/api/fashion/brands/{brand['brand_id']}/follow", headers=headers_for(fan))
    assert gone.json()["brand"]["followers"] == 0
    assert gone.json()["brand"]["following"] is False


def test_team_roles_are_enforced(isolated_client):
    brand = create_brand(isolated_client, "team-owner", name="Team House")
    brand_id = brand["brand_id"]
    designer = "team-designer"
    ensure_account(designer)

    added = isolated_client.post(
        f"/api/fashion/brands/{brand_id}/members",
        headers=headers_for("team-owner"),
        json={"target_user_id": designer, "role": "designer"},
    )
    assert added.status_code == 200, added.text
    assert {member["user_id"]: member["role"] for member in added.json()["brand"]["members"]}[designer] == "designer"

    denied = isolated_client.post(
        f"/api/fashion/brands/{brand_id}/members",
        headers=headers_for(designer),
        json={"target_user_id": "someone", "role": "model"},
    )
    assert denied.status_code == 403

    owner_removal = isolated_client.delete(
        f"/api/fashion/brands/{brand_id}/members/team-owner", headers=headers_for("team-owner"),
    )
    assert owner_removal.status_code == 422

    removed = isolated_client.delete(
        f"/api/fashion/brands/{brand_id}/members/{designer}", headers=headers_for("team-owner"),
    )
    assert removed.status_code == 200
    assert designer not in [member["user_id"] for member in removed.json()["brand"]["members"]]


def test_collection_lifecycle_and_validation(isolated_client):
    brand = create_brand(isolated_client, "collection-owner", name="Collection House")
    brand_id = brand["brand_id"]
    owner_headers = headers_for("collection-owner")
    look = {
        "name": "Midnight suit",
        "items": [
            {"kind": "avatar_outfit", "slot": "top", "item_id": "wya-shirt", "name": "Silk shirt", "color": "#101010", "unknown": "dropped"},
            {"kind": "avatar_outfit", "slot": "shoes", "item_id": "wya-heels", "name": "Heels"},
        ],
    }
    created = isolated_client.post(
        f"/api/fashion/brands/{brand_id}/collections",
        headers=owner_headers,
        json={"title": "Nocturne", "season": "autumn", "year": 2026, "looks": [look]},
    )
    assert created.status_code == 200, created.text
    collection = created.json()["collection"]
    assert collection["status"] == "draft"
    assert "unknown" not in collection["looks"][0]["items"][0]

    stranger_headers = headers_for("collection-stranger")
    assert isolated_client.get(f"/api/fashion/collections/{collection['collection_id']}", headers=stranger_headers).status_code == 404

    published = isolated_client.post(
        f"/api/fashion/collections/{collection['collection_id']}/status",
        headers=owner_headers,
        json={"status": "published"},
    )
    assert published.status_code == 200, published.text
    assert published.json()["collection"]["status"] == "published"
    assert published.json()["collection"]["published_at"]
    visible = isolated_client.get(f"/api/fashion/collections/{collection['collection_id']}", headers=stranger_headers)
    assert visible.status_code == 200, visible.text

    bad_look = isolated_client.post(
        f"/api/fashion/brands/{brand_id}/collections",
        headers=owner_headers,
        json={"title": "Unsafe", "looks": [{"items": [{"image_url": "data:image/png;base64,AAAA"}]}]},
    )
    assert bad_look.status_code == 422

    bad_season = isolated_client.post(
        f"/api/fashion/brands/{brand_id}/collections",
        headers=owner_headers,
        json={"title": "Wrong season", "season": "monsoon"},
    )
    assert bad_season.status_code == 422

    no_looks = isolated_client.post(
        f"/api/fashion/brands/{brand_id}/collections",
        headers=owner_headers,
        json={"title": "Empty"},
    ).json()["collection"]
    empty_publish = isolated_client.post(
        f"/api/fashion/collections/{no_looks['collection_id']}/status",
        headers=owner_headers,
        json={"status": "published"},
    )
    assert empty_publish.status_code == 422


def test_collection_writes_require_brand_membership(isolated_client):
    brand_a = create_brand(isolated_client, "member-a", name="House A")
    brand_b = create_brand(isolated_client, "member-b", name="House B")
    denied = isolated_client.post(
        f"/api/fashion/brands/{brand_b['brand_id']}/collections",
        headers=headers_for("member-a"),
        json={"title": "Not mine"},
    )
    assert denied.status_code == 403

    allowed = isolated_client.post(
        f"/api/fashion/brands/{brand_a['brand_id']}/collections",
        headers=headers_for("member-a"),
        json={"title": "Mine"},
    )
    assert allowed.status_code == 200
