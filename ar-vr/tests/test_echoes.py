"""ECHOES — "The Lane Remembers" backend tests.

Covers capture limits, privacy/opt-out, blocklist, retention, server-resolved
outfits, deterministic district trends, two-account inspection and the
honest try-this-look shop resolution.
"""
from __future__ import annotations

import time

import pytest
import sqlalchemy
from app import auth, database, echoes
from app.main import app
from app.services import inventory_service
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'echoes.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def wear(user_id: str, *, item_id: str = "mall:mall-denim-0", slot: str = "top",
         color: str = "#1F6B4A", name: str = "Indigo straight jeans") -> None:
    """Give the user a canonical worn outfit + ownership (server-resolved)."""
    db = database.get_db_session()
    try:
        if db.query(database.AvatarProfiles).filter_by(user_id=user_id).first() is None:
            db.add(database.AvatarProfiles(user_id=user_id, primary_color="#1F6B4A"))
        existing = db.query(database.AvatarEquippedItems).filter_by(user_id=user_id, slot=slot).first()
        if existing is None:
            db.add(database.AvatarEquippedItems(
                user_id=user_id, slot=slot, source="mall", item_id=item_id,
                name=name, category="clothing", color=color,
            ))
        inventory_service.grant(
            db, user_id, item_id=item_id, source="mall", kind="garment",
            name=name, appearance={"color": color}, transaction_id=f"test-{user_id}-{item_id}",
        )
        db.commit()
    finally:
        db.close()


def capture(test_client, user_id: str, anchor_id: str = "lane:fountain",
            activity: str = "linger", frames=None):
    return test_client.post(
        "/api/echoes/capture",
        headers=headers(user_id),
        json={
            "anchor_id": anchor_id,
            "activity_id": activity,
            "pose_keyframes": frames or [
                {"t": 0, "x": 3.5, "y": 0, "z": -2.0, "yaw": 0},
                {"t": 2, "x": 3.6, "y": 0, "z": -2.1, "yaw": 0.4},
            ],
        },
    )


def test_anchors_cover_lane_and_all_venues(client):
    response = client.get("/api/echoes/anchors", headers=headers("echo-anchors"))
    assert response.status_code == 200, response.text
    anchors = response.json()["anchors"]
    assert len(anchors) >= 30
    assert {a["district"] for a in anchors} >= {"lane", "residential", "commercial", "recreational", "cultural"}
    venue_anchors = [a for a in anchors if a["kind"] == "venue"]
    assert len({a["venue_id"] for a in venue_anchors}) == 24


def test_settings_default_on_and_explained(client):
    response = client.get("/api/echoes/settings", headers=headers("echo-settings"))
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is True
    assert "anonymous" in body["explanation"].lower()


def test_capture_resolves_outfit_server_side_and_anonymises(client):
    user = "echo-capture"
    wear(user, item_id="mall:mall-denim-0", slot="top", color="#1F6B4A")
    response = capture(client, user)
    assert response.status_code == 200, response.text
    echo = response.json()["echo"]
    assert echo["owner_label"] == "A resident"
    assert "owner_id" not in echo
    outfit_ids = {item["item_id"] for item in echo["outfit"]}
    assert "mall:mall-denim-0" in outfit_ids
    # Client-declared outfits are impossible: the body has no outfit field.
    assert "outfit" not in response.request.content.decode()


def test_capture_rejects_unknown_anchor_and_bad_keyframes(client):
    bad_anchor = capture(client, "echo-bad-anchor", anchor_id="lane:nowhere")
    assert bad_anchor.status_code == 404
    too_long = capture(client, "echo-bad-frames", frames=[
        {"t": 0, "x": 0, "y": 0, "z": 0, "yaw": 0},
        {"t": 30, "x": 0, "y": 0, "z": 0, "yaw": 0},
    ])
    assert too_long.status_code == 422


