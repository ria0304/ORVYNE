from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

ResourceCategory = Literal["natural", "household", "workshop"]


@dataclass(frozen=True)
class ResourceDefinition:
    id: str
    name: str
    category: ResourceCategory
    icon: str
    stack_limit: int
    respawn_seconds: int
    yield_quantity: int
    description: str


@dataclass(frozen=True)
class RecipeDefinition:
    id: str
    name: str
    station: Literal["workbench", "decorative workshop"]
    inputs: dict[str, int]
    output_item_id: str
    output_label: str
    output_quantity: int
    duration_seconds: int
    unlock: dict[str, int]
    quality_weight: float
    description: str


@dataclass(frozen=True)
class ItemDefinition:
    id: str
    label: str
    icon: str
    category: str
    placeable: bool
    source: str | None


RESOURCES: dict[str, ResourceDefinition] = {
    resource.id: resource
    for resource in (
        ResourceDefinition("wood", "Forest wood", "natural", "\U0001fab5", 99, 90, 2, "A small bundle of clean timber."),
        ResourceDefinition("stone", "River stone", "natural", "\U0001faa8", 99, 120, 2, "Smooth stones for sturdy builds."),
        ResourceDefinition("herb", "Garden herb", "natural", "\U0001f33f", 99, 60, 3, "Fragrant herbs from a garden pot."),
        ResourceDefinition("fabric", "Recycled fabric", "household", "\U0001f9f5", 99, 150, 2, "Clean offcuts saved from household projects."),
        ResourceDefinition("wire", "Copper wire", "workshop", "\U0001f50c", 99, 180, 1, "A short length of insulated copper wire."),
        ResourceDefinition("crystal", "Sun crystal", "workshop", "\U0001f48e", 50, 240, 1, "A bright decorative crystal."),
        ResourceDefinition("clay", "Pottery clay", "household", "\U0001f9f1", 99, 120, 2, "Soft clay ready for shaping."),
    )
}

CRAFTING_STATIONS = ("workbench", "decorative workshop")

RECIPES: dict[str, RecipeDefinition] = {
    recipe.id: recipe
    for recipe in (
        RecipeDefinition(
            "woven-rug",
            "Woven rug",
            "workbench",
            {"resource-wood": 2, "resource-fabric": 3},
            "rug",
            "Woven rug",
            1,
            8,
            {"min_resources_collected": 5},
            1.0,
            "Weave household offcuts into a soft floor rug.",
        ),
        RecipeDefinition(
            "garden-planter",
            "Garden planter",
            "decorative workshop",
            {"resource-wood": 3, "resource-clay": 2},
            "plant",
            "Potted plant",
            1,
            12,
            {"min_resources_collected": 8},
            1.0,
            "Shape clay and timber into a planted container.",
        ),
        RecipeDefinition(
            "studio-lamp",
            "Studio lamp",
            "decorative workshop",
            {"resource-wire": 2, "resource-crystal": 1},
            "lamp",
            "Studio lamp",
            1,
            15,
            {"min_items_crafted": 1},
            1.0,
            "Assemble a warm accent lamp for a work area.",
        ),
        RecipeDefinition(
            "workbench",
            "Workbench",
            "decorative workshop",
            {"resource-wood": 4, "resource-stone": 2},
            "workbench",
            "Workbench",
            1,
            20,
            {"min_level": 2},
            1.0,
            "Build a sturdy station for more advanced projects.",
        ),
        RecipeDefinition(
            "jewellery-display",
            "Jewellery display",
            "workbench",
            {"resource-crystal": 3, "resource-stone": 2, "resource-wire": 1},
            "display case",
            "Display case",
            1,
            25,
            {"min_items_crafted": 2, "min_level": 3},
            1.0,
            "Create a low-poly display case for treasured pieces.",
        ),
        RecipeDefinition(
            "outfit-mannequin",
            "Outfit mannequin",
            "decorative workshop",
            {"resource-fabric": 3, "resource-wood": 2},
            "outfit mannequin",
            "Outfit mannequin",
            1,
            18,
            {"min_saved_looks": 1},
            1.0,
            "Craft a mannequin to display one of your saved complete looks.",
        ),
        RecipeDefinition(
            "atelier-pedestal",
            "Atelier pedestal",
            "workbench",
            {"resource-crystal": 2, "resource-wire": 2},
            "atelier pedestal",
            "Atelier pedestal",
            1,
            20,
            {"min_velaris_meshes": 1},
            1.0,
            "Build an illuminated pedestal to showcase VELARIS 3D jewellery.",
        ),
        RecipeDefinition(
            "atrium-planter",
            "Scented atrium planter",
            "decorative workshop",
            {"resource-clay": 3, "resource-herb": 3},
            "atrium planter",
            "Scented atrium planter",
            1,
            14,
            {"min_resources_collected": 6},
            1.0,
            "Shape a fragrant botanical planter that boosts Room Harmony.",
        ),
        RecipeDefinition(
            "framed-memory",
            "Framed memory",
            "decorative workshop",
            {"resource-wood": 2},
            "framed memory",
            "Framed memory",
            1,
            10,
            {"min_captures": 1},
            1.0,
            "Craft a wall frame to display one of your Gallery captures.",
        ),
        RecipeDefinition(
            "luna-dock",
            "Luna charging dock",
            "workbench",
            {"resource-wire": 2, "resource-stone": 2},
            "luna dock",
            "Luna dock",
            1,
            15,
            {"min_level": 2},
            1.0,
            "Assemble a cozy resting and charging perch for Luna.",
        ),
    )
}

