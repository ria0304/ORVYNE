"""World inhabitant (NPC) data, helpers and endpoints extracted from main.py."""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .. import database
from ..auth import get_current_user
from ..fashion import culture as fashion_culture
from ..gateway_helpers import _advance_story_for_activity, _record_activity
from ..npc import dialogue as npc_dialogue
from ..npc.depth import autonomous_tick
from .social import _require_visit_context

logger = logging.getLogger(__name__)
router = APIRouter()

# ── Personal identity and in-world inhabitants ────────────────────────────────

NPC_CATALOG: list[dict[str, Any]] = [
    {
        "npc_id": "lumi", "name": "Lumi", "role": "gardener", "color": "#6fbf73",
        "schedule": [
            {"hour": 6, "room_id": "garden", "activity": "watering the plants", "offset": [1.2, 0, 0.8], "dialogue": "Good morning. The garden is waking up."},
            {"hour": 12, "room_id": "courtyard", "activity": "resting in the shade", "offset": [-0.8, 0, 0.7], "dialogue": "It is a lovely day for a walk outside."},
            {"hour": 18, "room_id": "garden", "activity": "closing the greenhouse", "offset": [0.9, 0, -0.7], "dialogue": "The flowers will sleep well tonight."},
            {"hour": 22, "room_id": "hallway", "activity": "heading home", "offset": [0.4, 0, 0.5], "dialogue": "I am heading in. See you tomorrow."},
        ],
    },
    {
        "npc_id": "orin", "name": "Orin", "role": "reader", "color": "#7aa2f7",
        "schedule": [
            {"hour": 7, "room_id": "kitchen", "activity": "making tea", "offset": [-0.7, 0, 0.4], "dialogue": "There is always time for tea."},
            {"hour": 11, "room_id": "study", "activity": "reading by the window", "offset": [0.6, 0, -0.5], "dialogue": "I found a wonderful book for you."},
            {"hour": 16, "room_id": "living_room", "activity": "listening to music", "offset": [-0.9, 0, 0.6], "dialogue": "This album suits the afternoon."},
            {"hour": 21, "room_id": "study", "activity": "putting books away", "offset": [0.3, 0, 0.8], "dialogue": "I will leave the light on for you."},
        ],
    },
    {
        "npc_id": "mia", "name": "Mia", "role": "maker", "color": "#e0a96d",
        "schedule": [
            {"hour": 8, "room_id": "studio", "activity": "sketching designs", "offset": [0.8, 0, 0.6], "dialogue": "Every design starts with a small sketch."},
            {"hour": 14, "room_id": "wardrobe", "activity": "organising fabric samples", "offset": [-0.6, 0, 0.5], "dialogue": "Your wardrobe has such interesting pieces."},
            {"hour": 19, "room_id": "studio", "activity": "arranging the display case", "offset": [0.4, 0, -0.6], "dialogue": "I saved a place for your newest creation."},
        ],
    },
    {
        "npc_id": "sora", "name": "Sora", "role": "shop_assistant", "color": "#f59e8b",
        "shop_role": "shop_assistant", "shop_hours": {"opens": 9, "closes": 21},
        "schedule": [
            {"hour": 9, "room_id": "living_room", "activity": "preparing the display", "offset": [0.5, 0, 0.3], "dialogue": "Welcome in. I can help you find what you need."},
            {"hour": 13, "room_id": "hallway", "activity": "guiding visitors", "offset": [-0.4, 0, 0.8], "dialogue": "Looking for something specific? I can point you there."},
            {"hour": 17, "room_id": "living_room", "activity": "restocking shelves", "offset": [0.7, 0, -0.4], "dialogue": "Fresh arrivals are in. Take your time browsing."},
        ],
    },
    {
        "npc_id": "theo", "name": "Theo", "role": "visitor", "color": "#8bd3c7",
        "shop_role": "shopper", "shop_hours": {"opens": 9, "closes": 21},
        "schedule": [
            {"hour": 10, "room_id": "courtyard", "activity": "sightseeing", "offset": [0.2, 0, 1.0], "dialogue": "This neighbourhood has a great vibe."},
            {"hour": 15, "room_id": "garden", "activity": "taking photos", "offset": [-1.0, 0, 0.2], "dialogue": "I had to stop and look around. It's peaceful here."},
            {"hour": 20, "room_id": "hallway", "activity": "heading out", "offset": [0.1, 0, -0.9], "dialogue": "Thanks for having me around. See you next time."},
        ],
    },
    {
        "npc_id": "noor", "name": "Noor", "role": "barista", "color": "#c49a6c",
        "shop_role": "barista", "shop_hours": {"opens": 7, "closes": 19},
        "schedule": [
            {"hour": 7, "room_id": "kitchen", "activity": "opening the cafe counter", "offset": [0.9, 0, -0.2], "dialogue": "Fresh coffee is on. Want a recommendation?"},
            {"hour": 12, "room_id": "living_room", "activity": "serving lunch guests", "offset": [0.3, 0, 0.9], "dialogue": "Today's special is calm and cozy."},
            {"hour": 18, "room_id": "kitchen", "activity": "cleaning up", "offset": [-0.2, 0, 0.6], "dialogue": "Last cups for the day, then I tidy up."},
        ],
    },
    {
        "npc_id": "juno", "name": "Juno", "role": "shop_keeper", "color": "#f2c94c",
        "shop_role": "shopkeeper", "shop_hours": {"opens": 9, "closes": 20},
        "schedule": [
            {"hour": 9, "room_id": "studio", "activity": "arranging products", "offset": [-0.8, 0, 0.1], "dialogue": "New items are on display. I can help you compare them."},
            {"hour": 14, "room_id": "wardrobe", "activity": "assisting shoppers", "offset": [0.2, 0, -0.8], "dialogue": "Looking for style or function? I can suggest both."},
            {"hour": 20, "room_id": "studio", "activity": "closing the register", "offset": [0.6, 0, 0.4], "dialogue": "Register closed, but you can still browse tomorrow."},
        ],
    },
]


class NpcEnabledBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True


# Personas are static character data; the relationship to the *user* is per-user state.
NPC_PERSONAS = {
    "lumi": {
        "traits": ["gentle", "observant", "patient"],
        "personality": {"warmth": 0.9, "curiosity": 0.5, "formality": 0.3, "energy": 0.6},
        "interests": ["the garden", "the weather", "quiet mornings", "herb cuttings"],
        "relationships": {
            "orin": "Orin|an old friend from the reading circle",
            "mia": "Mia|she supplies the flowers for the studio",
            "noor": "Noor|she brings me tea on long afternoons",
        },
    },
    "orin": {
        "traits": ["thoughtful", "curious", "dry-witted"],
        "personality": {"warmth": 0.7, "curiosity": 0.9, "formality": 0.5, "energy": 0.4},
        "interests": ["books", "tea", "rainy days", "vinyl records"],
        "relationships": {
            "lumi": "Lumi|an old friend from the reading circle",
            "mia": "Mia|she borrows my art books and never returns them on time",
        },
    },
    "mia": {
        "traits": ["energetic", "perfectionist", "warm"],
        "personality": {"warmth": 0.8, "curiosity": 0.7, "formality": 0.2, "energy": 0.9},
        "interests": ["fabric", "colour", "design sketches", "handmade gifts"],
        "relationships": {
            "juno": "Juno|we trade materials more often than we trade stories",
            "sora": "Sora|she models my new pieces when I finish them",
        },
    },
    "sora": {
        "traits": ["chatty", "helpful", "stylish"],
        "personality": {"warmth": 0.9, "curiosity": 0.6, "formality": 0.4, "energy": 0.8},
        "interests": ["new arrivals", "shoes", "accessories", "mall events"],
        "relationships": {
            "juno": "Juno|she runs the shop and keeps us all in order",
            "noor": "Noor|we share lunch breaks when the shops are quiet",
        },
    },
    "theo": {
        "traits": ["curious", "easygoing", "camera-happy"],
        "personality": {"warmth": 0.7, "curiosity": 0.9, "formality": 0.2, "energy": 0.7},
        "interests": ["photography", "street food", "hidden corners", "architecture"],
        "relationships": {
            "noor": "Noor|I am a regular at the café counter",
        },
    },
    "noor": {
        "traits": ["calm", "warm", "witty"],
        "personality": {"warmth": 0.9, "curiosity": 0.4, "formality": 0.3, "energy": 0.6},
        "interests": ["coffee", "rainy afternoons", "pastries", "quiet corners"],
        "relationships": {
            "lumi": "Lumi|she grows the herbs I use behind the counter",
            "theo": "Theo|he orders the same thing and pretends it is a surprise",
        },
    },
    "juno": {
        "traits": ["sharp", "playful", "businesslike"],
        "personality": {"warmth": 0.7, "curiosity": 0.6, "formality": 0.6, "energy": 0.7},
        "interests": ["displays", "pricing", "collectors", "window design"],
        "relationships": {
            "mia": "Mia|my favourite local maker",
            "sora": "Sora|my best shop assistant",
        },
    },
}
for _npc in NPC_CATALOG:
    _npc.update(NPC_PERSONAS.get(_npc["npc_id"], {}))
