"""Regression: ORM models must not shadow Declarative's reserved `metadata`."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from app import database
from app.models.game import CommunityEvents, GroupEvents, PersonalProjects
from sqlalchemy import inspect, text
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def session(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'models-metadata.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    db = session_factory()
    try:
        yield db, engine
    finally:
        db.close()
        engine.dispose()


def test_models_use_safe_python_names_and_keep_sql_column_name(session):
    db, engine = session
    inspector = inspect(engine)
    for table in ("group_events", "personal_projects", "community_events"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert "metadata" in columns, f"{table} lost its SQL 'metadata' column"

    assert GroupEvents.event_metadata.property.columns[0].name == "metadata"
    assert PersonalProjects.project_metadata.property.columns[0].name == "metadata"
    assert CommunityEvents.community_metadata.property.columns[0].name == "metadata"

    # Declarative's model metadata class attribute is intact.
    assert GroupEvents.metadata.__class__.__name__ == "MetaData"
    assert PersonalProjects.metadata.__class__.__name__ == "MetaData"
    assert CommunityEvents.metadata.__class__.__name__ == "MetaData"


def test_create_read_update_round_trip_through_new_attributes(session):
    db, engine = session
    db.add(GroupEvents(
        group_id="group:meta", author_id="user-a", kind="system",
        title="Created", description="hello", event_metadata={"source": "test"},
    ))
    project = PersonalProjects(
        user_id="user-a", title="Redecorate", kind="decoration",
        goal_value=5, target_value=5, project_metadata={"room": "living"},
    )
    db.add(project)
    event = CommunityEvents(
        event_id="comm:meta", title="Festival", description="",
        start_at=datetime.now(timezone.utc) - timedelta(hours=1),
        end_at=datetime.now(timezone.utc) + timedelta(hours=1),
        kind="festival", status="active", community_metadata={},
    )
    db.add(event)
    db.commit()

    group_row = db.query(GroupEvents).filter_by(group_id="group:meta").one()
    assert group_row.event_metadata == {"source": "test"}
    project_row = db.query(PersonalProjects).filter_by(user_id="user-a").one()
    assert project_row.project_metadata == {"room": "living"}

    event_row = db.query(CommunityEvents).filter_by(event_id="comm:meta").one()
    event_row.community_metadata = {"participants": ["user-a"]}
    db.commit()
    db.refresh(event_row)
    assert event_row.community_metadata == {"participants": ["user-a"]}

    # The data really lives in the SQL column named "metadata".
    with engine.connect() as conn:
        raw = conn.execute(text("SELECT metadata FROM community_events WHERE event_id = 'comm:meta'")).scalar()
        assert "user-a" in str(raw)
        raw_group = conn.execute(text("SELECT metadata FROM group_events WHERE group_id = 'group:meta'")).scalar()
        assert "test" in str(raw_group)
        raw_project = conn.execute(text("SELECT metadata FROM personal_projects WHERE user_id = 'user-a'")).scalar()
        assert "living" in str(raw_project)
