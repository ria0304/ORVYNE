from __future__ import annotations

from orvyne_common.env import env_bool, env_int, env_list, env_str
from orvyne_common.rate_limit import FixedWindowLimiter

ENV = {"FLAG": "yes", "COUNT": "7", "NAMES": "a, b,,c", "EMPTY": ""}


def test_env_helpers():
    assert env_bool("FLAG", env=ENV) is True
    assert env_bool("MISSING", default=True, env=ENV) is True
    assert env_int("COUNT", env=ENV) == 7
    assert env_int("COUNT", env={**ENV, "COUNT": "nope"}) == 0
    assert env_list("NAMES", env=ENV) == ["a", "b", "c"]
    assert env_str("EMPTY", "fallback", env=ENV) == "fallback"


def test_fixed_window_limiter():
    limiter = FixedWindowLimiter(limit=2, window_seconds=10)
    assert limiter.allow("k", now=0)
    assert limiter.allow("k", now=1)
    assert not limiter.allow("k", now=2)
    assert limiter.remaining("k", now=3) == 0
    # Next window resets the count.
    assert limiter.allow("k", now=11)
    # Other keys have their own window.
    assert limiter.allow("other", now=11)
    assert limiter.prune(now=30) == 2