del _npc


def _npc_state_row(db: Any, user_id: str, npc_id: str) -> Any:
    row = db.query(database.NpcStates).filter_by(user_id=user_id, npc_id=npc_id).first()
    if row is None:
        row = database.NpcStates(user_id=user_id, npc_id=npc_id, enabled=True, interaction_count=0)
        db.add(row)
    elif row.interaction_count is None:
        row.interaction_count = 0
    return row


def _npc_schedule_entry(npc: Dict[str, Any], hour: float) -> Dict[str, Any]:
    schedule = sorted(npc["schedule"], key=lambda entry: entry["hour"])
    current = schedule[0]
    for entry in schedule:
        if entry["hour"] <= hour:
            current = entry
    return current


def _npc_history(row: Any) -> list[Dict[str, Any]]:
    raw = getattr(row, "dialogue_history", None)
    if isinstance(raw, list):
        entries = raw
    else:
        try:
            entries = json.loads(raw or "[]")
        except (TypeError, ValueError):
            entries = []
    return [entry for entry in entries if isinstance(entry, dict)][-20:]


def _npc_topics(row: Any) -> list[str]:
    raw = getattr(row, "topics", None)
    if isinstance(raw, list):
        return [str(item) for item in raw][-6:]
    try:
        parsed = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [str(item) for item in parsed][-6:] if isinstance(parsed, list) else []


