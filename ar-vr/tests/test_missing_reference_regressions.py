"""Code paths that referred to names which do not exist."""
from app import database
from app.npc import kinship, population
from app.npc import life as npc_life
from app.npc.relationships import mark_relationship_status
from app.world.living import economy, services


def _npc(db, npc_id):
    state = npc_life.load_or_create(db, npc_id, name=npc_id.title())
    db.flush()
    return state


def test_mark_relationship_status_records_the_status(db_session):
    heir = _npc(db_session, "heir-a")
    record = mark_relationship_status(heir, "parent-a", status="deceased", now=3.0)
    assert record["status"] == "deceased"


def test_inheritance_records_the_death_on_the_heir(db_session):
    heir, parent = _npc(db_session, "heir-b"), _npc(db_session, "parent-b")
    kinship.inherit_estate(heir, parent, day=5.0)
    assert heir.relationships["parent-b"]["status"] == "deceased"


def test_city_governance_overview_loads(db_session):
    assert services.city_governance_overview(db_session)


def test_business_tick_updates_existing_finances(db_session):
    db_session.add(database.BusinessFinances(
        business_id="b1", owner_user_id="u1", capital=1000, weekly_income=200, weekly_expenses=10,
    ))
    db_session.flush()
    economy.advance_local_resources(db_session, 7)


def test_population_day_runs_with_persistent_npcs(db_session):
    _npc(db_session, "resident-a")
    _npc(db_session, "resident-b")
    population.sync_district_population_counts(db_session)
    population.migrate_npcs_between_districts(db_session, day=1.0)
    assert population.advance_population(db_session, day=2)["day"] == 2


def test_utility_install_charges_once_and_is_listed(db_session):
    from app import mall

    before = mall.get_wallet(db_session, "util-user")["credits"]
    first = services.install_utility(db_session, "util-user", utility_type="water", destination_id="city-hall")
    db_session.commit()
    again = services.install_utility(db_session, "util-user", utility_type="water", destination_id="city-hall")
    assert not first["replayed"] and again["replayed"]
    assert mall.get_wallet(db_session, "util-user")["credits"] == before - 100
    assert [u["utility_type"] for u in services.list_utilities(db_session, "util-user")] == ["water"]


def test_landmarks_can_be_recorded_and_upgraded(db_session):
    from app.world.living import landmarks

    made = landmarks.record_district_landmark(
        db_session, district_id="district:lane", destination_id="city-hall",
        landmark_type="statue", name="Founder",
    )
    landmarks.update_landmark_quality(db_session, made["landmark_id"], "iconic", "u1")
    [row] = landmarks.list_district_landmarks(db_session, "district:lane")
    assert row["quality"] == "iconic" and row["metadata"]["modified_by"] == "u1"


def test_every_friendship_level_has_its_own_name():
    from app.npc.friendship import FRIENDSHIP_LEVELS, LEVEL_THRESHOLDS

    assert sorted(FRIENDSHIP_LEVELS) == [0, *[level for _, level in LEVEL_THRESHOLDS]]
    assert FRIENDSHIP_LEVELS[2]["name"] == "Close Friend"
    assert [FRIENDSHIP_LEVELS[level]["threshold"] for _, level in LEVEL_THRESHOLDS] == [t for t, _ in LEVEL_THRESHOLDS]


def test_movement_prediction_uses_latest_velocity():
    from app.world.multiplayer import _predict_position

    history = [
        {"position": {"x": 100.0, "z": 0.0}, "at_epoch": 0.0},
        {"position": {"x": 0.0, "z": 0.0}, "at_epoch": 1.0},
        {"position": {"x": 2.0, "z": 0.0}, "at_epoch": 2.0},
    ]
    # 2 units/s for 1 s, damped by half; the older jump must not count.
    assert _predict_position(history, {"x": 2.0, "z": 0.0}, 3.0) == {"x": 3.0, "z": 0.0}
    assert _predict_position(history, {"x": 2.0, "z": 0.0}, 60.0) == {"x": 3.0, "z": 0.0}
    assert _predict_position(history[:1], {"x": 0.0}, 3.0) is None
