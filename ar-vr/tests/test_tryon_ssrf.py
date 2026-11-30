"""SSRF protection tests for the TryOn service adapter."""
from urllib.parse import urlsplit

import pytest

from app.services.tryon_service import TryOnService, get_tryon_service


# ---------------------------------------------------------------------------
# Helper: build a TryOnService instance with a dummy base URL.
# ---------------------------------------------------------------------------
@pytest.fixture
def tryon_service():
    service = get_tryon_service()
    service.base_url = "http://tryon-test.local:12345"
    return service


# ---------------------------------------------------------------------------
# _remote_host_is_allowed tests – verify that unsafe hosts are rejected.
# ---------------------------------------------------------------------------
class TestRemoteHostIsAllowed:
    def test_loopback_rejected(self, tryon_service):
        assert not tryon_service._remote_host_is_allowed(
            urlsplit("http://127.0.0.1:9000/fake")
        )

    def test_ipv6_loopback_rejected(self, tryon_service):
        assert not tryon_service._remote_host_is_allowed(
            urlsplit("http://::1:9000/fake")
        )

    def test_link_local_rejected(self, tryon_service):
        assert not tryon_service._remote_host_is_allowed(
            urlsplit("http://fe80::1:9000/fake")
        )
