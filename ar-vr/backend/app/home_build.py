"""Home build backend (Pack 6): plan, furniture, paint, harmony, events.

Additive router mounted under /api/game/home by game.py. Storage is one
`home_build_states` row per user. Everything here is deterministic:
plan validation, interior harmony scoring, mood-board proposals and
housewarming reactions are pure functions of the stored state, and the
housewarming XP grant is deduped per day (`game:housewarming:day<N>` —
one key per day, replays pay nothing extra).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from . import database, game_clock, inventory_service, mall, progression_service
from .auth import get_current_user
from .game_scoring import classify_colour
from .npc_friendship import PERSONAS, level_for_points

router = APIRouter(prefix="/home", tags=["home-build"])  # mounted under /api/game by game.py

PLAN_W = 10.0
PLAN_D = 8.0
FLOOR_STYLES = ("wood", "tile", "carpet")
LIGHTING_PRESETS = ("warm", "bright", "romantic", "studio")
ROOM_LIGHTING_PRESETS = ("warm", "bright", "romantic", "studio", "off")
ROOM_FUNCTIONS = ("lounge", "bedroom", "kitchen", "studio", "wardrobe", "bathroom")

DEFAULT_ROOMS: List[Dict[str, Any]] = [
    {"id": "living", "label": "Living room", "x": 0, "z": 0, "w": 10, "d": 4, "function": "lounge", "wallColor": "#5b4c63"},
    {"id": "bedroom", "label": "Bedroom", "x": 0, "z": 4, "w": 5, "d": 4, "function": "bedroom", "wallColor": "#4a4157"},
    {"id": "kitchen", "label": "Kitchen", "x": 5, "z": 4, "w": 5, "d": 2.2, "function": "kitchen", "wallColor": "#33524f"},
    {"id": "bath", "label": "Bathroom", "x": 5, "z": 6.2, "w": 5, "d": 1.8, "function": "bathroom", "wallColor": "#7fb4a8"},
]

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


def validate_plan(rooms: Any) -> List[Dict[str, Any]]:
    """Validate authored room rectangles in plan units (10 x 8)."""
    if not isinstance(rooms, list) or not (1 <= len(rooms) <= 12):
        raise ValueError("A plan needs between 1 and 12 rooms.")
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
        function = str(raw.get("function") or "lounge").strip().lower()
        cleaned.append({
            "id": room_id,
            "label": str(raw.get("label") or room_id).strip()[:60] or room_id,
            "x": round(x, 2), "z": round(z, 2), "w": round(w, 2), "d": round(d, 2),
            "function": function if function in ROOM_FUNCTIONS else "lounge",
            "wallColor": str(raw.get("wallColor") or "#5b4c63")[:16],
        })
    for i, a in enumerate(cleaned):
        for b in cleaned[i + 1:]:
            overlap_x = a["x"] < b["x"] + b["w"] - 0.01 and b["x"] < a["x"] + a["w"] - 0.01
            overlap_z = a["z"] < b["z"] + b["d"] - 0.01 and b["z"] < a["z"] + a["d"] - 0.01
            if overlap_x and overlap_z:
                raise ValueError(f"Rooms {a['id']} and {b['id']} overlap — adjust the plan.")
    return cleaned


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
    model_config = ConfigDict(extra="ignore")

    rooms: list[dict[str, Any]] = Field(default_factory=list)


class MoodboardBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    colours: list[str] = Field(default_factory=list, max_length=12)


class HousewarmingBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day_index: int = 0


def _state_row(db: Any, user_id: str):
    row = db.query(database.HomeBuildState).filter_by(user_id=user_id).first()
    if row is None:
        walls = {r["id"]: r.get("wallColor", "#5b4c63") for r in DEFAULT_ROOMS}
        row = database.HomeBuildState(
            user_id=user_id,
            plan={"source": "starter"},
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
    return row


def _payload(row: Any) -> Dict[str, Any]:
    state = {
        "rooms": row.rooms or [],
        "wall_colors": row.wall_colors or {},
        "furniture": row.furniture or [],
    }
    return {
        "success": True,
        "plan": row.plan or {},
        "rooms": row.rooms or [],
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
        entry = {
            "id": str(raw.get("id") or f"{kind}-{len(cleaned)}"),
            "kind": kind,
            "room_id": room_id,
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
    if _active_visit_session(db, host_user_id, visitor_user_id) is not None:
        return True
    prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
    policy = (prof.home_visit_policy if prof else "friends") or "friends"
    if policy == "public":
        return True
    if policy == "friends":
        return _are_friends(db, host_user_id, visitor_user_id)
    return False  # private, invite (session required above), or unknown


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
            can_edit = sess is not None and str(getattr(sess, "role", "") or "") == "collaborator"
            payload["host_user_id"] = target
            payload["can_edit"] = can_edit
            payload["read_only"] = not can_edit
        db.commit()
        return payload
    finally:
        db.close()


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
            if sess is None or str(getattr(sess, "role", "") or "") != "collaborator" or _blocked_between(db, target, auth_user_id):
                raise HTTPException(status_code=403, detail="Only the host or an invited collaborator can edit this home")
            owner_id = target
        row = _state_row(db, owner_id)
        if body.base_revision is not None and body.base_revision != int(row.revision or 1):
            raise HTTPException(
                status_code=409,
                detail="Someone else saved this home since you opened it. Reload to get their changes, then reapply yours.",
            )
        if body.rooms is not None:
            try:
                row.rooms = validate_plan(body.rooms)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        if body.furniture is not None:
            cleaned = _clean_furniture(body.furniture)
            # Ownership gate: newly placed purchasable pieces must be owned;
            # pieces already placed in the saved build are grandfathered.
            existing_ids = {
                str(item.get("id") or "")
                for item in (row.furniture or [])
                if isinstance(item, dict)
            }
            try:
                inventory_service.assert_furniture_ownership(
                    db, owner_id,
                    [item for item in cleaned if str(item.get("id") or "") not in existing_ids],
                )
            except mall.MallError as error:
                raise HTTPException(status_code=error.status_code, detail=error.detail) from error
            row.furniture = cleaned
        if body.wall_colors is not None:
            row.wall_colors = {str(k)[:40]: str(v)[:16] for k, v in list(body.wall_colors.items())[:24]}
            for room in row.rooms or []:
                if room["id"] in row.wall_colors:
                    room["wallColor"] = row.wall_colors[room["id"]]
            row.rooms = row.rooms
        if body.floor_style is not None:
            row.floor_style = body.floor_style if body.floor_style in FLOOR_STYLES else "wood"
        if body.lighting is not None:
            row.lighting = body.lighting if body.lighting in LIGHTING_PRESETS else "warm"
        if body.room_functions is not None:
            row.room_functions = {
                str(k)[:40]: (v if v in ROOM_FUNCTIONS else "lounge")
                for k, v in list(body.room_functions.items())[:24]
            }
            _sync_room_assignments(db, owner_id, row.room_functions)
        if body.room_lighting is not None:
            row.room_lighting = {
                str(k)[:40]: (v if v in ROOM_LIGHTING_PRESETS else "warm")
                for k, v in list(body.room_lighting.items())[:24]
            }
        if body.palette is not None:
            row.palette = [str(c)[:16] for c in body.palette[:8]]
        row.revision = int(row.revision or 1) + 1
        payload = _payload(row)
        db.commit()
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
            rooms = validate_plan(body.rooms)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        row = _state_row(db, auth_user_id)
        row.rooms = rooms
        row.plan = {"source": "applied", "room_count": len(rooms)}
        row.room_functions = {r["id"]: r["function"] for r in rooms}
        _sync_room_assignments(db, auth_user_id, row.room_functions)
        for room in rooms:
            row.wall_colors = {**(row.wall_colors or {}), room["id"]: room.get("wallColor", "#5b4c63")}
        payload = _payload(row)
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
