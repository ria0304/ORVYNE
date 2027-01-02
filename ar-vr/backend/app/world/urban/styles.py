"""Deterministic architectural identity and interior layout for city buildings."""
from __future__ import annotations

import hashlib
from typing import Any, Dict

STYLES = (
    ("brick_townhouse", "red_brick", "slate"),
    ("art_deco", "cream_stone", "copper"),
    ("glass_modern", "glass_steel", "flat_green"),
    ("garden_cottage", "timber_render", "clay_tile"),
    ("warehouse", "dark_brick", "sawtooth"),
)
ROOMS = {
    "residential": ("lobby", "apartment", "apartment"),
    "commercial": ("shop_floor", "stockroom", "office"),
    "mixed": ("shop_floor", "apartment", "apartment"),
    "industrial": ("workshop", "storage", "office"),
    "cultural": ("gallery", "auditorium", "archive"),
    "civic": ("reception", "service_desk", "office"),
    "recreational": ("activity_hall", "changing_room", "cafe"),
}


def building_style(building_id: str, district_id: str, building_type: str, level: int) -> Dict[str, Any]:
    # Seeded by district so neighbours share an identity; some buildings vary.
    digest = hashlib.sha256(f"{district_id}".encode()).digest()[0]
    own = hashlib.sha256(building_id.encode()).digest()[0]
    index = digest % len(STYLES) if own % 4 else own % len(STYLES)
    name, facade, roof = STYLES[index]
    rooms = ROOMS.get(building_type, ROOMS["civic"])
    return {
        "style": name, "facade": facade, "roof": roof,
        "interior": [
            {"floor": floor, "room": rooms[min(floor, len(rooms) - 1)]}
            for floor in range(max(1, min(6, int(level) + 1)))
        ],
    }
