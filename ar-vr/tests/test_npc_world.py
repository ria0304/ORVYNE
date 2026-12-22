"""NPC world behaviour: routing, movement, perception, objects, vehicles, emergencies."""

from __future__ import annotations

import pytest
from app.npc import awareness as npc_awareness
from app.npc import goals as npc_goals
from app.npc import life as npc_life
from app.npc import navigation as npc_navigation
from app.npc import safety as npc_safety
from app.npc import society as npc_society
from app.npc import transit as npc_transit
from app.npc import world as npc_world
from app.npc import world_actions as npc_world_actions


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


def test_movement_speed_follows_emotion(db_session):
    npc = _npc(db_session)
    npc.emotions = {**npc.emotions, "excitement": 1.0, "exhaustion": 0.0}
    fast = npc_world.movement_speed(npc)
    npc.emotions = {**npc.emotions, "excitement": 0.0, "exhaustion": 1.0}
    slow = npc_world.movement_speed(npc)
    assert slow < fast
    assert 0.6 <= slow <= 1.4
    assert 0.6 <= fast <= 1.4


def test_movement_speed_reflects_personality(db_session):
    npc = _npc(db_session)
    npc.personality = {**npc.personality, "discipline": 1.0, "introversion": 0.0}
    swift = npc_world.movement_speed(npc)
    npc.personality = {**npc.personality, "discipline": 0.0, "introversion": 1.0}
    slow = npc_world.movement_speed(npc)
    assert slow < swift


# ── Physicality, elevators, crowds and obstacles ───────────────────────

def test_elevator_registration_changes_the_edge():
    try:
        before = npc_world.edge_feature("studio", "school")
        registered = npc_navigation.register_elevator("studio", "school")
        assert registered["registered"] is True
        assert npc_world.edge_feature("studio", "school") == "elevator"
        route = npc_world.plan_route("studio", "school")
        assert route["reachable"] is True
        assert any(leg["feature"] == "elevator" for leg in route["legs"])
    finally:
        npc_world.ELEVATORS.discard(frozenset({"studio", "school"}))
    assert npc_world.edge_feature("studio", "school") == before


def test_physical_condition_and_movement_style(db_session):
    npc = _npc(db_session)
    npc.needs = {**npc.needs, "energy": 1.0}
    npc.emotions = {**npc.emotions, "exhaustion": 0.0, "excitement": 0.0}
    healthy = npc_navigation.physical_condition(npc)
    fast = npc_world.movement_speed(npc)
    npc.needs = {**npc.needs, "energy": 0.0}
    npc.emotions = {**npc.emotions, "exhaustion": 1.0}
    tired = npc_navigation.physical_condition(npc)
    slow = npc_world.movement_speed(npc)
    assert healthy["score"] > tired["score"]
    assert fast > slow
    npc.emotions = {**npc.emotions, "excitement": 1.0}
    assert npc_navigation.physical_condition(npc)["style"] == "hurried"


