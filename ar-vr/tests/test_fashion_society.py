"""Fashion System 2.0: social network, trends, NPC culture, events and AI."""

from __future__ import annotations

import pytest
from app import database
from app.fashion import society, wardrobe
from app.fashion.common import FashionSystemError
from fashion_support import make_account, make_item


def _look():
    return {"items": [make_item("tee", "top", "#223344"), make_item("jeans", "bottom", "#223344")]}


# ── Social network ─────────────────────────────────────────────────────


def test_profile_follow_and_feed_visibility(db_session):
    db = db_session
    for user in ("alice", "bob", "carol"):
        make_account(db, user)

    profile = society.get_profile(db, "alice")
    assert profile["handle"].startswith("style-")
    updated = society.update_profile(db, "alice", {"handle": "aster", "bio": "Quiet luxury"})
    assert updated["handle"] == "aster"

    society.get_profile(db, "bob")
    with pytest.raises(FashionSystemError):
        society.update_profile(db, "bob", {"handle": "aster"})

    followed = society.follow(db, "alice", "bob")
    assert followed["followers"] == 1
    assert society.get_profile(db, "alice")["following"] == 1

    public = society.create_post(db, "bob", caption="Street", look=_look(), hashtags=["street"])
    followers_only = society.create_post(db, "bob", caption="Inner circle", look=_look(), visibility="followers")
    private = society.create_post(db, "bob", caption="Secret", look=_look(), visibility="private")

    alice_feed = society.feed(db, "alice")
    ids = {post["post_id"] for post in alice_feed["posts"]}
    assert public["post_id"] in ids
    assert followers_only["post_id"] in ids
    assert private["post_id"] not in ids

    carol_feed = society.feed(db, "carol")
    assert carol_feed["total"] == 0 or public["post_id"] not in {post["post_id"] for post in carol_feed["posts"]}
    assert private["post_id"] in {post["post_id"] for post in society.feed(db, "bob", scope="mine")["posts"]}

    society.unfollow(db, "alice", "bob")
    with pytest.raises(FashionSystemError):
        society.unfollow(db, "alice", "bob")

    with pytest.raises(FashionSystemError):
        society.create_post(db, "alice", look={"items": []})


def test_post_reactions_comments_and_moderation(db_session):
    db = db_session
    for user in ("alice", "bob", "carol"):
        make_account(db, user)
    post = society.create_post(db, "alice", caption="Look", look=_look(), hashtags=["minimal"])

    liked = society.like_post(db, "bob", post["post_id"])
    assert liked["likes"] == 1
    assert society.like_post(db, "bob", post["post_id"])["likes"] == 1
    assert society.unlike_post(db, "bob", post["post_id"])["likes"] == 0

    assert society.bookmark_post(db, "bob", post["post_id"])["bookmarked"] is True
    commented = society.comment_post(db, "bob", post["post_id"], "Love the silhouette")
    assert commented["comments"] == 1
    with pytest.raises(FashionSystemError):
        society.comment_post(db, "bob", post["post_id"], "   ")

    detail = society.get_post(db, "bob", post["post_id"])
    assert detail["bookmarked"] is True
    assert detail["comment_list"][0]["text"] == "Love the silhouette"

    trending = society.trending_fashion(db)
    assert ("minimal", 1) in trending["hashtags"]
    assert trending["outfits"]

    with pytest.raises(FashionSystemError):
        society.moderate_post(db, "bob", post["post_id"], "hide")

    reported = society.moderate_post(db, "bob", post["post_id"], "report", "spam")
    assert reported["reported"] is True
    with pytest.raises(FashionSystemError):
        society.moderate_post(db, "bob", post["post_id"], "report")

    hidden = society.moderate_post(db, "alice", post["post_id"], "hide")
    assert hidden["status"] == "hidden"
    assert society.feed(db, "alice", scope="mine")["total"] == 0
    society.moderate_post(db, "alice", post["post_id"], "restore")

    society.get_profile(db, "alice")
    society.get_profile(db, "bob")
    discovered = society.discover(db, "carol", kind="all")
    assert {entry["user_id"] for entry in discovered} == {"alice", "bob"}


