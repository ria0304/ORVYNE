"""Style-life features: passport, colour season, forecast, thrift market,
magazine, dance floor, costume challenges and photo-to-style match."""

from __future__ import annotations

import base64
import io

import pytest
from app import auth, config, database, mall
from app.main import app
from app.style.features import grade_dance_hits, weather_for_day
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'style.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


WARM_LOOK = [
    {"slot": "top", "category": "top", "name": "Camel knit", "color": "#C68B59"},
    {"slot": "bottom", "category": "bottom", "name": "Espresso trousers", "color": "#5A3E2B"},
    {"slot": "shoes", "category": "shoes", "name": "Tan loafers", "color": "#8B5E3C"},
    {"slot": "outer", "category": "outer", "name": "Cream coat", "color": "#D9B99B"},
]

SPRING_ANSWERS = {
    "undertone": "golden", "contrast": "fresh", "hair": "honey",
    "reach_for": "peach", "metal": "gold", "vibe": "fresh",
}


def _complete_first_mission(client: TestClient, user: str) -> None:
    assert client.post("/api/game/missions/lane-welcome/accept", headers=headers(user)).status_code == 200
    done = client.post(
        "/api/game/missions/lane-welcome/complete",
        headers=headers(user),
        json={"location_id": "neighbour-studio", "items": WARM_LOOK},
    )
    assert done.status_code == 200


def _credits(client: TestClient, user: str) -> int:
    return client.get("/api/game/state", headers=headers(user)).json()["wallet"]["credits"]


# ---------------------------------------------------------------- passport

def test_passport_and_svg_image(client):
    user = "style-passport-user"
    _complete_first_mission(client, user)
    quiz = client.post("/api/style/colour-season/quiz", headers=headers(user), json={"answers": SPRING_ANSWERS})
    assert quiz.status_code == 200

    card = client.get("/api/style/passport", headers=headers(user))
    assert card.status_code == 200
    body = card.json()
    assert body["rank"] == "Newcomer"
    assert body["colour_season"] == "spring"
    assert body["favourite_colours"], "favourite colours derived from the judged look"
    assert body["top_looks"] and body["top_looks"][0]["title"] == "First Impression"
    assert "First Impression" not in body["share_text"]  # share text is the identity line
    assert body["missions_completed"] == 1

    svg = client.get("/api/style/passport/image.svg", headers=headers(user))
    assert svg.status_code == 200
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert "STYLE PASSPORT" in svg.text


def test_style_endpoints_require_auth(client):
    assert client.get("/api/style/passport").status_code == 401
    assert client.get("/api/style/colour-season/quiz").status_code == 401


# ------------------------------------------------------------ colour quiz

def test_colour_season_quiz_spring_and_match(client):
    user = "style-quiz-user"
    questions = client.get("/api/style/colour-season/quiz", headers=headers(user)).json()
    assert len(questions["questions"]) == 6
    assert {s["id"] for s in questions["seasons"]} == {"spring", "summer", "autumn", "winter"}

    result = client.post("/api/style/colour-season/quiz", headers=headers(user), json={"answers": SPRING_ANSWERS})
    assert result.status_code == 200
    body = result.json()
    assert body["season"] == "spring"
    assert body["palette"] and body["luna_tip"]
    assert body["suggested_looks"][0]["palette_match"] >= body["suggested_looks"][-1]["palette_match"]
    assert body["xp_awarded"] == 20

    again = client.post("/api/style/colour-season/quiz", headers=headers(user), json={"answers": SPRING_ANSWERS})
    assert again.json()["xp_awarded"] == 0, "same-season retake must not re-pay XP"

    saved = client.get("/api/style/colour-season", headers=headers(user)).json()
    assert saved["season"] == "spring"

    match = client.post(
        "/api/style/colour-season/match", headers=headers(user),
        json={"items": WARM_LOOK + [{"slot": "shoes", "category": "shoes", "name": "Loafers", "color": "#8B5E3C"}]},
    )
    assert match.status_code == 200
    assert match.json()["palette_match"] > 0
    assert match.json()["season"] == "spring"