def test_personal_space_and_interaction_position(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    first.personality = {**first.personality, "introversion": 1.0, "friendliness": 0.0}
    reserved = npc_navigation.personal_space(first)
    first.personality = {**first.personality, "introversion": 0.0, "friendliness": 1.0}
    open_person = npc_navigation.personal_space(first)
    assert reserved > open_person
    stranger = npc_navigation.interaction_position(first, second)
    for _ in range(10):
        npc_life.apply_social_event(first, "orin", "help", now=0.0)
    friend = npc_navigation.interaction_position(first, second)
    assert friend["distance_metres"] < stranger["distance_metres"]


def test_collision_yielding_blocks_progress_until_it_clears(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    first.current_place = "home"
    second.current_place = "cafe"
    first.personality = {**first.personality, "confidence": 0.0, "aggression": 0.0}
    second.personality = {**second.personality, "confidence": 1.0, "aggression": 1.0}
    npc_world.begin_journey(first, "cafe", now=1.0, mode="walk")
    npc_world.begin_journey(second, "home", now=1.0, mode="walk")
    outcome = npc_navigation.avoid_collision(first, second, now=1.0)
    assert outcome["avoided"] is True
    assert outcome["yielder"] == "lumi"
    waiting = npc_world.advance_movement(first, hours=0.001, now=1.0)
    assert waiting["waiting"] is True
    later = npc_world.advance_movement(first, hours=0.5, now=2.0)
    assert later.get("waiting") is not True


def test_obstacle_avoidance_reroutes_a_journey(db_session):
    npc = _npc(db_session)
    npc.current_place = "home"
    npc_world.begin_journey(npc, "cafe", now=1.0)
    outcome = npc_navigation.avoid_obstacle(npc, place="lane", now=1.1)
    assert "rerouted" in outcome


def test_crowd_navigation_returns_a_real_route(db_session):
    npc = _npc(db_session, "lumi")
    others = [_npc(db_session, npc_id) for npc_id in ("orin", "mia", "theo")]
    for other in others:
        other.current_place = "lane"
    outcome = npc_navigation.crowd_navigation(npc, others, destination="cafe", now=1.0)
    assert outcome["routed"] is True
    assert outcome["route"][-1] == "cafe"
    assert outcome["crowd_along_route"] >= 0


def test_navigation_priorities_prefer_urgent_goals(db_session):
    npc = _npc(db_session)
    npc_goals.set_objective(npc, "Repair the cafe awning", target="cafe", priority=1.0, now=0.0)
    ranked = npc_navigation.prioritise_destination(npc, [
        {"place": "park", "urgency": 0.1, "kind": "rest"},
        {"place": "cafe", "urgency": 0.2, "kind": "eat"},
    ])
    assert ranked[0]["place"] == "cafe"
    assert ranked[0]["score"] > ranked[1]["score"]


def test_contextual_idle_animations_and_transitions(db_session):
    npc = _npc(db_session)
    night = npc_navigation.idle_animation(npc, place="home", hour=23.0)
    cafe = npc_navigation.idle_animation(npc, place="cafe", hour=12.0)
    assert night["clip"] != cafe["clip"]
    transition = npc_navigation.animation_transition("walk", "talk")
    assert transition["blend_seconds"] > 0
    assert npc_navigation.animation_transition("sit", "stand")["easing"] == "ease-in-out"


def test_interrupted_movement_remembers_the_destination(db_session):
    npc = _npc(db_session)
    npc.current_place = "home"
    npc_world.begin_journey(npc, "park", now=1.0)
    outcome = npc_navigation.interrupt_movement(npc, now=1.2, reason="a shout")
    assert outcome["interrupted"] is True
    assert outcome["destination"] == "park"
    assert npc_goals.current_intention(npc)["place"] == "park"
    assert npc.movement["journey"] is None


def test_occupancy_prevents_walls_and_overcrowding(db_session):
    npc = _npc(db_session, "lumi")
    npc.current_place = "home"
    wall = npc_navigation.can_occupy(npc, "market")
    assert wall == {"allowed": False, "reason": "no-direct-path"}
    assert npc_navigation.can_occupy(npc, "lane")["allowed"] is True
    npc.current_place = "lane"
    crowd = [_npc(db_session, npc_id) for npc_id in ("a", "b", "c")]
    for person in crowd:
        person.current_place = "cafe"
    blocked = npc_navigation.can_occupy(npc, "cafe", others=crowd)
    assert blocked["allowed"] is False
    assert blocked["reason"] == "crowded"


# ── Awareness ─────────────────────────────────────────────────────────

def test_environment_awareness_reports_light_objects_and_safety(db_session):
    npc = _npc(db_session)
    npc.current_place = "home"
    day = npc_awareness.perceive_environment(npc, weather="clear", hour=12.0)
    night = npc_awareness.perceive_environment(npc, weather="clear", hour=2.0)
    assert day["visibility"] > night["visibility"]
    assert {entry["object_id"] for entry in day["objects"]} >= {"bed", "computer"}
    assert day["safe_place"] is True


def test_crowd_awareness_counts_familiar_people(db_session):
    npc = _npc(db_session, "lumi")
    npc.current_place = "plaza"
    friend = _npc(db_session, "orin")
    friend.current_place = "plaza"
    stranger = _npc(db_session, "stranger-1")
    stranger.current_place = "plaza"
    for _ in range(6):
        npc_life.apply_social_event(npc, "orin", "help", now=0.0)
    awareness = npc_awareness.crowd_awareness(npc, [friend, stranger])
    assert awareness["density"] == 2
    assert awareness["familiar"] == ["orin"]
    assert awareness["strangers"] == 1


def test_event_awareness_filters_by_place_and_time(db_session):
    npc = _npc(db_session)
    npc.current_place = "home"
    events = [
        {"id": "near", "place": "lane", "day": 1.0, "importance": 0.5},
        {"id": "far", "place": "market", "day": 1.0, "importance": 0.9},
        {"id": "old", "place": "lane", "day": -20.0, "importance": 1.0},
        {"id": "news", "day": 1.2, "importance": 0.4},
    ]
    noticed = npc_awareness.perceive_events(npc, events, now=1.2)
    ids = [event["id"] for event in noticed]
    assert "near" in ids and "news" in ids
    assert "far" not in ids and "old" not in ids


def test_suspicious_behaviour_is_flagged_from_real_history(db_session):
    npc = _npc(db_session, "lumi")
    npc.current_place = "plaza"
    for _ in range(12):
        npc_life.apply_social_event(npc, "shady", "betrayal", now=0.0)
    flagged = npc_awareness.detect_suspicious(npc, [
        {"npc_id": "shady", "place": "plaza", "reputation": 0.1, "behaviour": "loitering"},
        {"npc_id": "helper", "place": "plaza", "reputation": 0.8, "behaviour": "helping"},
    ])
    assert [entry["npc_id"] for entry in flagged] == ["shady"]


# ── World interaction ─────────────────────────────────────────────────

def test_service_use_moves_money_to_the_provider(db_session):
    customer = _npc(db_session, "lumi")
    provider = _npc(db_session, "orin")
    customer.finances = {**customer.finances, "wallet": 100.0}
    before = npc_society.wallet_balance(provider)
    outcome = npc_world_actions.use_service(customer, provider=provider, service="a haircut", price=15.0, day=1.0)
    assert outcome["used"] is True
    assert npc_society.wallet_balance(provider) == pytest.approx(before + 15.0)


def test_event_objects_and_persistent_changes(db_session):
    npc = _npc(db_session)
    npc.current_activity = "attend_event"
    outcome = npc_world_actions.interact_with_event_object(npc, object_kind="stage", now=1.0)
    assert outcome["interacted"] is True
    allowed = npc_world_actions.make_persistent_change(npc, place=str(npc.home_place), kind="paint", detail="painted the door", now=2.0)
    assert allowed["changed"] is True
    denied = npc_world_actions.make_persistent_change(npc, place="hill_home", kind="paint", detail="painted the door", now=2.5)
    assert denied == {"changed": False, "reason": "not-authorised", "place": "hill_home"}


# ── Transportation ────────────────────────────────────────────────────

def test_vehicle_preferences_are_deterministic(db_session):
    npc = _npc(db_session)
    first = npc_transit.vehicle_preference(npc)
    second = npc_transit.vehicle_preference(npc)
    assert first == second
    assert first["preferred"] in ("bicycle", "car", "transit")


def test_parking_driver_behaviour_and_vehicle_sharing(db_session):
    owner = _npc(db_session, "lumi")
    user = _npc(db_session, "orin")
    owner.finances = {**owner.finances, "wallet": 200.0}
    acquired = npc_world.buy_vehicle(owner, kind="bicycle", price=40.0, now=1.0)
    vehicle_id = acquired["vehicle"]["id"]
    assert npc_transit.park_vehicle(owner, vehicle_id, place="cafe")["parked"] is True
    assert npc_world._vehicles(owner)[0]["parked_at"] == "cafe"
    assert npc_transit.driver_behaviour(owner)["style"] in ("cautious", "steady", "assertive", "reckless")
    shared = npc_transit.share_vehicle(owner, user, vehicle_id=vehicle_id, day=2.0)
    assert shared["shared"] is True
    assert "orin" in npc_world._vehicles(owner)[0]["shared_with"]


def test_carpool_boards_passengers(db_session):
    driver = _npc(db_session, "lumi")
    passenger = _npc(db_session, "orin")
    driver.finances = {**driver.finances, "wallet": 200.0}
    npc_world.buy_vehicle(driver, kind="bicycle", price=40.0, now=1.0)
    driver.current_place = "home"
    outcome = npc_transit.carpool(driver, [passenger], destination="cafe", now=2.0)
    assert outcome["started"] is True
    assert outcome["passengers"] == ["orin"]
    assert driver.movement["journey"]["passengers"] == ["orin"]


def test_traffic_delays_and_costs_are_explicit():
    rush = npc_transit.traffic_delay(minutes=20.0, hour=8.5)
    quiet = npc_transit.traffic_delay(minutes=20.0, hour=13.0)
    assert rush["adjusted_minutes"] > quiet["adjusted_minutes"]
    route = npc_transit.traffic_aware_route("home", "cafe", hour=8.5)
    assert route["routed"] is True
    assert route["best"]["adjusted_minutes"] >= route["best"]["base_minutes"]
    assert npc_transit.transport_cost(mode="walk", minutes=10.0)["cost"] == 0.0
    assert npc_transit.transport_cost(mode="transit", minutes=10.0)["cost"] > 0.0


def test_transport_fares_can_be_paid(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 50.0}
    before = npc_society.wallet_balance(npc)
    outcome = npc_transit.pay_transport(npc, mode="transit", minutes=20.0, day=1.0)
    assert outcome["paid"] is True
    assert npc_society.wallet_balance(npc) < before


# ── Safety ───────────────────────────────────────────────────────────

def test_unsafe_places_are_refused():
    npc_place = "lane"
    outcome = npc_safety.can_enter_place(
        type("S", (), {"current_place": npc_place, "npc_id": "x", "home_place": "home", "career": {}, "personality": {}, "relationships": {}})(),
        "market", hazard="fire",
    )
    assert outcome["allowed"] is False
    assert outcome["reason"] in ("unsafe", "no-direct-path")


def test_emergency_services_find_real_responders(db_session):
    victim = _npc(db_session, "lumi")
    doctor = _npc(db_session, "dr-1")
    doctor.career = {**doctor.career, "occupation": "doctor", "status": "employed"}
    outcome = npc_safety.call_emergency_services(victim, "medical", now=1.0, responders=[doctor])
    assert outcome["called"] is True
    assert [entry["npc_id"] for entry in outcome["responders"]] == ["dr-1"]
    assert outcome["eta_minutes"] is not None
