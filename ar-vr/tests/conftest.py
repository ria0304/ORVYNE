import os
import tempfile

_test_db_dir = tempfile.mkdtemp(prefix="orvyne-pytest-")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_test_db_dir, 'integration.db')}"

import pytest

from app import database
from app.rate_limiter import limiter
import app.luna_proactive as _luna_proactive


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


@pytest.fixture(autouse=True)
def reset_luna_proactive_cooldowns():
    _luna_proactive._LAST_DELIVERY.clear()
    yield
    _luna_proactive._LAST_DELIVERY.clear()
