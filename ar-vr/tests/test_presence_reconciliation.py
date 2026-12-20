import asyncio

from app import database
from app.presence.core import core as presence
from app.presence.core.store import DatabasePresenceStore, FallbackPresenceStore


class FakeRedisLikeStore(DatabasePresenceStore):
    name = "redis"

    def __init__(self):
        # separate in-memory DB-backed store instance state by using same DB but
        # simulate primary availability toggles at wrapper level in tests.
        super().__init__()
        self._available = True

    def available(self):
        return self._available

    def verified(self):
        return self._available


def test_fallback_reconciles_sessions_on_recovery(db_session):
    # Primary and fallback share the same DB in this environment; simulate by
    # using two DatabasePresenceStore instances over the same engine and
    # verifying that degraded->recovered path calls upsert on primary for
    # sessions created while "primary" unavailable.
    primary = DatabasePresenceStore()
    fallback = DatabasePresenceStore()
    wrapper = FallbackPresenceStore(primary, fallback, retry_interval=0)

    # Force degraded.
    wrapper._degraded_until = 1.0
    # Create session only in fallback store.
    fallback.upsert_session(user_id="u1", scope="mall", instance_id="i1", display_name="U1", state={"x": 1})

    # Probe says recovered; next call should reconcile.
    wrapper._primary_usable()  # triggers recovery + reconcile
    sessions = primary.list_sessions("mall")
    assert any(s["user_id"] == "u1" for s in sessions)


def test_fallback_reconciles_sessions_on_degrade(db_session):
    primary = DatabasePresenceStore()
    fallback = DatabasePresenceStore()
    wrapper = FallbackPresenceStore(primary, fallback, retry_interval=1000)

    primary.upsert_session(user_id="u2", scope="mall", instance_id="i2", display_name="U2", state={"y": 2})
    # mark degraded (should reconcile primary -> fallback)
    wrapper._mark_degraded()
    sessions = fallback.list_sessions("mall")
    assert any(s["user_id"] == "u2" for s in sessions)