def test_colour_quiz_rejects_unknown_and_empty(client):
    user = "style-quiz-bad"
    bad = client.post("/api/style/colour-season/quiz", headers=headers(user), json={"answers": {"undertone": "sparkly"}})
    assert bad.status_code == 422
    empty = client.post("/api/style/colour-season/quiz", headers=headers(user), json={"answers": {}})
    assert empty.status_code == 422


# ---------------------------------------------------------------- forecast

def test_forecast_rate_rain_ready_pays_once(client):
    user = "style-forecast-user"
    rain_day = next(d for d in range(60) if weather_for_day(d) == "rain")
    forecast = client.get(f"/api/style/forecast?day_index={rain_day}", headers=headers(user)).json()
    assert forecast["weather"] == "rain"
    assert "outer" in " ".join(forecast["wear_today"]).lower()

    rain_look = [
        {"slot": "outer", "category": "coat", "name": "Rain coat", "color": "#23202A"},
        {"slot": "top", "category": "top", "name": "Knit", "color": "#5A3E2B"},
        {"slot": "bottom", "category": "bottom", "name": "Trousers", "color": "#23202A"},
        {"slot": "shoes", "category": "boots", "name": "Boots", "color": "#1B1A1F"},
    ]
    before = _credits(client, user)
    rated = client.post(
        "/api/style/forecast/rate", headers=headers(user),
        json={"day_index": rain_day, "weather": "rain", "items": rain_look},
    )
    assert rated.status_code == 200
    body = rated.json()
    assert body["rating"]["follows_forecast"] is True
    assert body["rewards"]["coins"] > 0
    assert _credits(client, user) == before + body["rewards"]["coins"]

    replay = client.post(
        "/api/style/forecast/rate", headers=headers(user),
        json={"day_index": rain_day, "weather": "rain", "items": rain_look},
    )
    assert replay.json()["replayed"] is True
    assert _credits(client, user) == before + body["rewards"]["coins"], "replay must not double-pay"


def test_forecast_clear_day(client):
    user = "style-forecast-clear"
    clear_day = next(d for d in range(60) if weather_for_day(d) == "clear")
    body = client.get(f"/api/style/forecast?day_index={clear_day}", headers=headers(user)).json()
    assert body["weather"] == "clear"
    assert body["day_label"] == f"Day {clear_day + 1}"


# ------------------------------------------------------------- thrift

def test_thrift_market_closed_open_buy_and_upcycle(client):
    user = "style-thrift-user"
    closed_day = 0  # 0 % 7 != 5
    market = client.get(f"/api/style/thrift/market?day_index={closed_day}", headers=headers(user)).json()
    assert market["is_open"] is False
    first_listing = market["stalls"][0]["items"][0]

    blocked = client.post(
        "/api/style/thrift/market/buy", headers=headers(user),
        json={"listing_id": first_listing["listing_id"], "day_index": closed_day},
    )
    assert blocked.status_code == 409

    open_day = 5  # first market day of week 0... catalogue is per-week, week 0 == day 0 week
    open_market = client.get(f"/api/style/thrift/market?day_index={open_day}", headers=headers(user)).json()
    assert open_market["is_open"] is True
    assert open_market["week_index"] == 0
    item = open_market["stalls"][0]["items"][0]
    assert item["listing_id"] == first_listing["listing_id"], "same week, same catalogue"

    before = _credits(client, user)
    bought = client.post(
        "/api/style/thrift/market/buy", headers=headers(user),
        json={"listing_id": item["listing_id"], "day_index": open_day},
    )
    assert bought.status_code == 200
    body = bought.json()
    assert body["replayed"] is False
    assert body["green_score"] == item["green_gain"] > 0
    assert body["wallet_credits"] == before - item["price"]
    assert body["upcycle_hint"]

    replay = client.post(
        "/api/style/thrift/market/buy", headers=headers(user),
        json={"listing_id": item["listing_id"], "day_index": open_day},
    )
    assert replay.json()["replayed"] is True
    assert _credits(client, user) == before - item["price"], "replay must not charge twice"

    up = client.post("/api/style/thrift/upcycle", headers=headers(user), json={"listing_id": item["listing_id"]})
    assert up.status_code == 200
    assert up.json()["green_score"] == item["green_gain"] + 5
    up_again = client.post("/api/style/thrift/upcycle", headers=headers(user), json={"listing_id": item["listing_id"]})
    assert up_again.json()["replayed"] is True
    assert up_again.json()["green_score"] == item["green_gain"] + 5

    profile = client.get("/api/style/profile", headers=headers(user)).json()
    assert profile["thrift_buys"] == 1
    assert profile["upcycled_count"] == 1


