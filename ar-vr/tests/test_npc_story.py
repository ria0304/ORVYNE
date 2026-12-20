"""NPC reputation, milestones, story arcs, opportunities and player reactions."""

from __future__ import annotations

from app import npc_life, npc_society, npc_story


def _npc(db, npc_id="lumi"):
    npc = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(npc)
    npc_story.ensure_reputation(npc)
    npc_story.ensure_story(npc)
    return npc


# ── Reputation ──────────────────────────────────────────────────────────

def test_reputation_initialises_deterministically(db_session):
    npc = _npc(db_session)
    first = dict(npc.reputation)
    npc_story.ensure_reputation(npc)
    assert dict(npc.reputation) == first
    assert set(first["communities"]) == set(npc_story.REPUTATION_COMMUNITIES)


def test_witnessed_action_moves_opinion_and_reputation(db_session):
    observer = _npc(db_session, "lumi")
    actor = _npc(db_session, "orin")
    before = float(actor.reputation["self"]["standing"])
    outcome = npc_story.record_witnessed_action(observer, actor, "heroic", day=1.0)
    assert float(actor.reputation["self"]["standing"]) > before
    assert outcome["observer_opinion"]["trust"] > 0.3
    assert any(memory["subject"] == "orin" for memory in observer.memories)


def test_observers_can_disagree_about_the_same_person(db_session):
    actor = _npc(db_session, "mia")
    warm = _npc(db_session, "lumi")
    cold = _npc(db_session, "orin")
    warm.personality = {**warm.personality, "aggression": 1.0, "trustfulness": 1.0, "honesty": 1.0}
    cold.personality = {**cold.personality, "aggression": 0.0, "trustfulness": 0.0, "honesty": 0.0}
    npc_story.record_witnessed_action(warm, actor, "betrayal", day=1.0)
    npc_story.record_witnessed_action(cold, actor, "betrayal", day=1.0)
    assert float(warm.relationships["mia"]["trust"]) < float(cold.relationships["mia"]["trust"])


def test_reputation_differs_between_communities(db_session):
    observer = _npc(db_session, "lumi")
    actor = _npc(db_session, "irin")
    npc_story.record_witnessed_action(observer, actor, "generous", day=1.0, community="market")
    communities = actor.reputation["communities"]
    assert float(communities["market"]) > float(communities["studio"])


def test_reputation_decays_toward_baseline(db_session):
    npc = _npc(db_session)
    reputation = dict(npc.reputation)
    reputation["self"] = {**reputation["self"], "standing": 1.0}
    npc.reputation = reputation
    npc_story.decay_reputation(npc, now=100.0, days=100.0)
    standing = float(npc.reputation["self"]["standing"])
    assert npc_story.REPUTATION_BASELINE < standing < 1.0


def test_reputation_modifier_stays_in_range(db_session):
    npc = _npc(db_session)
    assert -1.0 <= npc_story.reputation_modifier(npc) <= 1.0


# ── Milestones ─────────────────────────────────────────────────────────

def test_promotion_milestone_is_detected_exactly_once(db_session):
    npc = _npc(db_session)
    career = dict(npc.career)
    career.update({"level": 4, "title": "Senior Maker"})
    npc.career = career
    found = npc_story.detect_milestones(npc, now=2.0)
    assert any(milestone["kind"] == "promotion" for milestone in found)
    assert npc_story.detect_milestones(npc, now=2.5) == []


def test_business_and_housing_milestones(db_session):
    npc = _npc(db_session)
    career = dict(npc.career)
    career["business"] = {"name": "Corner Studio"}
    npc.career = career
    npc_society.move_home(npc, "cafe", day=3.0)
    found = npc_story.detect_milestones(npc, now=3.0)
    kinds = {milestone["kind"] for milestone in found}
    assert "business" in kinds
    assert "housing" in kinds
    career = dict(npc.career)
    career["business"] = None
    npc.career = career
    closed = npc_story.detect_milestones(npc, now=4.0)
    assert any(milestone["kind"] == "business_closed" for milestone in closed)


# ── Stories ───────────────────────────────────────────────────────────

def test_story_arc_opens_advances_and_concludes(db_session):
    npc = _npc(db_session)
    assert npc.story["arcs"]
    arc = npc.story["arcs"][-1]
    career = dict(npc.career)
    career.update({"level": 5, "performance": 1.0, "reputation": 0.9})
    npc.career = career
    outcome = npc_story.advance_stories(npc, now=5.0)
    assert outcome["concluded"]
    concluded = next(item for item in npc.story["arcs"] if item["id"] == arc["id"])
    assert concluded["status"] == "concluded"
    assert concluded["branch"]


