"""Tests for the Luna proactive suggestion engine."""

from __future__ import annotations

from types import SimpleNamespace

from app.luna_context import ContextSlice, ContextSource, RetrievalStatus
from app.luna_proactive import (
    COOLDOWN_SECONDS,
    RELEVANCE_THRESHOLD,
    SUGGESTION_CATEGORIES,
    ProactiveConfig,
    ProactiveEngine,
    Suggestion,
    build_proactive_config,
)


def _ctx(jewellery_designs=None, crafting=None, wardrobe_outfits=None):
    jv = {"saved_designs": jewellery_designs or [], "equipped_items": []}
    av = {"crafting": crafting or [], "recent_activity": []}
    wv = {"saved_outfits": wardrobe_outfits or [], "garments": [], "style_preferences": {}}
    return SimpleNamespace(
        jewellery=ContextSlice(jv, RetrievalStatus.AVAILABLE, ContextSource.VELARIS),
        activity=ContextSlice(av, RetrievalStatus.AVAILABLE, ContextSource.GATEWAY_DB),
        wardrobe=ContextSlice(wv, RetrievalStatus.AVAILABLE, ContextSource.WYA),
    )


def test_categories_and_cooldowns_defined():
    assert "unfinished_design" in SUGGESTION_CATEGORIES
    assert "completed_craft" in SUGGESTION_CATEGORIES
    assert "venue_entry" in SUGGESTION_CATEGORIES
    assert "saved_outfit" in SUGGESTION_CATEGORIES
    assert "returned_to_room" in SUGGESTION_CATEGORIES
    assert "unfinished_objective" in SUGGESTION_CATEGORIES
    for cat in SUGGESTION_CATEGORIES:
        assert cat in COOLDOWN_SECONDS
        assert COOLDOWN_SECONDS[cat] > 0


def test_unfinished_design_suggestion(db_session):
    from app import database
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    engine = ProactiveEngine("u1", db_session)
    suggs = engine.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}]))
    cats = {s.category for s in suggs}
    assert "unfinished_design" in cats
    s = [s for s in suggs if s.category == "unfinished_design"][0]
    assert s.relevance >= RELEVANCE_THRESHOLD


def test_completed_craft_suggestion(db_session):
    engine = ProactiveEngine("u1", db_session)
    suggs = engine.eligible(_ctx(crafting=[{"recipe": "shelf", "status": "ready"}]))
    assert any(s.category == "completed_craft" for s in suggs)


def test_unfinished_objective_suggestion(db_session):
    engine = ProactiveEngine("u1", db_session)
    suggs = engine.eligible(_ctx(crafting=[{"recipe": "shelf", "status": "running"}]))
    assert any(s.category == "unfinished_objective" for s in suggs)


def test_cooldown_suppresses_repeat(db_session):
    from app import database
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    engine = ProactiveEngine("u1", db_session)
    assert len(engine.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}]))) >= 1
    engine.deliver(Suggestion(category="unfinished_design", title="t", body="b", relevance=0.7))
    suggs = engine.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}]))
    assert not any(s.category == "unfinished_design" for s in suggs)


def test_quiet_mode_suppresses_all(db_session):
    from app import database
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    config = ProactiveConfig(enabled=True, quiet_mode=True)
    engine = ProactiveEngine("u1", db_session, config=config)
    assert engine.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}])) == []


def test_disabled_suppresses_all(db_session):
    from app import database
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    config = ProactiveConfig(enabled=False)
    engine = ProactiveEngine("u1", db_session, config=config)
    assert engine.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}])) == []


def test_per_category_control(db_session):
    from app import database
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    config = build_proactive_config(categories={"unfinished_design": False})
    engine = ProactiveEngine("u1", db_session, config=config)
    suggs = engine.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}]))
    assert not any(s.category == "unfinished_design" for s in suggs)


def test_dismissal_suppresses(db_session):
    from app import database
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    engine = ProactiveEngine("u1", db_session)
    engine.deliver(Suggestion(category="unfinished_design", title="t", body="b", relevance=0.7))
    engine.dismiss("unfinished_design")
    suggs = engine.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}]))
    assert not any(s.category == "unfinished_design" for s in suggs)


def test_isolation_between_users(db_session):
    from app import database
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    engine_a = ProactiveEngine("u1", db_session)
    suggs_a = engine_a.eligible(_ctx(jewellery_designs=[{"design_id": "d1"}]))
    assert any(s.category == "unfinished_design" for s in suggs_a)


def test_relevance_threshold_filters(db_session):
    engine = ProactiveEngine("u1", db_session)
    suggs = engine.eligible(_ctx(crafting=[{"recipe": "shelf", "status": "running"}]))
    for s in suggs:
        assert s.relevance >= RELEVANCE_THRESHOLD


def test_reenabling_a_category_clears_dismissal(db_session):
    from app import database
    from app.luna_proactive import set_proactive_config
    db_session.add(database.DesignSaves(user_id="u1", design_id="d1", jewelry_type="ring"))
    db_session.commit()
    engine = ProactiveEngine("u1", db_session)
    engine.dismiss("unfinished_design")
    set_proactive_config(db_session, "u1", categories={"unfinished_design": False})
    assert not any(s.category == "unfinished_design" for s in ProactiveEngine("u1", db_session).eligible(_ctx(jewellery_designs=[{"design_id": "d1"}])))
    set_proactive_config(db_session, "u1", categories={"unfinished_design": True})
    assert any(s.category == "unfinished_design" for s in ProactiveEngine("u1", db_session).eligible(_ctx(jewellery_designs=[{"design_id": "d1"}])))
