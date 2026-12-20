"""NPC world behaviour: routing, movement, perception, objects, vehicles, emergencies."""

from __future__ import annotations

from app import npc_life, npc_society, npc_world


def _npc(db, npc_id="lumi"):
    npc = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(npc)
    npc_world.ensure_movement(npc)
    return npc


# ── Routing ────────────────────────────────────────────────────────────

def test_plan_route_returns_contiguous_legs():
    route = npc_world.plan_route("home", "cafe")
    assert route["reachable"] is True
    assert route["route"][0] == "home"
    assert route["route"][-1] == "cafe"
    assert route["minutes"] > 0
    for before, after in zip(route["legs"], route["legs"][1:]):
        assert before["to"] == after["from"]


def test_driving_is_faster_than_walking():
    walk = npc_world.plan_route("home", "garden", mode="walk")
    drive = npc_world.plan_route("home", "garden", mode="drive")
    assert drive["reachable"] is True
    assert drive["minutes"] < walk["minutes"]


def test_transit_route_uses_a_bus_leg():
    route = npc_world.plan_route("home", "hill_home", mode="transit")
    assert route["reachable"] is True
    assert any(leg["feature"] == "bus" for leg in route["legs"])


def test_avoiding_the_destination_makes_it_unreachable():
    route = npc_world.plan_route("home", "cafe", avoid=["cafe"])
    assert route["reachable"] is False
    assert route["reason"] == "destination-avoided"


def test_route_alternatives_are_distinct():
    alternatives = npc_world.route_alternatives("home", "cafe")
    assert alternatives
    assert alternatives[0]["route"] != npc_world.plan_route("home", "cafe")["route"]


# ── Movement ───────────────────────────────────────────────────────────

def test_journey_arrives_and_records_a_memory(db_session):
    npc = _npc(db_session)
    started = npc_world.begin_journey(npc, "cafe", now=1.0)
    assert started["started"] is True
    outcome = npc_world.advance_movement(npc, hours=1.0, now=1.2)
    assert outcome["arrived"] is True
    assert npc.current_place == "cafe"
    assert npc.movement["journey"] is None
    assert any("Arrived at cafe" in memory["content"] for memory in npc.memories)


def test_blocked_journey_recovers_without_getting_stuck(db_session):
    npc = _npc(db_session)
    npc.current_place = "home"
    npc_world.begin_journey(npc, "cafe", now=1.0)
    npc_world.block_journey(npc, "lane")
    outcome = npc_world.advance_movement(npc, hours=0.2, now=1.1)
    assert outcome["moved"] is False
    assert outcome["stranded"] is True
    assert npc.movement["journey"] is None


def test_movement_persists_across_reload(db_session):
    npc = _npc(db_session)
    npc_world.begin_journey(npc, "park", now=1.0)
    npc_life.save(db_session, npc, commit=True)
    db_session.expire_all()
    reloaded = _npc(db_session)
    assert reloaded.movement["journey"]["destination"] == "park"


# ── Perception ────────────────────────────────────────────────────────

def test_perception_respects_walls_and_distance(db_session):
    npc = _npc(db_session)
    npc.current_place = "home"
    perceived = npc_world.perceive(
        npc,
        [
            {"npc_id": "same-room", "place": "home"},
            {"npc_id": "through-door", "place": "lane"},
            {"npc_id": "across-town", "place": "market"},
        ],
        now=1.0,
    )
    seen = {entry["npc_id"]: entry for entry in perceived["seen"]}
    assert seen["same-room"]["certainty"] == 1.0
    assert seen["through-door"]["certainty"] == 0.5
    assert "across-town" not in seen
    assert not any(entry["npc_id"] == "across-town" for entry in perceived["heard"])


def test_attention_prefers_familiar_people(db_session):
    npc = _npc(db_session)
    npc.current_place = "home"
    npc_life.apply_social_event(npc, "old-friend", "help", now=1.0)
    relationships = dict(npc.relationships)
    relationships["old-friend"] = {**relationships["old-friend"], "affection": 1.0}
    npc.relationships = relationships
    perceived = npc_world.perceive(
        npc,
        [{"npc_id": "same-room", "place": "home"}, {"npc_id": "old-friend", "place": "lane"}],
        now=2.0,
    )
    assert perceived["attention"] == "old-friend"


def test_perception_memory_marks_uncertainty(db_session):
    npc = _npc(db_session)
    stored = npc_world.remember_perception(
        npc,
        {"seen": [], "heard": [{"npc_id": "ghost", "place": "market", "certainty": 0.3, "distance": 9.0}]},
        now=1.0,
    )
    assert stored == 1
    memory = next(memory for memory in npc.memories if memory["subject"] == "ghost")
    assert memory["source"] == "inferred"
    assert memory["uncertain"] is True


# ── Objects ───────────────────────────────────────────────────────────