def test_story_arcs_do_not_reset(db_session):
    npc = _npc(db_session)
    first = [arc["id"] for arc in npc.story["arcs"]]
    npc_story.advance_stories(npc, now=6.0)
    npc_life.save(db_session, npc, commit=True)
    db_session.expire_all()
    reloaded = _npc(db_session)
    assert [arc["id"] for arc in reloaded.story["arcs"]] == first


# ── Opportunities ──────────────────────────────────────────────────────

def test_opportunities_are_deterministic_and_resolve_persistently(db_session):
    npc = _npc(db_session)
    career = dict(npc.career)
    career["status"] = "unemployed"
    npc.career = career
    first = npc_story.offer_opportunities(npc, now=10.0)
    second = npc_story.offer_opportunities(npc, now=10.0)
    assert first
    assert second == []
    job = next(item for item in first if item["kind"] == "job")
    resolved = npc_story.resolve_opportunity(npc, job["id"], accepted=True, now=11.0, player_id="player-1")
    assert resolved["resolved"] is True
    assert resolved["status"] == "accepted"
    again = npc_story.resolve_opportunity(npc, job["id"], accepted=False, now=11.5)
    assert again["resolved"] is False
    assert any("Accepted an opportunity" in memory["content"] for memory in npc.memories)


def test_expired_opportunity_cannot_be_resolved(db_session):
    npc = _npc(db_session)
    career = dict(npc.career)
    career["status"] = "unemployed"
    npc.career = career
    opportunity = npc_story.offer_opportunities(npc, now=10.0)[0]
    outcome = npc_story.resolve_opportunity(npc, opportunity["id"], accepted=True, now=40.0)
    assert outcome["resolved"] is False
    assert outcome["reason"] == "expired"


# ── Player reactions ──────────────────────────────────────────────────

def test_player_recognition_grows_with_encounters(db_session):
    npc = _npc(db_session)
    assert npc_story.recognize_player(npc, "player-1", now=1.0)["tier"] == "stranger"
    for index in range(3):
        npc_life.player_interaction(npc, player_id="player-1", kind="chat", now=1.0 + index)
    assert npc_story.recognize_player(npc, "player-1", now=5.0)["tier"] == "familiar"


def test_player_reactions_depend_on_stimulus_and_persist(db_session):
    npc = _npc(db_session)
    gift = npc_story.react_to_player(npc, player_id="player-1", stimulus="gift", now=2.0)
    assert "Thank you" in gift["text"]
    assert gift["consequence"]["memory_recorded"] is True
    trust_after_gift = gift["consequence"]["trust_after"]
    insult = npc_story.react_to_player(npc, player_id="player-1", stimulus="insult", now=3.0)
    assert insult["consequence"]["trust_after"] < trust_after_gift
    assert "remember" in insult["text"]


def test_private_visit_is_guarded_with_strangers(db_session):
    npc = _npc(db_session)
    reaction = npc_story.react_to_player(npc, player_id="stranger-9", stimulus="private_visit", now=2.0)
    assert reaction["text"] == "I would rather we talked out here."


# ── Knowledge of reputation ───────────────────────────────────────────

def test_reputation_rumour_is_second_hand(db_session):
    speaker = _npc(db_session, "lumi")
    listener = _npc(db_session, "orin")
    npc_life.apply_social_event(speaker, "mia", "help", now=1.0)
    outcome = npc_story.spread_reputation(speaker, listener, "mia", now=2.0)
    assert "I heard" in outcome["claim"]
    memory = next(m for m in listener.memories if m["id"] == outcome["memory_id"])
    assert memory["source"] == "rumour"
    assert memory["experienced"] is False


def test_world_history_merges_public_events(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    for npc, level in ((first, 4), (second, 5)):
        career = dict(npc.career)
        career.update({"level": level, "title": f"Level {level}"})
        npc.career = career
        npc_story.detect_milestones(npc, now=float(level))
    history = npc_story.world_history(db_session, limit=20)
    ids = {entry["npc_id"] for entry in history}
    assert {"lumi", "orin"} <= ids
    days = [float(entry["day"]) for entry in history]
    assert days == sorted(days)
