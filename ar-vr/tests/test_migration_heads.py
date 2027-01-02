"""Guard: the Alembic history must resolve to exactly one head.

Production runs ``alembic upgrade head`` before serving (docker-compose), which
fails outright with multiple heads. This test keeps branch merges honest.
"""

from __future__ import annotations

import os

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))


def _script_directory() -> ScriptDirectory:
    config_path = os.path.join(BACKEND_DIR, "alembic.ini")
    cfg = Config(config_path)
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    return ScriptDirectory.from_config(cfg)


def test_alembic_has_a_single_head():
    heads = _script_directory().get_heads()
    assert len(heads) == 1, f"Multiple Alembic heads would break `alembic upgrade head`: {heads}"


def test_every_revision_resolves_to_the_head():
    script = _script_directory()
    head = script.get_heads()[0]
    # Walking the revision map must not raise (no missing down_revisions).
    revisions = [rev.revision for rev in script.walk_revisions(base="base", head=head)]
    assert revisions, "Migration history is empty"
    assert revisions[0] == head

def test_migrations_apply_to_a_fresh_database(tmp_path, monkeypatch):
    """The full chain must actually run, not just resolve to one head."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    database_path = tmp_path / "migrated.db"
    url = f"sqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")

    engine = create_engine(url, future=True)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        home_columns = {column["name"] for column in inspector.get_columns("home_build_states")}
    finally:
        engine.dispose()
    assert {
        "world_snapshots", "world_state_history", "fashion_supply_orders",
        "community_events", "home_access_grants", "npc_life_states",
        "world_instances", "vehicle_garage",
    } <= tables
    assert "crdt_meta" in home_columns


def test_upgrade_from_0030_preserves_existing_home_build_data(tmp_path, monkeypatch):
    """The additive CRDT migration must keep existing home builds intact."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    database_path = tmp_path / "existing.db"
    url = f"sqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0030_vehicle_garage")

    engine = create_engine(url, future=True)
    try:
        with engine.begin() as connection:
            # Simulate a database created before the CRDT migration existed.
            connection.execute(text("ALTER TABLE home_build_states DROP COLUMN crdt_meta"))
            connection.execute(text(
                "INSERT INTO home_build_states "
                "(user_id, plan, rooms, furniture, wall_colors, floor_style, lighting, "
                "room_functions, room_lighting, revision, palette) "
                "VALUES ('existing-user', '{}', '[]', '[]', '{}', 'wood', 'warm', "
                "'{}', '{}', 7, '[]')"
            ))
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")

    engine = create_engine(url, future=True)
    try:
        columns = {column["name"] for column in inspect(engine).get_columns("home_build_states")}
        with engine.connect() as connection:
            row = connection.execute(text(
                "SELECT user_id, revision, crdt_meta FROM home_build_states"
            )).one()
    finally:
        engine.dispose()
    assert "crdt_meta" in columns
    assert row.user_id == "existing-user"
    assert row.revision == 7
    assert row.crdt_meta is None


def test_history_table_holds_the_longest_revision_id():
    """SQLite ignores VARCHAR limits, PostgreSQL does not: check them here."""
    from app import database

    longest = max(len(rev.revision) for rev in _script_directory().walk_revisions())
    assert database.MigrationHistory.__table__.c.version_num.type.length >= longest
    assert database.MIGRATION_VERSION_TABLE.c.version_num.type.length >= longest
