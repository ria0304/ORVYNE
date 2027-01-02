"""Autonomous NPC families, partnerships, births and generations."""

from __future__ import annotations

import copy

from app import database
from app.npc import families as npc_families
from app.npc import life as npc_life
from app.npc import society as npc_society
from app.npc.society_profiles import DAYS_PER_YEAR
from app.world.framework import coordinator as framework


def _adult(db, npc_id: str, *, age: float = 30.0):
    state = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(state)
    family = dict(state.family or {})
    family["birth_day"] = -float(age) * DAYS_PER_YEAR
    family["life_stage"] = "adult"
    state.family = family
    return state


def _compatible(db, first_id: str = "lumi", second_id: str = "orin"):
    first = _adult(db, first_id)
    second = _adult(db, second_id)
    personality = copy.deepcopy(dict(first.personality))
    first.personality = personality
    second.personality = copy.deepcopy(personality)
    first_identity = dict(first.identity or {})
    second_identity = dict(second.identity or {})
    shared = ["walking", "music", "cooking"]
    first_identity["interests"] = list(shared)
    second_identity["interests"] = list(shared)
    first.identity = first_identity
    second.identity = second_identity
    first.relationships = {second_id: {"affection": 1.0}}
    second.relationships = {first_id: {"affection": 1.0}}
    return first, second


def _find_family_for(db, npc_id: str):
    for family in npc_families.list_families(db):
        if any(member["npc_id"] == npc_id for member in family["members"]):
            return family
    raise AssertionError(f"{npc_id} is not in a family")


def test_existing_npcs_materialise_into_city_anchored_families(db_session):
    _adult(db_session, "lumi")
    _adult(db_session, "orin")
    summary = npc_families.ensure_families(db_session)
    assert summary["families"] == 2
    assert summary["members"] == 2
    assert summary["created"]

    again = npc_families.ensure_families(db_session)
    assert again["created"] == []
    assert again["families"] == 2

    families = npc_families.list_families(db_session)
    assert len(families) == 2
    for family in families:
        assert family["generation_count"] == 1
        assert family["member_count"] == 1
        assert family["home_building_id"]
        building = db_session.query(database.CityBuilding).filter_by(
            building_id=family["home_building_id"]
        ).one()
        assert building.status == "operational"
        assert building.building_type in ("residential", "mixed")
        assert family["family_id"] in (building.building_metadata or {}).get("family_ids", [])
        assert family["generations"][0]["generation"] == 1
    assert db_session.query(database.NpcFamilyMember).count() == 2


def test_partnership_merges_households_and_records_family_history(db_session):
    first, second = _compatible(db_session)
    npc_families.ensure_families(db_session)
    first_family = _find_family_for(db_session, "lumi")
    second_family = _find_family_for(db_session, "orin")
    assert first_family["family_id"] != second_family["family_id"]

    outcome = npc_families.form_partnership(db_session, "lumi", "orin", day=1, force=True)
    assert outcome["partnered"] is True
    family_id = outcome["family_id"]
    assert outcome["partner_ids"] == ["lumi", "orin"]

    detail = npc_families.get_family(db_session, family_id)
    assert detail["member_count"] == 2
    assert {member["role"] for member in detail["members"]} == {"founder", "partner"}
    assert all(member["generation"] == 1 for member in detail["members"])
    lumi = db_session.query(database.NpcLifeState).filter_by(npc_id="lumi").one()
    orin = db_session.query(database.NpcLifeState).filter_by(npc_id="orin").one()
    assert lumi.family["partner"] == "orin"
    assert orin.family["partner"] == "lumi"
    assert any(event["event_type"] == "partnership" for event in detail["history"])
    source = npc_families.get_family(db_session, second_family["family_id"])
    assert source["status"] == "merged"
    assert source["member_count"] == 0
    assert any(event["event_type"] == "merged" for event in source["history"])

    assert db_session.query(database.WorldTimelineEntry).filter_by(
        event_type="family", destination_id=detail["destination_id"]
    ).count() >= 1
    assert db_session.query(database.WorldNotification).filter_by(
        kind="family", related_entity_id=family_id
    ).count() >= 1
    assert db_session.query(database.WorldMilestone).filter_by(
        milestone_id="family-first-partnership"
    ).first() is not None
    assert npc_families.form_partnership(db_session, "lumi", "orin", day=2, force=True)["reason"] == "already-partnered"


def test_birth_creates_real_next_generation_member_and_history(db_session):
    _compatible(db_session)
    npc_families.ensure_families(db_session)
    partnership = npc_families.form_partnership(db_session, "lumi", "orin", day=1, force=True)
    family_id = partnership["family_id"]

    first = npc_families.register_birth(
        db_session, family_id, day=10, parent_ids=("lumi", "orin"), first_name="Ada",
    )
    assert first["born"] is True
    assert first["generation"] == 2
    assert first["generation_count"] == 2
    assert first["is_heir"] is True
    assert first["new_generation"] is True
    child = db_session.query(database.NpcLifeState).filter_by(npc_id=first["child_id"]).one()
    assert child.name == f"Ada {npc_families.get_family(db_session, family_id)['surname']}"
    assert child.family["birth_day"] == 10.0
    assert child.family["parents"] == ["lumi", "orin"]
    assert child.family["generation"] == 2
    assert child.career["status"] == "student"
    assert float(child.finances["salary_per_day"]) == 0.0
    assert child.simulated_until == 10.0

    second = npc_families.register_birth(
        db_session, family_id, day=11, parent_ids=("lumi", "orin"), first_name="Bram",
    )
    assert second["born"] is True
    assert second["generation"] == 2
    assert second["is_heir"] is False
    assert second["new_generation"] is False

    detail = npc_families.get_family(db_session, family_id)
    assert detail["member_count"] == 4
    assert detail["generation_count"] == 2
    assert detail["generations"][1]["count"] == 2
    assert len([event for event in detail["history"] if event["event_type"] == "birth"]) == 2
    assert len([event for event in detail["history"] if event["event_type"] == "new_generation"]) == 1
    lumi = db_session.query(database.NpcLifeState).filter_by(npc_id="lumi").one()
    orin = db_session.query(database.NpcLifeState).filter_by(npc_id="orin").one()
    assert lumi.family["children"] == [first["child_id"], second["child_id"]]
    assert orin.family["children"] == [first["child_id"], second["child_id"]]
    assert child.family["siblings"] == [second["child_id"]]
    assert db_session.query(database.WorldTimelineEntry).filter_by(
        event_type="family", destination_id=detail["destination_id"]
    ).count() >= 3
    assert db_session.query(database.WorldNotification).filter_by(
        kind="family", related_entity_id=family_id
    ).count() >= 3


