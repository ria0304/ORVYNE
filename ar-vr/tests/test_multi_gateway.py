"""Multi-gateway integration over one shared database.

Two ``DatabasePresenceStore`` objects and two gateway ids model two gateway
processes on one coordination database (the SQLite fixture) - the in-process
equivalent of the docker-compose two-worker validation. Redis is exercised by
the same store contract when the profile is available.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import database
from app.presence import store as presence_store
from app.presence.sanitize import validate_presence_access
from app.world import multiplayer

SCOPE = "venue:lane-plaza"


def test_presence_sessions_are_shared_between_gateway_stores(db_session):
    gateway_a = presence_store.DatabasePresenceStore()
    gateway_b = presence_store.DatabasePresenceStore()

    gateway_a.upsert_session(
        user_id="alice", scope=SCOPE, instance_id="gw-a-1", display_name="Alice", state={"room": "plaza"}
    )
    gateway_b.upsert_session(
        user_id="bob", scope=SCOPE, instance_id="gw-b-1", display_name="Bob", state={"room": "plaza"}
    )

    for store in (gateway_a, gateway_b):
        seen = {s["user_id"] for s in store.list_sessions(SCOPE)}
        assert {"alice", "bob"} <= seen, "each gateway must see players connected to the other"


def test_presence_events_cross_gateways_in_order(db_session):
    gateway_a = presence_store.DatabasePresenceStore()
    gateway_b = presence_store.DatabasePresenceStore()

    first = gateway_a.publish(SCOPE, "alice", "chat", {"text": "hello"})
    second = gateway_a.publish(SCOPE, "alice", "emote", {"name": "wave"})

    events = gateway_b.read_events(after_id=first - 1)
    kinds = [e["kind"] for e in events if e["id"] in (first, second)]
    assert kinds == ["chat", "emote"]
    # No gap: the B gateway can resume from its last acked id.
    assert gateway_b.max_event_id() >= second


def test_two_gateways_share_one_instance_until_capacity(db_session):
    alice = multiplayer.enter(db_session, "alice", "lane-plaza", gateway_id="gw-a")
    bob = multiplayer.enter(db_session, "bob", "lane-plaza", gateway_id="gw-b")

    assert alice["instance"]["id"] == bob["instance"]["id"]
    assert [p["user_id"] for p in bob["peers"]] == ["alice"]

    # A one-seat destination forces a second instance for the next player.
    solo_a = multiplayer.enter(db_session, "carol", "tiny-studio", capacity=1, gateway_id="gw-a")
    solo_b = multiplayer.enter(db_session, "dave", "tiny-studio", capacity=1, gateway_id="gw-b")
    assert solo_a["instance"]["id"] != solo_b["instance"]["id"]


def test_instance_lease_is_owned_by_one_gateway_until_expiry(db_session):
    session = multiplayer.enter(db_session, "alice", "lane-plaza", gateway_id="gw-a")
    instance_id = session["instance"]["id"]

    now = datetime.now(timezone.utc).timestamp()
    assert multiplayer.claim_instance_lease(db_session, instance_id, "gw-a", now_epoch=now, commit=True)
    # Another gateway cannot steal a live lease...
    assert not multiplayer.claim_instance_lease(db_session, instance_id, "gw-b", now_epoch=now + 1, commit=True)
    # ...but can take it over once it expires (gateway crash recovery).
    assert multiplayer.claim_instance_lease(
        db_session, instance_id, "gw-b", now_epoch=now + multiplayer.INSTANCE_LEASE_SECONDS + 1, commit=True
    )


def test_reconnect_resumes_the_same_instance(db_session):
    first = multiplayer.enter(db_session, "alice", "lane-plaza", gateway_id="gw-a")
    again = multiplayer.enter(db_session, "alice", "lane-plaza", gateway_id="gw-b")

    assert first["instance"]["id"] == again["instance"]["id"]
    assert again["resumed_count"] == first["resumed_count"] + 1


def test_home_roster_controls_visitor_access(db_session):
    host, visitor = "host-user", "visitor-user"
    scope = f"home:{host}"

    assert validate_presence_access(host, scope, db_session) is True
    assert validate_presence_access(visitor, scope, db_session) is False

    db_session.add(
        database.HomeVisitSession(
            session_id="visit-1", host_user_id=host, visitor_user_id=visitor,
            status="active", role="visitor",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
    )
    db_session.commit()
    assert validate_presence_access(visitor, scope, db_session) is True

    # An expired visit no longer grants access.
    row = db_session.query(database.HomeVisitSession).one()
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()
    assert validate_presence_access(visitor, scope, db_session) is False


def test_accepted_invite_grants_access(db_session):
    host, visitor = "host-user", "invitee-user"
    db_session.add(
        database.HomeVisitInvite(
            invite_id="invite-1", host_user_id=host, invitee_user_id=visitor, status="accepted",
        )
    )
    db_session.commit()
    assert validate_presence_access(visitor, f"home:{host}", db_session) is True
    assert validate_presence_access("stranger", f"home:{host}", db_session) is False

def test_takeover_only_releases_the_socket_on_the_source_gateway():
    import asyncio

    from app.presence.core import PresenceHub

    class _Socket:
        def __init__(self) -> None:
            self.closed: list[int] = []

        async def close(self, code: int = 1000) -> None:
            self.closed.append(code)

    event = {
        "kind": "takeover",
        "origin": "gw-c",
        "scope": SCOPE,
        "payload": {"from_instance": "gw-a", "user_id": "alice"},
    }

    async def scenario(instance_id: str) -> list[int]:
        hub = PresenceHub(instance_id=instance_id)
        sock = _Socket()
        hub._sockets["alice"] = sock
        await hub.deliver_remote(dict(event))
        return sock.closed

    # The instance that lost the session releases its socket...
    assert asyncio.run(scenario("gw-a")) == [4001]
    # ...but a healthy instance holding a live socket must not be disowned.
    assert asyncio.run(scenario("gw-b")) == []
