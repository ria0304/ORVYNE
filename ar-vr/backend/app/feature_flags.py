"""Product scope as feature flags: four game loops first, everything else frozen.

The repo contains far more surface than the game needs to be a game. This module
names the four loops that make ORVYNE playable:

* ``walk_lane``   - walk the Lane / world presence
* ``enter_venue`` - enter a venue and meet its inhabitants
* ``try_outfits`` - wardrobe, fitting and inventory
* ``talk_luna``   - talk to Luna

Every other surface is a *frozen* feature: it stays in the codebase and keeps
its tests, but a deployment can switch it off without deleting it. Resolution:

1. ``ORVYNE_FEATURE_PROFILE=core|full`` (default: ``full`` in development/test,
   ``core`` elsewhere),
2. then per-feature ``ORVYNE_FEATURE_<KEY>=on|off`` overrides.

Enforcement is opt-in (``ORVYNE_ENFORCE_FEATURE_FLAGS=true``) so the existing
suite keeps exercising every feature; a frozen path then answers ``404`` with an
explicit detail instead of pretending the feature exists.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, Mapping, Tuple


@dataclass(frozen=True)
class Feature:
    key: str
    title: str
    core: bool
    prefixes: Tuple[str, ...] = ()


# Order matters only for display. Prefix matching uses the longest match.
FEATURES: Tuple[Feature, ...] = (
    # ── the four loops ──────────────────────────────────────────────────
    Feature("walk_lane", "Walk the Lane", True, ("/api/world", "/api/presence", "/api/navigation")),
    Feature("enter_venue", "Enter a venue", True, ("/api/room", "/api/npcs", "/api/npc-depth")),
    Feature("try_outfits", "Try outfits", True, ("/api/wardrobe", "/api/tryon", "/api/inventory")),
    Feature("talk_luna", "Talk to Luna", True, ("/api/luna",)),
    # ── frozen surfaces ────────────────────────────────────────────────
    Feature("avatar", "Avatar creation", False, ("/api/avatar",)),
    Feature("home_build", "Home build & floor plan", False, ("/api/home", "/api/batisse", "/api/game/home", "/api/game/build")),
    Feature("jewellery", "Jewellery atelier", False, ("/api/jewellery", "/api/velaris")),
    Feature("crafting", "Crafting", False, ("/api/crafting",)),
    Feature("pets", "Pets", False, ("/api/pets",)),
    Feature("careers", "Careers", False, ("/api/careers",)),
    Feature("communities", "Communities", False, ("/api/communities",)),
    Feature("marketplace", "Marketplace", False, ("/api/marketplace",)),
    Feature("stories", "Stories & Book of Fate", False, ("/api/stories", "/api/game/diary")),
    Feature("echoes", "Echoes", False, ("/api/echoes",)),
    Feature("social", "Friends & social", False, ("/api/social", "/api/game/social", "/api/game/invitations", "/api/game/swaps", "/api/game/battles")),
    Feature("creation_studio", "Creator studio", False, ("/api/creations", "/api/creators")),
    Feature("vehicles", "Vehicles", False, ("/api/vehicles",)),
    Feature("style_studio", "Style studio & challenges", False, ("/api/style", "/api/game/trend", "/api/game/runway", "/api/game/moodboard")),
    Feature("economy", "Economy & mall", False, ("/api/economy", "/api/mall", "/api/game/commissions")),
    Feature("albums", "Photo albums", False, ("/api/albums",)),
    Feature("memories", "Memories timeline", False, ("/api/memories",)),
    Feature("commissions", "Commissions", False, ("/api/commissions",)),
    Feature("ai_agents", "AI agents & experiences", False, ("/api/agents", "/api/ai", "/api/experiences")),
    Feature("moderation", "Moderation", False, ("/api/moderation",)),
)

FEATURES_BY_KEY: Dict[str, Feature] = {feature.key: feature for feature in FEATURES}
CORE_LOOPS: Tuple[str, ...] = tuple(feature.key for feature in FEATURES if feature.core)

_TRUTHY = {"1", "true", "yes", "on", "enabled"}
_FALSY = {"0", "false", "no", "off", "disabled"}


def default_profile(env: Mapping[str, str] | None = None) -> str:
    source = env if env is not None else os.environ
    configured = str(source.get("ORVYNE_FEATURE_PROFILE", "")).strip().lower()
    if configured in {"core", "full"}:
        return configured
    environment = str(source.get("ORVYNE_ENV", "development")).strip().lower()
    return "full" if environment in {"development", "test", "testing"} else "core"


def _env_override(key: str, env: Mapping[str, str]) -> bool | None:
    raw = str(env.get(f"ORVYNE_FEATURE_{key.upper()}", "")).strip().lower()
    if raw in _TRUTHY:
        return True
    if raw in _FALSY:
        return False
    return None


def resolve(profile: str | None = None, env: Mapping[str, str] | None = None) -> Dict[str, bool]:
    """Resolve every feature to on/off from the profile plus env overrides."""
    source = env if env is not None else os.environ
    selected = (profile or default_profile(source)).strip().lower()
    resolved: Dict[str, bool] = {}
    for feature in FEATURES:
        # In the core profile only the four loops stay on.
        value = True if selected == "full" else feature.core
        override = _env_override(feature.key, source)
        if override is not None:
            value = override
        resolved[feature.key] = value
    return resolved


_RESOLVED: Dict[str, bool] = resolve()


def enabled(key: str, resolved: Mapping[str, bool] | None = None) -> bool:
    return bool((resolved or _RESOLVED).get(key, True))


def frozen(resolved: Mapping[str, bool] | None = None) -> Tuple[str, ...]:
    table = resolved or _RESOLVED
    return tuple(feature.key for feature in FEATURES if not table.get(feature.key, True))


def feature_for_path(path: str) -> Feature | None:
    """Longest-prefix match of a request path to a feature, if any."""
    best: Feature | None = None
    for feature in FEATURES:
        for prefix in feature.prefixes:
            if path == prefix or path.startswith(prefix + "/"):
                if best is None or len(prefix) > max(len(p) for p in best.prefixes):
                    best = feature
    return best


def path_allowed(path: str, resolved: Mapping[str, bool] | None = None) -> Tuple[bool, str | None]:
    """Whether a path may be served, and the frozen feature key if not."""
    feature = feature_for_path(path)
    if feature is None:
        return True, None
    if enabled(feature.key, resolved):
        return True, None
    return False, feature.key


def enforcement_enabled(env: Mapping[str, str] | None = None) -> bool:
    source = env if env is not None else os.environ
    return str(source.get("ORVYNE_ENFORCE_FEATURE_FLAGS", "")).strip().lower() in _TRUTHY


def snapshot(resolved: Mapping[str, bool] | None = None) -> list[dict]:
    table = resolved or _RESOLVED
    return [
        {
            "key": feature.key,
            "title": feature.title,
            "core_loop": feature.core,
            "enabled": bool(table.get(feature.key, True)),
            "prefixes": list(feature.prefixes),
        }
        for feature in FEATURES
    ]
