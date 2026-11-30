import os
import tempfile

_test_db_dir = tempfile.mkdtemp(prefix="orvyne-pytest-")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_test_db_dir, 'integration.db')}"

import pytest

from app.rate_limiter import limiter


@pytest.fixture(autouse=True)
def reset_gateway_rate_limits():
    limiter._storage.reset()
    yield
    limiter._storage.reset()
