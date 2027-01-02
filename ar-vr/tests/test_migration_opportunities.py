"""Occupation- and employment-aware migration targeting.

Covers the replacement for the old commercial-building count heuristics:
occupation workplaces, real business vacancies/wages, housing cost and family
ties all feed a deterministic score, and the migration loop records the match.
"""
from __future__ import annotations

from types import SimpleNamespace

from app import database
from app.npc import population


def _npc(occupation: str = "vendor", *, home: str = "lane", **career_extra):
    career = {"occupation": occupation, "status": "employed"}
    career.update(career_extra)
    return SimpleNamespace(
        npc_id="npc-1",
        name="Npc",
        home_place=home,
        current_place=home,
        career=career,
        finances={},
        family={},
        relationships={},
        history=[],
    )


def test_commute_score_recognises_workplace_and_adjacency():
    assert population._commute_score("cafe", "cafe") == 1.0
    # cafe is a neighbour of lane in PLACE_GRAPH.
    assert population._commute_score("cafe", "lane") == 0.85
    # Unrelated places get the low fallback.
    assert population._commute_score("school", "home") == 0.2


def test_vacancy_rich_occupation_place_ranks_first():
    npc = _npc("vendor")  # vendor's canonical workplace is "market"
    context = {
        "employment": {
            "market": {"businesses": 1, "jobs": 2, "vacancies": 3, "avg_wage": 95.0},
        },
        "place_jobs": {},
        "home_by_id": {},
    }
    ranked = population.rank_migration_targets(npc, "lane", context, intent="career")
    assert ranked[0]["place"] == "market"
    top = ranked[0]
    assert top["workplace"] == "market"
    assert top["vacancies"] == 3
    assert top["avg_wage"] == 95.0
    assert 0.0 <= top["score"] <= 1.0


def test_family_ties_boost_a_target():
    npc = _npc("vendor")
    npc.family = {"partner_id": "partner-1"}
    context = {
        "employment": {},
        "place_jobs": {},
        "home_by_id": {"partner-1": "garden"},
    }
    tied = population.score_migration_target(npc, "garden", context, intent="lifestyle")
    alone = population.score_migration_target(npc, "garden", {
        "employment": {}, "place_jobs": {}, "home_by_id": {},
    }, intent="lifestyle")
    assert tied["family_ties"] == 1
    assert tied["score"] > alone["score"]


def test_build_context_aggregates_real_business_vacancies_and_wages(db_session):
    owner = database.NpcLifeState(
        npc_id="owner-1",
        name="Owner",
        home_place="market",
        current_place="market",
        career={
            "status": "business_owner",
            "business": {
                "name": "Market Stall",
                "kind": "market",
                "capacity": 2.0,
                "employees": [{"npc_id": "clerk-1", "salary": 80.0}],
            },
        },
    )
    db_session.add(owner)
    db_session.flush()

    rows = db_session.query(database.NpcLifeState).all()
    context = population.build_migration_context(db_session, rows)
    employment = context["employment"]["market"]
    assert employment["jobs"] == 1
    assert employment["vacancies"] >= 1
    assert employment["avg_wage"] == 80.0


def test_career_migration_moves_npc_toward_occupation_place(db_session, monkeypatch):
    # Deterministic gates and top-ranked selection.
    monkeypatch.setattr(population, "_unit", lambda *parts, **kw: 0.0)
    monkeypatch.setattr(population, "_seed", lambda *parts, **kw: 0)

    db_session.add(database.NpcLifeState(
        npc_id="vendor-mover",
        name="Vendor",
        home_place="lane",
        current_place="lane",
        career={"occupation": "vendor", "status": "employed"},
        finances={"wallet": 1000.0, "debt": 0.0},
        family={"life_stage": "adult", "events": []},
    ))
    db_session.flush()

    summary = population.migrate_npcs_between_districts(db_session, day=5)

    moved = db_session.query(database.NpcLifeState).filter_by(npc_id="vendor-mover").one()
    assert moved.home_place == "market"
    assert summary["migrated"] == 1
    detail = summary["details"][0]
    assert detail["to"] == "market"
    assert detail["match"]["workplace"] == "market"
    assert detail["reasons"][0].startswith("career")
    assert moved.history[-1]["kind"] == "migration"
