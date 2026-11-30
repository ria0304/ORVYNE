import pytest

from app.rate_limiter import limiter


@pytest.fixture(autouse=True)
def reset_gateway_rate_limits():
    limiter._storage.reset()
    yield
    limiter._storage.reset()
