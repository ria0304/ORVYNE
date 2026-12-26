"""Phase 6 AI experience boundary tests: honest availability and output moderation."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, config, database, experience_ai
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'experience_ai.db'}",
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


def test_capabilities_label_the_local_generator_in_mock_mode():
    payload = experience_ai.capabilities("mock", "wya")
    assert payload["available"] is True
    assert payload["provider"] == "local-generator"
    assert payload["local_fallback"] is True
    assert "no language model" in payload["note"]
    live = experience_ai.capabilities("live", "wya")
    assert live["available"] is True
    assert live["provider"] == "wya"
    assert live["local_fallback"] is False


def test_generate_route_uses_the_labelled_local_generator_in_mock_mode(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    headers = auth_headers("ai-user")
    response = isolated_client.post(
        "/api/experiences/ai/generate",
        headers=headers,
        json={"kind": "home-design", "prompt": "A calm reading corner", "context": {"style": "minimal"}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "local"
    assert body["provider"] == "local-generator"
    assert "calm reading corner" in body["content"].lower()
    assert "not a language-model answer" in body["content"].lower()

    # Bad input is still rejected in local mode.
    bad = isolated_client.post(
        "/api/experiences/ai/generate", headers=headers, json={"kind": "teleportation", "prompt": "x"},
    )
    assert bad.status_code == 422

    capabilities = isolated_client.get("/api/experiences/ai/capabilities", headers=headers)
    assert capabilities.status_code == 200
    assert capabilities.json()["provider"] == "local-generator"


def test_local_generator_passes_through_moderation():
    text = experience_ai.local_generate("story-generation", "A lantern festival in the rain")
    assert experience_ai.validate_output(text) == text
    with pytest.raises(experience_ai.ExperienceAIError):
        experience_ai.local_generate("story-generation", "   ")


def test_prompt_rejects_unknown_kind_and_empty_prompt():
    with pytest.raises(experience_ai.ExperienceAIError):
        experience_ai.build_prompt("teleportation", "Take me away")
    with pytest.raises(experience_ai.ExperienceAIError):
        experience_ai.build_prompt("home-design", "   ")


def test_prompt_keeps_only_sanitised_context():
    prompt = experience_ai.build_prompt(
        "fashion-inspiration",
        "An outfit for the gallery",
        {"style": "minimal", "email": "private@example.com", "unknown": "drop"},
    )
    assert "style=minimal" in prompt
    assert "private@example.com" not in prompt
    assert "unknown" not in prompt


def test_output_validation_rejects_unsafe_content():
    with pytest.raises(experience_ai.ExperienceAIError):
        experience_ai.validate_output("")
    with pytest.raises(experience_ai.ExperienceAIError):
        experience_ai.validate_output("<script>alert(1)</script>")
    with pytest.raises(experience_ai.ExperienceAIError):
        experience_ai.validate_output("Contact me at person@example.com")
    assert experience_ai.validate_output("  Warm wood, low seating, soft evening light.  ") == "Warm wood, low seating, soft evening light."


def test_output_validation_applies_privacy_checks_to_provider_text():
    # Contact details and identifiers that were only checked on input before.
    rejected = (
        "Call +1 (555) 010-9999 for the full plan",
        "Ship it to 42 Harbour Road, Bristol",
        "My national id is 123-45-6789",
        "Visit us at SW1A 1AA for the workshop",
        "Postal code: 90210, CA",
        "My name is Ada Lovelace",
        "Passport number: X1234567",
    )
    for text in rejected:
        with pytest.raises(experience_ai.ExperienceAIError) as exc:
            experience_ai.validate_output(text)
        assert exc.value.status_code == 422

    # Ordinary prose with numbers and an "I am" sentence still passes.
    fine = "I am sketching a calm studio with 12 seats and 3 windows near the harbour."
    assert experience_ai.validate_output(fine) == fine


def test_output_validation_rejects_international_postcodes():
    for text in ("Bristol BS1 4DJ", "Toronto M5V 2T6", "Sao Paulo 01310-100"):
        with pytest.raises(experience_ai.ExperienceAIError):
            experience_ai.validate_output(text)


def test_local_generator_output_still_passes_output_privacy_checks():
    for kind in experience_ai.EXPERIENCE_KINDS:
        text = experience_ai.local_generate(kind, "A quiet evening by the harbour")
        assert experience_ai.validate_output(text) == text
