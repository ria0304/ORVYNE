"""NPC-to-NPC social acts: invitations, visits, gatherings, goods, investigation."""

from __future__ import annotations

from app.npc import life as npc_life
from app.npc import social as npc_social
from app.npc import society as npc_society


def _npc(db, npc_id="lumi"):
    npc = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(npc)
    return npc


def _warm(first, second, level: float = 1.0) -> None:
    npc_life.apply_social_event(first, str(second.npc_id), "chat", now=1.0)
    npc_life.apply_social_event(second, str(first.npc_id), "chat", now=1.0)
    for actor, other in ((first, second), (second, first)):
        relationships = dict(actor.relationships)
        relationships[str(other.npc_id)] = {
            **relationships[str(other.npc_id)],
            "trust": level, "affection": level, "respect": level,
        }
        actor.relationships = relationships


def test_invitation_accepted_when_close_and_declined_when_cold(db_session):
    host = _npc(db_session, "lumi")
    guest = _npc(db_session, "orin")
    _warm(host, guest)
    guest.personality = {**guest.personality, "introversion": 0.0}
    guest.needs = {**guest.needs, "energy": 1.0}
    accepted = npc_social.invite_activity(host, guest, "a walk", day=2.0)
    assert accepted["accepted"] is True

    stranger_host = _npc(db_session, "mia")
    stranger_guest = _npc(db_session, "sora")
    stranger_guest.personality = {**stranger_guest.personality, "introversion": 1.0}
    stranger_guest.needs = {**stranger_guest.needs, "energy": 0.0}
    declined = npc_social.invite_activity(stranger_host, stranger_guest, "a walk", day=2.0)
    assert declined["accepted"] is False
    assert any("declined" in memory["content"] for memory in stranger_host.memories)


def test_home_visit_requires_trust(db_session):
    host = _npc(db_session, "lumi")
    guest = _npc(db_session, "orin")
    denied = npc_social.visit_home(host, guest, day=2.0)
    assert denied["visited"] is False
    _warm(host, guest)
    allowed = npc_social.visit_home(host, guest, day=3.0)
    assert allowed["visited"] is True
    assert any("Visited" in memory["content"] for memory in guest.memories)


def test_gathering_counts_only_accepting_guests(db_session):
    host = _npc(db_session, "lumi")
    guests = [_npc(db_session, npc_id) for npc_id in ("orin", "mia", "sora")]
    for guest in guests:
        _warm(host, guest)
        guest.personality = {**guest.personality, "introversion": 0.0}
        guest.needs = {**guest.needs, "energy": 1.0}
    outcome = npc_social.organise_gathering(host, guests, day=4.0)
    assert outcome["invited"] == 3
    assert len(outcome["attendees"]) == 3
    assert float(host.emotions["happiness"]) > npc_life.baseline_emotions(host.personality)["happiness"]


