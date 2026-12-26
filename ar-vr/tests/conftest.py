import os
import tempfile

_test_db_dir = tempfile.mkdtemp(prefix="orvyne-pytest-")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_test_db_dir, 'integration.db')}"
os.environ["AVATAR_ASSETS_DIR"] = os.path.join(_test_db_dir, "avatar_assets")
# init_db runs once per test session: pre-migration backups are an ops safety
# net, and writing one per test fills the disk (observed: 1.7 GB / 2300 dirs).
os.environ["ORVYNE_DISABLE_DB_BACKUP"] = "1"

import shutil

import pytest
from app import database
from app.rate_limiter import limiter


def pytest_sessionfinish(session, exitstatus):
    """Remove the session database directory instead of leaking it in /tmp."""
    shutil.rmtree(_test_db_dir, ignore_errors=True)


@pytest.fixture
def db_session(tmp_path, monkeypatch):
    """Isolated SQLAlchemy session for one test, with the gateway schema initialized."""
    import sqlalchemy
    import sqlalchemy.orm

    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'session.db'}",
        future=True, connect_args={"check_same_thread": False},
    )
    session_factory = sqlalchemy.orm.sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    session = database.get_db_session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def reset_gateway_rate_limits():
    limiter._storage.reset()
    yield
    limiter._storage.reset()

