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


__all__ = ["step_economy", "step_environment", "step_events"]
