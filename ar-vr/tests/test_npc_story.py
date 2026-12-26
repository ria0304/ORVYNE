"""NPC reputation, milestones, story arcs, opportunities and player reactions."""

from __future__ import annotations

from app.npc import domestic as npc_domestic
from app.npc import events as npc_events
from app.npc import goals as npc_goals
from app.npc import influence as npc_influence
from app.npc import life as npc_life
from app.npc import society as npc_society
from app.npc import story as npc_story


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
    npc_domestic.move_home(npc, "cafe", day=3.0)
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


def test_rumour_changes_target_reputation_and_can_recover(db_session):
    speaker = _npc(db_session, "lumi")
    listener = _npc(db_session, "orin")
    about = _npc(db_session, "mia")
    for _ in range(5):
        npc_life.apply_social_event(speaker, "mia", "help", now=1.0)
    before = float(about.reputation["self"]["standing"])
    outcome = npc_story.spread_reputation(speaker, listener, "mia", now=2.0, about=about)
    assert outcome["target_standing"] > before
    recovered = npc_story.recover_reputation(about, now=3.0, amount=0.1, reason="apologised")
    assert recovered["standing"] > outcome["target_standing"]
    assert recovered["notoriety"] <= float(about.reputation["self"]["notoriety"])


# ── Celebrations, festivals and community events ──────────────────────

def test_festival_calendar_is_deterministic():
    first = npc_events.local_festival(3.4)
    second = npc_events.local_festival(3.9)
    assert first == second
    assert first["name"] == "Lantern Day"
    assert npc_events.local_festival(4.0) is None
    later = npc_events.local_festival(31.0)
    assert later["key"] != first["key"]


def test_celebration_is_a_milestone_and_memory(db_session):
    npc = _npc(db_session)
    outcome = npc_events.celebrate(npc, "a new home", now=2.0)
    assert outcome["celebrated"] is True
    assert any(milestone["kind"] == "celebration" for milestone in npc.story["milestones"])
    assert any("new home" in memory["content"] for memory in npc.memories)
    assert float(npc.emotions["happiness"]) > npc_life.baseline_emotions(npc.personality)["happiness"]


def test_relationship_milestone_touches_the_relationship(db_session):
    npc = _npc(db_session)
    outcome = npc_events.relationship_milestone(npc, "orin", years=1, now=3.0)
    assert outcome["other_id"] == "orin"
    assert npc.relationships["orin"]["interactions"] == 1


def test_disappointment_is_recorded_persistently(db_session):
    npc = _npc(db_session)
    outcome = npc_events.record_disappointment(npc, "missed the audition", now=4.0, severity=0.8)
    assert outcome["recorded"] is True
    assert any(milestone["kind"] == "setback" for milestone in npc.story["milestones"])
    assert float(npc.emotions["disappointment"]) > npc_life.baseline_emotions(npc.personality)["disappointment"]


def test_community_event_includes_attendees(db_session):
    npc = _npc(db_session, "lumi")
    friend = _npc(db_session, "orin")
    outcome = npc_events.community_event(npc, title="Street cleanup", place="lane", attendees=[friend], now=5.0)
    assert outcome["attendees"] == ["orin"]
    assert npc.relationships["orin"]["interactions"] == 1
    assert any(milestone["key"].startswith("community:") for milestone in npc.story["milestones"])


def test_public_celebration_raises_popularity(db_session):
    npc = _npc(db_session)
    before = float(npc.reputation["self"]["popularity"])
    outcome = npc_events.public_celebration(npc, reason="opening a stall", now=6.0, crowd=3)
    assert outcome["crowd"] == 3
    assert float(npc.reputation["self"]["popularity"]) > before


def test_event_participation_and_missed_consequences(db_session):
    npc = _npc(db_session)
    npc.personality = {**npc.personality, "introversion": 0.0, "curiosity": 1.0}
    npc.needs = {**npc.needs, "social": 0.0}
    decision = npc_events.consider_event(npc, {"title": "Plaza concert", "place": "plaza", "hour": 19.0}, now=6.5)
    assert decision["attend"] is True
    assert npc_goals.current_intention(npc)["place"] == "plaza"
    assert len(npc.story["event_rsvps"]) == 1
    before_trust = float(npc.reputation["self"]["public_trust"])
    missed = npc_events.missed_event(npc, {"title": "Town meeting", "public": True}, now=7.0)
    assert missed["public"] is True
    assert float(npc.reputation["self"]["public_trust"]) < before_trust


# ── Player reactions to broader context ──────────────────────────────

def test_reaction_respects_player_reputation(db_session):
    npc = _npc(db_session)
    respected = npc_influence.react_to_player_reputation(npc, player_id="player-1", reputation={"standing": 0.9}, now=1.0)
    distrusted = npc_influence.react_to_player_reputation(npc, player_id="player-2", reputation={"standing": 0.1}, now=1.0)
    assert respected["perceived_standing"] > distrusted["perceived_standing"]
    assert respected["admiration"] > distrusted["admiration"]
    assert respected["stimulus"] == "help"
    assert distrusted["stimulus"] == "insult"


def test_reaction_to_player_business_and_home(db_session):
    npc = _npc(db_session)
    business = npc_influence.react_to_player_business(
        npc, player_id="player-1", business={"name": "Corner Tea", "reputation": 0.8}, now=2.0,
    )
    assert "Corner Tea" in business["text"]
    assert business["business_reputation"] == 0.8
    npc_life.apply_social_event(npc, "player-1", "help", now=0.0)
    home = npc_influence.react_to_player_home(
        npc, player_id="player-1", home={"place": "plaza", "condition": 0.9}, now=3.0,
    )
    assert home["home"] == "plaza"
    assert home["comfort"] > 0.5


# ── Player influence over NPC stories ───────────────────────────────

def test_player_can_influence_an_npc_story(db_session):
    npc = _npc(db_session)
    npc_story.advance_stories(npc, now=1.0)
    arc = next(arc for arc in npc.story["arcs"] if arc["status"] == "active")
    before = float(arc["progress"])
    outcome = npc_influence.player_influence_story(npc, player_id="player-1", choice="encourage", now=2.0, arc_id=arc["id"])
    assert outcome["influenced"] is True
    assert outcome["progress"] == before + 0.15
    assert npc.relationships["player-1"]["interactions"] == 1


def test_introduction_links_player_and_friend(db_session):
    npc = _npc(db_session)
    outcome = npc_influence.introduce_player_to(npc, player_id="player-1", friend_id="orin", now=1.0)
    assert outcome["introduced"] is True
    assert any("Introduced the player to orin" in memory["content"] for memory in npc.memories)


def test_opportunities_include_social_and_business_offers(db_session):
    npc = _npc(db_session)
    for _ in range(6):
        npc_life.apply_social_event(npc, "orin", "help", now=0.0)
    npc.finances = {**npc.finances, "wallet": 500.0}
    npc_society.open_business(npc, name="Lumi's", day=1.0, capital=50.0)
    npc.career = {**npc.career, "business": {**npc.career["business"], "reputation": 0.9}}
    created = npc_story.offer_opportunities(npc, now=2.0)
    kinds = {item["kind"] for item in created}
    assert "introduction" in kinds
    assert "partnership" in kinds
