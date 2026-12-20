"""Phase 6 optional story and quest progression tests."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'stories.db'}",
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


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_catalog_lists_optional_stories(isolated_client):
    headers = auth_headers("story-player")
    response = isolated_client.get("/api/stories", headers=headers)
    assert response.status_code == 200
    stories = response.json()["stories"]
    assert len(stories) >= 3
    assert all(story["optional"] is True for story in stories)
    assert {story["status"] for story in stories} == {"available"}


def test_story_start_advance_complete_and_achievement(isolated_client):
    headers = auth_headers("story-player")
    started = isolated_client.post("/api/stories/harbour-ledger/start", headers=headers, json={"replay": False})
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "active"
    assert started.json()["current_objective"]["objective_id"] == "visit-archive"

    wrong = isolated_client.post(
        "/api/stories/harbour-ledger/advance",
        headers=headers,
        json={"objective_id": "inspect-desk"},
    )
    assert wrong.status_code == 409

    advanced = isolated_client.post(
        "/api/stories/harbour-ledger/advance",
        headers=headers,
        json={"objective_id": "visit-archive", "detail": {"landmark": "waterfront-archive"}},
    )
    assert advanced.status_code == 200, advanced.text
    assert advanced.json()["objective_index"] == 1
    assert advanced.json()["completed_objectives"] == ["visit-archive"]

    detail = isolated_client.get("/api/stories/harbour-ledger", headers=headers).json()
    objectives = [objective["objective_id"] for chapter in detail["chapters"] for objective in chapter["objectives"]]
    for objective_id in objectives[1:]:
        response = isolated_client.post(
            "/api/stories/harbour-ledger/advance",
            headers=headers,
            json={"objective_id": objective_id},
        )
        assert response.status_code == 200, response.text

    final = response.json()
    assert final["status"] == "completed"
    achievements = isolated_client.get("/api/stories/achievements", headers=headers).json()["achievements"]
    assert any(item["achievement_id"] == "story:harbour-ledger" for item in achievements)


def test_story_replay_resets_objectives(isolated_client):
    headers = auth_headers("story-player")
    isolated_client.post("/api/stories/mountain-trail/start", headers=headers, json={"replay": False})
    isolated_client.post("/api/stories/mountain-trail/advance", headers=headers, json={"objective_id": "reach-trailhead"})
    reset = isolated_client.post("/api/stories/mountain-trail/reset", headers=headers)
    assert reset.status_code == 200
    assert reset.json()["status"] == "available"
    replay = isolated_client.post("/api/stories/mountain-trail/start", headers=headers, json={"replay": True})
    assert replay.json()["objective_index"] == 0


def test_story_progress_is_per_user(isolated_client):
    owner = auth_headers("story-player")
    other = auth_headers("story-other")
    isolated_client.post("/api/stories/gallery-voices/start", headers=owner, json={"replay": False})
    catalog = isolated_client.get("/api/stories", headers=other).json()["stories"]
    gallery = next(story for story in catalog if story["story_id"] == "gallery-voices")
    assert gallery["status"] == "available"


def test_story_progress_includes_chapter_narration_and_objective_hints(isolated_client):
    headers = auth_headers("story-narration")
    isolated_client.post("/api/stories/harbour-ledger/start", headers=headers, json={"replay": False})

    catalog = isolated_client.get("/api/stories", headers=headers).json()["stories"]
    active = next(story for story in catalog if story["story_id"] == "harbour-ledger")
    assert active["current_chapter"]["chapter_id"] == "arrival"
    assert active["current_chapter"]["narration"]
    assert active["current_objective"]["hint"]

    detail = isolated_client.get("/api/stories/harbour-ledger", headers=headers).json()
    assert detail["chapters"]
    for chapter in detail["chapters"]:
        assert chapter["narration"]
        for objective in chapter["objectives"]:
            assert objective["hint"]


def test_gap_analysis_style_words_do_not_leak_into_story_targets(isolated_client):
    headers = auth_headers("story-targets")
    detail = isolated_client.get("/api/stories/gallery-voices", headers=headers).json()
    targets = [objective["target"] for chapter in detail["chapters"] for objective in chapter["objectives"]]
    assert len(targets) == len(set(targets))


def test_advance_for_activity_only_matches_the_current_objective(db_session):
    from app.services import story_service

    story_service.start(db_session, "story-actor", "gallery-voices", replay=False)

    assert story_service.advance_for_activity(db_session, "story-actor", "photography", text="kitchen") == []

    # attend: venue-entry token match (gallery-opening ~ art-galleries)
    attend = story_service.advance_for_activity(db_session, "story-actor", "attend", venue_id="art-galleries")
    assert [item["objective_index"] for item in attend] == [1]

    # interact: object token match
    interact = story_service.advance_for_activity(
        db_session, "story-actor", "interact", object_key="gallery:triptych", label="Triptych",
    )
    assert [item["objective_index"] for item in interact] == [2]

    interact2 = story_service.advance_for_activity(
        db_session, "story-actor", "interact", object_key="gallery:portrait", label="Portrait",
    )
    assert [item["objective_index"] for item in interact2] == [3]

    # photography: capture text token match
    photo = story_service.advance_for_activity(db_session, "story-actor", "photography", text="Gallery plaque photo")
    assert [item["objective_index"] for item in photo] == [4]

    # social: community wall token match
    social = story_service.advance_for_activity(db_session, "story-actor", "social", text="community-wall")
    assert social[-1]["status"] == "completed"


def test_target_matches_text_is_token_based():
    from app.services import story_service

    assert story_service.target_matches_text("gallery-opening", "art-galleries") is True
    assert story_service.target_matches_text("market:festival", "food-market festival") is True
    assert story_service.target_matches_text("gallery:triptych", "kitchen table") is False
    assert story_service.target_matches_text("", "anything") is False


def test_target_matches_text_strict_interaction_mode():
    from app.services import story_service

    def strict(target, *texts):
        return story_service.target_matches_text(target, *texts, strict=True)
    # Structured venue:object id match (primary mechanism).
    assert strict("gallery:triptych", "gallery:triptych-plaque") is True
    assert strict("gallery:triptych", "gallery:triptych") is True
    # One-word target matches on its single token.
    assert strict("bench", "mountain:bench") is True
    assert strict("bench", "mountain:summit-shelter") is False
    # Multi-word stays strict: one shared token is not enough.
    assert strict("gallery:triptych", "gallery:portrait") is False
    assert strict("market:cooking-stall", "cafe:market-stall", "Market stall") is False
    assert strict("market:stall", "cafe:market-stall", "Market stall") is True
    # len(default) venue synonym behaviour is unchanged.
    assert story_service.target_matches_text("gallery-opening", "art-galleries") is True


def test_talking_with_a_neighbour_advances_an_npc_story(db_session):
    from app.services import story_service

    story_service.start(db_session, "story-talker", "neighbourhood-confidante", replay=False)
    advanced = story_service.advance_for_activity(
        db_session, "story-talker", "talk", npc_id="maya-01", label="Maya",
    )
    assert [item["objective_index"] for item in advanced] == [1]
    # Unrelated activities never advance it.
    assert story_service.advance_for_activity(db_session, "story-talker", "talk", npc_id="maya-01") == []


def test_story_choice_is_validated_persisted_and_changes_narration(isolated_client):
    headers = auth_headers("story-branch")
    started = isolated_client.post("/api/stories/neighbourhood-confidante/start", headers=headers, json={"replay": False})
    assert started.status_code == 200, started.text

    first = isolated_client.post(
        "/api/stories/neighbourhood-confidante/advance", headers=headers,
        json={"objective_id": "talk-neighbour"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["current_objective"]["objective_id"] == "keep-or-share"

    missing = isolated_client.post(
        "/api/stories/neighbourhood-confidante/advance", headers=headers,
        json={"objective_id": "keep-or-share"},
    )
    assert missing.status_code == 422
    assert "choice" in missing.json()["detail"]

    invalid = isolated_client.post(
        "/api/stories/neighbourhood-confidante/advance", headers=headers,
        json={"objective_id": "keep-or-share", "detail": {"choice": "sell-secret"}},
    )
    assert invalid.status_code == 422

    decided = isolated_client.post(
        "/api/stories/neighbourhood-confidante/advance", headers=headers,
        json={"objective_id": "keep-or-share", "detail": {"choice": "keep-secret"}},
    )
    assert decided.status_code == 200, decided.text
    payload = decided.json()
    assert payload["choices"] == {"keep-or-share": "keep-secret"}
    # Persistent consequence: the closing chapter reads the choice back.
    assert payload["current_chapter"]["chapter_id"] == "consequence"
    assert "stays between you" in payload["current_chapter"]["narration"]

    finished = isolated_client.post(
        "/api/stories/neighbourhood-confidante/advance", headers=headers,
        json={"objective_id": "close-loop"},
    )
    assert finished.json()["status"] == "completed"

    replay = isolated_client.post(
        "/api/stories/neighbourhood-confidante/start", headers=headers, json={"replay": True},
    )
    assert replay.json()["choices"] == {}
