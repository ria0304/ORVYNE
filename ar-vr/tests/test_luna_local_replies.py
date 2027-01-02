from app.luna import local_replies as luna_local_replies


def _ctx(world=None, user=None, activity=None, core=None):
    def slice_(value):
        return {"status": "available", "value": value or {}}

    return {
        "world": slice_(world),
        "user": slice_(user),
        "activity": slice_(activity),
        "core": slice_(core),
    }


def test_weather_question_uses_world_context():
    reply = luna_local_replies.local_reply("what's the weather?", "conversation", _ctx(world={"weather": "Rain", "room": "living"}))
    assert "rain" in reply.lower()
    assert "umbrella" in reply.lower()


def test_greeting_grounds_time_and_place():
    reply = luna_local_replies.local_reply(
        "hello",
        "conversation",
        _ctx(world={"simulated_time": 8.5, "weather": "Clear", "room": "kitchen"}),
    )
    assert "Good morning" in reply
    assert "kitchen" in reply


def test_outfit_help_lists_equipped_pieces():
    reply = luna_local_replies.local_reply(
        "help me choose an outfit",
        "outfit-help",
        _ctx(user={"equipped": [{"slot": "top", "name": "Linen shirt", "category": "top"}]}, world={"weather": "Clear"}),
    )
    assert "Linen shirt" in reply


def test_gap_analysis_names_a_missing_basics_slot():
    reply = luna_local_replies.local_reply(
        "what is missing from my wardrobe?",
        "gap-analysis",
        _ctx(user={"equipped": [{"slot": "top", "name": "Silk blouse", "category": "top"}]}),
    )
    assert "Silk blouse" in reply
    assert "bottom" in reply or "shoes" in reply


def test_inventory_summary_counts_categories():
    reply = luna_local_replies.local_reply(
        "what do i have in my inventory?",
        "conversation",
        _ctx(core={"inventory": [
            {"label": "Oak", "category": "wood", "quantity": 3},
            {"label": "Iron", "category": "metal", "quantity": 2},
        ]}),
    )
    assert "2 stacks" in reply
    assert "wood" in reply and "metal" in reply


def test_crafting_question_reports_active_jobs_only():
    reply = luna_local_replies.local_reply(
        "what am i crafting?",
        "conversation",
        _ctx(activity={"crafting": [
            {"recipe": "chair", "status": "running"},
            {"recipe": "lamp", "status": "complete"},
        ]}),
    )
    assert "chair" in reply
    assert "lamp" not in reply


def test_memory_question_reads_saved_fact():
    reply = luna_local_replies.local_reply(
        "what do you remember about me?",
        "conversation",
        _ctx(),
        memory={"enabled": True, "status": "available", "memories": [{"content": "You prefer warm colours"}]},
    )
    assert "warm colours" in reply


def test_fallback_is_deterministic_and_grounded():
    context = _ctx(world={"weather": "Clear", "room": "studio"})
    first = luna_local_replies.local_reply("tell me a story", "conversation", context)
    second = luna_local_replies.local_reply("tell me a story", "conversation", context)
    assert first == second
    assert "studio" in first or "clear" in first


def test_empty_context_still_replies_safely():
    reply = luna_local_replies.local_reply("hello", "conversation", None)
    assert reply
    assert len(reply) <= luna_local_replies._MAX_REPLY


def test_mock_chat_grounds_the_reply_in_world_context(tmp_path, monkeypatch):
    from app import auth, config, database
    from app.main import app
    from auth_support import ensure_account
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(
        f"sqlite:///{tmp_path / 'luna-local.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    try:
        ensure_account("luna-local-ctx")
        headers = {"Authorization": f"Bearer {auth.create_access_token('luna-local-ctx')}"}
        saved = client.put("/api/world/state", headers=headers, json={"weather": "rain", "time_of_day": 0.85})
        assert saved.status_code == 200, saved.text
        response = client.post("/api/luna/chat", headers=headers, json={"message": "what's the weather like?"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["mode"] == "mock"
        assert body["source"] == "mock-fixture"
        assert "rain" in body["reply"].lower()
        assert "Mock fixture:" in body["reply"]
    finally:
        client.close()
        engine.dispose()