# -------------------------------------------------------------- magazine

def test_magazine_cover_generate_idempotent_and_svg(client):
    user = "style-magazine-user"
    _complete_first_mission(client, user)
    first = client.post("/api/style/magazine/generate", headers=headers(user), json={})
    assert first.status_code == 200
    cover = first.json()["cover"]
    assert cover["masthead"] == "ORVYNE"
    assert cover["headline"]
    assert len(cover["cover_lines"]) == 3
    assert cover["palette"], "cover built from the best look's colours"

    again = client.post("/api/style/magazine/generate", headers=headers(user), json={})
    assert again.json()["replayed"] is True
    assert again.json()["cover"]["cover_id"] == cover["cover_id"]

    latest = client.get("/api/style/magazine", headers=headers(user)).json()
    assert latest["cover"]["cover_id"] == cover["cover_id"]

    svg = client.get(f"/api/style/magazine/{cover['cover_id']}/image.svg", headers=headers(user))
    assert svg.status_code == 200
    assert "ORVYNE" in svg.text


# ------------------------------------------------------------------ dance

def test_dance_floor_session_scoring_and_replay(client):
    user = "style-dance-user"
    started = client.post("/api/style/dance/session", headers=headers(user), json={"day_index": 3, "hour": 21})
    assert started.status_code == 200
    body = started.json()
    assert body["is_club_night"] is True
    chart = body["chart"]
    assert chart["bpm"] == 112
    assert len(chart["notes"]) >= 10

    perfect_hits = [{"note_index": n["index"], "offset_ms": 0} for n in chart["notes"]]
    scored = client.post(
        f"/api/style/dance/session/{body['session_id']}/score", headers=headers(user), json={"hits": perfect_hits},
    )
    assert scored.status_code == 200
    result = scored.json()["grade_result"]
    assert result["percent"] == 100
    assert result["grade"] == "S"
    assert scored.json()["rewards"]["coins"] == 60

    replay = client.post(
        f"/api/style/dance/session/{body['session_id']}/score", headers=headers(user), json={"hits": perfect_hits},
    )
    assert replay.json()["replayed"] is True

    history = client.get("/api/style/dance/history", headers=headers(user)).json()
    assert history["sessions"][0]["grade"] == "S"


def test_dance_reward_is_once_per_night(client):
    """R2 D2: a second scored set the same day grades but pays nothing."""
    user = "style-dance-night-user"
    def play_once():
        started = client.post("/api/style/dance/session", headers=headers(user), json={"day_index": 7, "hour": 21})
        chart = started.json()["chart"]
        hits = [{"note_index": n["index"], "offset_ms": 0} for n in chart["notes"]]
        return client.post(
            f"/api/style/dance/session/{started.json()['session_id']}/score",
            headers=headers(user), json={"hits": hits},
        ).json()
    first = play_once()
    assert first["rewards"]["coins"] == 60
    assert first["grade_result"].get("night_replay") is False
    second = play_once()
    assert second["grade_result"]["percent"] == 100  # still graded…
    assert second["rewards"] == {"coins": 0, "xp": 0}  # …but the night already paid
    assert second["grade_result"].get("night_replay") is True