def test_editorial_and_personal_identity(db_session):
    db = db_session
    with pytest.raises(FashionSystemError):
        society.publish_editorial(db, "alice", title="Issue 1", sections=[])

    issue = society.publish_editorial(
        db, "alice", title="Issue 1",
        sections=[{"title": "Letter", "body": "A new season"}],
    )
    assert issue["kind"] == "editorial"

    wardrobe.create_outfit(db, "alice", name="Street", items=[make_item("hoodie", "top")], occasion="street")
    identity = society.personal_style_identity(db, "alice")
    assert identity["dominant"] == "streetwear"
    assert identity["evidence"]["outfits"] == 1


# ── Trends ────────────────────────────────────────────────────────────


def test_trend_cycle_is_idempotent_and_forecastable(db_session):
    db = db_session
    assert society.ensure_trends(db) == len(society.TREND_SEED)
    assert society.ensure_trends(db) == 0

    first = society.advance_trends(db)
    assert first["week"] == 1
    assert len(first["advanced"]) == len(society.TREND_SEED)
    replay = society.advance_trends(db, 1)
    assert replay["advanced"] == []
    second = society.advance_trends(db, 2)
    assert second["week"] == 2 and second["advanced"]

    forecast = society.trend_forecast(db, weeks=3)
    assert len(forecast) == len(society.TREND_SEED)
    assert len(forecast[0]["path"]) == 3

    report = society.trend_report(db)
    assert report["headline"]
    assert report["region_styles"]["paris"]

    paris = society.region_preferences("paris")
    assert paris["known"] is True
    unknown = society.region_preferences("atlantis")
    assert unknown["known"] is False


def test_create_and_boost_trend_requires_social_evidence(db_session):
    db = db_session
    society.ensure_trends(db)
    with pytest.raises(FashionSystemError):
        society.create_trend(db, "alice", name="Quiet Luxury")

    trend = society.create_trend(db, "alice", name="Neon Tailoring", tags=["neon"], regions={"paris": 0.4})
    assert trend["created_by"] == "alice"
    with pytest.raises(FashionSystemError):
        society.boost_trend(db, "alice", trend["trend_id"])

    society.create_post(db, "alice", look=_look(), hashtags=["neon"])
    boosted = society.boost_trend(db, "alice", trend["trend_id"])
    assert boosted["boost"] > 0
    assert boosted["mentions"] == 1
    with pytest.raises(FashionSystemError):
        society.boost_trend(db, "alice", trend["trend_id"])


# ── NPC fashion culture ──────────────────────────────────────────────


def test_npc_fashion_identity_is_deterministic(db_session):
    db = db_session
    first = society.ensure_npc_profile(db, "npc-1")
    second = society.ensure_npc_profile(db, "npc-1")
    assert first.npc_id == second.npc_id
    assert first.style_identity == second.style_identity
    assert first.role in society.NPC_FASHION_ROLES

    payload = society.get_npc_fashion(db, "npc-1")
    assert payload["wardrobe"]

    day = society.npc_fashion_day(db, "npc-1", day=4, weather="rain")
    assert day["outfit"]["weather"] == "rain"
    assert day["outfit"]["items"]
    repeat = society.npc_fashion_day(db, "npc-1", day=4, weather="rain")
    assert repeat["outfit"]["items"] == day["outfit"]["items"]

    reaction = society.npc_react_to_outfit(db, "npc-1", _look()["items"])
    assert reaction["reaction"] in ("loves it", "likes it", "is unsure", "would restyle it")
    assert reaction["quote"].startswith("As a")

    recommendation = society.npc_recommend_designer(db, "npc-1", ["designer-a", "designer-b"])
    assert recommendation["designer_id"] in ("designer-a", "designer-b")
    with pytest.raises(FashionSystemError):
        society.npc_recommend_designer(db, "npc-1", [])

    relation = society.npc_relationship(db, "npc-1", "npc-2", kind="mentor")
    assert relation["relationships"]["npc-2"]["kind"] == "mentor"
    assert society.get_npc_fashion(db, "npc-2")["relationships"]["npc-1"]["kind"] == "mentor"

    snapshot = society.npc_community_snapshot(db)
    assert snapshot["npcs"] == 2
    assert snapshot["relationships"] == 2


