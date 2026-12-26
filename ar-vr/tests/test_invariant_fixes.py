"""Regression tests for the critical-fix invariants."""

from __future__ import annotations

import pytest
from app import database
from app.npc import life as npc_life
from app.presence.sanitize import validate_presence_access
from app.world import framework
from sqlalchemy.exc import IntegrityError


def _npc(db_session):
    row = database.NpcLifeState(npc_id="npc-1", name="Npc", archetype="resident")
    db_session.add(row)
    db_session.commit()
    db_session.expire_all()
    return db_session.query(database.NpcLifeState).filter_by(npc_id="npc-1").one()


def test_npc_life_save_rejects_version_conflict(db_session):
    npc = _npc(db_session)
    version = int(npc.version or 0)
    npc.finances = {"wallet": 5.0}
    npc_life.save(db_session, npc, expected_version=version)
    db_session.commit()
    # A second writer advanced the row: the CAS must reject the stale version.
    npc2 = db_session.query(database.NpcLifeState).filter_by(npc_id="npc-1").one()
    npc2.finances = {"wallet": 9.0}
    with pytest.raises(npc_life.NpcLifeConflict):
        npc_life.save(db_session, npc2, expected_version=version)
    db_session.rollback()
    reloaded = db_session.query(database.NpcLifeState).filter_by(npc_id="npc-1").one()
    assert reloaded.finances["wallet"] == 5.0


def test_validate_presence_access_rejects_unknown_venue(db_session):
    assert validate_presence_access("user", "venue:not-a-destination", db_session) is False
    # A known public destination id must be accepted (format valid + registered + access allowed).
    assert validate_presence_access("user", "venue:luxury-residences", db_session) is True


def test_marketplace_refund_purchase_is_unique(db_session):
    db_session.add(database.MarketplaceRefunds(
        refund_id="r1", purchase_id="p1", listing_id="l1", creation_id="c1",
        buyer_id="b1", seller_id="s1", amount=10,
    ))
    db_session.commit()
    db_session.add(database.MarketplaceRefunds(
        refund_id="r2", purchase_id="p1", listing_id="l1", creation_id="c1",
        buyer_id="b1", seller_id="s1", amount=10, status="pending",
    ))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_world_domain_event_ids_are_deduplicated(db_session):
    framework.enqueue_domain_event(
        db_session, "world.tick", {"n": 1}, day=1, event_id="evt-dup-1", source="gw-a"
    )
    duplicate = framework.enqueue_domain_event(
        db_session, "world.tick", {"n": 1}, day=1, event_id="evt-dup-1", source="gw-a"
    )
    db_session.commit()
    rows = db_session.query(database.WorldDomainEvent).filter_by(event_id="evt-dup-1").all()
    assert len(rows) == 1
    assert duplicate.payload == {"n": 1}