def test_dance_grading_is_forgiving():
    notes = [{"index": i} for i in range(10)]
    # Every hit 250ms late is still an "ok" — the floor never fails you outright.
    result = grade_dance_hits(notes, [{"note_index": i, "offset_ms": 250} for i in range(10)])
    assert result["counts"]["ok"] == 10
    assert result["grade"] == "C"
    miss = grade_dance_hits(notes, [])
    assert miss["counts"]["miss"] == 10
    assert miss["grade"] == "D"
    assert miss["percent"] == 0


# ---------------------------------------------------------------- costume

def test_costume_challenge_submit_and_resubmit(client):
    user = "style-costume-user"
    briefs = client.get("/api/style/costume/briefs", headers=headers(user)).json()["briefs"]
    assert {b["id"] for b in briefs} >= {"ghost-story", "beach-wedding", "cyberpunk-night"}

    gothic = [
        {"slot": "dress", "category": "dress", "name": "Black velvet dress", "color": "#23202A"},
        {"slot": "shoes", "category": "boots", "name": "Black lace boots", "color": "#1B1A1F"},
        {"slot": "bag", "category": "bag", "name": "Ink clutch", "color": "#23202A"},
    ]
    first = client.post("/api/style/costume/briefs/ghost-story/submit", headers=headers(user), json={"items": gothic})
    assert first.status_code == 200
    body = first.json()
    assert body["rating"]["total"] >= 55
    assert body["first_reward_paid"] is True
    assert body["rewards"]["coins"] > 0
    assert "Mara" in body["client_quote"]

    assert body["rating"]["breakdown"]["sustainability"] == 0, "first submission: nothing re-worn yet"

    second = client.post("/api/style/costume/briefs/ghost-story/submit", headers=headers(user), json={"items": gothic})
    assert second.json()["first_reward_paid"] is False
    assert second.json()["rewards"]["coins"] == 0
    assert second.json()["attempts"] == 2
    assert second.json()["rating"]["breakdown"]["originality"] == 4, "exact repeat scores low on originality"
    assert second.json()["rating"]["breakdown"]["sustainability"] == 15, "same pieces re-worn in full"

    mine = client.get("/api/style/costume/my", headers=headers(user)).json()
    assert mine["progress"][0]["brief_id"] == "ghost-story"

    assert client.post(
        "/api/style/costume/briefs/nope/submit", headers=headers(user), json={"items": gothic}
    ).status_code == 404
    assert client.post(
        "/api/style/costume/briefs/ghost-story/submit", headers=headers(user), json={"items": []}
    ).status_code == 422


# ------------------------------------------------------------- photo match

def _photo_data_url() -> str:
    from PIL import Image

    image = Image.new("RGB", (200, 300), (255, 127, 107))  # coral top
    for y in range(200, 300):
        for x in range(200):
            image.putpixel((x, y), (27, 42, 74))  # navy lower
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def test_photo_match_extracts_and_recreates(client):
    user = "style-photo-user"
    wardrobe = [
        {"slot": "top", "category": "top", "item_id": "w-coral-top", "name": "Coral top", "color": "#FF7F6B"},
        {"slot": "bottom", "category": "bottom", "item_id": "w-navy-trouser", "name": "Navy trousers", "color": "#1B2A4A"},
        {"slot": "shoes", "category": "shoes", "item_id": "w-white-sneaker", "name": "White sneakers", "color": "#F4EFE7"},
        {"slot": "outer", "category": "coat", "item_id": "w-cream-coat", "name": "Cream coat", "color": "#D9B99B"},
    ]
    result = client.post(
        "/api/style/photo-match", headers=headers(user),
        json={"image_data_url": _photo_data_url(), "wardrobe_items": wardrobe},
    )
    assert result.status_code == 200
    body = result.json()
    assert body["pool_source"] == "wardrobe"
    families = {fam for c in body["extracted"]["colours"] for fam in c["families"]}
    assert families & {"warm", "cool"}, body["extracted"]
    assert body["extracted"]["bands"]["upper"] and body["extracted"]["bands"]["lower"]
    look = body["suggested_look"]
    assert look["items"], "a recreation was built from the wardrobe"
    assert look["items"][0]["slot"] == "top"
    assert body["match_score"] >= 50
    assert "never stored" in body["privacy"]


