from starlette.requests import Request

import rate_limiter


def make_request(peer, forwarded=None):
    headers = [(b"host", b"wya.test")]
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode("utf-8")))
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/health",
        "query_string": b"",
        "headers": headers,
        "client": (peer, 12345),
    }
    return Request(scope)


def test_exact_trusted_proxy_entry_still_works(monkeypatch):
    monkeypatch.setattr(rate_limiter, "_TRUSTED_PROXIES", {"203.0.113.9"})
    monkeypatch.setattr(rate_limiter, "_TRUSTED_NETWORKS", rate_limiter._trusted_networks({"203.0.113.9"}))
    request = make_request("203.0.113.9", "198.51.100.7, 203.0.113.9")
    assert rate_limiter.client_key(request) == "198.51.100.7"


def test_trusted_proxy_cidr_accepts_peer_in_range(monkeypatch):
    monkeypatch.setattr(rate_limiter, "_TRUSTED_PROXIES", {"127.0.0.0/8"})
    monkeypatch.setattr(rate_limiter, "_TRUSTED_NETWORKS", rate_limiter._trusted_networks({"127.0.0.0/8"}))
    request = make_request("127.0.0.2", "198.51.100.25")
    assert rate_limiter.client_key(request) == "198.51.100.25"


def test_untrusted_peer_xff_is_ignored(monkeypatch):
    monkeypatch.setattr(rate_limiter, "_TRUSTED_PROXIES", {"127.0.0.0/8"})
    monkeypatch.setattr(rate_limiter, "_TRUSTED_NETWORKS", rate_limiter._trusted_networks({"127.0.0.0/8"}))
    request = make_request("198.51.100.9", "203.0.113.4")
    assert rate_limiter.client_key(request) == "198.51.100.9"


def test_empty_or_invalid_trust_config_denies_xff(monkeypatch):
    monkeypatch.setattr(rate_limiter, "_TRUSTED_PROXIES", set())
    monkeypatch.setattr(rate_limiter, "_TRUSTED_NETWORKS", rate_limiter._trusted_networks(set()))
    assert rate_limiter.client_key(make_request("127.0.0.1", "198.51.100.7")) == "127.0.0.1"

    monkeypatch.setattr(rate_limiter, "_TRUSTED_PROXIES", {"not-an-ip"})
    monkeypatch.setattr(rate_limiter, "_TRUSTED_NETWORKS", rate_limiter._trusted_networks({"not-an-ip"}))
    assert rate_limiter.client_key(make_request("127.0.0.1", "198.51.100.7")) == "127.0.0.1"
