from app import database
from app.world.living import events as living_events
from fashion_support import make_account, seed_wallet


def test_dbg(db_session):
    db = db_session
    make_account(db, "u1")
    seed_wallet(db, "u1", 500)
    event = living_events.create_world_event(db, user_id="u1", event_type="popup", title="T")
    print("event", event["event_id"])
    living_events.register_for_event(db, "u1", event["event_id"])
    regs = db.query(database.WorldEventRegistration).all()
    print("regs", [(r.id, r.user_id) for r in regs])