def test_photo_match_fallback_pool_and_validation(client):
    user = "style-photo-fallback"
    result = client.post(
        "/api/style/photo-match", headers=headers(user), json={"image_data_url": _photo_data_url()}
    )
    assert result.status_code == 200
    assert result.json()["pool_source"] == "starter-capsule"

    assert client.post(
        "/api/style/photo-match", headers=headers(user), json={"image_data_url": "not-a-photo"}
    ).status_code == 422
    assert client.post(
        "/api/style/photo-match", headers=headers(user), json={}
    ).status_code == 422


def test_photo_match_tags_only_no_image(client):
    """R2 D7: on-device tags (hex + shares + bands) match with no photo bytes."""
    user = "style-photo-tags-user"
    wardrobe = [
        {"slot": "top", "category": "top", "item_id": "w-coral-top", "name": "Coral top", "color": "#FF7F6B"},
        {"slot": "bottom", "category": "bottom", "item_id": "w-navy-trouser", "name": "Navy trousers", "color": "#1B2A4A"},
        {"slot": "shoes", "category": "shoes", "item_id": "w-white-sneaker", "name": "White sneakers", "color": "#F4EFE7"},
    ]
    result = client.post(
        "/api/style/photo-match/tags", headers=headers(user),
        json={
            "colours": [{"hex": "#FF7F6B", "share": 42.0}, {"hex": "#1B2A4A", "share": 31.0}],
            "bands": {"upper": "#FF7F6B", "middle": "#C9A24A", "lower": "#1B2A4A"},
            "contrast": "high", "dark_share": 31.0, "pale_share": 5.0, "mean_luminance": 110.0,
            "wardrobe_items": wardrobe,
        },
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["pool_source"] == "wardrobe"
    assert body["suggested_look"]["items"], "a recreation was built from tags alone"
    assert body["suggested_look"]["items"][0]["slot"] == "top"
    assert "only colour tags were sent" in body["privacy"]
    # Validation: bad hex and empty colours are honest 422s.
    assert client.post(
        "/api/style/photo-match/tags", headers=headers(user),
        json={"colours": [{"hex": "banana", "share": 10}], "bands": {}},
    ).status_code == 422
    assert client.post(
        "/api/style/photo-match/tags", headers=headers(user), json={"colours": [], "bands": {}},
    ).status_code == 422


# ------------------------------------------------- style achievements

def test_style_activity_unlocks_codex_achievements(client):
    user = "style-codex-user"
    session = database.SessionLocal()
    try:
        row = session.query(database.MallWallets).filter_by(user_id=user).first()
        if row is None:
            row = database.MallWallets(user_id=user, credits=5000, currency="ORV", stock=dict(mall.INITIAL_STOCK), owned={}, version=0)
            session.add(row)
            session.flush()
            session.add(database.MallTransactions(
                user_id=user, wallet_id=row.id, type="initial_allocation",
                amount=5000, balance_after=5000, currency="ORV",
                description="Test seed",
                created_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            ))
        else:
            row.credits = 5000
            row.version = int(row.version or 0) + 1
        session.commit()
    finally:
        session.close()
    market_day = 5  # day 6 of the Lane week — Thrift Market open

    quiz = client.post("/api/style/colour-season/quiz", headers=headers(user), json={"answers": SPRING_ANSWERS})
    assert quiz.status_code == 200

    market = client.get(f"/api/style/thrift/market?day_index={market_day}", headers=headers(user)).json()
    assert market["is_open"] is True
    listings = [item for stall in market["stalls"] for item in stall["items"]]
    assert len(listings) >= 5
    for item in listings:
        bought = client.post(
            "/api/style/thrift/market/buy", headers=headers(user),
            json={"listing_id": item["listing_id"], "day_index": market_day},
        )
        assert bought.status_code == 200
    up = client.post("/api/style/thrift/upcycle", headers=headers(user), json={"listing_id": listings[0]["listing_id"]})
    assert up.status_code == 200

    cover = client.post("/api/style/magazine/generate", headers=headers(user), json={"force": False})
    assert cover.status_code == 200

    costume = client.post(
        "/api/style/costume/briefs/ghost-story/submit", headers=headers(user),
        json={"items": [
            {"slot": "top", "category": "top", "name": "Ink lace top", "color": "#1C1B22"},
            {"slot": "bottom", "category": "bottom", "name": "Velvet trousers", "color": "#2A2433"},
            {"slot": "shoes", "category": "shoes", "name": "Black boots", "color": "#151419"},
        ]},
    )
    assert costume.status_code == 200

    session = client.post("/api/style/dance/session", headers=headers(user), json={"day_index": market_day, "hour": 22})
    assert session.status_code == 200
    session_id = session.json()["session_id"]
    scored = client.post(
        f"/api/style/dance/session/{session_id}/score", headers=headers(user),
        json={"hits": []},
    )
    assert scored.status_code == 200

    state = client.get("/api/game/state", headers=headers(user)).json()
    unlocked = {a["id"] for a in state["achievements"] if a["unlocked"]}
    for ach in (
        "colour-seasoned", "thrift-debut", "thrift-five", "upcycler",
        "dance-debut", "cover-star", "costume-debut",
    ):
        assert ach in unlocked, f"{ach} should unlock after style activity"
    assert "green-heart" in unlocked, "buying out the stall + upcycling clears 50 Green Score"


def test_thrift_purchase_appears_in_wardrobe(client, monkeypatch):
    from app.routes import wardrobe as wardrobe_module

    class FakeWya:
        async def get_wardrobe(self, token):
            return []

    monkeypatch.setattr(wardrobe_module, "get_wya_service", lambda: FakeWya(), raising=True)
    monkeypatch.setattr(wardrobe_module, "get_wya_token", lambda uid: "tok", raising=True)

    user = "style-thrift-wardrobe"
    market_day = 5
    market = client.get(f"/api/style/thrift/market?day_index={market_day}", headers=headers(user)).json()
    listing = market["stalls"][0]["items"][0]
    assert client.post(
        "/api/style/thrift/market/buy", headers=headers(user),
        json={"listing_id": listing["listing_id"], "day_index": market_day},
    ).status_code == 200

    wardrobe = client.get("/api/wardrobe", headers=headers(user))
    assert wardrobe.status_code == 200, wardrobe.text
    body = wardrobe.json()
    assert body["owned_thrift_count"] >= 1
    thrifted = [item for item in body["items"] if item["source"] == "thrift_purchase"]
    assert thrifted and thrifted[0]["name"] == listing["name"]
    assert thrifted[0]["category"] == listing["slot"]


def test_costume_and_photo_looks_save_to_lookbook(client):
    user = "style-lookbook-user"
    items = [
        {"slot": "top", "category": "top", "name": "Sea-glass blouse", "color": "#7FBFA8"},
        {"slot": "bottom", "category": "bottom", "name": "Linen culottes", "color": "#F1E6D4"},
        {"slot": "shoes", "category": "shoes", "name": "Woven sandals", "color": "#C68B59"},
    ]
    # The style features return look items that the lookbook endpoint accepts.
    saved = client.post(
        "/api/integrate/save-look", headers=headers(user),
        json={
            "name": "Beach Wedding costume",
            "garment_type": "outfit",
            "items": [{"kind": "avatar_outfit", **item} for item in items],
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["success"] is True

    looks = client.get("/api/integrate/looks", headers=headers(user)).json()
    assert any(look["name"] == "Beach Wedding costume" for look in looks["looks"])
