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
        f"sqlite:///{tmp_path / 'runway.db'}",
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


LOOK = {
    "items": [
        {"kind": "avatar_outfit", "slot": "top", "item_id": "silk-shirt", "name": "Silk shirt", "color": "#101010"},
        {"kind": "avatar_outfit", "slot": "bottom", "item_id": "wide-trouser", "name": "Wide trouser", "color": "#101010"},
        {"kind": "avatar_outfit", "slot": "shoes", "item_id": "heels", "name": "Heels", "color": "#d8b98a"},
    ],
}


def create_show(client, host="runway-host", **overrides):
    payload = {"title": "Midnight Salon", "theme": "winter gala", "venue_id": "lane-boutique", **overrides}
    response = client.post("/api/runway/shows", headers=headers_for(host), json=payload)
    assert response.status_code == 200, response.text
    return response.json()["show"]


def test_runway_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/runway/shows").status_code == 401
    assert isolated_client.post("/api/runway/shows", json={"title": "No auth"}).status_code == 401
    assert isolated_client.get("/api/runway/shows/show_missing").status_code == 401


def test_full_runway_flow_scores_and_closes(isolated_client):
    show = create_show(isolated_client)
    show_id = show["show_id"]
    assert show["status"] == "open"
    assert show["can_manage"] is True

    discovered = isolated_client.get("/api/runway/shows", headers=headers_for("runway-audience")).json()
    assert [entry["show_id"] for entry in discovered["shows"]] == [show_id]

    walk_a = isolated_client.post(f"/api/runway/shows/{show_id}/entries", headers=headers_for("runway-model-a"), json=LOOK)
    walk_b = isolated_client.post(f"/api/runway/shows/{show_id}/entries", headers=headers_for("runway-model-b"), json=LOOK)
    assert walk_a.status_code == 200, walk_a.text
    assert walk_b.status_code == 200, walk_b.text
    assert len(walk_b.json()["show"]["entries"]) == 2

    audience = headers_for("runway-audience")
    self_vote = isolated_client.post(f"/api/runway/shows/{show_id}/votes", headers=headers_for("runway-model-a"),
                                    json={"entry_user_id": "runway-model-a"})
    assert self_vote.status_code == 422
    missing_vote = isolated_client.post(f"/api/runway/shows/{show_id}/votes", headers=audience,
                                       json={"entry_user_id": "nobody"})
    assert missing_vote.status_code == 404
    vote = isolated_client.post(f"/api/runway/shows/{show_id}/votes", headers=audience,
                                json={"entry_user_id": "runway-model-a"})
    assert vote.status_code == 200, vote.text
    changed = isolated_client.post(f"/api/runway/shows/{show_id}/votes", headers=audience,
                                   json={"entry_user_id": "runway-model-b"})
    assert changed.status_code == 200
    assert changed.json()["show"]["my_vote"] == "runway-model-b"
    assert sum(entry["votes"] for entry in changed.json()["show"]["entries"]) == 1

    denied = isolated_client.post(f"/api/runway/shows/{show_id}/close", headers=headers_for("runway-stranger"))
    assert denied.status_code == 403

    closed = isolated_client.post(f"/api/runway/shows/{show_id}/close", headers=headers_for("runway-host"))
    assert closed.status_code == 200, closed.text
    payload = closed.json()["show"]
    assert payload["status"] == "closed"
    assert payload["judging"]["winner_user_id"] == "runway-model-b"
    scores = {entry["user_id"]: entry["score"] for entry in payload["entries"]}
    assert scores["runway-model-b"]["rank"] == 1
    assert scores["runway-model-a"]["rank"] == 2
    for score in scores.values():
        assert {"judge_total", "audience", "total", "rank"} <= set(score)

    late_entry = isolated_client.post(f"/api/runway/shows/{show_id}/entries", headers=headers_for("runway-late"), json=LOOK)
    assert late_entry.status_code == 409
    late_vote = isolated_client.post(f"/api/runway/shows/{show_id}/votes", headers=headers_for("runway-late"),
                                     json={"entry_user_id": "runway-model-a"})
    assert late_vote.status_code == 409
    again = isolated_client.post(f"/api/runway/shows/{show_id}/close", headers=headers_for("runway-host"))
    assert again.status_code == 200


def test_one_entry_per_player_and_bounded_lineup(isolated_client):
    show = create_show(isolated_client, max_entries=2)
    show_id = show["show_id"]
    first = isolated_client.post(f"/api/runway/shows/{show_id}/entries", headers=headers_for("solo-model"), json=LOOK)
    assert first.status_code == 200
    second = isolated_client.post(f"/api/runway/shows/{show_id}/entries", headers=headers_for("solo-model"),
                                  json={"items": LOOK["items"][:1], "note": "edited"})
    assert second.status_code == 200
    entries = second.json()["show"]["entries"]
    assert len(entries) == 1
    assert len(entries[0]["look"]["items"]) == 1

    assert isolated_client.post(f"/api/runway/shows/{show_id}/entries", headers=headers_for("second-model"), json=LOOK).status_code == 200
    full = isolated_client.post(f"/api/runway/shows/{show_id}/entries", headers=headers_for("third-model"), json=LOOK)
    assert full.status_code == 409


def test_runway_rejects_embedded_data_urls(isolated_client):
    show = create_show(isolated_client)
    response = isolated_client.post(
        f"/api/runway/shows/{show['show_id']}/entries",
        headers=headers_for("unsafe-model"),
        json={"items": [{"kind": "avatar_outfit", "item_id": "x", "image_url": "data:image/png;base64,AAAA"}]},
    )
    assert response.status_code == 422


def test_brand_managers_can_close_a_label_show(isolated_client):
    brand = isolated_client.post(
        "/api/fashion/brands", headers=headers_for("runway-brand-owner"), json={"name": "Runway House"},
    ).json()["brand"]
    ensure_account("runway-manager")
    added = isolated_client.post(
        f"/api/fashion/brands/{brand['brand_id']}/members",
        headers=headers_for("runway-brand-owner"),
        json={"target_user_id": "runway-manager", "role": "manager"},
    )
    assert added.status_code == 200, added.text
    show = create_show(isolated_client, host="runway-brand-owner", brand_id=brand["brand_id"])
    isolated_client.post(f"/api/runway/shows/{show['show_id']}/entries", headers=headers_for("brand-model"), json=LOOK)
    closed = isolated_client.post(f"/api/runway/shows/{show['show_id']}/close", headers=headers_for("runway-manager"))
    assert closed.status_code == 200, closed.text
    outsider = create_show(isolated_client, host="runway-brand-owner", brand_id=brand["brand_id"], title="Second")
    isolated_client.post(f"/api/runway/shows/{outsider['show_id']}/entries", headers=headers_for("brand-model"), json=LOOK)
    assert isolated_client.post(
        f"/api/runway/shows/{outsider['show_id']}/close", headers=headers_for("runway-outsider")
    ).status_code == 403
