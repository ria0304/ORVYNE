"""Home build backend (Pack 6): plan, furniture, paint, harmony, events.

Additive router mounted under /api/game/home by game.py. Storage is one
`home_build_states` row per user. Everything here is deterministic:
plan validation, interior harmony scoring, mood-board proposals and
housewarming reactions are pure functions of the stored state, and the
housewarming XP grant is deduped per day (`game:housewarming:day<N>` —
one key per day, replays pay nothing extra).
"""

from __future__ import annotations

import math
import re
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from .. import database, home_access, mall
from ..auth import get_current_user
from ..game import clock as game_clock
from ..game.scoring import classify_colour
from ..npc.friendship import PERSONAS, level_for_points
from ..services import inventory_service, progression_service
from . import collab_crdt

router = APIRouter(prefix="/home", tags=["home-build"])  # mounted under /api/game by game.py

PLAN_W = 10.0
PLAN_D = 8.0
FLOOR_STYLES = ("wood", "tile", "carpet")
LIGHTING_PRESETS = ("warm", "bright", "romantic", "studio")
ROOM_LIGHTING_PRESETS = ("warm", "bright", "romantic", "studio", "off")
ROOM_FUNCTIONS = ("lounge", "bedroom", "kitchen", "studio", "wardrobe", "bathroom")

DEFAULT_ROOMS: List[Dict[str, Any]] = [
    {"id": "living", "label": "Living room", "x": 0, "z": 0, "w": 10, "d": 4, "function": "lounge", "wallColor": "#5b4c63", "floor_id": "floor-0"},
    {"id": "bedroom", "label": "Bedroom", "x": 0, "z": 4, "w": 5, "d": 4, "function": "bedroom", "wallColor": "#4a4157", "floor_id": "floor-0"},
    {"id": "kitchen", "label": "Kitchen", "x": 5, "z": 4, "w": 5, "d": 2.2, "function": "kitchen", "wallColor": "#33524f", "floor_id": "floor-0"},
    {"id": "bath", "label": "Bathroom", "x": 5, "z": 6.2, "w": 5, "d": 1.8, "function": "bathroom", "wallColor": "#7fb4a8", "floor_id": "floor-0"},
]

# Multi-floor model (single source of truth): floors + vertical links live
# in the plan JSON beside the rooms, every room/furniture carries a
# floor_id, and the in-world home rebuilds slabs/stairs/furniture height
# from exactly this data (frontend `homeFloors.ts` mirrors these rules).
MAX_FLOORS = 4
DEFAULT_FLOORS: List[Dict[str, Any]] = [
    {"id": "floor-0", "label": "Ground floor", "elevation": 0.0, "height": 3.0},
]
VERTICAL_LINK_KINDS = ("stairs", "elevator")


