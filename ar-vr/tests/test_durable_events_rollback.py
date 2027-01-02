"""A duplicate event id must not throw away the caller's other pending work."""
from app import database
from app.world.framework import durable_events


def test_duplicate_race_keeps_the_callers_transaction(db_session, monkeypatch):
    durable_events.enqueue_domain_event(db_session, "city.day", {"n": 1}, event_id="evt-race")
    db_session.commit()

    db_session.add(database.PlayerProgression(user_id="race-user", skills={}, achievements=[], legacy={}))
    db_session.flush()

    # Simulate another gateway inserting between the lookup and the insert.
    real_query = db_session.query
    calls = []

    def query_that_misses_once(model, *args):
        query = real_query(model, *args)
        if model is database.WorldDomainEvent and not calls:
            calls.append(1)
            return query.filter(database.WorldDomainEvent.id < 0)
        return query

    monkeypatch.setattr(db_session, "query", query_that_misses_once)
    event = durable_events.enqueue_domain_event(db_session, "city.day", {"n": 2}, event_id="evt-race")
    db_session.commit()

    assert event.payload == {"n": 1}
    assert real_query(database.PlayerProgression).filter_by(user_id="race-user").count() == 1
