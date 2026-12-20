"""NPC population, uniqueness, voice/animation and presentation consistency."""

from __future__ import annotations

from app import npc_life, npc_population, npc_society


def _npc(db, npc_id="lumi"):
    npc = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(npc)
    return npc


# ── Population ────────────────────────────────────────────────────────

def test_population_plan_is_deterministic_and_time_aware():
    noon = npc_population.population_plan(hour=12.0, day=3)
    night = npc_population.population_plan(hour=23.0, day=3)
    assert noon == npc_population.population_plan(hour=12.0, day=3)
    assert noon["places"]["workplace"] > night["places"]["workplace"]
    festival = npc_population.population_plan(hour=12.0, day=3, event="festival")
    assert festival["places"]["plaza"] >= noon["places"]["plaza"]
    assert festival["total"] <= npc_population.MAX_TOTAL_POPULATION


def test_distribution_respects_capacity_and_is_deterministic(db_session):
    states = [_npc(db_session, npc_id) for npc_id in ("lumi", "orin", "mia", "sora", "noor", "juno")]
    plan = {"places": {"lane": 2, "cafe": 1}}
    first = npc_population.distribute_population(states, plan, hour=12.0, day=3)
    second = npc_population.distribute_population(states, plan, hour=12.0, day=3)
    assert first == second
    assert first["total"] <= 3
    assert len(first["unassigned"]) >= 3


def test_should_present_never_deletes_persistent_state(db_session):
    npc = _npc(db_session)
    despawn = npc_population.should_present(npc, place="lane", active_count=5, capacity=2)
    assert despawn["present"] is False
    assert despawn["state_kept"] is True
    npc.reputation = {"self": {"standing": 1.0}}
    for index in range(10):
        npc_life.apply_social_event(npc, f"friend-{index}", "help", now=1.0)
    keep = npc_population.should_present(npc, place="lane", active_count=5, capacity=2)
    assert keep["present"] is True
    assert keep["reason"] == "important-npc-override"


def test_relocation_persists_a_new_home(db_session):
    npc = _npc(db_session)
    outcome = npc_population.relocate_npc(npc, "cafe", day=4.0)
    assert outcome["relocated"] is True
    assert npc.home_place == "cafe"
    assert npc.housing["place"] == "cafe"
    assert any("Moved from" in memory["content"] for memory in npc.memories)


def test_population_snapshot_counts_homes(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    second.home_place = first.home_place
    snapshot = npc_population.population_snapshot([first, second])
    assert snapshot["total"] == 2
    assert snapshot["by_home"][first.home_place] == 2


# ── Uniqueness ───────────────────────────────────────────────────────

def test_uniqueness_report_detects_clones(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    second.personality = dict(first.personality)
    second.name = first.name
    report = npc_population.uniqueness_report(second, [first])
    assert report["unique"] is False
    assert report["collisions"][0]["peer"] == "lumi"


def test_unique_variant_is_reproducible(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    second.personality = dict(first.personality)
    second.name = first.name
    original_identity = dict(second.identity)
    one = npc_population.ensure_unique_identity(second, [first])
    assert one["adjusted"] is True
    assert one["variant"] == 1
    second.identity = dict(original_identity)
    second.name = first.name
    two = npc_population.ensure_unique_identity(second, [first])
    assert two == one


def test_identity_fingerprint_detects_tampering(db_session):
    npc = _npc(db_session)
    npc_population.stamp_identity(npc)
    assert npc_population.verify_identity(npc)["stable"] is True
    npc.name = "Someone Else"
    assert npc_population.verify_identity(npc)["stable"] is False


def test_appearance_profiles_are_stable_and_varied(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    assert npc_population.appearance_profile(first) == npc_population.appearance_profile(first)
    assert npc_population.appearance_profile(first) != npc_population.appearance_profile(second)


# ── Voice and animation ──────────────────────────────────────────────

def test_voice_profile_reacts_to_emotion(db_session):
    npc = _npc(db_session)
    calm = npc_population.voice_profile(npc)
    npc.emotions = {**npc.emotions, "fear": 1.0}
    afraid = npc_population.voice_profile(npc)
    assert afraid["pitch"] > calm["pitch"]
    assert afraid["emotion"] == "fear"


def test_animation_cues_and_lip_sync_are_bounded(db_session):
    npc = _npc(db_session)
    npc.emotions = {**npc.emotions, "anger": 1.0}
    cues = npc_population.animation_cues(npc, text="hello there")
    assert cues["facial_expression"] == "tight jaw"
    assert cues["lip_sync"]
    long_text = "a" * 200
    assert len(npc_population.lip_sync(long_text)) <= npc_population.VISEME_LIMIT


def test_dialogue_distance_changes_style():
    assert npc_population.dialogue_distance(0.5)["style"] == "whisper"
    assert npc_population.dialogue_distance(3.0)["style"] == "normal"
    assert npc_population.dialogue_distance(8.0)["style"] == "call"
    assert npc_population.dialogue_distance(20.0)["audible"] is False


def test_voice_fallback_is_text_only(db_session):
    npc = _npc(db_session)
    fallback = npc_population.voice_fallback(npc)
    assert fallback["mode"] == "text"
    assert fallback["reason"] == "no-speech-provider"


# ── Presentation consistency ────────────────────────────────────────

def test_presentation_merge_resolves_by_version(db_session):
    npc = _npc(db_session)
    first = npc_population.presentation_state(npc, session_id="a")
    newer = {**first, "session_id": "b", "version": first["version"] + 1, "place": "cafe"}
    merged = npc_population.merge_presentation([first, newer])
    assert merged["merged"]["lumi"]["session_id"] == "b"
    assert merged["conflicts"] == []
    tied = npc_population.merge_presentation([first, {**first, "session_id": "c"}])
    assert tied["conflicts"][0]["npc_id"] == "lumi"
