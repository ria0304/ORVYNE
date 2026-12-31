"""NPC population, uniqueness, voice/animation and presentation consistency."""

from __future__ import annotations

from app.npc import crowds as npc_crowds
from app.npc import individuality as npc_individuality
from app.npc import life as npc_life
from app.npc import population as npc_population
from app.npc import society as npc_society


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


# ── Population dynamics ──────────────────────────────────────────────

def test_visitor_population_follows_time_and_events():
    midday = npc_crowds.visitor_population(hour=12.0, day=3)
    night = npc_crowds.visitor_population(hour=23.0, day=3)
    festival = npc_crowds.visitor_population(hour=12.0, day=3, event="festival")
    assert midday == npc_crowds.visitor_population(hour=12.0, day=3)
    assert midday["commuters"] > night["commuters"]
    assert festival["tourists"] > midday["tourists"]
    assert festival["total"] == festival["tourists"] + festival["commuters"] + festival["regulars"]


def test_population_migration_keeps_identity(db_session):
    residents = [
        npc_life.load_or_create(db_session, npc_id, home_place="lane")
        for npc_id in ("lumi", "orin", "mia", "theo")
    ]
    lone = npc_life.load_or_create(db_session, "suki", home_place="park")
    for state in residents + [lone]:
        npc_society.ensure_society(state)
    outcome = npc_crowds.population_migration(residents + [lone], day=10.0, max_moves=2)
    assert outcome["count"] == 2
    assert all(move["to"] == "park" for move in outcome["moved"])
    moved_ids = {move["npc_id"] for move in outcome["moved"]}
    for state in residents:
        if str(state.npc_id) in moved_ids:
            assert state.home_place == "park"
            assert state.name


def test_crowd_simulation_reports_density_and_comfort(db_session):
    states = [_npc(db_session, npc_id) for npc_id in ("lumi", "orin", "mia", "theo")]
    crowd = npc_crowds.crowd_simulation(states, hour=12.0, day=3)
    assert crowd["people"] == 4
    assert crowd["places"]
    assert 0.0 <= crowd["comfort"] <= 1.0
    assert all(value >= 0 for value in crowd["density"].values())
    assert isinstance(crowd["bottlenecks"], list)


# ── Uniqueness ───────────────────────────────────────────────────────

def test_culture_is_regional(db_session):
    npc = _npc(db_session)
    npc.home_place = "market"
    culture = npc_individuality.apply_culture(npc)
    assert culture == npc_individuality.regional_culture("market")
    assert npc.identity["culture"]["specialty"] == "spiced noodles"


def test_unique_name_avoids_peers(db_session):
    npc = _npc(db_session, "lumi")
    peer = _npc(db_session, "orin")
    npc.name = "Ada"
    peer.name = "Ada"
    chosen = npc_individuality.unique_name(npc, [peer])
    assert chosen != "Ada"


