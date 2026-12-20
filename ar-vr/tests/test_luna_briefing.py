"""Luna daily briefing tests: cross-system aggregation, isolation and greeting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from app import auth, careers, communities, database
from app.luna import reminders as luna_reminders
from app.services import pet_service
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'briefing.db'}",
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


def headers(user_id: str = "briefing-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def briefing(client, h, hour: int | None = None):
    suffix = f"?hour={hour}" if hour is not None else ""
    response = client.get(f"/api/luna/briefing{suffix}", headers=h)
    assert response.status_code == 200, response.text
    return response.json()


def section(data, key):
    return next(item for item in data["sections"] if item["key"] == key)


def seed_all(user_id: str) -> None:
    db = database.get_db_session()
    try:
        # Due within today (briefing counts "due today"): now+1h crosses
        # midnight when the suite runs after 23:00 UTC, which made this
        # fixture fail for 1h/day. Clamp to just before end of today.
        _now = datetime.now(timezone.utc)
        _today_end = _now.replace(hour=23, minute=58, second=0, microsecond=0)
        luna_reminders.create(db, user_id, "Water the plants", min(_now + timedelta(hours=1), _today_end))
        pet = pet_service.adopt(db, user_id, "dog", "Biscuit")
        row = db.query(database.Pets).filter_by(pet_id=pet["pet_id"]).one()
        row.needs = {"fullness": 10, "happiness": 20, "energy": 30, "hygiene": 60, "bond": 15}
        careers.start_project(db, user_id, "stylist", "first_lookbook")
        owned = communities.create(db, user_id, name="Briefing Club")
        ensure_account("briefing-requester")
        db.add(database.CommunityMembers(community_id=owned["community_id"], user_id="briefing-requester", role="member", status="pending"))
        db.add(database.ActivityEvents(user_id=user_id, event_id="brief-act", kind="furniture_placed", detail={}))
        db.commit()
    finally:
        db.close()


def test_briefing_requires_auth(isolated_client):
    assert isolated_client.get("/api/luna/briefing").status_code == 401


def test_empty_account_is_quiet_and_honest(isolated_client):
    data = briefing(isolated_client, headers())
    assert data["headline"] == "Everything is quiet."
    assert section(data, "reminders")["lines"] == ["Nothing due today."]
    assert section(data, "pets")["lines"] == ["No companion animals yet."]
    assert section(data, "careers")["lines"] == ["No active projects. Pick one in Careers."]
    assert section(data, "communities")["lines"] == ["Nothing waiting."]
    assert section(data, "memories")["lines"] == ["Your timeline is quiet."]


def test_briefing_aggregates_real_state(isolated_client):
    h = headers()
    seed_all("briefing-user")
    data = briefing(isolated_client, h)
    assert section(data, "reminders")["count"] == 1
    assert any("Water the plants" in line for line in section(data, "reminders")["lines"])
    assert section(data, "pets")["count"] == 1
    assert any("Biscuit" in line for line in section(data, "pets")["lines"])
    assert section(data, "careers")["count"] == 1
    assert any("Save your first look" in line for line in section(data, "careers")["lines"])
    assert any("1 join request" in line for line in section(data, "communities")["lines"])
    assert any("Placed furniture" in line for line in section(data, "memories")["lines"])
    assert data["headline"] != "Everything is quiet."


def test_overdue_reminders_come_first(isolated_client):
    h = headers("overdue-user")
    db = database.get_db_session()
    try:
        luna_reminders.create(db, "overdue-user", "Later task", datetime.now(timezone.utc) + timedelta(hours=3))
        luna_reminders.create(db, "overdue-user", "Urgent task", datetime.now(timezone.utc) + timedelta(minutes=30))
    finally:
        db.close()
    data = briefing(isolated_client, h)
    lines = section(data, "reminders")["lines"]
    assert lines[0].startswith("Urgent task")


def test_briefing_is_isolated_between_users(isolated_client):
    seed_all("briefing-user")
    other = briefing(isolated_client, headers("briefing-other"))
    assert other["headline"] == "Everything is quiet."
    assert section(other, "pets")["lines"] == ["No companion animals yet."]
    assert all("Biscuit" not in line for line in section(other, "pets")["lines"])
    assert all("Water the plants" not in line for line in section(other, "reminders")["lines"])


def test_greeting_follows_the_requested_hour(isolated_client):
    h = headers()
    assert briefing(isolated_client, h, hour=8)["greeting"] == "Good morning"
    assert briefing(isolated_client, h, hour=14)["greeting"] == "Good afternoon"
    assert briefing(isolated_client, h, hour=19)["greeting"] == "Good evening"
    assert briefing(isolated_client, h, hour=2)["greeting"] == "Working late"
    assert isolated_client.get("/api/luna/briefing?hour=99", headers=h).status_code == 422


def test_briefing_tool_is_scoped_to_the_owner(isolated_client):
    seed_all("briefing-user")
    owner = isolated_client.post("/api/luna/tools/get_daily_briefing/execute", headers=headers("briefing-user"), json={"args": {}})
    assert owner.status_code == 200, owner.text
    assert owner.json()["ok"] is True
    assert any("Biscuit" in line for section in owner.json()["data"]["sections"] if section["key"] == "pets" for line in section["lines"])

    other = isolated_client.post("/api/luna/tools/get_daily_briefing/execute", headers=headers("briefing-other"), json={"args": {}})
    assert other.json()["data"]["headline"] == "Everything is quiet."


def test_briefing_includes_style_daybook_snapshot(isolated_client):
    user = "briefing-style"
    h = headers(user)
    empty = briefing(isolated_client, h)
    assert "Colour Season Quiz" in section(empty, "style")["lines"][0]

    db = database.get_db_session()
    try:
        db.add(database.StyleProfiles(
            user_id=user, colour_season="autumn", green_score=42, thrift_buys=3,
            upcycled=["thrift-w0-camel-coat"],
        ))
        db.commit()
    finally:
        db.close()

    data = briefing(isolated_client, h)
    lines = section(data, "style")["lines"]
    assert any("Autumn palette" in line for line in lines)
    assert any("Green Score 42" in line and "3 thrifted" in line for line in lines)
    assert any("1 piece(s) upcycled" in line for line in lines)


def test_briefing_surfaces_this_seasons_events(isolated_client):
    h = headers("events-user")
    data = briefing(isolated_client, h)
    events = section(data, "events")
    assert events["count"] == 1
    assert any("Spring trend" in line for line in events["lines"])
    assert any("Blossom Brunch" in line and "invited" in line for line in events["lines"])

    db = database.get_db_session()
    try:
        db.add(database.GameInvitation(user_id="events-user", invitation_id="blossom-brunch", status="attended", score={}))
        db.commit()
    finally:
        db.close()
    attended = section(briefing(isolated_client, h), "events")
    assert attended["count"] == 0
    assert any("Blossom Brunch" in line and "attended" in line for line in attended["lines"])