ITEM_CATALOG: dict[str, ItemDefinition] = {
    **{
        f"resource-{resource.id}": ItemDefinition(
            f"resource-{resource.id}",
            resource.name,
            resource.icon,
            "materials",
            False,
            "gathered",
        )
        for resource in RESOURCES.values()
    },
    "rug": ItemDefinition("rug", "Woven rug", "\U0001f7e5", "decoration", True, "crafted"),
    "plant": ItemDefinition("plant", "Potted plant", "\U0001fab4", "plants", True, "crafted"),
    "lamp": ItemDefinition("lamp", "Studio lamp", "\U0001f4a1", "lighting", True, "crafted"),
    "workbench": ItemDefinition("workbench", "Workbench", "\U0001f6e0\ufe0f", "furniture", True, "crafted"),
    "display case": ItemDefinition("display case", "Display case", "\U0001f48e", "furniture", True, "crafted"),
    "outfit mannequin": ItemDefinition("outfit mannequin", "Outfit mannequin", "\U0001f457", "decoration", True, "crafted"),
    "atelier pedestal": ItemDefinition("atelier pedestal", "Atelier pedestal", "\U0001f48d", "decoration", True, "crafted"),
    "atrium planter": ItemDefinition("atrium planter", "Scented atrium planter", "\U0001f33f", "plants", True, "crafted"),
    "framed memory": ItemDefinition("framed memory", "Framed memory", "\U0001f5bc\ufe0f", "decoration", True, "crafted"),
    "luna dock": ItemDefinition("luna dock", "Luna dock", "\U0001f50b", "furniture", True, "crafted"),
}


def validate_catalogs() -> None:
    if len(RESOURCES) != len({resource.name for resource in RESOURCES.values()}):
        raise RuntimeError("resource names must be unique")
    if len(RECIPES) != len({recipe.name for recipe in RECIPES.values()}):
        raise RuntimeError("recipe names must be unique")
    for recipe in RECIPES.values():
        if recipe.station not in CRAFTING_STATIONS:
            raise RuntimeError(f"unknown crafting station for {recipe.id}")
        if recipe.output_quantity < 1 or recipe.duration_seconds < 1:
            raise RuntimeError(f"invalid output or duration for {recipe.id}")
        if recipe.output_item_id not in ITEM_CATALOG:
            raise RuntimeError(f"unknown output item for {recipe.id}")
        if not recipe.inputs or any(qty < 1 for qty in recipe.inputs.values()):
            raise RuntimeError(f"invalid inputs for {recipe.id}")
        for item_id in recipe.inputs:
            if item_id not in ITEM_CATALOG:
                raise RuntimeError(f"unknown input item {item_id} for {recipe.id}")


validate_catalogs()


def resource_item_id(resource_id: str) -> str:
    return f"resource-{resource_id}"


def level_for_xp(xp: int) -> int:
    return 1 + max(0, int(xp)) // 25


def is_unlocked(recipe: RecipeDefinition, progression: dict[str, Any]) -> bool:
    discovered = set(progression.get("recipes_discovered") or [])
    if recipe.id in discovered:
        return True
    for key, required in recipe.unlock.items():
        actual_key = key.removeprefix("min_")
        if int(progression.get(actual_key, 0)) < int(required):
            return False
    return True


def unlocked_recipe_ids(progression: dict[str, Any]) -> list[str]:
    return [recipe.id for recipe in RECIPES.values() if is_unlocked(recipe, progression)]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