def test_object_permissions_respect_private_homes_and_jobs(db_session):
    npc = _npc(db_session)
    npc.home_place = "home"
    bed = npc_world.object_spec("home", "bed")
    assert npc_world.can_use_object(npc, "home", bed)["allowed"] is True
    npc.home_place = "plaza"
    assert npc_world.can_use_object(npc, "home", bed)["allowed"] is False
    bench = npc_world.object_spec("park", "bench")
    assert npc_world.can_use_object(npc, "park", bench)["allowed"] is True
    counter = npc_world.object_spec("boutique", "counter")
    assert npc_world.can_use_object(npc, "boutique", counter)["role"] == "customer"
    career = dict(npc.career)
    career.update({"workplace": "boutique", "occupation": "shopkeeper"})
    npc.career = career
    assert npc_world.can_use_object(npc, "boutique", counter)["role"] == "employee"


def test_object_interaction_updates_needs(db_session):
    npc = _npc(db_session)
    npc.home_place = "home"
    npc.current_place = "home"
    before = float(npc.needs["energy"])
    outcome = npc_world.interact_with_object(npc, object_id="bed", now=2.0, hours=1.0)
    assert outcome["interacted"] is True
    assert float(npc.needs["energy"]) > before


# ── Vehicles ──────────────────────────────────────────────────────────

def test_vehicle_purchase_is_unique_and_limited_by_money(db_session):
    npc = _npc(db_session)
    finances = dict(npc.finances)
    finances["wallet"] = 100.0
    npc.finances = finances
    first = npc_world.buy_vehicle(npc, kind="bicycle", price=40.0)
    assert first["bought"] is True
    assert npc_society.wallet_balance(npc) == 60.0
    again = npc_world.buy_vehicle(npc, kind="bicycle", price=40.0)
    assert again["bought"] is False
    assert again["reason"] == "already-owned"
    expensive = npc_world.buy_vehicle(npc, kind="car", price=500.0)
    assert expensive["bought"] is False
    assert expensive["reason"] == "cannot-afford"


def test_vehicle_occupants_are_deduplicated(db_session):
    npc = _npc(db_session)
    npc_world.buy_vehicle(npc, kind="bicycle", price=10.0)
    vehicle_id = npc.housing["vehicles"][0]["id"]
    first = npc_world.board_vehicle(npc, vehicle_id, "lumi")
    second = npc_world.board_vehicle(npc, vehicle_id, "lumi")
    assert first["boarded"] is True
    assert second["boarded"] is False
    assert first["occupants"] == ["lumi"]


def test_vehicle_breakdown_interrupts_the_journey(db_session):
    npc = _npc(db_session)
    npc_world.buy_vehicle(npc, kind="bicycle", price=10.0)
    vehicle_id = npc.housing["vehicles"][0]["id"]
    npc_world.begin_journey(npc, "cafe", now=1.0, mode="drive")
    assert npc.movement["journey"]["vehicle_id"] == vehicle_id
    outcome = npc_world.vehicle_breakdown(npc, vehicle_id, now=2.0)
    assert outcome["broken_down"] is True
    assert "lumi" in outcome["stranded"]
    assert npc.movement["journey"] is None


# ── Emergencies ───────────────────────────────────────────────────────

def test_timid_npc_evacuates_from_danger(db_session):
    npc = _npc(db_session)
    npc.current_place = "cafe"
    npc.personality = {**npc.personality, "confidence": 0.0, "empathy": 0.0, "introversion": 1.0}
    outcome = npc_world.respond_to_emergency(npc, "fire", place="cafe", now=3.0)
    assert outcome["action"] == "evacuate"
    assert outcome["evacuating_to"] in npc_world.HAZARDS["fire"]["safe"]


def test_brave_npc_helps_and_requests_assistance(db_session):
    hero = _npc(db_session, "lumi")
    victim = _npc(db_session, "orin")
    hero.personality = {**hero.personality, "confidence": 1.0, "empathy": 1.0, "introversion": 0.0}
    hero.emotions = {**hero.emotions, "fear": 0.0}
    outcome = npc_world.respond_to_emergency(hero, "medical", place="plaza", others=[victim], now=4.0)
    assert outcome["action"] == "help"
    assert outcome["assistance_requested"] is True
    assert outcome["first_aid"] is not None


def test_panic_spreads_from_the_crowd(db_session):
    npc = _npc(db_session, "lumi")
    panicking = _npc(db_session, "orin")
    panicking.emotions = {**panicking.emotions, "fear": 0.95}
    npc.emotions = {**npc.emotions, "fear": 0.0}
    outcome = npc_world.respond_to_emergency(npc, "fire", place="plaza", others=[panicking], now=5.0)
    assert outcome["panic_from_crowd"] > 0.3
    assert float(npc.emotions["fear"]) > 0.0


def test_first_aid_reduces_victim_fear(db_session):
    helper = _npc(db_session, "lumi")
    victim = _npc(db_session, "orin")
    victim.emotions = {**victim.emotions, "fear": 0.8}
    outcome = npc_world.first_aid(helper, victim, now=6.0)
    assert outcome["success"] is True
    assert float(victim.emotions["fear"]) < 0.8
    assert float(victim.emotions["gratitude"]) > npc_life.baseline_emotions(victim.personality)["gratitude"]