def test_autonomous_day_forms_partnerships_and_generations_idempotently(db_session):
    _compatible(db_session)
    first = npc_families.advance_families(db_session, 1)
    assert first["replayed"] is False
    assert len(first["partnerships"]) == 1
    family_id = first["partnerships"][0]["family_id"]
    replay = npc_families.advance_families(db_session, 1)
    assert replay["replayed"] is True
    assert replay["partnerships"] == first["partnerships"]
    assert db_session.query(database.NpcFamilyDay).filter_by(day_index=1).count() == 1

    births = []
    for day in range(2, 75):
        outcome = npc_families.advance_families(db_session, day)
        births.extend(outcome["births"])
        if births:
            break
    assert births, "an eligible partnered household should autonomously welcome a child"
    birth = births[0]
    assert birth["family_id"] == family_id
    assert birth["generation"] == 2
    assert birth["generation_count"] == 2
    family = npc_families.get_family(db_session, family_id)
    assert family["generation_count"] == 2
    assert any(member["role"] in ("child", "heir") and member["generation"] == 2 for member in family["members"])
    born_day = birth["generation"] and db_session.query(database.NpcFamilyEvent).filter_by(
        event_id=birth["event_id"]
    ).one().day_index
    replay_birth_day = npc_families.advance_families(db_session, born_day)
    assert replay_birth_day["replayed"] is True
    assert db_session.query(database.NpcFamilyMember).filter_by(
        npc_id=birth["child_id"]
    ).count() == 1


def test_child_comes_of_age_into_an_employed_heir(db_session):
    _compatible(db_session)
    npc_families.ensure_families(db_session)
    partnership = npc_families.form_partnership(db_session, "lumi", "orin", day=1, force=True)
    family_id = partnership["family_id"]
    birth_day = 10.0 - 18.0 * DAYS_PER_YEAR + 0.25
    birth = npc_families.register_birth(
        db_session, family_id, day=10, parent_ids=("lumi", "orin"),
        first_name="Cleo", birth_day=birth_day,
    )
    assert birth["born"] is True
    child = db_session.query(database.NpcLifeState).filter_by(npc_id=birth["child_id"]).one()
    assert child.family["life_stage"] == "child"
    at_ten = npc_families.advance_families(db_session, 10)
    assert at_ten["coming_of_age"] == []
    at_eleven = npc_families.advance_families(db_session, 11)
    assert len(at_eleven["coming_of_age"]) == 1
    came = at_eleven["coming_of_age"][0]
    assert came["npc_id"] == birth["child_id"]
    assert came["role"] == "heir"
    assert came["occupation"]
    assert child.family["life_stage"] == "adult"
    assert child.career["status"] == "employed"
    assert float(child.career["salary_per_day"]) > 0
    member = db_session.query(database.NpcFamilyMember).filter_by(npc_id=birth["child_id"]).one()
    assert member.role == "heir"
    assert member.member_metadata["came_of_age_day"] == 11
    detail = npc_families.get_family(db_session, family_id)
    assert any(event["event_type"] == "coming_of_age" for event in detail["history"])


def test_family_overview_reports_world_generations(db_session):
    _compatible(db_session)
    npc_families.ensure_families(db_session)
    partnership = npc_families.form_partnership(db_session, "lumi", "orin", day=1, force=True)
    npc_families.register_birth(
        db_session, partnership["family_id"], day=8,
        parent_ids=("lumi", "orin"), first_name="Dara",
    )
    overview = npc_families.family_overview(db_session)
    world = overview["world"]
    assert world["families"] == 1
    assert world["members"] == 3
    assert world["generations"] == 2
    assert world["partnerships"] >= 1
    assert world["births"] == 1
    assert overview["generation_counts"] == [
        {"generation": 1, "members": 2},
        {"generation": 2, "members": 1},
    ]
    assert overview["recent_events"]



def test_framework_day_advances_families(db_session):
    _compatible(db_session)
    out = framework.run_day(db_session, 3)
    steps = {step["step"]: step["result"] for step in out["steps"]}
    assert "npc.families" in steps
    family_result = steps["npc.families"]
    assert family_result["families"] >= 1
    assert family_result["members"] >= 2
    families = {row.family_id: row for row in db_session.query(database.NpcFamily).all()}
    active = [row for row in families.values() if row.status == "active"]
    assert len(active) == 1
    assert active[0].member_count == 2
    again = framework.run_day(db_session, 3)
    assert again["replayed"] is True
    assert db_session.query(database.NpcFamilyDay).filter_by(day_index=3).count() == 1