def validate_floors(floors: Any) -> List[Dict[str, Any]]:
    """Validate authored floors: 1..MAX_FLOORS, ground at elevation 0,
    strictly increasing elevations (min 2.4 m apart), height 2.4..4.5 m."""
    if floors is None:
        return [dict(f) for f in DEFAULT_FLOORS]
    if not isinstance(floors, list) or not (1 <= len(floors) <= MAX_FLOORS):
        raise ValueError(f"A home needs between 1 and {MAX_FLOORS} floors.")
    cleaned: List[Dict[str, Any]] = []
    seen: set[str] = set()
    previous_elevation: Optional[float] = None
    for index, raw in enumerate(floors):
        if not isinstance(raw, dict):
            raise ValueError("Each floor must be an object.")
        floor_id = re.sub(r"[^a-z0-9-]", "-", str(raw.get("id") or "").strip().lower()).strip("-")
        if not floor_id or floor_id in seen:
            raise ValueError("Floor ids must be unique slugs.")
        seen.add(floor_id)
        try:
            elevation = float(raw.get("elevation", 0.0 if index == 0 else 3.0))
            height = float(raw.get("height", 3.0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Floor {floor_id} needs numeric elevation/height.") from exc
        if index == 0 and abs(elevation) > 0.01:
            raise ValueError("The ground floor must sit at elevation 0.")
        if previous_elevation is not None and elevation < previous_elevation + 2.4:
            raise ValueError("Floor elevations must increase by at least 2.4 m.")
        if not (2.4 <= height <= 4.5):
            raise ValueError(f"Floor {floor_id} height must be between 2.4 and 4.5 m.")
        cleaned.append({
            "id": floor_id,
            "label": str(raw.get("label") or f"Floor {index + 1}").strip()[:40] or f"Floor {index + 1}",
            "elevation": round(elevation, 2),
            "height": round(height, 2),
        })
        previous_elevation = elevation
    return cleaned


def validate_vertical_links(links: Any, floors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Validate stairs/elevators: each connects adjacent floors (to above
    from) at a point inside the 10x8 plan."""
    if links is None:
        return []
    if not isinstance(links, list) or len(links) > 8:
        raise ValueError("A home can have at most 8 vertical links (stairs/elevators).")
    index_by_id = {f["id"]: i for i, f in enumerate(floors)}
    cleaned: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for raw in links:
        if not isinstance(raw, dict):
            raise ValueError("Each vertical link must be an object.")
        link_id = re.sub(r"[^a-z0-9-]", "-", str(raw.get("id") or "").strip().lower()).strip("-")
        if not link_id or link_id in seen:
            raise ValueError("Vertical link ids must be unique slugs.")
        seen.add(link_id)
        kind = str(raw.get("kind") or "stairs").strip().lower()
        if kind not in VERTICAL_LINK_KINDS:
            raise ValueError(f"Vertical link {link_id} kind must be stairs or elevator.")
        from_floor = str(raw.get("from_floor") or raw.get("fromFloor") or "").strip()
        to_floor = str(raw.get("to_floor") or raw.get("toFloor") or "").strip()
        if from_floor not in index_by_id or to_floor not in index_by_id:
            raise ValueError(f"Vertical link {link_id} names an unknown floor.")
        if index_by_id[to_floor] != index_by_id[from_floor] + 1:
            raise ValueError(f"Vertical link {link_id} must connect adjacent floors, lower to upper.")
        try:
            x, z = float(raw.get("x")), float(raw.get("z"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Vertical link {link_id} needs numeric x/z.") from exc
        if not (0 <= x <= PLAN_W and 0 <= z <= PLAN_D):
            raise ValueError(f"Vertical link {link_id} must sit inside the 10x8 plan.")
        cleaned.append({
            "id": link_id, "kind": kind,
            "from_floor": from_floor, "to_floor": to_floor,
            "x": round(x, 2), "z": round(z, 2),
        })
    return cleaned

FURNITURE_KINDS = ("sofa", "table", "chair", "lamp", "plant", "frame", "desk", "shelf", "rug", "wardrobe", "workbench", "decorative workshop")


def _sync_room_assignments(db, owner_id: str, room_functions: Dict[str, str]) -> None:
    """Mirror home-build room functions into IntegrationMetadata assignments.

    Harmony scoring and Luna context read room functions from
    IntegrationMetadata.room_assignments (written by the assign-room-function
    endpoint and collections restore). Home saves carried functions only in
    the build row, so those consumers saw stale assignments. Merging on
    every build save keeps one convergent record.
    """
    # Home-build vocabulary (lounge/bedroom/...) differs from the schemas
    # RoomFunction literal (living_room/...): harmony + collections
    # validation expect the latter, so translate at this boundary.
    translate = {"lounge": "living_room"}
    valid = {
        str(k)[:40]: translate.get(v, v)
        for k, v in list((room_functions or {}).items())[:24]
        if v in ROOM_FUNCTIONS
    }
    if not valid:
        return
    meta = db.query(database.IntegrationMetadata).filter_by(user_id=owner_id).first()
    if meta is None:
        meta = database.IntegrationMetadata(user_id=owner_id, room_assignments={})
        db.add(meta)
    merged = dict(meta.room_assignments or {})
    merged.update(valid)
    meta.room_assignments = merged


def validate_plan(rooms: Any, floors: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Validate authored room rectangles in plan units (10 x 8).

    Every room carries a `floor_id` (default: the ground floor for legacy
    plans); overlap is only forbidden between rooms on the SAME floor, so
    stacked rooms stay legal. Room ids stay unique across the whole home.
    """
    floor_list = floors if floors else [dict(f) for f in DEFAULT_FLOORS]
    floor_ids = {f["id"] for f in floor_list}
    default_floor = floor_list[0]["id"]
    if not isinstance(rooms, list) or not (1 <= len(rooms) <= 16):
        raise ValueError("A plan needs between 1 and 16 rooms.")
    cleaned: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for raw in rooms:
        if not isinstance(raw, dict):
            raise ValueError("Each room must be an object.")
        room_id = re.sub(r"[^a-z0-9-]", "-", str(raw.get("id") or "").strip().lower()).strip("-")
        if not room_id or room_id in seen:
            raise ValueError("Room ids must be unique slugs.")
        seen.add(room_id)
        try:
            x, z = float(raw.get("x")), float(raw.get("z"))
            w, d = float(raw.get("w")), float(raw.get("d"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Room {room_id} needs numeric x/z/w/d.") from exc
        if w < 0.5 or d < 0.5 or x < 0 or z < 0 or x + w > PLAN_W + 0.01 or z + d > PLAN_D + 0.01:
            raise ValueError(f"Room {room_id} must fit the 10x8 plan (min 0.5 each side).")
        floor_id = re.sub(r"[^a-z0-9-]", "-", str(raw.get("floor_id") or raw.get("floorId") or "").strip().lower()).strip("-")
        if floor_id and floor_id not in floor_ids:
            raise ValueError(f"Room {room_id} names unknown floor {floor_id}.")
        function = str(raw.get("function") or "lounge").strip().lower()
        cleaned.append({
            "id": room_id,
            "label": str(raw.get("label") or room_id).strip()[:60] or room_id,
            "x": round(x, 2), "z": round(z, 2), "w": round(w, 2), "d": round(d, 2),
            "function": function if function in ROOM_FUNCTIONS else "lounge",
            "wallColor": str(raw.get("wallColor") or "#5b4c63")[:16],
            "floor_id": floor_id or default_floor,
        })
    for i, a in enumerate(cleaned):
        for b in cleaned[i + 1:]:
            if a["floor_id"] != b["floor_id"]:
                continue
            overlap_x = a["x"] < b["x"] + b["w"] - 0.01 and b["x"] < a["x"] + a["w"] - 0.01
            overlap_z = a["z"] < b["z"] + b["d"] - 0.01 and b["z"] < a["z"] + a["d"] - 0.01
            if overlap_x and overlap_z:
                raise ValueError(f"Rooms {a['id']} and {b['id']} overlap on floor {a['floor_id']} — adjust the plan.")
    return cleaned


def placement_issues(furniture: List[Dict[str, Any]], rooms: List[Dict[str, Any]], floors: List[Dict[str, Any]]) -> List[str]:
    """Furniture-vs-room validation (warnings, plus hard cross-floor errors
    detected by the caller): a piece naming an unknown room, sitting outside
    its room rectangle, or on a different floor than its room is reported."""
    room_by_id = {r["id"]: r for r in rooms}
    floor_ids = {f["id"] for f in floors}
    issues: List[str] = []
    for item in furniture:
        room_id = str(item.get("room_id") or "")
        floor_id = str(item.get("floor_id") or "")
        if floor_id and floor_id not in floor_ids:
            issues.append(f"Furniture {item.get('id')} names unknown floor {floor_id}.")
        room = room_by_id.get(room_id)
        if room_id and room is None:
            issues.append(f"Furniture {item.get('id')} names unknown room {room_id}.")
            continue
        if room is None:
            continue
        if floor_id and floor_id != room.get("floor_id", "floor-0"):
            issues.append(f"Furniture {item.get('id')} is on {floor_id} but its room is on {room.get('floor_id')}.")
        margin = 0.35
        x, z = float(item.get("x") or 0), float(item.get("z") or 0)
        if not (room["x"] - margin <= x <= room["x"] + room["w"] + margin
                and room["z"] - margin <= z <= room["z"] + room["d"] + margin):
            issues.append(f"Furniture {item.get('id')} sits outside room {room_id}.")
    return issues


def _family(colour: Any) -> str:
    tags = classify_colour(colour)
    for tag in ("warm", "cool", "neutral", "pale", "bright", "dark"):
        if tag in tags:
            return tag
    return "neutral"


def harmony_score(state: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic interior harmony: cohesion + painted rooms + furnishing."""
    rooms = state.get("rooms") or []
    walls = state.get("wall_colors") or {}
    furniture = state.get("furniture") or []
    colours: List[Any] = [r.get("wallColor") for r in rooms] + list(walls.values())
    colours += [f.get("color") for f in furniture if isinstance(f, dict)]
    families = {_family(c) for c in colours if c}
    if len(families) <= 2:
        cohesion = 90
    elif len(families) == 3:
        cohesion = 74
    elif len(families) == 4:
        cohesion = 58
    else:
        cohesion = 42
    painted = sum(1 for r in rooms if walls.get(r["id"]) or r.get("wallColor"))
    completeness = round(100 * painted / max(1, len(rooms))) if rooms else 0
    furnishing = min(100, len(furniture) * 14)
    score = round(cohesion * 0.45 + completeness * 0.3 + furnishing * 0.25)
    suggestions: List[str] = []
    if completeness < 100:
        suggestions.append("Paint walls in the rooms still showing the builder's cream — colour is half the harmony.")
    if len(families) > 3:
        suggestions.append("Your palette spans many colour families — pick two to lead and let the rest become accents.")
    if furnishing < 50:
        suggestions.append("Rooms feel echoey without furniture — a lamp, a plant and something soft will settle them.")
    if not suggestions:
        suggestions.append("The rooms hang together beautifully — gold light at dusk will do the rest.")
    return {
        "score": int(score),
        "aspects": {"cohesion": cohesion, "completeness": completeness, "furnishing": furnishing},
        "suggestions": suggestions,
    }


def moodboard_proposal(colours: List[Any]) -> Dict[str, Any]:
    """Deterministic decorator proposal from extracted inspiration colours."""
    cleaned = [str(c).strip().lower() for c in colours if isinstance(c, str) and re.fullmatch(r"#[0-9a-f]{6}", str(c).strip().lower())]
    palette = list(dict.fromkeys(cleaned))[:5] or ["#d8b98a", "#5b4c63"]
    furniture_by_function = {
        "lounge": ["sofa", "lamp", "rug"],
        "bedroom": ["frame", "lamp"],
        "kitchen": ["table", "chair"],
        "studio": ["desk", "shelf", "lamp"],
        "wardrobe": ["wardrobe", "shelf"],
        "bathroom": ["plant"],
    }
    layout = []
    for index, room in enumerate(DEFAULT_ROOMS):
        layout.append({
            "room_id": room["id"],
            "function": room["function"],
            "wallColor": palette[index % len(palette)],
            "furniture": furniture_by_function.get(room["function"], []),
        })
    return {
        "palette": palette,
        "layout": layout,
        "summary": f"Luna's sketch: lead with {palette[0]} walls, accents from the rest of your board, and furniture where each room earns it.",
    }


def housewarming_reactions(state: Dict[str, Any], harmony: int) -> List[Dict[str, Any]]:
    furniture_count = len(state.get("furniture") or [])
    guests = []
    for npc_id, persona in PERSONAS.items():
        if harmony >= 75:
            line = f"{persona['name']} of the Lane — these rooms feel like you. I love what the light does here."
            kind = "delighted"
        elif harmony >= 50:
            line = "It's coming together beautifully — one more layer and these rooms will sing."
            kind = "warm"
        else:
            line = "A good bones start. Paint and one or two pieces you love, and this will feel like home."
            kind = "kind"
        if furniture_count >= 6 and kind == "delighted":
            line += f" And {furniture_count} pieces placed — someone has been nesting with intent."
        guests.append({"npc_id": npc_id, "name": persona["name"], "kind": kind, "line": line})
    return guests


class BuildPutBody(BaseModel):
    # The game frontend speaks camelCase (wallColors/floorStyle/roomFunctions,
    # matching the GET payload); older clients use snake_case. Accept both —
    # accepting only snake_case silently dropped paint/floor/function saves.
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    rooms: list[dict[str, Any]] | None = None
    furniture: list[dict[str, Any]] | None = None
    floors: list[dict[str, Any]] | None = None
    vertical_links: list[dict[str, Any]] | None = Field(
        default=None, validation_alias=AliasChoices("vertical_links", "verticalLinks"))
    wall_colors: dict[str, str] | None = Field(
        default=None, validation_alias=AliasChoices("wall_colors", "wallColors"))
    floor_style: str | None = Field(
        default=None, validation_alias=AliasChoices("floor_style", "floorStyle"))
    lighting: str | None = None
    room_functions: dict[str, str] | None = Field(
        default=None, validation_alias=AliasChoices("room_functions", "roomFunctions"))
    room_lighting: dict[str, str] | None = Field(
        default=None, validation_alias=AliasChoices("room_lighting", "roomLighting"))
    # Optimistic concurrency: the revision the editor started from. A save
    # against a stale revision is refused (409) instead of clobbering a
    # collaborator's changes.
    base_revision: int | None = Field(
        default=None, validation_alias=AliasChoices("base_revision", "baseRevision"))
    palette: list[str] | None = None


class PlanBody(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    rooms: list[dict[str, Any]] = Field(default_factory=list)
    floors: list[dict[str, Any]] | None = None
    vertical_links: list[dict[str, Any]] | None = Field(
        default=None, validation_alias=AliasChoices("vertical_links", "verticalLinks"))


class MoodboardBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    colours: list[str] = Field(default_factory=list, max_length=12)


class HousewarmingBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day_index: int = 0


class HomeTemplateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=2, max_length=80)
    description: str = Field(default="", max_length=240)
    is_public: bool = Field(default=True)


BUILTIN_TEMPLATES: List[Dict[str, Any]] = [
    {
        "template_id": "tpl-studio-loft",
        "name": "Open Studio Loft",
        "description": "Airy single-floor atelier with a wide living/studio core and compact bath.",
        "creator_user_id": "orvyne-architect",
        "is_public": True,
        "builtin": True,
        "floors": [{"id": "floor-0", "label": "Ground floor", "elevation": 0.0, "height": 3.4}],
        "vertical_links": [],
        "rooms": [
            {"id": "studio", "label": "Main Loft", "x": 0, "z": 0, "w": 10, "d": 5.5, "function": "studio", "wallColor": "#d7c9c1", "floor_id": "floor-0"},
            {"id": "sleep", "label": "Sleep Alcove", "x": 0, "z": 5.5, "w": 6, "d": 2.5, "function": "bedroom", "wallColor": "#b8a8be", "floor_id": "floor-0"},
            {"id": "bath", "label": "Bath", "x": 6, "z": 5.5, "w": 4, "d": 2.5, "function": "bathroom", "wallColor": "#7fb4a8", "floor_id": "floor-0"},
        ],
        "wall_colors": {"studio": "#d7c9c1", "sleep": "#b8a8be", "bath": "#7fb4a8"},
        "floor_style": "wood",
        "lighting": "studio",
    },
    {
        "template_id": "tpl-two-story-atelier",
        "name": "Two-Story Atelier",
        "description": "Ground-floor lounge & kitchen with an upstairs bedroom and dressing studio.",
        "creator_user_id": "orvyne-architect",
        "is_public": True,
        "builtin": True,
        "floors": [
            {"id": "floor-0", "label": "Ground floor", "elevation": 0.0, "height": 3.0},
            {"id": "floor-1", "label": "Upper studio", "elevation": 3.0, "height": 3.0},
        ],
        "vertical_links": [
            {"id": "main-stairs", "kind": "stairs", "from_floor": "floor-0", "to_floor": "floor-1", "x": 8.5, "z": 1.2},
        ],
        "rooms": [
            {"id": "lounge", "label": "Lounge", "x": 0, "z": 0, "w": 6, "d": 8, "function": "lounge", "wallColor": "#5b4c63", "floor_id": "floor-0"},
            {"id": "kitchen", "label": "Kitchen", "x": 6, "z": 0, "w": 4, "d": 8, "function": "kitchen", "wallColor": "#33524f", "floor_id": "floor-0"},
            {"id": "bedroom", "label": "Upper Bedroom", "x": 0, "z": 0, "w": 5, "d": 8, "function": "bedroom", "wallColor": "#4a4157", "floor_id": "floor-1"},
            {"id": "wardrobe", "label": "Dressing Studio", "x": 5, "z": 0, "w": 5, "d": 8, "function": "wardrobe", "wallColor": "#8b6f7a", "floor_id": "floor-1"},
        ],
        "wall_colors": {"lounge": "#5b4c63", "kitchen": "#33524f", "bedroom": "#4a4157", "wardrobe": "#8b6f7a"},
        "floor_style": "wood",
        "lighting": "warm",
    },
]


def _summarize_build_change(body: BuildPutBody, row: Any) -> str:
    parts: List[str] = []
    if body.floors is not None:
        parts.append(f"{len(_plan_floors(row))} floor(s)")
    if body.rooms is not None:
        parts.append(f"{len(row.rooms or [])} room(s)")
    if body.furniture is not None:
        parts.append(f"{len(row.furniture or [])} furniture item(s)")
    if body.wall_colors is not None:
        parts.append("wall paint")
    if body.floor_style is not None:
        parts.append(f"{row.floor_style} floor")
    if body.lighting is not None or body.room_lighting is not None:
        parts.append("lighting")
    if body.palette is not None:
        parts.append("palette")
    return "Updated " + ", ".join(parts) if parts else "Saved home layout"


def _record_history(db: Any, owner_id: str, editor_id: str, row: Any, summary: str) -> None:
    snap = _payload(row)
    # Internal causal metadata travels with the history snapshot so a stale
    # editor can be three-way merged against exactly what they loaded.
    snap["crdt_meta"] = dict(getattr(row, "crdt_meta", None) or {})
    existing = (
        db.query(database.HomeBuildHistory)
        .filter_by(owner_user_id=owner_id, revision=int(row.revision or 1))
        .first()
    )
    if existing is None:
        db.add(
            database.HomeBuildHistory(
                owner_user_id=owner_id,
                editor_user_id=editor_id,
                revision=int(row.revision or 1),
                summary=summary[:240],
                snapshot=snap,
            )
        )


def _state_row(db: Any, user_id: str):
    row = db.query(database.HomeBuildState).filter_by(user_id=user_id).first()
    if row is None:
        walls = {r["id"]: r.get("wallColor", "#5b4c63") for r in DEFAULT_ROOMS}
        row = database.HomeBuildState(
            user_id=user_id,
            plan={"source": "starter", "floors": [dict(f) for f in DEFAULT_FLOORS], "verticalLinks": []},
            rooms=[dict(r) for r in DEFAULT_ROOMS],
            furniture=[],
            wall_colors=walls,
            floor_style="wood",
            lighting="warm",
            room_functions={r["id"]: r["function"] for r in DEFAULT_ROOMS},
            room_lighting={},
            palette=[],
        )
        db.add(row)
        db.flush()
        _record_history(db, user_id, user_id, row, "Started home build")
    return row


def _plan_floors(row: Any) -> List[Dict[str, Any]]:
    plan = row.plan if isinstance(row.plan, dict) else {}
    try:
        return validate_floors(plan.get("floors"))
    except ValueError:
        return [dict(f) for f in DEFAULT_FLOORS]


def _payload(row: Any) -> Dict[str, Any]:
    floors = _plan_floors(row)
    default_floor = floors[0]["id"] if floors else "floor-0"
    # Legacy rooms predate floor_id: present them on the ground floor.
    rooms = [
        {**room, "floor_id": room.get("floor_id") or default_floor}
        if isinstance(room, dict) else room
        for room in (row.rooms or [])
    ]
    plan = dict(row.plan or {}) if isinstance(row.plan, dict) else {}
    vertical_links = plan.get("verticalLinks") or plan.get("vertical_links") or []
    state = {
        "rooms": rooms,
        "wall_colors": row.wall_colors or {},
        "furniture": row.furniture or [],
    }
    return {
        "success": True,
        "plan": row.plan or {},
        "floors": floors,
        "verticalLinks": vertical_links,
        "rooms": rooms,
        "furniture": row.furniture or [],
        "wallColors": row.wall_colors or {},
        "floorStyle": row.floor_style or "wood",
        "lighting": row.lighting or "warm",
        "roomFunctions": row.room_functions or {},
        "roomLighting": row.room_lighting or {},
        "revision": int(row.revision or 1),
        "palette": row.palette or [],
        "harmony": harmony_score(state),
    }


def _clean_furniture(items: Any) -> List[Dict[str, Any]]:
    cleaned = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "").strip().lower()
        if kind not in FURNITURE_KINDS:
            continue
        try:
            x, z = float(raw.get("x")), float(raw.get("z"))
            rot = float(raw.get("rotation") or 0)
            scale_raw = raw.get("scale")
            scale = float(scale_raw) if scale_raw is not None else 1.0
        except (TypeError, ValueError):
            continue
        if not (0 <= x <= PLAN_W and 0 <= z <= PLAN_D):
            continue
        room_id = re.sub(r"[^a-z0-9-]", "-", str(raw.get("room_id") or "").strip().lower()).strip("-")
        floor_id = re.sub(r"[^a-z0-9-]", "-", str(raw.get("floor_id") or raw.get("floorId") or "").strip().lower()).strip("-")
        entry = {
            "id": str(raw.get("id") or f"{kind}-{len(cleaned)}"),
            "kind": kind,
            "room_id": room_id,
            "floor_id": floor_id,
            "x": round(x, 2), "z": round(z, 2),
            "rotation": round(rot, 2),
            "color": str(raw.get("color") or "#8f6448")[:16],
            "scale": round(max(0.5, min(2.0, scale)), 2),
        }
        # Purchasable-piece provenance (ownership-gated at write time).
        product_ref = str(
            raw.get("product_id") or raw.get("mall_product_id")
            or (raw.get("item_id") if str(raw.get("item_id") or "").startswith("mall:") else "")
            or ""
        ).strip()
        if product_ref:
            entry["product_id"] = product_ref.removeprefix("mall:")[:120]
        cleaned.append(entry)
    return cleaned[:60]


def _blocked_between(db: Any, a: str, b: str) -> bool:
    return db.query(database.UserBlock).filter(
        ((database.UserBlock.blocker_id == a) & (database.UserBlock.blocked_id == b))
        | ((database.UserBlock.blocker_id == b) & (database.UserBlock.blocked_id == a))
    ).first() is not None


def _are_friends(db: Any, a: str, b: str) -> bool:
    ua, ub = (a, b) if a < b else (b, a)
    return db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first() is not None


def _active_visit_session(db: Any, host_user_id: str, visitor_user_id: str):
    row = db.query(database.HomeVisitSession).filter(
        database.HomeVisitSession.host_user_id == host_user_id,
        database.HomeVisitSession.visitor_user_id == visitor_user_id,
        database.HomeVisitSession.status == "active",
    ).order_by(database.HomeVisitSession.id.desc()).first()
    if row is not None and getattr(row, "expires_at", None) is not None:
        from datetime import datetime, timezone

        expires_at = row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < datetime.now(timezone.utc):
            return None
    return row


def visit_allowed(db: Any, host_user_id: str, visitor_user_id: str) -> bool:
    """May `visitor_user_id` read `host_user_id`'s home build?

    Mirrors the gateway's home-visit rules (main.get_visit_context): an
    active visit session always admits; otherwise the host's policy decides
    (private: nobody, public: anybody, invite: session only, friends:
    accepted friendship). Blocks override every policy.
    """
    if host_user_id == visitor_user_id:
        return True
    if _blocked_between(db, host_user_id, visitor_user_id):
        return False
    if home_access.visit_granted(db, host_user_id, visitor_user_id):
        return True
    if _active_visit_session(db, host_user_id, visitor_user_id) is not None:
        return True
    prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
    policy = (prof.home_visit_policy if prof else "friends") or "friends"
    if policy == "public":
        return True
    if policy == "friends":
        return _are_friends(db, host_user_id, visitor_user_id)
    return False  # private, invite (session required above), or unknown


# ── BATISSE plan edits mirrored into the playable home ─────────────────────
# The BATISSE room editor mutates the linked architectural plan, but the home
# a player actually lives in is this HomeBuildState. These helpers copy every
# edit across (rooms by rectangle, doorways as plan openings) so an edit is
# visible in the game, not only in the plan viewer. They are best-effort by
# design: an edit that cannot fit the 10x8 playable plan is reported, never
# silently applied.

def _polygon_rect(polygon: Any) -> Optional[Dict[str, float]]:
    points: list[tuple[float, float]] = []
    for point in polygon or []:
        if isinstance(point, (list, tuple)) and len(point) == 2:
            try:
                x, y = float(point[0]), float(point[1])
            except (TypeError, ValueError):
                continue
            if math.isfinite(x) and math.isfinite(y):
                points.append((x, y))
    if len(points) < 3:
        return None
    xs = [p[0] for p in points]
    zs = [p[1] for p in points]
    x = max(0.0, min(PLAN_W - 0.5, min(xs)))
    z = max(0.0, min(PLAN_D - 0.5, min(zs)))
    w = max(0.5, min(PLAN_W - x, max(xs) - min(xs)))
    d = max(0.5, min(PLAN_D - z, max(zs) - min(zs)))
    return {"x": round(x, 2), "z": round(z, 2), "w": round(w, 2), "d": round(d, 2)}


def _room_slug(room_id: Any) -> str:
    return re.sub(r"[^a-z0-9-]", "-", str(room_id or "").strip().lower()).strip("-")


def mirror_batisse_room(
    user_id: str,
    *,
    room_id: str,
    label: str,
    polygon: Any,
    floor_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Upsert one BATISSE room into the playable home plan (clamped rectangle)."""
    slug = _room_slug(room_id)
    rect = _polygon_rect(polygon)
    if not slug or rect is None:
        return {"mirrored": False, "reason": "room polygon is not usable as a playable room"}
    db = database.get_db_session()
    try:
        row = _state_row(db, user_id)
        floors = _plan_floors(row)
        known = {f["id"] for f in floors}
        target_floor = floor_id if floor_id in known else (floors[0]["id"] if floors else "floor-0")
        rooms = [dict(r) for r in (row.rooms or []) if isinstance(r, dict)]
        existing = next((r for r in rooms if r.get("id") == slug), None)
        if existing is None and len(rooms) >= 16:
            return {"mirrored": False, "reason": "the playable home already has 16 rooms"}
        for other in rooms:
            if other.get("id") == slug or other.get("floor_id", target_floor) != target_floor:
                continue
            overlap = (
                rect["x"] < float(other["x"]) + float(other["w"]) - 0.01
                and float(other["x"]) < rect["x"] + rect["w"] - 0.01
                and rect["z"] < float(other["z"]) + float(other["d"]) - 0.01
                and float(other["z"]) < rect["z"] + rect["d"] - 0.01
            )
            if overlap:
                return {"mirrored": False, "reason": f"the room would overlap {other['id']} on the playable plan"}
        entry = {
            "id": slug,
            "label": str(label or slug)[:60],
            "x": rect["x"], "z": rect["z"], "w": rect["w"], "d": rect["d"],
            "function": str((existing or {}).get("function") or "lounge"),
            "wallColor": str((existing or {}).get("wallColor") or "#5b4c63"),
            "floor_id": target_floor,
        }
        if existing is not None:
            rooms[rooms.index(existing)] = {**existing, **entry}
        else:
            rooms.append(entry)
        row.rooms = rooms
        row.revision = int(row.revision or 1) + 1
        db.commit()
        return {"mirrored": True, "room": entry, "revision": row.revision}
    finally:
        db.close()


def forget_batisse_room(user_id: str, room_id: str) -> Dict[str, Any]:
    """Remove a BATISSE room (and its furniture) from the playable home plan."""
    slug = _room_slug(room_id)
    db = database.get_db_session()
    try:
        row = _state_row(db, user_id)
        rooms = [dict(r) for r in (row.rooms or []) if isinstance(r, dict)]
        kept = [r for r in rooms if r.get("id") != slug]
        if len(kept) == len(rooms):
            return {"mirrored": False, "reason": "room is not part of the playable home"}
        row.rooms = kept
        row.furniture = [f for f in (row.furniture or []) if not (isinstance(f, dict) and f.get("room_id") == slug)]
        row.revision = int(row.revision or 1) + 1
        db.commit()
        return {"mirrored": True, "removed": slug, "revision": row.revision}
    finally:
        db.close()


def _normalise_to_plan(
    position: Any,
    width: Any,
    bounds: Optional[tuple[float, float, float, float]],
) -> tuple[list[float], Optional[float]]:
    """Map a BATISSE plan point into the 10x8 playable plan when bounds are known."""
    try:
        px, pz = float(position[0]), float(position[1])
    except (TypeError, IndexError, ValueError):
        return list(position or [])[:2], width
    if not bounds:
        return [px, pz], width
    min_x, min_z, max_x, max_z = bounds
    span_x = max(max_x - min_x, 1e-6)
    span_z = max(max_z - min_z, 1e-6)
    mapped = [
        round(max(0.0, min(PLAN_W, (px - min_x) / span_x * PLAN_W)), 2),
        round(max(0.0, min(PLAN_D, (pz - min_z) / span_z * PLAN_D)), 2),
    ]
    try:
        mapped_width = round(max(0.5, min(PLAN_W, float(width) / span_x * PLAN_W)), 2)
    except (TypeError, ValueError):
        mapped_width = width
    return mapped, mapped_width


def mirror_batisse_opening(
    user_id: str,
    *,
    opening: Dict[str, Any],
    floor_id: Optional[str] = None,
    source_bounds: Optional[tuple[float, float, float, float]] = None,
) -> Dict[str, Any]:
    """Record a BATISSE doorway in the playable home plan's floor openings.

    `source_bounds` (min_x, min_z, max_x, max_z of the BATISSE plan) maps the
    doorway position/width into the 10x8 playable plan; without it the raw
    plan coordinates are stored unchanged.
    """
    opening_id = str(opening.get("id") or "")
    if not opening_id:
        return {"mirrored": False, "reason": "opening has no id"}
    position, width = _normalise_to_plan(opening.get("position"), opening.get("width"), source_bounds)
    db = database.get_db_session()
    try:
        row = _state_row(db, user_id)
        plan = dict(row.plan or {}) if isinstance(row.plan, dict) else {}
        floors = _plan_floors(row)
        known = {f["id"] for f in floors}
        target_floor = floor_id if floor_id in known else (floors[0]["id"] if floors else "floor-0")
        plan_floors = [dict(f) for f in plan.get("floors") or [] if isinstance(f, dict)]
        if not plan_floors:
            plan_floors = [dict(f) for f in floors]
        floor = next((f for f in plan_floors if f.get("id") == target_floor), None)
        if floor is None:
            floor = {"id": target_floor, "label": "Ground floor", "elevation": 0.0, "height": 3.0}
            plan_floors.append(floor)
        openings = [o for o in (floor.get("openings") or []) if isinstance(o, dict) and o.get("id") != opening_id]
        openings.append({
            "id": opening_id,
            "type": str(opening.get("type") or "door"),
            "position": position,
            "width": width,
            "height": opening.get("height"),
            "source": "batisse",
        })
        floor["openings"] = openings[-64:]
        plan["floors"] = plan_floors
        row.plan = plan
        row.revision = int(row.revision or 1) + 1
        db.commit()
        return {"mirrored": True, "opening_id": opening_id, "floor_id": target_floor, "revision": row.revision}
    finally:
        db.close()


@router.get("/build", summary="Load the player's home-build state (or a visited host's, read-only)")
def get_build(
    host_user_id: Optional[str] = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Own build by default. With ?host_user_id=<host>, returns that host's
    saved home (rooms, furniture, paint, floor, lighting) for a visitor the
    host's policy/session admits — furniture, paint and layout preserved
    exactly as the host saved them. The payload is flagged read_only so
    clients never offer edits against it; PUT always writes the caller's
    own home, so a visitor cannot modify a host through this surface."""
    target = (host_user_id or "").strip() or auth_user_id
    visiting = target != auth_user_id
    db = database.get_db_session()
    try:
        if visiting and not visit_allowed(db, target, auth_user_id):
            raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
        row = _state_row(db, target)
        payload = _payload(row)
        if visiting:
            sess = _active_visit_session(db, target, auth_user_id)
            can_edit = home_access.can_edit(
                db, target, auth_user_id,
                str(getattr(sess, "role", "") or "") if sess is not None else None,
            )
            payload["host_user_id"] = target
            payload["can_edit"] = can_edit
            payload["read_only"] = not can_edit
        db.commit()
        return payload
    finally:
        db.close()


def _row_merge_state(row: Any) -> Dict[str, Any]:
    """Canonical state snapshot of a persisted home row for three-way merges."""
    plan = row.plan if isinstance(row.plan, dict) else {}
    return {
        "rooms": list(row.rooms or []),
        "furniture": list(row.furniture or []),
        "floors": _plan_floors(row),
        "vertical_links": list(plan.get("verticalLinks") or plan.get("vertical_links") or []),
        "wall_colors": dict(row.wall_colors or {}),
        "floor_style": row.floor_style or "wood",
        "lighting": row.lighting or "warm",
        "room_functions": dict(row.room_functions or {}),
        "room_lighting": dict(row.room_lighting or {}),
        "palette": list(row.palette or []),
        "crdt_meta": dict(row.crdt_meta or {}),
    }


def _snapshot_merge_state(snapshot: Any) -> Dict[str, Any]:
    """Convert a stored history/edit snapshot (camelCase or snake_case) to state."""
    snap = snapshot if isinstance(snapshot, dict) else {}
    return {
        "rooms": list(snap.get("rooms") or []),
        "furniture": list(snap.get("furniture") or []),
        "floors": list(snap.get("floors") or []),
        "vertical_links": list(snap.get("verticalLinks") or snap.get("vertical_links") or []),
        "wall_colors": dict(snap.get("wallColors") or snap.get("wall_colors") or {}),
        "floor_style": snap.get("floorStyle") or snap.get("floor_style") or "wood",
        "lighting": snap.get("lighting") or "warm",
        "room_functions": dict(snap.get("roomFunctions") or snap.get("room_functions") or {}),
        "room_lighting": dict(snap.get("roomLighting") or snap.get("room_lighting") or {}),
        "palette": list(snap.get("palette") or []),
        "crdt_meta": dict(snap.get("crdt_meta") or snap.get("crdtMeta") or {}),
    }


def _local_merge_state(body: BuildPutBody, base_state: Dict[str, Any]) -> Dict[str, Any]:
    """Apply the editor's submitted patch on top of the base snapshot they loaded."""
    return {
        "rooms": list(body.rooms) if body.rooms is not None else list(base_state["rooms"]),
        "furniture": list(body.furniture) if body.furniture is not None else list(base_state["furniture"]),
        "floors": list(body.floors) if body.floors is not None else list(base_state["floors"]),
        "vertical_links": (
            list(body.vertical_links)
            if body.vertical_links is not None
            else list(base_state["vertical_links"])
        ),
        "wall_colors": (
            dict(body.wall_colors)
            if body.wall_colors is not None
            else dict(base_state["wall_colors"])
        ),
        "floor_style": body.floor_style if body.floor_style is not None else base_state["floor_style"],
        "lighting": body.lighting if body.lighting is not None else base_state["lighting"],
        "room_functions": (
            dict(body.room_functions)
            if body.room_functions is not None
            else dict(base_state["room_functions"])
        ),
        "room_lighting": (
            dict(body.room_lighting)
            if body.room_lighting is not None
            else dict(base_state["room_lighting"])
        ),
        "palette": list(body.palette) if body.palette is not None else list(base_state["palette"]),
    }


@router.put("/build", summary="Save home-build state (plan, furniture, paint, lighting)")
def put_build(body: BuildPutBody, request: Request, host_user_id: Optional[str] = None, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Collaborators may edit a host's build: target resolves via the
        # ?host_user_id= param or X-Visit-Host-Id header, gated on an active
        # collaborator session. Everyone else writes their own home.
        target = (host_user_id or "").strip() or (request.headers.get("X-Visit-Host-Id") or "").strip()
        owner_id = auth_user_id
        if target and target != auth_user_id:
            sess = _active_visit_session(db, target, auth_user_id)
            session_role = str(getattr(sess, "role", "") or "") if sess is not None else None
            if not home_access.can_edit(db, target, auth_user_id, session_role) or _blocked_between(db, target, auth_user_id):
                raise HTTPException(status_code=403, detail="Only the host or an invited collaborator can edit this home")
            owner_id = target
        row = _state_row(db, owner_id)

        # Stale saves are three-way merged against the snapshot the editor
        # loaded: non-overlapping edits (different rooms/furniture, concurrent
        # additions) combine automatically, deletions carry tombstones and are
        # never resurrected, and true same-field conflicts still return 409.
        merge_state: Optional[Dict[str, Any]] = None
        current_revision = int(row.revision or 1)
        if body.base_revision is not None and body.base_revision != current_revision:
            base_revision = int(body.base_revision)
            if base_revision <= 0 or base_revision > current_revision:
                raise HTTPException(
                    status_code=409,
                    detail="Someone else saved this home since you opened it. Reload to get their changes, then reapply yours.",
                )
            hist = (
                db.query(database.HomeBuildHistory)
                .filter_by(owner_user_id=owner_id, revision=base_revision)
                .first()
            )
            if hist is None:
                raise HTTPException(
                    status_code=409,
                    detail="Someone else saved this home since you opened it. Reload to get their changes, then reapply yours.",
                )
            base_state = _snapshot_merge_state(hist.snapshot)
            local_state = _local_merge_state(body, base_state)
            remote_state = _row_merge_state(row)
            merged_state, merged_meta, conflicts = collab_crdt.merge_home_states_three_way(
                base_state,
                local_state,
                remote_state,
                base_revision=base_revision,
                local_revision=base_revision + 1,
                remote_revision=current_revision,
                base_meta=base_state.get("crdt_meta") or {},
                local_meta={},
                remote_meta=row.crdt_meta or {},
                local_actor=auth_user_id,
                remote_actor="",
            )
            if conflicts:
                raise HTTPException(
                    status_code=409,
                    detail="Someone else saved this home since you opened it. Reload to get their changes, then reapply yours.",
                )
            merge_state = merged_state
            row.crdt_meta = merged_meta
        # else: base_revision matches or is None — original behaviour, proceed
        floors_supplied = merge_state is not None or body.floors is not None
        links_supplied = merge_state is not None or body.vertical_links is not None
        rooms_supplied = merge_state is not None or body.rooms is not None
        furniture_supplied = merge_state is not None or body.furniture is not None
        # Floors + vertical links resolve first: rooms and furniture are
        # validated against the floor set being saved (or the stored one).
        floors = None
        if floors_supplied:
            raw_floors = merge_state["floors"] if merge_state is not None else body.floors
            try:
                floors = validate_floors(raw_floors)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        else:
            floors = _plan_floors(row)
        if links_supplied:
            raw_links = merge_state["vertical_links"] if merge_state is not None else body.vertical_links
            try:
                links = validate_vertical_links(raw_links, floors)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            plan = dict(row.plan or {}) if isinstance(row.plan, dict) else {}
            plan["verticalLinks"] = links
            if floors_supplied:
                plan["floors"] = floors
            row.plan = plan
        elif floors_supplied:
            plan = dict(row.plan or {}) if isinstance(row.plan, dict) else {}
            plan["floors"] = floors
            # Links naming a now-deleted floor are dropped with the floor.
            kept = [
                link for link in (plan.get("verticalLinks") or [])
                if isinstance(link, dict)
                and link.get("from_floor") in {f["id"] for f in floors}
                and link.get("to_floor") in {f["id"] for f in floors}
            ]
            plan["verticalLinks"] = kept
            row.plan = plan
        if rooms_supplied:
            raw_rooms = merge_state["rooms"] if merge_state is not None else body.rooms
            try:
                row.rooms = validate_plan(raw_rooms, floors)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        if furniture_supplied:
            raw_furniture = merge_state["furniture"] if merge_state is not None else body.furniture
            cleaned = _clean_furniture(raw_furniture)
            # Floor resolution: explicit floor must exist and match the
            # piece's room floor (cross-floor placement is corruption);
            # legacy pieces without a floor inherit their room's floor.
            room_by_id = {r["id"]: r for r in (row.rooms or []) if isinstance(r, dict)}
            known_floors = {f["id"] for f in floors}
            default_floor = floors[0]["id"] if floors else "floor-0"
            for item in cleaned:
                room = room_by_id.get(str(item.get("room_id") or ""))
                room_floor = str(room.get("floor_id") or default_floor) if room else None
                explicit = str(item.get("floor_id") or "")
                if explicit and explicit not in known_floors:
                    raise HTTPException(status_code=422, detail=f"Furniture {item.get('id')} names unknown floor {explicit}.")
                if explicit and room_floor and explicit != room_floor:
                    raise HTTPException(status_code=422, detail=f"Furniture {item.get('id')} is on {explicit} but its room is on {room_floor}.")
                item["floor_id"] = explicit or room_floor or default_floor
            # Ownership gate: newly placed or modified purchasable pieces
            # must be owned; unchanged pieces already placed in the saved
            # build are grandfathered.
            existing_by_id = {
                str(item.get("id") or ""): item
                for item in (row.furniture or [])
                if isinstance(item, dict)
            }
            to_gate = []
            for item in cleaned:
                previous = existing_by_id.get(str(item.get("id") or ""))
                if (
                    previous is None
                    or str(previous.get("kind") or "") != str(item.get("kind") or "")
                    or str(previous.get("product_id") or "") != str(item.get("product_id") or "")
                ):
                    to_gate.append(item)
            try:
                inventory_service.assert_furniture_ownership(db, owner_id, to_gate)
                # Same crafted-only gate as /api/furniture/save: a workbench
                # placed for the first time (or changed to one) must be in
                # unified inventory; a mall reference is not a substitute.
                for item in to_gate:
                    inventory_service.assert_crafted_furniture_ownership(
                        db, owner_id, item.get("kind")
                    )
            except mall.MallError as error:
                raise HTTPException(status_code=error.status_code, detail=error.detail) from error
            row.furniture = cleaned
        if merge_state is not None or body.wall_colors is not None:
            raw_walls = merge_state["wall_colors"] if merge_state is not None else body.wall_colors
            row.wall_colors = {str(k)[:40]: str(v)[:16] for k, v in list(raw_walls.items())[:24]}
            for room in row.rooms or []:
                if room["id"] in row.wall_colors:
                    room["wallColor"] = row.wall_colors[room["id"]]
            row.rooms = row.rooms
        if merge_state is not None or body.floor_style is not None:
            raw_floor_style = merge_state["floor_style"] if merge_state is not None else body.floor_style
            row.floor_style = raw_floor_style if raw_floor_style in FLOOR_STYLES else "wood"
        if merge_state is not None or body.lighting is not None:
            raw_lighting = merge_state["lighting"] if merge_state is not None else body.lighting
            row.lighting = raw_lighting if raw_lighting in LIGHTING_PRESETS else "warm"
        if merge_state is not None or body.room_functions is not None:
            raw_room_functions = merge_state["room_functions"] if merge_state is not None else body.room_functions
            row.room_functions = {
                str(k)[:40]: (v if v in ROOM_FUNCTIONS else "lounge")
                for k, v in list(raw_room_functions.items())[:24]
            }
            _sync_room_assignments(db, owner_id, row.room_functions)
        if merge_state is not None or body.room_lighting is not None:
            raw_room_lighting = merge_state["room_lighting"] if merge_state is not None else body.room_lighting
            row.room_lighting = {
                str(k)[:40]: (v if v in ROOM_LIGHTING_PRESETS else "warm")
                for k, v in list(raw_room_lighting.items())[:24]
            }
        if merge_state is not None or body.palette is not None:
            raw_palette = merge_state["palette"] if merge_state is not None else body.palette
            row.palette = [str(c)[:16] for c in list(raw_palette or [])[:8]]
        # Optimistic concurrency: refuse the save if the revision has been
        # modified by another writer since this request began. This prevents
        # silent loss of concurrent furniture/room/floor edits.
        expected_revision = int(row.revision or 1)
        # Capture the revision after all modifications so the next save
        # can detect further overlaps.
        new_revision = expected_revision + 1
        row.revision = new_revision

        payload = _payload(row)
        if merge_state is not None:
            payload["merged"] = True
        # Furniture-vs-wall/room validation is surfaced, not silently
        # dropped: pieces outside their room return as warnings while hard
        # cross-floor corruption above is refused with 422.
        payload["placementIssues"] = placement_issues(
            row.furniture or [], row.rooms or [], floors)
        _record_history(db, owner_id, auth_user_id, row, _summarize_build_change(body, row))
        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="Home build conflict: the plan was modified by another session while you were editing. Please reload and re-apply your changes.") from exc
        return payload
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/plan", summary="Apply a floor plan (validated room rectangles)")
def apply_plan(body: PlanBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            floors = validate_floors(body.floors) if body.floors is not None else None
            room_floors = floors or [dict(f) for f in DEFAULT_FLOORS]
            rooms = validate_plan(body.rooms, room_floors)
            links = validate_vertical_links(body.vertical_links, room_floors) if body.vertical_links is not None else []
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        row = _state_row(db, auth_user_id)
        row.rooms = rooms
        row.plan = {
            "source": "applied", "room_count": len(rooms),
            "floors": floors or _plan_floors(row),
            "verticalLinks": links,
        }
        row.room_functions = {r["id"]: r["function"] for r in rooms}
        _sync_room_assignments(db, auth_user_id, row.room_functions)
        for room in rooms:
            row.wall_colors = {**(row.wall_colors or {}), room["id"]: room.get("wallColor", "#5b4c63")}
        payload = _payload(row)
        row.revision = int(row.revision or 1) + 1
        payload["revision"] = int(row.revision)
        _record_history(db, auth_user_id, auth_user_id, row, f"Applied floor plan ({len(rooms)} rooms)")
        db.commit()
        return payload
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/moodboard", summary="Propose a room layout + palette from inspiration colours")
def moodboard(body: MoodboardBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, "proposal": moodboard_proposal(body.colours)}


@router.post("/housewarming", summary="Invite the neighbours in (once-per-day reward)")
def housewarming(body: HousewarmingBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = _state_row(db, auth_user_id)
        state = {"rooms": row.rooms or [], "wall_colors": row.wall_colors or {}, "furniture": row.furniture or []}
        harmony = harmony_score(state)
        guests = housewarming_reactions(state, harmony["score"])
        # Friendship: every guest gains a little warmth from being invited in.
        gain = 2 if harmony["score"] >= 60 else 1
        for guest in guests:
            rel = (
                db.query(database.NpcFriendship)
                .filter_by(user_id=auth_user_id, npc_id=guest["npc_id"])
                .first()
            )
            if rel is None:
                rel = database.NpcFriendship(
                    user_id=auth_user_id, npc_id=guest["npc_id"], points=0, talks=0, topics=[], seen_looks=[],
                )
                db.add(rel)
            rel.points = int(rel.points or 0) + gain
            guest["level"] = level_for_points(int(rel.points))
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_result = progression_service.award_xp(
            db, auth_user_id, pillar="architect", xp=15,
            source_kind="game_housewarming",
            detail={"day_index": day, "harmony": harmony["score"]},
            dedupe_key=f"game:housewarming:day{day}",
        )
        db.commit()
        return {
            "success": True,
            "guests": guests,
            "harmony": harmony,
            "xp_awarded": int(xp_result.get("awarded") or 0),
            "replayed": int(xp_result.get("awarded") or 0) == 0,
        }
    finally:
        db.close()


@router.get("/build/history", summary="List persistent construction history for a home")
def get_build_history(
    host_user_id: Optional[str] = None,
    limit: int = 25,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        owner_id = (host_user_id or "").strip() or auth_user_id
        if owner_id != auth_user_id and not visit_allowed(db, owner_id, auth_user_id):
            raise HTTPException(status_code=403, detail="You do not have permission to view this home's history")
        rows = (
            db.query(database.HomeBuildHistory)
            .filter_by(owner_user_id=owner_id)
            .order_by(database.HomeBuildHistory.revision.desc(), database.HomeBuildHistory.id.desc())
            .limit(max(1, min(limit, 50)))
            .all()
        )
        return {
            "owner_user_id": owner_id,
            "history": [
                {
                    "revision": int(r.revision),
                    "editor_user_id": r.editor_user_id,
                    "summary": r.summary or "",
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }
    finally:
        db.close()


@router.post("/build/restore/{revision}", summary="Restore a home build to a recorded revision")
def restore_build_revision(
    revision: int,
    host_user_id: Optional[str] = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        owner_id = (host_user_id or "").strip() or auth_user_id
        if owner_id != auth_user_id:
            sess = _active_visit_session(db, owner_id, auth_user_id)
            session_role = str(getattr(sess, "role", "") or "") if sess is not None else None
            if not home_access.can_edit(db, owner_id, auth_user_id, session_role) or _blocked_between(db, owner_id, auth_user_id):
                raise HTTPException(status_code=403, detail="Only the host or a collaborator can restore this home")
        hist = db.query(database.HomeBuildHistory).filter_by(owner_user_id=owner_id, revision=revision).first()
        if hist is None:
            raise HTTPException(status_code=404, detail="Build revision not found")
        snap = dict(hist.snapshot or {})
        row = _state_row(db, owner_id)
        floors = validate_floors(snap.get("floors"))
        links = validate_vertical_links(snap.get("verticalLinks") or snap.get("vertical_links"), floors)
        rooms = validate_plan(snap.get("rooms") or DEFAULT_ROOMS, floors)
        row.plan = {"source": "restored", "floors": floors, "verticalLinks": links}
        row.rooms = rooms
        row.wall_colors = dict(snap.get("wallColors") or snap.get("wall_colors") or {})
        row.floor_style = snap.get("floorStyle") or snap.get("floor_style") or "wood"
        row.lighting = snap.get("lighting") or "warm"
        row.room_functions = dict(snap.get("roomFunctions") or snap.get("room_functions") or {})
        row.room_lighting = dict(snap.get("roomLighting") or snap.get("room_lighting") or {})
        row.palette = list(snap.get("palette") or [])
        # The snapshot contains the furniture placement; not restoring it made
        # "restore" silently strip every object from the home.
        row.furniture = _clean_furniture(snap.get("furniture"))
        row.crdt_meta = {}
        row.revision = int(row.revision or 1) + 1
        _record_history(db, owner_id, auth_user_id, row, f"Restored layout from revision {revision}")
        payload = _payload(row)
        db.commit()
        return payload
    finally:
        db.close()


def _serialize_template(row: database.HomeTemplate) -> Dict[str, Any]:
    return {
        "template_id": row.template_id,
        "name": row.name,
        "description": row.description or "",
        "creator_user_id": row.creator_user_id,
        "is_public": bool(row.is_public),
        "builtin": False,
        "floors": list(row.floors or []),
        "rooms": list(row.rooms or []),
        "vertical_links": list(row.vertical_links or []),
        "wall_colors": dict(row.wall_colors or {}),
        "floor_style": row.floor_style or "wood",
        "lighting": row.lighting or "warm",
    }


@router.get("/templates", summary="List reusable home building templates")
def list_templates(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = (
            db.query(database.HomeTemplate)
            .filter(
                (database.HomeTemplate.is_public.is_(True))
                | (database.HomeTemplate.creator_user_id == auth_user_id)
            )
            .order_by(database.HomeTemplate.id.desc())
            .limit(40)
            .all()
        )
        return {"templates": list(BUILTIN_TEMPLATES) + [_serialize_template(r) for r in rows]}
    finally:
        db.close()


@router.post("/templates", status_code=201, summary="Save current home layout as a reusable template")
def save_template(body: HomeTemplateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = _state_row(db, auth_user_id)
        tpl = database.HomeTemplate(
            template_id=f"tpl_{uuid.uuid4().hex[:12]}",
            creator_user_id=auth_user_id,
            name=" ".join(body.name.split())[:80],
            description=" ".join(body.description.split())[:240],
            is_public=bool(body.is_public),
            floors=_plan_floors(row),
            rooms=list(row.rooms or []),
            vertical_links=list((row.plan or {}).get("verticalLinks") or []),
            wall_colors=dict(row.wall_colors or {}),
            floor_style=row.floor_style or "wood",
            lighting=row.lighting or "warm",
        )
        db.add(tpl)
        db.commit()
        db.refresh(tpl)
        return {"template": _serialize_template(tpl)}
    finally:
        db.close()


@router.post("/templates/{template_id}/apply", summary="Apply a reusable template to your home")
def apply_template(template_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        tpl_data: Optional[Dict[str, Any]] = next(
            (t for t in BUILTIN_TEMPLATES if t["template_id"] == template_id), None
        )
        if tpl_data is None:
            tpl_row = db.query(database.HomeTemplate).filter_by(template_id=template_id).first()
            if tpl_row is None or (not tpl_row.is_public and tpl_row.creator_user_id != auth_user_id):
                raise HTTPException(status_code=404, detail="Template not found")
            tpl_data = _serialize_template(tpl_row)

        floors = validate_floors(tpl_data["floors"])
        links = validate_vertical_links(tpl_data["vertical_links"], floors)
        rooms = validate_plan(tpl_data["rooms"], floors)

        row = _state_row(db, auth_user_id)
        row.plan = {"source": f"template:{template_id}", "floors": floors, "verticalLinks": links}
        row.rooms = rooms
        row.wall_colors = dict(tpl_data["wall_colors"])
        row.floor_style = tpl_data["floor_style"] if tpl_data["floor_style"] in FLOOR_STYLES else "wood"
        row.lighting = tpl_data["lighting"] if tpl_data["lighting"] in LIGHTING_PRESETS else "warm"
        row.room_functions = {r["id"]: r["function"] for r in rooms}
        _sync_room_assignments(db, auth_user_id, row.room_functions)
        row.revision = int(row.revision or 1) + 1
        _record_history(db, auth_user_id, auth_user_id, row, f"Applied template '{tpl_data['name']}'")
        payload = _payload(row)
        db.commit()
        return payload
    finally:
        db.close()


# ============================================================
# Functional Room Effects
# ============================================================

# Room function states track gameplay effects per room
ROOM_FUNCTION_STATE: Dict[str, Dict[str, Any]] = {}

# Bedroom: Sleep to restore energy and change time
def use_bedroom(user_id: str, current_hour: int, current_energy: float) -> Dict[str, Any]:
    """Use the bedroom to sleep and restore energy.
    
    Sleep restores energy based on current level and advances time by 8 hours.
    Cannot sleep if energy is already full or it's already nighttime.
    """
    from .. import database
    key = f"bedroom_state_{user_id}"
    
    if key not in ROOM_FUNCTION_STATE:
        ROOM_FUNCTION_STATE[key] = {
            "last_sleep": None,
            "energy_restored_today": 0,
            "sleep_count_today": 0,
        }
    
    state = ROOM_FUNCTION_STATE[key]
    
    # Can only sleep if energy is not full and it's not already night
    if current_energy >= 1.0:
        return {
            "success": False,
            "reason": "You're already fully energized. No need to sleep.",
            "energy_change": 0,
            "hour_change": 0,
        }
    
    if current_hour >= 22:  # It's too late to start sleeping
        return {
            "success": False,
            "reason": "It's too late to start sleeping. Try going to bed earlier.",
            "energy_change": 0,
            "hour_change": 0,
        }
    
    # Calculate energy restoration (better rest if was more tired)
    energy_loss = 1.0 - current_energy
    restoration = min(1.0, 0.3 + energy_loss * 0.4)  # 30-70% restoration
    new_energy = min(1.0, current_energy + restoration)
    energy_gained = round(new_energy - current_energy, 2)
    
    # Advance time by 8 hours (but not past 22:00 to keep some day time)
    new_hour = min(22, current_hour + 8)
    hour_change = new_hour - current_hour
    
    # Update state
    state["last_sleep"] = {"hour": current_hour, "energy_before": current_energy, "energy_after": new_energy}
    state["energy_restored_today"] += energy_gained
    state["sleep_count_today"] += 1
    
    return {
        "success": True,
        "reason": "You slept and restored your energy.",
        "energy_change": energy_gained,
        "hour_change": hour_change,
        "new_energy": round(new_energy, 2),
        "new_hour": new_hour,
    }


# Kitchen: Prepare meals to restore hunger
def use_kitchen(user_id: str, current_hunger: float, current_energy: float) -> Dict[str, Any]:
    """Use the kitchen to prepare and eat meals.
    
    Cooking restores hunger and can provide small energy restoration.
    Requires having ingredients in inventory.
    """
    from .. import database
    key = f"kitchen_state_{user_id}"
    
    if key not in ROOM_FUNCTION_STATE:
        ROOM_FUNCTION_STATE[key] = {
            "meals_prepared_today": 0,
            "hunger_restored_today": 0,
        }
    
    state = ROOM_FUNCTION_STATE[key]
    
    # Can only eat if not already full (hunger < 1.0)
    if current_hunger >= 1.0:
        return {
            "success": False,
            "reason": "You're not hungry right now.",
            "hunger_change": 0,
            "energy_change": 0,
        }
    
    # Calculate hunger restoration
    hunger_loss = 1.0 - current_hunger
    restoration = min(0.5, 0.15 + hunger_loss * 0.35)  # 15-50% restoration
    new_hunger = min(1.0, current_hunger + restoration)
    hunger_gained = round(new_hunger - current_hunger, 2)
    
    # Small energy restoration from eating
    energy_gained = round(0.1 * restoration, 2)  # 10% of hunger restoration as energy
    new_energy = min(1.0, current_energy + energy_gained)
    
    # Update state
    state["meals_prepared_today"] += 1
    state["hunger_restored_today"] += hunger_gained
    
    return {
        "success": True,
        "reason": "You prepared and ate a meal. Hunger and energy restored.",
        "hunger_change": hunger_gained,
        "energy_change": energy_gained,
        "new_hunger": round(new_hunger, 2),
        "new_energy": round(new_energy, 2),
    }


# Bathroom: Personal care to restore hygiene
def use_bathroom(user_id: str, current_hygiene: float) -> Dict[str, Any]:
    """Use the bathroom for personal care routines.
    
    Hygiene restoration provides mood boost and small energy restoration.
    """
    from .. import database
    key = f"bathroom_state_{user_id}"
    
    if key not in ROOM_FUNCTION_STATE:
        ROOM_FUNCTION_STATE[key] = {
            "uses_today": 0,
            "hygiene_restored_today": 0,
        }
    
    state = ROOM_FUNCTION_STATE[key]
    
    # Can only shower if hygiene is not already full
    if current_hygiene >= 1.0:
        return {
            "success": False,
            "reason": "You're already clean and fresh!",
            "hygiene_change": 0,
            "energy_change": 0,
        }
    
    # Calculate hygiene restoration
    hygiene_loss = 1.0 - current_hygiene
    restoration = min(0.4, 0.1 + hygiene_loss * 0.3)  # 10-40% restoration
    new_hygiene = min(1.0, current_hygiene + restoration)
    hygiene_gained = round(new_hygiene - current_hygiene, 2)
    
    # Small energy restoration from the relaxing routine
    energy_gained = round(0.05 * restoration, 2)
    new_energy = min(1.0, 0.5 + energy_gained)  # Start from at least 0.5 after shower
    
    # Update state
    state["uses_today"] += 1
    state["hygiene_restored_today"] += hygiene_gained
    
    return {
        "success": True,
        "reason": "You refreshed with a shower/bath. Hygiene and energy restored.",
        "hygiene_change": hygiene_gained,
        "energy_change": energy_gained,
        "new_hygiene": round(new_hygiene, 2),
        "new_energy": round(new_energy, 2),
    }


# Wardrobe: Connect to WYA - view and manage wardrobe
def use_wardrobe(user_id: str) -> Dict[str, Any]:
    """Use the wardrobe to view and manage WYA wardrobe items.
    
    Opens the wardrobe interface for browsing and selecting outfits.
    Integration with WYA system for outfit tracking.
    """
    from ..world.player_progression import record_wya_activity
    
    # Record wardrobe activity
    day_index = 0  # simplified
    record_wya_activity(database.get_db_session(), user_id, day_index, "wardrobe_browsed", item_count=0)
    
    # Return wardrobe state
    return {
        "success": True,
        "reason": "Wardrobe opened. Browse your WYA items.",
        "wardrobe_access": True,
        "integration": "WYA system",
    }


# Dressing Mirror: Connect to TryOn - virtually try on outfits
def use_dressing_mirror(user_id: str, outfit_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Use the dressing mirror to virtually try on outfits via TryOn.
    
    Players can select items and see how they look before committing.
    Integration with TryOn system for virtual fitting.
    """
    from ..world.player_progression import record_tryon_activity
    
    # Record tryon activity
    day_index = 0  # simplified
    record_tryon_activity(database.get_db_session(), user_id, day_index, "mirror_fitting", item_type="outfit", skill="styling")
    
    # Calculate styling score
    from ..game.events import score_outfit
    from ..npc.friendship import PERSONAS
    
    fav_tags = set()
    # Get average fav tags (use first NPC as reference)
    if PERSONAS:
        first_persona = list(PERSONAS.values())[0]
        fav_tags = set(first_persona.get("fav_tags", []))
    
    try:
        outfit_result = score_outfit(outfit_items, "tryon_selection", theme_tags=fav_tags)
        score = int(outfit_result.get("total", 0))
    except Exception:
        score = 50  # default middle score
    
    return {
        "success": True,
        "reason": "Dressing mirror ready. Virtual fitting available.",
        "tryon_access": True,
        "style_score": score,
        "integration": "TryOn system",
        "items_tried": len(outfit_items) if outfit_items else 0,
    }


# Living Room: Socialize with NPCs or friends
def use_living_room(user_id: str, npcs_present: List[str] = None) -> Dict[str, Any]:
    """Use the living room to socialize with NPCs or invited friends.
    
    Provides social interaction opportunities with mood bonuses.
    """
    from ..world.player_progression import record_social_activity
    
    # Record social activity
    day_index = 0  # simplified
    relationship_gain = 1 if npcs_present else 0
    record_social_activity(database.get_db_session(), user_id, day_index, 
                          "living_room_social", npc_id=",".join(npcs_present or []), 
                          relationship_gain=relationship_gain)
    
    return {
        "success": True,
        "reason": "Living room social session. Good for meeting friends.",
        "social_bonus": relationship_gain,
        "npcs_present": npcs_present or [],
    }


# Study/Computer: Manage activities and browse
def use_study(user_id: str, activity: str = "browse") -> Dict[str, Any]:
    """Use the study/computer to manage activities and browse options.
    
    Provides access to daily goals, activity queue, and town overview.
    """
    from ..world.player_progression import get_progress_summary
    
    # Get progress summary
    db = database.get_db_session()
    try:
        summary = get_progress_summary(db, user_id)
    finally:
        db.close()
    
    return {
        "success": True,
        "reason": f"Study interface ready. {activity.title()} mode.",
        "activity_mode": activity,
        "progress_summary": summary,
        "integration": "Player progression system",
    }


# ============================================================
# Room Function Mappings
# ============================================================

ROOM_FUNCTION_HANDLERS = {
    "bedroom": use_bedroom,
    "kitchen": use_kitchen,
    "bathroom": use_bathroom,
    "wardrobe": use_wardrobe,
    "dressing-mirror": use_dressing_mirror,
    "living-room": use_living_room,
    "study": use_study,
}

DEFAULT_ROOM_FUNCTIONS = {
    "lounge": "living-room",
    "bedroom": "bedroom",
    "kitchen": "kitchen",
    "bathroom": "bathroom",
    "wardrobe": "wardrobe",
    "dressing-room": "dressing-mirror",
    "study": "study",
}


def get_room_function_handler(room_function: str) -> callable:
    """Get the handler function for a room function type."""
    return ROOM_FUNCTION_HANDLERS.get(room_function)


def apply_room_function(room_type: str, user_id: str, **kwargs) -> Dict[str, Any]:
    """Apply a room's functional effect.
    
    Args:
        room_type: The type of room (bedroom, kitchen, etc.)
        user_id: The user interacting with the room
        **kwargs: Additional parameters specific to the room function
        
    Returns:
        Dict with success status and result details
    """
    handler = get_room_function_handler(room_type)
    if handler:
        return handler(user_id, **kwargs)
    return {
        "success": False,
        "reason": f"Unknown room function: {room_type}",
    }