# ── Events ───────────────────────────────────────────────────────────


def test_event_invitation_registration_and_attendance(db_session):
    db = db_session
    make_account(db, "guest")
    event = society.create_event(
        db, "host", kind="fashion_week", title="Orvyne Fashion Week",
        starts_day=0, ends_day=2, capacity=10,
    )
    event_id = event["event_id"]

    with pytest.raises(FashionSystemError):
        society.invite_to_event(db, "guest", event_id, ["guest"])

    invited = society.invite_to_event(db, "host", event_id, ["guest", "ghost"])
    assert invited["invitations"] == ["guest"]

    with pytest.raises(FashionSystemError):
        society.register_for_event(db, "stranger", event_id)

    registered = society.register_for_event(db, "guest", event_id)
    assert registered["status"] == "registered"
    assert registered["seat"] == "general-1"
    assert society.register_for_event(db, "guest", event_id)["status"] == "registered"

    with pytest.raises(FashionSystemError):
        society.attend_event(db, "guest", event_id, day=5)

    attended = society.attend_event(db, "guest", event_id, day=1)
    assert attended["status"] == "attended"

    with pytest.raises(FashionSystemError):
        society.close_event(db, "guest", event_id)
    closed = society.close_event(db, "host", event_id)
    assert closed["status"] == "completed"
    assert closed["results"]["attended"] == 1

    calendar = society.event_calendar(db, 0, 7)
    assert calendar["events"][0]["event_id"] == event_id
    assert society.event_history(db, "guest")[0]["event_id"] == event_id

    living = society.living_calendar(db, 0)
    assert any(entry["event_id"] == event_id for entry in living["events"])


# ── AI assistance ───────────────────────────────────────────────────


def test_ai_fashion_assistance_is_deterministic_and_honest(db_session):
    db = db_session
    assert society.ai_mode()["live_model"] is False

    assert society.ai_content_safety("counterfeit replica bags")["allowed"] is False
    assert society.ai_content_safety("a silk gown")["allowed"] is True

    support = society.ai_customer_support("How do I sell an item?")
    assert support["matched"] == "sell"
    assert society.ai_customer_support("Where is the moon?")["matched"] is None

    inspiration = society.ai_design_inspiration("gothic romance", ["#112233"])
    assert inspiration == society.ai_design_inspiration("gothic romance", ["#112233"])
    assert inspiration["palette"] == ["#112233"]

    feedback = society.ai_design_feedback({"color": "#112233"})
    assert "material" in feedback["missing"]

    described = society.ai_outfit_description(_look()["items"])
    assert "look with" in described["description"]

    composition = society.ai_photo_composition(_look()["items"])
    assert composition["framing"] == "full-body"

    accessible = society.ai_accessibility_description(_look()["items"])
    assert accessible["alt_text"].startswith("Outfit:")

    judging = society.ai_competition_judging([{"user_id": "alice", "items": _look()["items"]}])
    assert judging["advisory"] is True
    assert judging["ranking"][0]["user_id"] == "alice"

    wardrobe.create_outfit(db, "alice", name="Daily", items=_look()["items"])
    lookbook = society.ai_lookbook(db, "alice")
    assert lookbook["pages"][0]["title"] == "Daily"

    db.add(database.FashionBrand(
        brand_id="brand-aster", owner_id="alice", name="Aster", slug="aster", aesthetic="quiet luxury",
    ))
    db.commit()
    copy = society.ai_campaign_copy(db, "alice", "brand-aster")
    assert "Aster" in copy["headline"]
    assert "#ORVYNEfashion" in copy["hashtags"]


