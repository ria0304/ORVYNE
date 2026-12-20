"""Priority 6 backend: marketplace ownership reaches the game world.

Seller creates a home-design with furniture objects, publishes it, the
listing is moderated active, a buyer purchases with ORV, ownership grants
read access to the scene, and furniture the buyer then places in their
game home build counts toward the Interior Designer career. Also pins the
destination quest templates + new birthday quests for the expanded cast.
"""

from __future__ import annotations

import pytest
from app import auth, careers, config, database
from app.game.engine.events import QUEST_TEMPLATES, _quest_for_day
from app.game.engine.missions import MISSIONS
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DESTINATION_IDS = {
    "luxury-residences", "apartment-towers", "waterfront-residences",
    "mountain-retreats", "countryside-villas", "luxury-shopping-avenue",
    "jewellery-district", "furniture-market", "technology-centre",
    "libraries-bookstores", "food-markets", "entertainment-complex",
    "orvyne-beach", "island-getaway", "botanical-gardens", "theme-parks",
    "sports-complex", "wellness-centre", "orvyne-museum", "art-galleries",
    "historical-quarter", "concert-venues", "theatres", "cultural-festivals",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/creator_gameplay.db", future=True,
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_purchase_grants_scene_access_and_home_furniture_counts_for_career(client: TestClient):
    seller, buyer = "creator-seller", "creator-buyer"
    created = client.post("/api/creations", headers=headers(seller), json={
        "kind": "home-design",
        "title": "Sunny Lane corner",
        "data": {"objects": [
            {"asset_id": "furniture.sofa", "position": {"x": 2.5, "y": 0, "z": 1.5}, "color": "#223344"},
            {"asset_id": "decor.floor-lamp", "position": {"x": 4, "y": 0, "z": 3}},
        ]},
        "visibility": "private",
    })
    assert created.status_code == 201, created.text
    creation_id = created.json()["creation_id"]

    listed = client.post("/api/marketplace/listings", headers=headers(seller), json={
        "creation_id": creation_id, "category": "interior-design", "price_credits": 120,
    })
    assert listed.status_code == 201, listed.text
    listing_id = listed.json()["listing_id"]
    assert listed.json()["status"] == "pending_review"

    # Moderation flip (admin endpoint needs an admin account; flip directly).
    db = database.get_db_session()
    try:
        row = db.query(database.MarketplaceListings).filter_by(listing_id=listing_id).first()
        row.status = "active"
        db.commit()
    finally:
        db.close()

    found = client.get("/api/marketplace/listings?q=Sunny", headers=headers(buyer))
    assert found.status_code == 200, found.text
    assert [row["listing_id"] for row in found.json()["listings"]] == [listing_id]

    bought = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=headers(buyer), json={})
    assert bought.status_code == 200, bought.text

    owned = client.get("/api/marketplace/owned", headers=headers(buyer))
    assert owned.status_code == 200, owned.text
    assert [row["creation_id"] for row in owned.json()["owned"]] == [creation_id]

    # Ownership grants viewer access to the scene document.
    scene = client.get(f"/api/creations/{creation_id}", headers=headers(buyer))
    assert scene.status_code == 200, scene.text
    assets = [obj["asset_id"] for obj in scene.json()["data"]["objects"]]
    assert assets == ["furniture.sofa", "decor.floor-lamp"]

    # Placing the bought pieces in the game home build counts for the career.
    db = database.get_db_session()
    try:
        assert careers.count_requirement(db, buyer, "furniture_placed") == 0
    finally:
        db.close()
    put = client.put("/api/game/home/build", headers=headers(buyer), json={
        "furniture": [
            {"id": "sofa-1", "kind": "sofa", "room_id": "living", "x": 2.5, "z": 1.5, "rotation": 0, "color": "#223344"},
            {"id": "lamp-1", "kind": "lamp", "room_id": "living", "x": 4, "z": 3, "rotation": 0, "color": "#d8b98a"},
        ],
    })
    assert put.status_code == 200, put.text
    db = database.get_db_session()
    try:
        assert careers.count_requirement(db, buyer, "furniture_placed") == 2
    finally:
        db.close()


def test_destination_quests_use_real_catalogue_venues_and_new_givers():
    destination_templates = [t for t in QUEST_TEMPLATES if t["kind"] == "destination"]
    assert len(destination_templates) >= 6
    for template in destination_templates:
        assert template["venue_id"] in DESTINATION_IDS, template
        assert template["giver_id"] in {"petra", "omar", "bea", "otto", "rhea"}


def test_birthday_quests_cover_the_expanded_cast():
    # Petra's birthday_day is 15 → day 15 (and 43, …) is her birthday quest.
    quest = _quest_for_day("someone", 15)
    assert quest["kind"] == "birthday"
    assert quest["giver_id"] in {"petra", "ines", "mara", "theo", "jun", "suki", "omar", "bea", "otto", "rhea"}


def test_new_missions_join_the_chain_with_unique_unlocks():
    assert MISSIONS["boutique-brave"]["giver_id"] == "petra"
    assert MISSIONS["boutique-brave"]["requires"] == "market-bright"
    assert MISSIONS["studio-portrait"]["requires"] == "boutique-brave"
    assert MISSIONS["market-morning"]["giver_id"] == "omar"
    assert MISSIONS["market-morning"]["requires"] == "studio-portrait"
    assert MISSIONS["harvest-layers"]["requires"] == "market-morning"
    unlocks = [m["unlock_key"] for m in MISSIONS.values()]
    assert len(unlocks) == len(set(unlocks))
    # Since Pack 3.2 the catalogue is a branching graph, not one linear chain:
    # 36 original + 6 career missions = 42 total; all unlock keys remain unique.
    # every requires target exists, no chain cycles, and the finale's ancestor
    # chain still terminates at the lane-welcome root.
    for mission_id, _mission in MISSIONS.items():
        seen = set()
        current = mission_id
        while current is not None:
            assert current not in seen, f"requires cycle through {mission_id}"
            seen.add(current)
            current = MISSIONS[current]["requires"]
    finale_chain = set()
    current = "lane-icon"
    while current is not None:
        finale_chain.add(current)
        current = MISSIONS[current]["requires"]
    assert "lane-welcome" in finale_chain
