"""Adapters from existing living-world subsystems into framework steps."""
from __future__ import annotations

from .registry import register_step


@register_step("living.events", order=10, domains=("events", "living"))
def step_events(ctx):
    from ..living import events

    result = events.handle_world_event_tick(ctx.db, {"day": ctx.day})
    ctx.publish("world.events.ticked", result)
    return result


@register_step("living.environment", order=20, domains=("environment", "living"))
def step_environment(ctx):
    from ..living import environment

    result = environment.handle_environment_tick(ctx.db, {"day": ctx.day})
    ctx.publish("world.environment.ticked", result)
    return result


@register_step("living.economy", order=30, domains=("economy", "living"))
def step_economy(ctx):
    from ..living import economy

    result = economy.handle_economy_tick(ctx.db, {"day": ctx.day})
    ctx.publish("world.economy.ticked", result)
    return result


@register_step("city.development", order=40, domains=("city", "development"))
def step_city_development(ctx):
    from .. import city_development

    result = city_development.advance_city(ctx.db, ctx.day)
    from .. import navigation_graph

    nav = navigation_graph.sync_navigation_graph(ctx.db, day=ctx.day)
    result["navigation_revision"] = nav["revision"]
    ctx.publish("city.day_advanced", result)
    ctx.publish("city.economy.linked", {
        "day": ctx.day,
        "domains": list(result.get("domains", ())),
    })
    ctx.publish("world.navigation.synced", nav)
    return result


@register_step("city.urban", order=45, domains=("city", "development"))
def step_city_urban(ctx):
    from .. import urban

    result = urban.advance_urban(ctx.db, day=ctx.day, duration_factor=ctx.capacity_factor)
    ctx.publish("city.urban.advanced", result)
    return result


@register_step("npc.families", order=50, domains=("npc", "family", "generations"))
def step_npc_families(ctx):
    from ...npc import families

    result = families.advance_families(ctx.db, ctx.day)
    ctx.publish("npc.families.advanced", result)
    return result


@register_step("npc.society", order=60, domains=("npc", "society", "relationships"))
def step_npc_society(ctx):
    from ...npc import autonomous

    result = autonomous.advance_society_day(ctx.db, ctx.day)
    ctx.publish("npc.society.advanced", result)
    return result


@register_step("npc.migration", order=65, domains=("npc", "population", "city"))
def step_npc_migration(ctx):
    from ...npc import population

    result = population.advance_population(ctx.db, day=ctx.day)
    ctx.publish("npc.migration.advanced", result)
    return result


@register_step("npc.population.spatial", order=70, domains=("npc", "population", "city"))
def step_npc_spatial(ctx):
    """Update NPCs with spatial partitioning and adaptive frequency.

    Only NPCs near the player receive full updates; distant NPCs get
    reduced-frequency or LOD updates. This optimises large-scale
    simulation performance across many gateways.
    """
    from ...npc.population import update_npcs_spatial
    from ..urban import budgets

    result = update_npcs_spatial(
        ctx.db,
        day=ctx.day,
        capacity_factor=budgets.capacity_factor(ctx.db, ctx.capacity_factor),
        stepwise=False,
    )
    ctx.publish("npc.population.spatial-updated", result)
    return result


@register_step("world.civilization", order=70, domains=("civilization", "city", "society"))
def step_civilization(ctx):
    from .. import civilization

    result = civilization.advance_civilization(ctx.db, ctx.day)
    ctx.publish("world.civilization.advanced", result)
    return result


@register_step("world.society", order=80, domains=("society", "governance", "economy"))
def step_society(ctx):
    from .. import society_layer

    result = society_layer.advance_society_layer(ctx.db, ctx.day)
    ctx.publish("world.society.advanced", result)
    return result


__all__ = [
    "step_city_development",
    "step_civilization",
    "step_economy",
    "step_environment",
    "step_events",
    "step_npc_families",
    "step_npc_migration",
    "step_npc_society",
    "step_society",
    "step_npc_spatial",
]