def test_capture_dedupes_then_enforces_cooldown(client):
    user = "echo-dedupe"
    first = capture(client, user)
    assert first.status_code == 200
    duplicate = capture(client, user)
    assert duplicate.status_code == 200
    assert duplicate.json()["deduplicated"] is True
    # A genuinely different moment at the same anchor hits the cooldown.
    moved = capture(client, user, activity="dance")
    assert moved.status_code == 429


def test_opt_out_blocks_capture_and_hides_existing(client):
    user = "echo-optout"
    wear(user)
    made = capture(client, user)
    assert made.status_code == 200
    echo_id = made.json()["echo"]["echo_id"]

    off = client.put("/api/echoes/settings", headers=headers(user), json={"enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False
    blocked = capture(client, user, activity="dance")
    assert blocked.status_code == 403

    viewer = headers("echo-viewer")
    listing = client.get("/api/echoes?anchor_id=lane:fountain", headers=viewer)
    assert echo_id not in {e["echo_id"] for e in listing.json()["echoes"]}


def test_forget_deletes_every_echo(client):
    user = "echo-forget"
    wear(user)
    assert capture(client, user).status_code == 200
    forgot = client.post("/api/echoes/forget", headers=headers(user))
    assert forgot.status_code == 200
    assert forgot.json()["forgotten"] == 1
    listing = client.get("/api/echoes?anchor_id=lane:fountain", headers=headers("echo-forget-viewer"))
    assert [e for e in listing.json()["echoes"] if e["mine"]] == []


def test_blocklist_hides_echoes(client):
    author, viewer = "echo-blocked-author", "echo-blocker"
    wear(author)
    echo_id = capture(client, author).json()["echo"]["echo_id"]
    db = database.get_db_session()
    try:
        db.add(database.UserBlock(blocker_id=viewer, blocked_id=author))
        db.commit()
    finally:
        db.close()
    listing = client.get("/api/echoes?anchor_id=lane:fountain", headers=headers(viewer))
    assert echo_id not in {e["echo_id"] for e in listing.json()["echoes"]}
    hidden = client.post(f"/api/echoes/{echo_id}/inspect", headers=headers(viewer))
    assert hidden.status_code == 404


def test_retention_ring_buffer_keeps_newest(client):
    db = database.get_db_session()
    try:
        now = time.time()
        for index in range(echoes.MAX_PER_ANCHOR + 4):
            db.add(database.Echoes(
                echo_id=f"old-{index}", owner_id=f"retention-{index}",
                anchor_id="lane:bench", district="lane", activity_id="linger",
                pose_keyframes=[{"t": 0, "x": 0, "y": 0, "z": 0, "yaw": 0}],
                outfit=[], jewellery=[], palette=[], signature=f"sig-{index}",
                epoch=now - 1000 + index,
            ))
        db.commit()
    finally:
        db.close()
    wear("echo-retention-new")
    made = capture(client, "echo-retention-new", anchor_id="lane:bench")
    assert made.status_code == 200, made.text
    db = database.get_db_session()
    try:
        rows = db.query(database.Echoes).filter_by(anchor_id="lane:bench").order_by(database.Echoes.epoch).all()
        assert len(rows) == echoes.MAX_PER_ANCHOR
        assert rows[-1].echo_id == made.json()["echo"]["echo_id"]
    finally:
        db.close()


def test_inspect_resolves_owned_and_missing_items_with_real_price(client):
    author, viewer = "echo-inspect-author", "echo-inspect-viewer"
    wear(author, item_id="mall:mall-denim-0", slot="top")
    wear(author, item_id="mall:mall-denim-1", slot="outer")
    echo_id = capture(client, author).json()["echo"]["echo_id"]
    # Viewer owns the top only.
    wear(viewer, item_id="mall:mall-denim-0", slot="top")

    response = client.post(f"/api/echoes/{echo_id}/inspect", headers=headers(viewer))
    assert response.status_code == 200, response.text
    body = response.json()
    assert {i["item_id"] for i in body["try_on"]} == {"mall:mall-denim-0"}
    missing = {i["item_id"]: i for i in body["missing"]}
    assert "mall:mall-denim-1" in missing
    assert missing["mall:mall-denim-1"]["shop"]["price"] > 0
    assert missing["mall:mall-denim-1"]["shop"]["location"]


def test_inspection_inspires_owner_once_with_cosmetic(client):
    author, viewer, other = "echo-reward-author", "echo-reward-viewer", "echo-reward-other"
    wear(author)
    echo_id = capture(client, author).json()["echo"]["echo_id"]
    first = client.post(f"/api/echoes/{echo_id}/inspect", headers=headers(viewer))
    assert first.status_code == 200 and first.json()["inspired_owner"] is True
    second = client.post(f"/api/echoes/{echo_id}/inspect", headers=headers(other))
    assert second.status_code == 200 and second.json()["inspired_owner"] is True
    db = database.get_db_session()
    try:
        rewards = db.query(database.EchoInspirationRewards).filter_by(echo_id=echo_id).all()
        assert len(rewards) == 1
        owned = db.query(database.OwnedItems).filter_by(
            user_id=author, item_id="cosmetic:echo-inspiration"
        ).count()
        assert owned == 1
    finally:
        db.close()


def test_save_to_inspiration_requires_inspection(client):
    author, viewer = "echo-save-author", "echo-save-viewer"
    wear(author)
    echo_id = capture(client, author).json()["echo"]["echo_id"]
    too_soon = client.post(f"/api/echoes/{echo_id}/save", headers=headers(viewer), json={"saved": True})
    assert too_soon.status_code == 404
    client.post(f"/api/echoes/{echo_id}/inspect", headers=headers(viewer))
    saved = client.post(f"/api/echoes/{echo_id}/save", headers=headers(viewer), json={"saved": True})
    assert saved.status_code == 200 and saved.json()["saved_to_inspiration"] is True


def test_report_hides_echo_from_others(client):
    author, viewer = "echo-report-author", "echo-report-viewer"
    wear(author)
    echo_id = capture(client, author).json()["echo"]["echo_id"]
    reported = client.post(f"/api/echoes/{echo_id}/report", headers=headers(viewer), json={"reason": "spam"})
    assert reported.status_code == 200
    listing = client.get("/api/echoes?anchor_id=lane:fountain", headers=headers("echo-report-third"))
    assert echo_id not in {e["echo_id"] for e in listing.json()["echoes"]}


def test_district_trends_are_deterministic(client):
    author = "echo-trend-author"
    wear(author, color="#1F6B4A")
    assert capture(client, author, anchor_id="lane:dance-circle", activity="dance").status_code == 200
    first = client.get("/api/echoes/trends", headers=headers(author)).json()
    second = client.get("/api/echoes/trends", headers=headers(author)).json()
    assert first == second
    assert first["districts"]["lane"]["sample_size"] >= 1
    assert first["lane_mood"]
    assert first["most_active_district"]


def test_nearby_returns_anchor_distance(client):
    author = "echo-nearby-author"
    wear(author)
    assert capture(client, author, anchor_id="lane:fountain").status_code == 200
    response = client.get("/api/echoes/nearby?x=3.5&z=-2&radius=5", headers=headers("echo-nearby-viewer"))
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 1
    assert body["echoes"][0]["distance"] <= 5


def test_inspirations_endpoint_reports_real_inspections(client):
    author, viewer = "echo-book-author", "echo-book-viewer"
    wear(author)
    echo_id = capture(client, author).json()["echo"]["echo_id"]
    empty = client.get("/api/echoes/inspirations", headers=headers(author))
    assert empty.status_code == 200 and empty.json()["count"] == 0
    client.post(f"/api/echoes/{echo_id}/inspect", headers=headers(viewer))
    filled = client.get("/api/echoes/inspirations", headers=headers(author)).json()
    assert filled["count"] == 1
    assert filled["entries"][0]["echo_id"] == echo_id
