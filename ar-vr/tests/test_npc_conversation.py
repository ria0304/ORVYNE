"""NPC conversation and knowledge: per-NPC knowledge, gossip, dialogue dynamics."""

from __future__ import annotations

from app import npc_conversation, npc_life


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