@router.get("/api/npcs", tags=["npcs"], summary="Scheduled inhabitants currently present in the user's world")
def npcs_list(hour: float | None = None, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        current_hour = hour if hour is not None else float(world.time_of_day if world else 0.35) * 24
        current_hour = min(24.0, max(0.0, current_hour))
        states = {
            row.npc_id: row for row in db.query(database.NpcStates).filter_by(user_id=auth_user_id).all()
        }
        depth_states = {
            row.npc_id: row for row in db.query(database.NpcDepthState).filter_by(user_id=auth_user_id).all()
        }
        result = []
        for npc in NPC_CATALOG:
            state = states.get(npc["npc_id"])
            depth = depth_states.get(npc["npc_id"])
            entry = _npc_schedule_entry(npc, current_hour)
            familiarity = int(state.familiarity or 0) if state else 0
            result.append({
                "npc_id": npc["npc_id"], "name": npc["name"], "role": npc["role"], "color": npc["color"],
                "last_seen_day": int(depth.last_seen_day or 0) if depth is not None else 0,
                "goal_progress": float(depth.goal_progress or 0.0) if depth is not None else 0.0,
                "mood": float(depth.mood) if depth is not None and depth.mood is not None else None,
                "enabled": state.enabled if state else True,
                "room_id": entry["room_id"], "activity": entry["activity"],
                "dialogue": entry["dialogue"], "offset": entry["offset"],
                "interaction_count": state.interaction_count if state else 0,
                "history": _npc_history(state) if state else [],
                "hour": current_hour,
                "familiarity": familiarity,
                "affinity": int(state.affinity or 0) if state else 0,
                "tier": npc_dialogue.familiarity_tier(familiarity),
                "topics": _npc_topics(state) if state else [],
                "persona": npc_dialogue.persona_summary(npc),
                "shop_role": npc.get("shop_role"),
                "shop_hours": npc.get("shop_hours"),
            })
        return {"success": True, "hour": current_hour, "npcs": result}
    finally:
        db.close()


@router.get("/api/npcs/fashion", tags=["npcs"], summary="The Lane's fashion mood: NPC style identities and this week's trend")
def npc_fashion(day_index: int = 0, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, **fashion_culture.culture_snapshot(day_index)}


@router.put("/api/npcs/{npc_id}", tags=["npcs"], summary="Enable or disable one world inhabitant")
def npc_set_enabled(npc_id: str, body: NpcEnabledBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify world state while visiting a host home")
    if not any(npc["npc_id"] == npc_id for npc in NPC_CATALOG):
        raise HTTPException(status_code=404, detail="NPC not found")
    db = database.get_db_session()
    try:
        row = _npc_state_row(db, auth_user_id, npc_id)
        row.enabled = body.enabled
        db.commit()
        return {"success": True, "npc_id": npc_id, "enabled": row.enabled}
    finally:
        db.close()


@router.post("/api/npcs/{npc_id}/interact", tags=["npcs"], summary="Talk to one world inhabitant")
def npc_interact(npc_id: str, hour: float | None = None, luna_present: bool = False, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    npc = next((item for item in NPC_CATALOG if item["npc_id"] == npc_id), None)
    if npc is None:
        raise HTTPException(status_code=404, detail="NPC not found")
    if hour is not None and (not math.isfinite(hour) or hour < 0 or hour > 24):
        raise HTTPException(status_code=422, detail="hour must be between 0 and 24")
    db = database.get_db_session()
    try:
        row = _npc_state_row(db, auth_user_id, npc_id)
        if not row.enabled:
            raise HTTPException(status_code=409, detail="NPC is disabled")
        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        current_hour = float(world.time_of_day if world else 0.35) * 24 if hour is None else hour
        current_hour = min(24.0, max(0.0, current_hour))
        entry = _npc_schedule_entry(npc, current_hour)
        weather = world.weather if world else "clear"
        avatar_row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        avatar = {
            "type": getattr(avatar_row, "avatar_type", None),
            "primary": getattr(avatar_row, "primary_color", None),
            "secondary": getattr(avatar_row, "secondary_color", None),
        } if avatar_row else None
        # Light autonomy/depth update: keep needs/activity in sync with world time.
        depth = None
        try:
            depth = autonomous_tick(db, auth_user_id, npc_id=npc_id, hour=current_hour, weather=str(weather or "clear"))
        except Exception:
            logger.debug("NPC autonomy tick skipped during conversation", exc_info=True)
            depth = None
        history = _npc_history(row)
        interaction_count = max(0, int(row.interaction_count or 0))
        result = npc_dialogue.build_npc_reply(
            npc,
            hour=current_hour,
            weather=str(weather or "clear"),
            activity=str(entry["activity"]),
            interaction_count=interaction_count,
            familiarity=int(row.familiarity or 0),
            affinity=int(row.affinity or 0),
            topics=_npc_topics(row),
            avatar=avatar,
            luna_present=bool(luna_present),
            history=history,
            dialogue=str(entry.get("dialogue") or ""),
        )
        reply = result["reply"]
        # Add a small state-aware line from autonomous NPC state when available.
        if isinstance(depth, dict):
            mood = depth.get("mood")
            need = depth.get("urgent_need")
            if need == "energy" and isinstance(mood, (int, float)) and mood < 0.45:
                reply = f"{reply} I might take a short rest soon."
            elif need == "social" and result.get("tier") in {"familiar", "close"}:
                reply = f"{reply} It's good seeing a familiar face."
        history.append({
            "reply": reply,
            "topic": result["topic"],
            "tier": result["tier"],
            "activity": entry["activity"],
            "hour": current_hour,
            "at": datetime.now(timezone.utc).isoformat(),
        })
        row.interaction_count = interaction_count + 1
        row.familiarity = result["familiarity"]
        row.affinity = result["affinity"]
        row.topics = result["topics"]
        row.last_dialogue = reply[:500]
        row.dialogue_history = history[-20:]
        row.last_interaction = datetime.now(timezone.utc)
        db.commit()
        # First conversation with this inhabitant per day earns companion XP;
        # friendship/familiarity still progress on every talk.
        _record_activity(
            auth_user_id, "npc_conversation", {"npc_id": npc_id}, db=db,
            dedupe_key=f"npc_conversation:{npc_id}:{datetime.now(timezone.utc).date().isoformat()}",
        )
        _advance_story_for_activity(auth_user_id, "talk", npc_id=npc_id, label=str(npc["name"]))
        return {
            "success": True, "npc_id": npc_id, "name": npc["name"], "role": npc["role"], "reply": reply,
            "activity": entry["activity"], "hour": current_hour,
            "interaction_count": row.interaction_count, "history": row.dialogue_history,
            "tier": result["tier"], "familiarity": row.familiarity, "affinity": row.affinity,
            "topic": result["topic"],
            "npc_state": depth,
        }
    finally:
        db.close()


@router.delete("/api/npcs/{npc_id}/relationship", tags=["npcs"], summary="Forget your history with one inhabitant")
def npc_forget_relationship(npc_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Owner-controlled privacy reset: clears familiarity, topics and dialogue history."""
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify world state while visiting a host home")
    if not any(npc["npc_id"] == npc_id for npc in NPC_CATALOG):
        raise HTTPException(status_code=404, detail="NPC not found")
    db = database.get_db_session()
    try:
        row = db.query(database.NpcStates).filter_by(user_id=auth_user_id, npc_id=npc_id).first()
        if row is None:
            return {"success": True, "npc_id": npc_id, "forgotten": False}
        row.interaction_count = 0
        row.familiarity = 0
        row.affinity = 0
        row.topics = []
        row.dialogue_history = []
        row.last_dialogue = None
        row.last_interaction = None
        db.commit()
        return {"success": True, "npc_id": npc_id, "forgotten": True}
    finally:
        db.close()


@router.post("/api/npcs/autonomy/tick", tags=["npc"], summary="Advance NPC goals and relationships for one game day")
def npc_autonomy_tick(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = autonomous_tick(db, auth_user_id)
        _record_activity(auth_user_id, "npc_autonomy_tick", {"day_index": result["day_index"]}, db=db)
        return result
    finally:
        db.close()


# ── Extracted to app/routes_world_objects.py (registered below via include_router) ──
# ── Extracted to app/routes_creations.py (registered below via include_router) ──
# ── Extracted to app/routes_marketplace.py (registered below via include_router) ──
# ── Extracted to app/routes_stories.py (registered below via include_router) ──
# ── Extracted to app/routes_photo_albums.py (registered below via include_router) ──
# ── Phase 6: AI-assisted experiences (honest provider boundary) ─────────────