# ── Multiplayer sessions ────────────────────────────────────────────


def test_multiplayer_session_revision_and_recovery(db_session):
    db = db_session
    session = society.create_session(db, "host", kind="styling", state={"look": []})
    session_id = session["session_id"]
    assert session["participants"][0]["role"] == "host"

    joined = society.join_session(db, "guest", session_id)
    assert joined["revision"] == 2
    assert len(joined["participants"]) == 2
    assert society.join_session(db, "guest", session_id)["revision"] == 2

    with pytest.raises(FashionSystemError):
        society.update_session(db, "guest", session_id, state={"look": ["x"]}, revision=1)
    with pytest.raises(FashionSystemError):
        society.update_session(db, "outsider", session_id, state={"look": ["x"]}, revision=2)

    saved = society.update_session(db, "guest", session_id, state={"look": ["x"]}, revision=2)
    assert saved["revision"] == 3
    assert saved["state"] == {"look": ["x"]}

    recovered = society.session_state(db, session_id)
    assert recovered["revision"] == 3
    assert recovered["state"] == {"look": ["x"]}

    left = society.leave_session(db, "guest", session_id)
    assert len(left["participants"]) == 1
    with pytest.raises(FashionSystemError):
        society.leave_session(db, "guest", session_id)

    with pytest.raises(FashionSystemError):
        society.close_session(db, "guest", session_id)
    closed = society.close_session(db, "host", session_id)
    assert closed["status"] == "closed"
    with pytest.raises(FashionSystemError):
        society.update_session(db, "host", session_id, state={}, revision=closed["revision"])


# ── Destinations and culture ───────────────────────────────────────


def test_fashion_locations_and_culture_snapshot(db_session):
    db = db_session
    runway = society.get_fashion_location("runway-hall")
    assert runway["kind"] == "runway"
    assert "host-show" in runway["activities"]
    with pytest.raises(FashionSystemError):
        society.get_fashion_location("nowhere")

    studios = society.list_fashion_locations("studio")
    assert len(studios) == 1

    society.ensure_npc_profile(db, "npc-1")
    society.create_post(db, "alice", look=_look(), hashtags=["minimal"])
    culture = society.emergent_culture(db)
    assert culture["npc_aesthetics"]
    assert culture["player_hashtags"][0][0] == "minimal"

    db.add(database.FashionBrand(brand_id="brand-aster", owner_id="alice", name="Aster", slug="aster"))
    db.commit()
    summary = society.collect_an_industry_summary(db, "alice")
    assert summary["brands"] == ["brand-aster"]
    assert "1 label(s)" in summary["summary"]


def test_npc_day_is_idempotent_and_influences_trends(db_session):
    db = db_session
    society.ensure_trends(db)
    db.query(database.FashionTrend).update({"influence": 1.0})
    db.commit()

    first = society.npc_fashion_day(db, "npc-1", day=3)
    second = society.npc_fashion_day(db, "npc-1", day=3)
    assert second["replayed"] is True
    assert second["outfit"]["items"] == first["outfit"]["items"]

    history = [entry for entry in society.get_npc_fashion(db, "npc-1")["history"] if entry.get("day") == 3]
    assert len(history) == 1

    trends = society.list_trends(db)
    assert any(
        entry.get("by") == "npc-1"
        for trend in trends for entry in trend["history"]
        if isinstance(entry, dict)
    )

    next_day = society.npc_fashion_day(db, "npc-1", day=4)
    assert next_day.get("replayed") is not True
    assert next_day["outfit"]["day"] == 4
