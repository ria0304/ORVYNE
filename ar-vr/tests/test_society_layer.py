from app import database
from app.npc import families as npc_families
from app.npc import life as npc_life
from app.npc import society as npc_society
from app.npc.society_profiles import DAYS_PER_YEAR
from app.world import player_progression, society_layer
from app.world.framework import coordinator as framework


def _adult(db, npc_id: str, age: float = 30.0):
    state = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(state)
    family = dict(state.family or {})
    family["birth_day"] = -float(age) * DAYS_PER_YEAR
    family["life_stage"] = "adult"
    state.family = family
    state.current_place = "plaza"
    identity = dict(state.identity or {})
    identity.setdefault("home_place", "orvyne-lane")
    state.identity = identity
    return state


def test_society_layer_advances_and_creates_governance(db_session):
    _adult(db_session, "lumi")
    _adult(db_session, "orin")
    npc_families.ensure_families(db_session)
    # ensure city exists and create pressure
    from app.world import city_development
    city_development.ensure_city(db_session)
    district = db_session.query(database.CityDistrict).first()
    assert district is not None
    district.population = 200
    district.residential_capacity = 10
    district.commercial_capacity = 5
    db_session.flush()

    out = society_layer.advance_society_layer(db_session, 4)
    assert out["organization_count"] >= 1
    assert out["proposal_count"] >= 1
    overview = society_layer.society_layer_overview(db_session)
    assert overview["organizations"]
    assert overview["proposals"]


def test_framework_runs_society_step(db_session):
    _adult(db_session, "lumi")
    npc_families.ensure_families(db_session)
    out = framework.run_day(db_session, 2)
    steps = [s["step"] for s in out["steps"]]
    assert "world.society" in steps


def test_player_progression_records_events(db_session):
    p = player_progression.progression_payload(db_session, "u1")
    assert p["level"] == 1
    p2 = player_progression.record_progress_event(
        db_session, user_id="u1", day=1, kind="property", title="Acquired property",
        details={"key": "prop-1", "skill": "economy", "reputation_delta": 0.05, "influence_delta": 0.03},
    )
    assert p2["user_id"] == "u1"
    assert p2["reputation"] > 0.5
    assert p2["skills"]["economy"] == 1.0
    assert p2["recent_events"]
