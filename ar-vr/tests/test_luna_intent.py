"""Tests for Luna intent detection and contextual reasoning."""

from __future__ import annotations

from app.luna_intent import (
    detect_intent, IntentContext, LUNA_INTENTS, clarification_for,
    LOW_CONFIDENCE, CLARIFICATION_CONFIDENCE,
)


def _ctx(message: str, **domains) -> IntentContext:
    base = dict(world={}, activity={}, home={}, wardrobe={}, tryon={}, jewellery={}, core={}, memory={})
    base.update(domains)
    return IntentContext(message=message, **base)


def test_intent_set_stable():
    assert "general_conversation" in LUNA_INTENTS
    assert "outfit_recommendation" in LUNA_INTENTS
    assert "wardrobe_search" in LUNA_INTENTS
    assert "jewellery_design_assistance" in LUNA_INTENTS
    assert "crafting_assistance" in LUNA_INTENTS
    assert "world_navigation" in LUNA_INTENTS
    assert "home_assistance" in LUNA_INTENTS
    assert "furniture_assistance" in LUNA_INTENTS
    assert "memory_retrieval" in LUNA_INTENTS
    assert "authorised_action" in LUNA_INTENTS


def test_furniture_assistance_from_message():
    r = detect_intent(_ctx("where did i put my favourite chair", home={"furniture": [{"furniture_type": "chair"}]}))
    assert r.intent == "furniture_assistance"
    assert r.confidence > 0.5
    assert not r.should_clarify


def test_outfit_recommendation_from_wardrobe_context():
    r = detect_intent(_ctx("suggest something i would like", wardrobe={"garments": [{"name": "shirt"}], "style_preferences": {}}))
    assert r.intent == "outfit_recommendation"
    assert r.confidence > 0.5


def test_jewellery_design_continuation():
    r = detect_intent(_ctx("continue the jewellery design I was working on", jewellery={"saved_designs": [{"design_id": "d1"}]}))
    assert r.intent == "jewellery_design_assistance"
    assert r.confidence > 0.5


def test_world_navigation():
    r = detect_intent(_ctx("how do I get to the atelier", world={"room": "hallway"}))
    assert r.intent == "world_navigation"


def test_crafting_assistance():
    r = detect_intent(_ctx("check my crafting job status", activity={"crafting": [{"recipe": "shelf", "status": "running"}]}))
    assert r.intent == "crafting_assistance"


def test_memory_retrieval():
    r = detect_intent(_ctx("what did I decide about my style last time", memory={"relevant_facts": [{"content": "minimalist"}]}))
    assert r.intent == "memory_retrieval"


def test_general_conversation_low_signal():
    r = detect_intent(_ctx("hello there"))
    assert r.intent == "general_conversation"


def test_low_confidence_triggers_clarification():
    r = detect_intent(_ctx("blah blah xyzzy"))
    assert r.confidence < CLARIFICATION_CONFIDENCE or r.intent == "general_conversation"
    if r.confidence < CLARIFICATION_CONFIDENCE:
        assert r.should_clarify is True
        assert r.clarification is not None


def test_clarification_for_known_intents():
    for intent in ("wardrobe_search", "outfit_recommendation", "jewellery_design_assistance", "home_assistance"):
        prompt = clarification_for(intent)
        assert isinstance(prompt, str) and len(prompt) > 0


def test_active_application_boosts():
    r = detect_intent(_ctx("show me things", active_application="wardrobe"))
    assert r.intent in ("wardrobe_search", "outfit_recommendation")
    r = detect_intent(_ctx("show me things", active_application="velaris"))
    assert r.intent == "jewellery_design_assistance"
