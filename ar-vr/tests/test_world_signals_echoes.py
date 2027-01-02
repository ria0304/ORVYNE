"""Echoes district-mood -> NPC mood/outfit and Luna briefing adapter.

Seeded warm/bright echoes bias NPC mood and outfit hints and appear in
Luna's briefing; with no echoes (or no database) every consumer falls
back to the neutral default.
"""
from __future__ import annotations

import pytest
from app import database
from app.luna import briefing as luna_briefing
from app.npc import depth as npc_depth
from app.world import signals as world_signals


@pytest.fixture
def echoes_provider():
    world_signals.register_provider(world_signals.echoes_provider)
    yield
    world_signals.clear_provider()
    world_signals.register_echoes_provider()


def _seed_warm_echoes(db) -> None:
    # Warm hues (orange/yellow) plus one saturated magenta (bright family).
    palettes = [["#e07020", "#ffff00"], ["#e07020", "#ff00ff"], ["#ffff00"]]
    for index, palette in enumerate(palettes):
        db.add(database.Echoes(
            echo_id=f"signals-test-{index}", owner_id="signals-owner",
            anchor_id="lane-plaza", district="lane", activity_id="linger",
            pose_keyframes=[], outfit=[{"slot": "dress", "item_id": "look-1"}],
            jewellery=[], palette=palette, signature="", epoch=float(index + 1),
            reported=False,
        ))
    db.commit()


def test_neutral_default_without_echoes(db_session, echoes_provider):
    signals = world_signals.get_world_signals(db_session, "anyone", "lane")
    assert signals["source"] == "neutral-default"
    assert signals["district_mood"] == "neutral"
    assert signals["style_vector"] == world_signals.NEUTRAL_STYLE_VECTOR


def test_neutral_default_without_database(echoes_provider):
    signals = world_signals.get_world_signals(None, "anyone", "lane")
    assert signals["source"] == "neutral-default"


def test_echoes_bias_world_signals(db_session, echoes_provider):
    _seed_warm_echoes(db_session)
    signals = world_signals.get_world_signals(db_session, "anyone", "lane")
    assert signals["source"] == "echoes-district-trends"
    assert signals["district"] == "lane"
    assert signals["sample_size"] == 3
    assert signals["district_mood"] == "golden-hour warmth"
    assert signals["mood_family"] in ("warm", "bright")
    vector = signals["style_vector"]
    assert vector["warmth"] > 0.5
    assert vector["playfulness"] > 0.5
    assert all(0.0 <= value <= 1.0 for value in vector.values())
    # Place names map onto the Lane district.
    via_place = world_signals.get_world_signals(db_session, "anyone", "cafe")
    assert via_place["district"] == "lane"
    assert via_place["source"] == "echoes-district-trends"


def test_npc_mood_and_outfit_consume_echoes(db_session, echoes_provider):
    neutral = npc_depth.state_payload(db_session, "mood-neutral", "ines", hour=12)
    assert neutral["world_signals"]["source"] == "neutral-default"
    assert neutral["outfit_hint"]["palette"] == "warm"  # warmth 0.5 boundary
    _seed_warm_echoes(db_session)
    biased = npc_depth.state_payload(db_session, "mood-biased", "ines", hour=12)
    assert biased["world_signals"]["source"] == "echoes-district-trends"
    assert biased["mood"] > neutral["mood"]
    assert biased["outfit_hint"]["source"] == "echoes-district-trends"
    assert biased["outfit_hint"]["palette"] == "warm"
    assert biased["outfit_hint"]["mood_family"] in ("warm", "bright")


def test_luna_briefing_consumes_echoes(db_session, echoes_provider):
    quiet = luna_briefing.build_briefing(db_session, "briefing-user")
    section = next(item for item in quiet["sections"] if item["key"] == "district_mood")
    assert "neutral" in section["lines"][0]
    assert quiet["world_signals"]["source"] == "neutral-default"
    assert quiet["headline"] == "Everything is quiet."
    _seed_warm_echoes(db_session)
    data = luna_briefing.build_briefing(db_session, "briefing-user")
    section = next(item for item in data["sections"] if item["key"] == "district_mood")
    assert "golden-hour warmth" in section["lines"][0]
    assert data["world_signals"]["source"] == "echoes-district-trends"
    assert data["world_signals"]["sample_size"] == 3
    # District mood is context only: it must not change the attention headline.
    assert data["headline"] == "Everything is quiet."