def test_backstory_is_unique_deterministic_and_consistent(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    story = npc_individuality.generate_backstory(first)
    assert story["generated"] is True
    assert story["birthplace"] in npc_individuality.REGION_CULTURES
    assert first.career["occupation"] in story["current"]
    assert npc_individuality.generate_backstory(first) == story
    assert npc_individuality.generate_backstory(second) != story


def test_unique_preferences_rotate_on_collision(db_session):
    npc = _npc(db_session, "lumi")
    peer = _npc(db_session, "orin")
    shared = {"favourite_activity": "reading"}
    npc.identity = {**npc.identity, "preferences": {**npc.identity.get("preferences", {}), **shared}}
    peer.identity = {**peer.identity, "preferences": {**peer.identity.get("preferences", {}), **shared}}
    outcome = npc_individuality.unique_preferences(npc, [peer])
    assert outcome["adjusted"] is True
    assert outcome["preferences"]["favourite_activity"] != "reading"


def test_unique_routine_diverges_from_a_copy(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    second.routine = {key: (list(value) if isinstance(value, list) else value) for key, value in dict(first.routine).items()}
    second.routine = {
        **second.routine,
        "weekday": [dict(segment) for segment in first.routine["weekday"]],
    }
    assert npc_individuality.routine_signature(first) == npc_individuality.routine_signature(second)
    outcome = npc_individuality.ensure_unique_routine(second, [first])
    assert outcome["adjusted"] is True
    assert npc_individuality.routine_signature(second) != npc_individuality.routine_signature(first)
    routine = second.routine["weekday"]
    assert routine[0]["from"] == 0.0 and routine[-1]["to"] == 24.0


def test_unique_occupation_avoids_a_crowded_profession(db_session):
    npc = _npc(db_session, "lumi")
    peers = [_npc(db_session, npc_id) for npc_id in ("orin", "mia")]
    for person in [npc] + peers:
        person.career = {**person.career, "occupation": "barista"}
        person.identity = {**person.identity, "occupation": "barista"}
    outcome = npc_individuality.assign_unique_occupation(npc, peers)
    assert outcome["changed"] is True
    assert outcome["occupation"] != "barista"
    assert npc.career["occupation"] == outcome["occupation"]


# ── Voice and animation ─────────────────────────────────────────────

def test_speech_timeline_is_ordered_and_bounded(db_session):
    npc = _npc(db_session)
    timeline = npc_population.speech_timeline(npc, "Hello there, neighbour! How are you?")
    assert timeline["visemes"]
    times = [frame["t"] for frame in timeline["visemes"]]
    assert times == sorted(times)
    assert all(moment <= 8.0 for moment in times)
    assert timeline["duration"] > 0
    assert timeline["voice"]["npc_id"] == "lumi"


def test_interruption_reaction_scales_with_urgency(db_session):
    npc = _npc(db_session)
    calm = npc_population.interruption_reaction(npc, urgency=0.1)
    urgent = npc_population.interruption_reaction(npc, urgency=0.9)
    assert urgent["surprise"] > calm["surprise"]
    assert npc_population.interruption_reaction(npc, urgency=0.9) == urgent
    assert urgent["recover_seconds"] > 0


def test_presentation_includes_speech_when_there_is_text(db_session):
    npc = _npc(db_session)
    payload = npc_population.presentation_state(npc, session_id="session-1", day=1.0, text="Good evening")
    assert payload["speech"]["visemes"]
    silent = npc_population.presentation_state(npc, session_id="session-1", day=1.0)
    assert silent["speech"] is None


# ── Spatial partitioning ──────────────────────────────────────────────

def test_regions_are_stable_and_depend_on_place(db_session):
    plaza = npc_population.region_of_place("plaza", db_session)
    city = npc_population.region_of_place("city", db_session)
    assert plaza == "region:0,-1"
    assert city == "region:0,1"
    assert plaza != city
    assert npc_population.region_of_place("plaza") == plaza
    assert npc_population.update_priority(5.0) == "full"
    assert npc_population.update_priority(60.0) == "reduced"
    assert npc_population.update_priority(150.0) == "lite"
    assert npc_population.update_priority(400.0) == "lod"


def test_batch_npcs_by_region_uses_current_place(db_session):
    near = _npc(db_session, "spatial-near")
    near.current_place = "plaza"
    far = _npc(db_session, "spatial-far")
    far.current_place = "city"
    db_session.commit()

    batches = npc_population.batch_npcs_by_region([near, far], db_session)
    assert [npc.npc_id for npc in batches["region:0,-1"]] == ["spatial-near"]
    assert [npc.npc_id for npc in batches["region:0,1"]] == ["spatial-far"]
    assert npc_population.npc_in_region(far, "region:0,1", db_session) is True


def test_spatial_update_runs_nearby_and_throttles_distant_npcs(db_session):
    near = _npc(db_session, "spatial-tick-near")
    near.current_place = "plaza"
    near.simulated_until = 0.0
    far = _npc(db_session, "spatial-tick-far")
    far.current_place = "art-galleries"
    far.simulated_until = 0.0
    db_session.commit()

    first = npc_population.update_npcs_spatial(
        db_session, day=2.0, player_position=(0.0, -48.0),
    )
    assert first["updated"] == 1
    assert first["skipped"] == 1
    assert first["regions"]["region:0,-1"] == 1
    assert near.simulated_until == 2.0
    assert far.simulated_until == 0.0
    assert near.runtime["spatial_priority"] == "full"
    assert far.runtime["spatial_priority"] == "reduced"
    assert near.runtime["spatial_tick"] == 1

    for _ in range(4):
        npc_population.update_npcs_spatial(
            db_session, day=3.0, player_position=(0.0, -48.0),
        )
    db_session.refresh(far)
    assert far.simulated_until == 3.0
