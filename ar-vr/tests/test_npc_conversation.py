"""NPC conversation and knowledge: per-NPC knowledge, gossip, dialogue dynamics."""

from __future__ import annotations

from app.npc import conversation as npc_conversation
from app.npc import information as npc_information
from app.npc import knowledge as npc_knowledge
from app.npc import life as npc_life


def _npc(db, npc_id="lumi"):
    return npc_life.load_or_create(db, npc_id)


def _snapshot(state) -> dict:
    return {
        "emotions": dict(state.emotions),
        "memories": [dict(memory) for memory in state.memories],
        "relationships": {key: dict(value) for key, value in state.relationships.items()},
        "mood": state.mood,
    }


def _restore(state, snapshot: dict) -> None:
    for key, value in snapshot.items():
        setattr(state, key, value)


# ── Knowledge ────────────────────────────────────────────────────────────

def test_knowledge_is_individual_not_universal(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    npc_life.remember_event(
        first, kind="event", content="The fountain was repaired", day=1.0, shareable=True,
    )
    assert npc_conversation.knows_about(first, "fountain", now=1.0)
    assert not npc_conversation.knows_about(second, "fountain", now=1.0)


def test_rumour_transmission_marks_receiver_as_hearsay(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    third = _npc(db_session, "mia")
    result = npc_life.remember_event(
        first, kind="event", content="The fountain was repaired", day=1.0, shareable=True,
    )
    transmission = npc_conversation.transmit_rumour(first, second, result["memory_id"], now=2.0)
    assert transmission["shared"] is True
    received = npc_conversation.knows_about(second, "fountain", now=2.0)[0]
    witnessed = npc_conversation.knows_about(first, "fountain", now=2.0)[0]
    assert received["source"] == "rumour"
    assert received["credibility"] < witnessed["credibility"]
    assert not npc_conversation.knows_about(third, "fountain", now=2.0)


def test_private_knowledge_is_never_transmitted(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    secret = npc_life.remember_event(
        first, kind="interaction", content="The player told me a secret", day=1.0, shareable=False,
    )
    transmission = npc_conversation.transmit_rumour(first, second, secret["memory_id"], now=2.0)
    assert transmission["shared"] is False
    assert transmission["reason"] == "private"
    assert not npc_conversation.knows_about(second, "secret", now=2.0)


def test_knowledge_profile_reports_sources_and_secrets(db_session):
    npc = _npc(db_session)
    npc_life.remember_event(npc, kind="event", content="Saw the parade", day=1.0, shareable=True)
    npc_life.remember_event(npc, kind="interaction", content="Player shared a secret", day=1.0, shareable=False)
    profile = npc_conversation.knowledge_profile(npc, now=1.0)
    assert profile["total"] == 2
    assert profile["by_source"]["witnessed"] == 2
    assert profile["secrets_held"] == 1


# ── Topic selection ────────────────────────────────────────────────────

def test_topic_choice_is_deterministic(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    one = npc_conversation.choose_topic(first, second, now=2.0)
    two = npc_conversation.choose_topic(first, second, now=2.0)
    assert one == two
    assert one in npc_conversation.TOPICS


def test_sad_npc_leans_toward_feelings(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    npc_life.apply_social_event(first, "orin", "chat", now=1.0)
    relationships = dict(first.relationships)
    relationships["orin"] = {**relationships["orin"], "interactions": 7}
    first.relationships = relationships
    emotions = dict(first.emotions)
    emotions["sadness"] = 0.95
    first.emotions = emotions
    assert npc_conversation.choose_topic(first, second, now=2.0) == "feelings"


# ── Conversation dynamics ─────────────────────────────────────────────

def test_conversation_is_deterministic_and_updates_both_sides(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    snapshot_first = _snapshot(first)
    snapshot_second = _snapshot(second)
    one = npc_conversation.converse(first, second, now=2.0)
    _restore(first, snapshot_first)
    _restore(second, snapshot_second)
    two = npc_conversation.converse(first, second, now=2.0)
    assert one == two
    assert one["started"] is True
    assert one["turns"]
    assert any(memory["kind"] == "social" for memory in first.memories)
    assert any(memory["kind"] == "social" for memory in second.memories)
    assert first.relationships["orin"]["interactions"] == 1
    assert second.relationships["lumi"]["interactions"] == 1


def test_conversation_cooldown_prevents_immediate_repetition(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    assert npc_conversation.converse(first, second, now=2.0)["started"] is True
    repeat = npc_conversation.converse(first, second, now=2.0 + 1.0 / 1440.0)
    assert repeat["started"] is False
    assert repeat["reason"] == "cooldown"


def test_enemies_argue(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    for index in range(12):
        npc_life.apply_social_event(first, "orin", "betrayal", now=float(index))
    assert first.relationships["orin"]["kind"] == "enemy"
    outcome = npc_conversation.converse(first, second, now=3.0)
    assert outcome["kind"] == "argument"
    assert float(first.emotions["anger"]) > npc_life.baseline_emotions(first.personality)["anger"]


def test_disappointed_friend_gets_an_apology(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    for _ in range(6):
        npc_life.apply_social_event(first, "orin", "help", now=0.0)
    assert first.relationships["orin"]["kind"] in ("friend", "close_friend")
    npc_life.trigger_emotion(first, "disappointment", 0.8, now=1.0)
    outcome = npc_conversation.converse(first, second, now=2.0)
    assert outcome["kind"] == "apology"


def test_group_conversation_needs_two_people(db_session):
    only = _npc(db_session)
    outcome = npc_conversation.group_converse([only], now=2.0)
    assert outcome["started"] is False


def test_group_conversation_excludes_hostile_member(db_session):
    people = [_npc(db_session, npc_id) for npc_id in ("lumi", "orin", "mia")]
    host = max(people, key=lambda person: (npc_life.extraversion(person.personality), person.npc_id))
    outsider = next(person for person in people if person is not host)
    npc_life.apply_social_event(host, outsider.npc_id, "chat", now=1.0)
    relationships = dict(host.relationships)
    relationships[outsider.npc_id] = {
        **relationships[outsider.npc_id], "kind": "enemy", "compatibility": -0.6,
    }
    host.relationships = relationships
    outcome = npc_conversation.group_converse(people, now=2.0)
    assert outcome["started"] is True
    assert outsider.npc_id in outcome["excluded"]
    assert any(turn["kind"] == "exclusion" for turn in outcome["turns"])
    assert float(outsider.emotions["disappointment"]) > npc_life.baseline_emotions(outsider.personality)["disappointment"]


# ── History, events, storytelling, humour ─────────────────────────────

def test_conversation_history_is_recorded(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    outcome = npc_conversation.converse(first, second, now=2.0)
    assert outcome["started"] is True
    history = npc_knowledge.conversation_history(first, other_id="orin")
    assert history
    assert history[0]["topic"] == outcome["topic"]
    assert history[0]["kind"] == outcome["kind"]


def test_recent_events_are_available_for_conversation(db_session):
    npc = _npc(db_session)
    npc_life.remember_event(npc, kind="event", content="The fountain was repaired", day=1.0)
    npc_life.remember_event(npc, kind="event", content="An old festival", day=-10.0)
    events = npc_knowledge.recent_events(npc, now=1.5, window_days=2.0)
    assert [entry["content"] for entry in events] == ["The fountain was repaired"]


def test_story_comes_from_a_real_memory(db_session):
    speaker = _npc(db_session, "lumi")
    listener = _npc(db_session, "orin")
    recorded = npc_life.remember_event(speaker, kind="event", content="The lantern parade was magical", day=1.0, valence=0.8)
    story = npc_knowledge.tell_story(speaker, listener, now=2.0)
    assert story["told"] is True
    assert story["memory_id"] == recorded["memory_id"]
    assert "lantern parade" in story["text"]
    assert any("told me a story" in memory["content"] for memory in listener.memories)


def test_story_is_not_invented_without_memories(db_session):
    speaker = _npc(db_session, "lumi")
    listener = _npc(db_session, "orin")
    assert npc_knowledge.tell_story(speaker, listener, now=2.0) == {"told": False}


def test_joke_lands_better_with_humour_and_warmth(db_session):
    speaker = _npc(db_session, "lumi")
    listener = _npc(db_session, "orin")
    speaker.personality = {**speaker.personality, "humour": 1.0}
    listener.personality = {**listener.personality, "humour": 1.0}
    for _ in range(8):
        npc_life.apply_social_event(listener, "lumi", "help", now=0.0)
    warm = npc_knowledge.tell_joke(speaker, listener, now=2.0)
    listener.personality = {**listener.personality, "humour": 0.0}
    listener.relationships = {}
    speaker.personality = {**speaker.personality, "humour": 0.0}
    cold = npc_knowledge.tell_joke(speaker, listener, now=2.0)
    assert warm["laughed"] is True
    assert cold["laughed"] is False


def test_converse_turns_are_well_formed(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    outcome = npc_conversation.converse(first, second, now=2.0, max_turns=10)
    kinds = {turn["kind"] for turn in outcome["turns"]}
    assert kinds <= {
        "greeting", "greeting_reply", "topic", "reply", "gossip", "gossip_reply",
        "event", "event_reply", "story", "story_reply", "joke", "joke_reply",
        "question", "answer", "farewell",
    }
    assert len(outcome["turns"]) <= 10


# ── Verification, misinformation, information requests ───────────────

def test_knowledge_verification_corroborates(db_session):
    npc = _npc(db_session)
    rumour = npc_life.remember_event(npc, kind="event", content="The bridge was repaired", day=1.0, source="rumour")
    npc_life.remember_event(npc, kind="event", content="The bridge was repaired yesterday", day=1.2, source="witnessed")
    result = npc_information.verify_knowledge(npc, rumour["memory_id"], now=2.0)
    assert result["status"] == "corroborated"
    assert result["verified"] is True


def test_knowledge_verification_disputes_contradictions(db_session):
    npc = _npc(db_session)
    rumour = npc_life.remember_event(npc, kind="event", content="The old bridge collapsed", day=1.0, source="rumour", valence=-0.8)
    npc_life.remember_event(npc, kind="event", content="The old bridge stood firm", day=1.1, source="witnessed", valence=0.8)
    result = npc_information.verify_knowledge(npc, rumour["memory_id"], now=2.0)
    assert result["status"] == "disputed"
    assert result["verified"] is False


def test_misinformation_can_be_planted_and_corrected(db_session):
    npc = _npc(db_session)
    planted = npc_information.plant_misinformation(
        npc, subject="the well", claim="The well has run dry", source="a stranger", now=1.0,
    )
    assert npc_information.is_misinformation(planted) is True
    assert npc_conversation.knows_about(npc, "well", now=1.0)
    corrected = npc_information.correct_misinformation(npc, planted["id"], truth="The well is fine", now=2.0)
    assert corrected["corrected"] is True
    memory = next(m for m in npc.memories if m["id"] == planted["id"])
    assert npc_information.is_misinformation(memory) is False
    assert memory["misinformation"]["truth"] == "The well is fine"


def test_information_request_moves_knowledge_as_hearsay(db_session):
    asker = _npc(db_session, "lumi")
    responder = _npc(db_session, "orin")
    npc_life.remember_event(responder, kind="event", content="The cafe changed owners", day=1.0, shareable=True)
    outcome = npc_information.request_information(asker, responder, "cafe", now=2.0)
    assert outcome["answered"] is True
    received = npc_conversation.knows_about(asker, "cafe", now=2.0)
    assert received and received[0]["source"] == "rumour"


def test_information_request_respects_privacy(db_session):
    asker = _npc(db_session, "lumi")
    responder = _npc(db_session, "orin")
    npc_life.remember_event(responder, kind="interaction", content="The player told me a secret about the cafe", day=1.0, shareable=False)
    outcome = npc_information.request_information(asker, responder, "cafe", now=2.0)
    assert outcome["answered"] is False
    assert not npc_conversation.knows_about(asker, "cafe", now=2.0)


def test_community_knowledge_counts_distinct_knowers(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    third = _npc(db_session, "mia")
    for npc in (first, second):
        npc_life.remember_event(npc, kind="event", content="The market roof was fixed", day=1.0, subject="market")
    npc_life.remember_event(third, kind="event", content="A cat lives at the market", day=1.0, subject="market")
    summary = npc_information.community_knowledge([first, second, third], now=1.0)
    market = next(entry for entry in summary if entry["subject"] == "market")
    assert market["knowers"] == 3