def test_coordination_moves_both_npcs_together(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    first.current_place = "cafe"
    outcome = npc_social.coordinate_activities(first, second, day=5.0)
    assert outcome["coordinated"] is True
    for npc in (first, second):
        assert npc.current_activity == "socialize"
        assert npc.current_place == "cafe"
        assert npc.activity_started_at == 5.0


def test_shared_event_raises_the_same_emotion_in_both(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    outcome = npc_social.react_to_event_together(first, second, "fire", day=6.0)
    assert outcome["emotion"] == "fear"
    assert outcome["valence"] < 0
    assert float(first.emotions["fear"]) > npc_life.baseline_emotions(first.personality)["fear"]
    assert float(second.emotions["fear"]) > npc_life.baseline_emotions(second.personality)["fear"]


def test_goods_exchange_requires_ownership(db_session):
    giver = _npc(db_session, "lumi")
    receiver = _npc(db_session, "orin")
    refused = npc_social.exchange_goods(giver, receiver, "vase", day=7.0)
    assert refused["exchanged"] is False
    assert refused["reason"] == "does-not-own"
    assert npc_social.acquire_goods(giver, "vase") is True
    moved = npc_social.exchange_goods(giver, receiver, "vase", day=7.0)
    assert moved["exchanged"] is True
    assert "vase" in receiver.housing["inventory"]
    assert "vase" not in giver.housing["inventory"]


def test_professional_opportunity_becomes_knowledge(db_session):
    advisor = _npc(db_session, "lumi")
    advisee = _npc(db_session, "orin")
    outcome = npc_social.share_professional_opportunity(advisor, advisee, day=8.0)
    assert outcome["shared"] is True
    assert any(memory["kind"] == "knowledge" and memory["subject"] == "lumi" for memory in advisee.memories)


def test_recommendation_can_result_in_a_hire(db_session):
    recommender = _npc(db_session, "lumi")
    candidate = _npc(db_session, "orin")
    employer = _npc(db_session, "juno")
    finances = dict(employer.finances)
    finances["wallet"] = 500.0
    employer.finances = finances
    npc_society.open_business(employer, name="Juno's Window", kind="boutique", day=1.0, capital=10.0)
    _warm(recommender, candidate)
    _warm(employer, recommender)
    outcome = npc_social.recommend_employee(recommender, candidate, employer, day=9.0)
    assert outcome["recommended"] is True
    assert outcome["hired"] is True


def test_introduction_creates_memories_for_both_npcs(db_session):
    introducer = _npc(db_session, "lumi")
    friend = _npc(db_session, "orin")
    outcome = npc_social.introduce_friend_to_player(introducer, friend, player_id="player-1", day=10.0)
    assert outcome["introduced"] is True
    assert any(memory["content"].startswith("Introduced") for memory in introducer.memories)
    assert any("introduced me" in memory["content"].lower() for memory in friend.memories)


def test_investigation_collects_second_hand_accounts(db_session):
    investigator = _npc(db_session, "lumi")
    witness = _npc(db_session, "orin")
    npc_life.remember_event(
        witness, kind="event", content="The fountain broke last night", day=1.0,
        importance=0.8, shareable=True,
    )
    outcome = npc_social.investigate(investigator, "fountain", [witness], now=2.0)
    assert outcome["investigated"] is True
    assert outcome["sources"] == ["orin"]
    assert outcome["verified_first_hand"] is False
    heard = [memory for memory in investigator.memories if memory.get("source") == "rumour"]
    assert heard


# ── Romance, neighbours, jealousy ─────────────────────────────────────

def test_romance_starts_maintains_and_ends(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    second.personality = dict(first.personality)
    for _ in range(15):
        npc_life.apply_social_event(second, "lumi", "help", now=0.0)
    courtship = npc_social.court(first, second, day=1.0)
    assert courtship["started"] is True
    assert first.family["partner"] == "orin"
    assert second.family["partner"] == "lumi"
    assert first.relationships["orin"]["category"] == "romantic"
    daily = npc_social.romance_day(first, second, day=2.0)
    assert daily["together"] is True
    ended = npc_social.break_up(first, second, day=3.0)
    assert ended["broke_up"] is True
    assert first.family["partner"] is None


def test_taken_npc_cannot_be_courted(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    first.family = {**first.family, "partner": "someone-else"}
    outcome = npc_social.court(first, second, day=1.0)
    assert outcome == {"courted": False, "reason": "taken"}


def test_neighbour_relationship_is_categorised(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    outcome = npc_social.neighbour_day(first, second, day=1.0)
    assert outcome["neighbour"] == "orin"
    assert first.relationships["orin"]["category"] == "neighbour"


def test_jealousy_rises_when_a_rival_is_closer(db_session):
    npc = _npc(db_session, "lumi")
    rival = _npc(db_session, "orin")
    for _ in range(10):
        npc_life.apply_social_event(rival, "mia", "help", now=0.0)
    baseline = npc_life.baseline_emotions(npc.personality)["jealousy"]
    outcome = npc_social.jealousy_between(npc, rival, focus_id="mia", day=1.0)
    assert outcome["jealous"] is True
    assert float(npc.emotions["jealousy"]) > baseline


# ── Groups, circles, reconcile, compete ──────────────────────────────

def test_social_groups_are_shared_between_members(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    third = _npc(db_session, "mia")
    formed = npc_social.form_social_group([first, second], name="Book club", day=1.0)
    assert formed["formed"] is True
    group = formed["group"]
    assert any(entry["name"] == "Book club" for entry in first.routine["social_groups"])
    joined = npc_social.join_group(third, group, day=2.0)
    assert "mia" in joined["group"]["members"]
    day = npc_social.group_day(first, [first, second], day=3.0, name="Book club")
    assert day["active"] is True
    assert day["action"] in ("gathering", "coordinated", "conversed")


def test_friend_circle_follows_the_friendship_graph(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    third = _npc(db_session, "mia")
    for _ in range(15):
        npc_life.apply_social_event(first, "orin", "help", now=0.0)
        npc_life.apply_social_event(second, "lumi", "help", now=0.0)
        npc_life.apply_social_event(second, "mia", "help", now=0.0)
        npc_life.apply_social_event(third, "orin", "help", now=0.0)
    circle = npc_social.friend_circle(first, [second, third])
    assert circle["circle"] == ["lumi", "mia", "orin"]
    assert circle["size"] == 3


def test_reconcile_requires_willingness(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    cold = npc_social.reconcile(first, second, day=1.0)
    assert cold["reconciled"] is False
    for _ in range(10):
        npc_life.apply_social_event(first, "orin", "help", now=0.0)
    warm = npc_social.reconcile(first, second, day=2.0)
    assert warm["reconciled"] is True


def test_compete_picks_a_deterministic_winner(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    npc_society.learn_skill(first, "retail", 1.0)
    npc_society.learn_skill(second, "retail", 0.1)
    outcome = npc_social.compete(first, second, contest="skill", day=1.0)
    assert outcome["winner"] == "lumi"
    repeat = npc_social.compete(first, second, contest="skill", day=1.0)
    assert repeat["scores"] == outcome["scores"]
