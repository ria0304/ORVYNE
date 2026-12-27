"""Migration step, boutique books and the world-event relay."""
import asyncio
import threading

from app import database
from app.npc import life as npc_life
from app.npc import population
from app.world.framework import relay, steps  # noqa: F401  (registers the steps)
from app.world.framework.events import WorldEventBus
from app.world.living import economy


def test_migration_runs_once_per_day(db_session):
    for npc_id in ("resident-a", "resident-b"):
        npc_life.load_or_create(db_session, npc_id, name=npc_id)
    db_session.flush()
    first = population.advance_population(db_session, day=3)
    again = population.advance_population(db_session, day=3)
    assert first["replayed"] is False and again["replayed"] is True
    assert first["migrated"] == again["migrated"]


def test_migration_is_part_of_the_daily_tick():
    from app.world.framework.registry import _DEFAULT_REGISTRY

    assert "npc.migration" in [step.step_id for step in _DEFAULT_REGISTRY.steps()]


def test_boutique_books_come_from_sales_rent_and_pay(db_session):
    db_session.add(database.FashionBoutique(
        boutique_id="btq-books", owner_id="owner-1", name="Books", rent_due=10,
        employees=[{"name": "A", "salary": 5}], revenue=900,
    ))
    db_session.add(database.FashionBoutiqueSale(boutique_id="btq-books", item_id="i1", price=300))
    db_session.commit()

    economy._sync_business_finances(db_session, 1)
    economy._sync_business_finances(db_session, 1)
    [row] = db_session.query(database.BusinessFinances).all()
    assert (row.owner_user_id, row.capital, row.weekly_income, row.weekly_expenses) == ("owner-1", 900, 300, 105)
    assert row.financial_health == "thriving"

    db_session.query(database.FashionBoutique).filter_by(boutique_id="btq-books").one().status = "closed"
    economy._sync_business_finances(db_session, 2)
    assert db_session.query(database.BusinessFinances).count() == 0


def test_world_events_from_a_worker_thread_reach_players():
    received = []

    class Hub:
        async def announce(self, message):
            received.append(message)

    async def scenario():
        bus = WorldEventBus()
        detach = relay.attach_world_relay(Hub(), asyncio.get_running_loop(), bus=bus)
        worker = threading.Thread(target=bus.publish, args=("city.day_advanced", {"secret": 1}), kwargs={"day": 4})
        worker.start()
        worker.join()
        await asyncio.sleep(0.05)
        detach()
        bus.publish("city.day_advanced", {}, day=5)
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert received == [{"type": "world_event", "event": "city.day_advanced", "day": 4}]


def test_migration_moves_npcs_to_real_places_without_touching_city_population(db_session, monkeypatch):
    from app import database
    from app.npc import population
    from app.npc import world as npc_world
    from app.world import city_development

    city_development.ensure_city(db_session)
    before = {row.district_id: row.population for row in db_session.query(database.CityDistrict).all()}
    db_session.add(database.NpcLifeState(npc_id="mover", name="Mover", home_place="lane", current_place="lane", family={"events": []}))
    db_session.flush()
    for name in ("MIGRATION_CHANCE_CHILD", "MIGRATION_CHANCE_ADULT", "MIGRATION_CHANCE_RETIRED"):
        monkeypatch.setattr(population, name, 1.0)

    result = population.advance_population(db_session, day=7)

    moved = db_session.query(database.NpcLifeState).filter_by(npc_id="mover").one()
    assert result["migrated"] >= 1
    assert moved.home_place != "lane" and moved.home_place in npc_world.PLACE_GRAPH
    db_session.expire(moved)
    assert moved.family["events"][-1]["kind"] == "migration"
    after = {row.district_id: row.population for row in db_session.query(database.CityDistrict).all()}
    assert after == before
