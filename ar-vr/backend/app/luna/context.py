"""Luna unified context engine.

Aggregates a versioned, typed, validated context snapshot for the authenticated
ORVYNE user from existing ORVYNE services and the integration database. Every
slice records its retrieval status (available / empty / unavailable / stale)
and source so Luna can distinguish "no data" from "could not reach the service"
and never fabricate unavailable information.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from .. import database
from ..game import clock as game_clock
from ..game import events as game_events
from ..game.missions import MISSIONS
from ..models.game import NpcFriendship, NpcStates
from ..models.npc_life import NpcLifeState
from ..presence import core as presence
from ..services.batisse_service import get_batisse_service
from ..services.batisse_ownership import resolve_project_id as _resolve_batisse_project_id
from ..services.wya_service import get_wya_service
from ..world import civilization as world_civilization
from ..world import society_layer as world_society

logger = logging.getLogger(__name__)

LUNA_CONTEXT_SCHEMA_VERSION = 1
LUNA_CONTEXT_TIMEOUT_SECONDS = 8.0
LUNA_CONTEXT_MAX_GARMENTS = 40
LUNA_CONTEXT_MAX_FURNITURE = 40
LUNA_CONTEXT_MAX_INVENTORY = 30
LUNA_CONTEXT_MAX_ACTIVITIES = 12
LUNA_CONTEXT_MAX_RECENT_MESSAGES = 8
LUNA_CONTEXT_STALE_SECONDS = 300


class RetrievalStatus(str, Enum):
    AVAILABLE = "available"
    EMPTY = "empty"
    UNAVAILABLE = "unavailable"
    STALE = "stale"


class ContextSource(str, Enum):
    GATEWAY_DB = "gateway-db"
    WYA = "wya"
    TRYON = "tryon"
    VELARIS = "velaris"
    BATISSE = "batisse"


@dataclass
class ContextSlice:
    """A single slice of context with retrieval metadata."""
    value: Any
    status: RetrievalStatus
    source: ContextSource
    retrieved_at: float = field(default_factory=time.time)
    error: Optional[str] = None
    ttl_seconds: float = LUNA_CONTEXT_STALE_SECONDS

    def is_fresh(self) -> bool:
        return (time.time() - self.retrieved_at) < self.ttl_seconds

    def to_dict(self) -> Dict[str, Any]:
        return {
            "value": self.value,
            "status": self.status,
            "source": self.source,
            "retrieved_at": datetime.fromtimestamp(self.retrieved_at, tz=timezone.utc).isoformat(),
            "error": self.error,
        }


# ── Cross-application context keys ────────────────────────────────────────

CONTEXT_KEY_USER_PREFERENCES = "user_preferences"
CONTEXT_KEY_AVATAR_MEASUREMENTS = "avatar_measurements"
CONTEXT_KEY_OWNED_PROPERTIES = "owned_properties"
CONTEXT_KEY_OWNED_BUSINESSES = "owned_businesses"
CONTEXT_KEY_RELATIONSHIP_STATUS = "relationship_status"
CONTEXT_KEY_SOCIAL_CIRCLE = "social_circle"
CONTEXT_KEY_RECENT_INTERACTIONS = "recent_interactions"


@dataclass
class LunaContext:
    """Versioned context snapshot for one authenticated user."""
    schema_version: int = LUNA_CONTEXT_SCHEMA_VERSION
    retrieved_at: float = field(default_factory=time.time)
    user: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.GATEWAY_DB))
    world: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.GATEWAY_DB))
    activity: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.GATEWAY_DB))
    home: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.GATEWAY_DB))
    wardrobe: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.WYA))
    tryon: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.TRYON))
    jewellery: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.VELARIS))
    core: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.GATEWAY_DB))
    memory: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.GATEWAY_DB))
    npc: ContextSlice = field(default_factory=lambda: ContextSlice(None, RetrievalStatus.UNAVAILABLE, ContextSource.GATEWAY_DB))
    service_status: dict[str, str] = field(default_factory=dict)
    workflow: dict[str, Any] = field(default_factory=lambda: {"active": None, "history": []})

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "retrieved_at": datetime.fromtimestamp(self.retrieved_at, tz=timezone.utc).isoformat(),
            "user": self.user.to_dict(),
            "world": self.world.to_dict(),
            "activity": self.activity.to_dict(),
            "home": self.home.to_dict(),
            "wardrobe": self.wardrobe.to_dict(),
            "tryon": self.tryon.to_dict(),
            "jewellery": self.jewellery.to_dict(),
            "core": self.core.to_dict(),
            "memory": self.memory.to_dict(),
            "npc": self.npc.to_dict(),
            "service_status": self.service_status,
            "workflow": self.workflow,
        }

    def available_sources(self) -> list[str]:
        """Names of domains that were successfully retrieved (non-empty)."""
        names = []
        for name in ("user", "world", "activity", "home", "wardrobe", "tryon", "jewellery", "core", "memory", "npc"):
            slice_ = getattr(self, name)
            if slice_.status == RetrievalStatus.AVAILABLE and slice_.value not in (None, {}, []):
                names.append(name)
        return names


def _slice_available(value: Any, source: ContextSource) -> ContextSlice:
    if value is None or value == {} or value == []:
        return ContextSlice(value, RetrievalStatus.EMPTY, source)
    return ContextSlice(value, RetrievalStatus.AVAILABLE, source)


def _slice_unavailable(error: str, source: ContextSource) -> ContextSlice:
    return ContextSlice(None, RetrievalStatus.UNAVAILABLE, source, error=error)


def _slice_stale(value: Any, source: ContextSource, error: Optional[str] = None) -> ContextSlice:
    return ContextSlice(value, RetrievalStatus.STALE, source, error=error)


def saved_look_summaries(db: Session, user_id: str, limit: int = 12) -> list[Dict[str, Any]]:
    """Bounded summaries of the user's gateway-saved complete looks.

    Reads the same ``OutfitSaves`` rows behind ``GET /api/integrate/looks``
    (envelope or legacy item lists) and projects each item to identity fields
    only — no image/audit metadata — so Luna can reference real saved looks
    without a linked WYA outfit service.
    """
    try:
        capped = max(1, min(int(limit), 25))
    except (TypeError, ValueError):
        capped = 12
    rows = (
        db.query(database.OutfitSaves)
        .filter_by(user_id=user_id)
        .order_by(database.OutfitSaves.created_at.desc(), database.OutfitSaves.id.desc())
        .limit(capped)
        .all()
    )
    looks: list[Dict[str, Any]] = []
    for row in rows:
        raw_items: Any = []
        look_id = f"legacy-{row.id}"
        version = 1
        try:
            parsed = json.loads(row.items_json) if isinstance(row.items_json, str) else row.items_json
        except Exception:
            logger.warning("unexpected error in %s", "saved_look_summaries", exc_info=True)
            parsed = None
        if isinstance(parsed, dict):
            look_id = str(parsed.get("look_id") or look_id)[:255]
            try:
                version = int(parsed.get("version") or 1)
            except (TypeError, ValueError):
                version = 1
            if isinstance(parsed.get("items"), list):
                raw_items = parsed["items"]
        elif isinstance(parsed, list):
            raw_items = parsed
        items: list[Dict[str, Any]] = []
        for entry in raw_items[:20]:
            if not isinstance(entry, dict):
                continue
            summary: Dict[str, Any] = {"kind": str(entry.get("kind") or "other")[:64]}
            for field_name, cap in (
                ("item_id", 255), ("name", 255), ("category", 100), ("color", 100),
                ("slot", 32), ("source", 32), ("jewelry_type", 100), ("gemstone", 100),
                ("metal", 100), ("design_id", 255),
            ):
                value = entry.get(field_name)
                if isinstance(value, str) and value.strip():
                    summary[field_name] = value.strip()[:cap]
            items.append(summary)
        created = row.created_at.isoformat() if hasattr(row.created_at, "isoformat") and row.created_at else ""
        looks.append({
            "look_id": look_id,
            "name": str(row.outfit_name or "")[:255],
            "garment_type": str(row.garment_type or "outfit")[:100],
            "rating": row.rating,
            "created_at": created,
            "version": version,
            "items": items,
        })
    return looks


class LunaContextEngine:
    """Aggregates context for one ORVYNE user from existing services."""

    def __init__(
        self,
        user_id: str,
        db: Session,
        wya_token: Optional[str] = None,
        now: Optional[float] = None,
    ):
        self.user_id = user_id
        self.db = db
        self.wya_token = wya_token
        self._now = now or time.time()

    # ── orchestration ──────────────────────────────────────────────────

    async def aggregate(self, include: Optional[list[str]] = None, query: str = "") -> LunaContext:
        """Build a context snapshot, fetching only the requested domains."""
        domains = include or [
            "user", "world", "activity", "home", "wardrobe", "tryon",
            "jewellery", "batisse", "core", "memory", "npc",
        ]
        ctx = LunaContext()

        fetchers = {
            "user": self._fetch_user,
            "world": self._fetch_world,
            "activity": self._fetch_activity,
            "home": self._fetch_home,
            "wardrobe": self._fetch_wardrobe,
            "tryon": self._fetch_tryon,
            "jewellery": self._fetch_jewellery,
            "batisse": self._fetch_batisse,
            "core": self._fetch_core,
            "memory": lambda: self._fetch_memory(query=query),
            "npc": self._fetch_npc,
        }

        for name in domains:
            if name not in fetchers:
                continue
            try:
                slice_ = await fetchers[name]()
            except Exception as exc:  # pragma: no cover - defensive
                logger = __import__("logging").getLogger(__name__)
                logger.exception("Context fetch failed for domain %s", name)
                slice_ = _slice_unavailable(str(exc)[:160], ContextSource.GATEWAY_DB)
            setattr(ctx, name, slice_)

        # Surface service availability summary for workflow decisions
        ctx.service_status = self._compute_service_status(ctx, domains)
        # Initialise workflow tracker for multi-service actions
        ctx.workflow = getattr(ctx, "workflow", None) or {"active": None, "history": []}

        return ctx

    @staticmethod
    def _compute_service_status(ctx: LunaContext, requested_domains: list[str]) -> dict[str, str]:
        """Map requested domains to their actual retrieval status for workflow awareness."""
        status_map: dict[str, str] = {}
        for domain in requested_domains:
            slice_ = getattr(ctx, domain, None)
            if slice_ is not None and hasattr(slice_, "status"):
                status_map[domain] = str(getattr(slice_.status, "value", slice_.status))
            else:
                status_map[domain] = "unknown"
        return status_map

    # ── domain fetchers ───────────────────────────────────────────────

    async def _fetch_user(self) -> ContextSlice:
        db = self.db
        avatar = db.query(database.AvatarProfiles).filter_by(user_id=self.user_id).first()
        equipped = (
            db.query(database.AvatarEquippedItems)
            .filter_by(user_id=self.user_id)
            .limit(12)
            .all()
        )
        avatar_value = None
        if avatar is not None:
            avatar_value = {
                "display_name": avatar.display_name,
                "avatar_type": avatar.avatar_type,
                "primary_color": avatar.primary_color,
                "secondary_color": avatar.secondary_color,
            }
        equipped_value = [
            {
                "slot": row.slot,
                "name": row.name,
                "category": row.category,
                "color": row.color,
                "source": row.source,
            }
            for row in equipped
        ]
        # Cross-application context from shared product ownership
        products = db.query(database.FashionProduct).filter(
            database.FashionProduct.owner_id == self.user_id
        ).limit(6).all()
        owned_products = [
            {
                "product_id": p.product_id,
                "kind": p.kind,
                "name": p.name,
                "price_cents": p.price_cents,
                "cross_app_ownership": p.cross_app_ownership,
            }
            for p in products
        ]
        body_profile = self.db.query(database.FashionBodyProfile).filter_by(user_id=self.user_id).first()
        style_profile = self.db.query(database.StyleProfiles).filter_by(user_id=self.user_id).first()
        value = {
            "avatar": avatar_value or {},
            "equipped": equipped_value,
            "owned_products": owned_products,
            "body_measurements": {
                "shape": getattr(body_profile, "shape", None),
                "preset": getattr(body_profile, "preset", None),
                "measurements_cm": getattr(body_profile, "measurements_cm", None) or {},
            } if body_profile is not None else None,
            "aesthetic_preferences": {
                "colour_season": getattr(style_profile, "colour_season", None),
                "style_dna": getattr(style_profile, "style_dna", None) or {},
                "green_score": int(getattr(style_profile, "green_score", 0) or 0),
            } if style_profile is not None else None,
        }
        status = RetrievalStatus.AVAILABLE if avatar_value or equipped_value or owned_products or body_profile or style_profile else RetrievalStatus.EMPTY
        return ContextSlice(value, status, ContextSource.GATEWAY_DB)

    async def _fetch_world(self) -> ContextSlice:
        db = self.db
        player = db.query(database.PlayerState).filter_by(user_id=self.user_id).first()
        world = db.query(database.WorldStates).filter_by(user_id=self.user_id).first()
        active_events: list[Dict[str, Any]] = []
        event_season: Optional[str] = None
        trend_label: Optional[str] = None
        try:
            day_index = game_clock.resolve_day(db, self.user_id, 0)
            event_season = game_events.season_for_day(day_index)
            trend_label = game_events.trend_for_day(day_index)["label"]
            rsvps = {
                row.invitation_id: row.status
                for row in db.query(database.GameInvitation).filter_by(user_id=self.user_id).all()
            }
            active_events = [
                {
                    "id": invitation["id"],
                    "title": invitation["title"],
                    "venue": invitation["venue_label"],
                    "dress_code": invitation["dress_code"],
                    "status": rsvps.get(invitation["id"], "invited"),
                }
                for invitation in game_events.INVITATIONS
                if invitation["season"] == event_season
            ]
        except Exception:
            logger.warning("unexpected error in %s", "LunaContextEngine._fetch_world", exc_info=True)
            active_events = []

        presence_scope: Optional[str] = None
        nearby_players: list[Dict[str, Any]] = []
        active_instance: Optional[Dict[str, Any]] = None
        active_vehicle: Optional[Dict[str, Any]] = None
        nearby_npcs: list[Dict[str, Any]] = []
        shared_objects: list[Dict[str, Any]] = []
        movement_state: Optional[str] = None
        world_simulation: Dict[str, Any] = {}
        try:
            world_simulation = {
                "civilization": world_civilization.civilization_overview(db),
                "society": world_society.society_layer_overview(db),
            }
        except Exception as e:  # noqa: BLE001 - overview is optional context
            logger.warning(f"Failed to get simulation overview: {e}")
            world_simulation = {}

        try:
            store = presence.get_presence_hub().shared_store
            if store is not None:
                own_presence = store.recent_session(self.user_id)
                if own_presence and not own_presence.get("closed") and own_presence.get("scope"):
                    presence_scope = own_presence["scope"]
                    movement_state = "in_world"
                    for peer in store.list_sessions(presence_scope):
                        if peer.get("user_id") == self.user_id or len(nearby_players) >= 12:
                            continue
                        state = peer.get("state") if isinstance(peer.get("state"), dict) else {}
                        nearby_players.append({
                            "user_id": peer.get("user_id"),
                            "display_name": peer.get("display_name"),
                            "room": state.get("room"),
                            "in_vehicle": bool(state.get("vehicle")),
                        })
            else:
                own_presence_row = (
                    db.query(database.PresenceSessions)
                    .filter(
                        database.PresenceSessions.user_id == self.user_id,
                        database.PresenceSessions.closed_epoch.is_(None),
                    )
                    .first()
                )
                if own_presence_row is not None:
                    presence_scope = own_presence_row.scope
                    movement_state = "in_world"
                    peers = (
                        db.query(database.PresenceSessions)
                        .filter(
                            database.PresenceSessions.scope == own_presence_row.scope,
                            database.PresenceSessions.user_id != self.user_id,
                            database.PresenceSessions.closed_epoch.is_(None),
                        )
                        .limit(12)
                        .all()
                    )
                    for peer in peers:
                        state = peer.state if isinstance(peer.state, dict) else {}
                        nearby_players.append({
                            "user_id": peer.user_id,
                            "display_name": peer.display_name,
                            "room": state.get("room"),
                            "in_vehicle": bool(state.get("vehicle")),
                        })
        except Exception:
            logger.warning("unexpected error reading presence in _fetch_world", exc_info=True)

        try:
            participant = (
                db.query(database.WorldInstanceMembers)
                .filter_by(user_id=self.user_id)
                .first()
            )
            if participant is not None:
                inst = db.query(database.WorldInstances).filter_by(id=participant.instance_id).first()
                if inst is not None and inst.status == "active":
                    active_instance = {
                        "instance_id": inst.id,
                        "destination_id": inst.destination_id,
                        "kind": inst.kind,
                        "population": int(inst.population or 0),
                        "gateway_id": inst.gateway_id,
                    }
        except Exception:
            logger.warning("unexpected error reading world instance in _fetch_world", exc_info=True)

        try:
            shared_vehicles = (
                db.query(database.VehicleSessions)
                .filter(database.VehicleSessions.parked.is_(False))
                .limit(20)
                .all()
            )
            for vs in shared_vehicles:
                occupants = vs.occupants if isinstance(vs.occupants, list) else []
                if vs.driver_user_id == self.user_id or self.user_id in occupants:
                    role = "driver" if vs.driver_user_id == self.user_id else "passenger"
                    active_vehicle = {
                        "vehicle_id": vs.vehicle_id,
                        "role": role,
                        "parked": bool(vs.parked),
                        "occupant_count": len(occupants),
                    }
                    movement_state = role
                    break
            if active_vehicle is None:
                personal = (
                    db.query(database.UserVehicleSessions)
                    .filter_by(user_id=self.user_id, parked=False)
                    .first()
                )
                if personal is not None:
                    active_vehicle = {
                        "vehicle_id": personal.vehicle_id,
                        "role": "driver",
                        "parked": False,
                        "occupant_count": 1,
                    }
                    movement_state = "driving"
        except Exception:
            logger.warning("unexpected error reading vehicle session in _fetch_world", exc_info=True)

        try:
            room = getattr(player, "current_room", None)
            npc_query = db.query(database.NpcLifeState)
            if room:
                # "Nearby" means where the NPC is right now, not where they
                # live: an NPC who wandered to the plaza is not in their home.
                # Rows that were never simulated have no current place yet, so
                # they count as being at home.
                npc_query = npc_query.filter(or_(
                    database.NpcLifeState.current_place == room,
                    and_(
                        database.NpcLifeState.simulated_until == 0,
                        database.NpcLifeState.home_place == room,
                    ),
                ))
            for npc in npc_query.limit(8).all():
                nearby_npcs.append({
                    "npc_id": npc.npc_id,
                    "name": npc.name,
                    "archetype": npc.archetype,
                    "home_place": npc.home_place,
                    "current_place": npc.current_place,
                    "activity": npc.current_activity,
                })
        except Exception:
            logger.warning("unexpected error reading nearby NPCs in _fetch_world", exc_info=True)

        try:
            scope_or_room = getattr(player, "current_room", None) or presence_scope
            if scope_or_room:
                objs = (
                    db.query(database.InteractiveObjectStates)
                    .filter(
                        database.InteractiveObjectStates.location_id == scope_or_room,
                        database.InteractiveObjectStates.user_id.in_([self.user_id, f"shared:{scope_or_room}"]),
                    )
                    .limit(10)
                    .all()
                )
                for obj in objs:
                    shared_objects.append({
                        "object_key": obj.object_key,
                        "kind": obj.kind,
                        "state": obj.state,
                        "shared": str(obj.user_id or "").startswith("shared:"),
                    })
        except Exception:
            logger.warning("unexpected error reading shared objects in _fetch_world", exc_info=True)

        value = {
            "location": {
                "x": getattr(player, "pos_x", None),
                "y": getattr(player, "pos_y", None),
                "z": getattr(player, "pos_z", None),
            } if player else None,
            "room": getattr(player, "current_room", None),
            "district": getattr(player, "current_room", None),
            "weather": getattr(world, "weather", None),
            "simulated_time": getattr(world, "time_of_day", None),
            "season": getattr(world, "season", None),
            "event_season": event_season,
            "trend": trend_label,
            "active_events": active_events,
            "movement_state": movement_state,
            "presence_scope": presence_scope,
            "nearby_players": nearby_players,
            "active_instance": active_instance,
            "active_vehicle": active_vehicle,
            "nearby_npcs": nearby_npcs,
            "shared_objects": shared_objects,
            "world_simulation": world_simulation,
        }
        has_data = (
            player is not None
            or world is not None
            or presence_scope is not None
            or active_instance is not None
            or active_vehicle is not None
        )
        return _slice_available(value, ContextSource.GATEWAY_DB) if has_data else _slice_available({}, ContextSource.GATEWAY_DB)

    async def _fetch_activity(self) -> ContextSlice:
        db = self.db
        jobs = (
            db.query(database.CraftingJob)
            .filter_by(user_id=self.user_id)
            .order_by(database.CraftingJob.created_at.desc())
            .limit(6)
            .all()
        )
        activity = (
            db.query(database.ActivityEvents)
            .filter_by(user_id=self.user_id)
            .order_by(database.ActivityEvents.created_at.desc())
            .limit(6)
            .all()
        )
        active_missions = []
        for row in db.query(database.GameMissionProgress).filter_by(user_id=self.user_id).all():
            definition = MISSIONS.get(row.mission_id)
            if definition is None or row.status not in ("accepted", "active", "ready_to_rate"):
                continue
            active_missions.append({
                "id": row.mission_id,
                "title": definition["title"],
                "giver": definition.get("giver"),
                "status": row.status,
                "dress_code": definition.get("dress_code"),
                "location_id": definition.get("location_id"),
                "location_label": definition.get("location_label"),
            })
        value = {
            "current_activity": None,
            "active_application": None,
            "interaction_target": None,
            "active_missions": active_missions,
            "crafting": [
                {
                    "job_id": row.job_id,
                    "recipe": row.recipe_id,
                    "status": row.status,
                    "output": row.output_item_id,
                }
                for row in jobs
            ],
            "recent_activity": [
                {"kind": row.kind, "detail": row.detail, "created_at": row.created_at.isoformat() if row.created_at else None}
                for row in activity
            ],
        }
        return _slice_available(value, ContextSource.GATEWAY_DB)

    async def _fetch_home(self) -> ContextSlice:
        db = self.db
        player = db.query(database.PlayerState).filter_by(user_id=self.user_id).first()
        furniture = (
            db.query(database.FurnitureSaves)
            .filter_by(user_id=self.user_id)
            .limit(LUNA_CONTEXT_MAX_FURNITURE)
            .all()
        )
        room_functions: dict[str, str] = {}
        try:
            meta = db.query(database.IntegrationMetadata).filter_by(user_id=self.user_id).first()
            if meta and isinstance(getattr(meta, "room_assignments", None), dict):
                room_functions = dict(meta.room_assignments)
        except Exception:
            logger.warning("unexpected error in %s", "LunaContextEngine._fetch_home", exc_info=True)
            room_functions = {}
        value = {
            "current_room": getattr(player, "current_room", None),
            "room_functions": room_functions,
            "furniture": [
                {
                    "furniture_id": row.furniture_id,
                    "furniture_type": row.furniture_type,
                    "room_id": row.room_id,
                    "position": {"x": row.position_x, "y": row.position_y, "z": row.position_z},
                    "rotation_y": row.rotation_y,
                }
                for row in furniture
            ],
        }
        has_data = bool(room_functions or furniture)
        return _slice_available(value, ContextSource.GATEWAY_DB) if has_data else _slice_available({}, ContextSource.GATEWAY_DB)

    async def _fetch_wardrobe(self) -> ContextSlice:
        if not self.wya_token:
            return _slice_unavailable("WYA session not linked", ContextSource.WYA)
        try:
            service = get_wya_service()
            items = await service.get_wardrobe(self.wya_token)
            garments = []
            for item in items[:LUNA_CONTEXT_MAX_GARMENTS]:
                if not isinstance(item, dict):
                    continue
                garments.append({
                    "item_id": str(item.get("item_id", "")),
                    "name": str(item.get("name", ""))[:120],
                    "category": str(item.get("category", ""))[:60],
                    "color": str(item.get("color", ""))[:40],
                    "fabric": str(item.get("fabric", ""))[:40],
                    "image_url": str(item.get("image_url", ""))[:200],
                })
            preferences = {}
            try:
                preferences = await service.get_preferences(self.user_id, self.wya_token)
            except Exception:
                logger.warning("unexpected error in %s", "LunaContextEngine._fetch_wardrobe", exc_info=True)
                preferences = {}
            value = {
                "garments": garments,
                "saved_outfits": saved_look_summaries(self.db, self.user_id, 12),
                "style_preferences": preferences if isinstance(preferences, dict) else {},
            }
            return _slice_available(value, ContextSource.WYA) if garments or preferences else _slice_available(value, ContextSource.WYA)
        except Exception as exc:
            logger.warning("unexpected error in %s", "LunaContextEngine._fetch_wardrobe", exc_info=True)
            return _slice_unavailable(str(exc)[:160], ContextSource.WYA)

    async def _fetch_tryon(self) -> ContextSlice:
        # TryOn previews are ephemeral and keyed by the TryOn guest user id, not
        # the ORVYNE account. Without an active TryOn session there is nothing
        # to report honestly.
        return _slice_available(
            {"selected_garment": None, "previews": [], "note": "TryOn previews require an active fitting session"},
            ContextSource.TRYON,
        )

    async def _fetch_jewellery(self) -> ContextSlice:
        db = self.db
        designs = (
            db.query(database.DesignSaves)
            .filter_by(user_id=self.user_id)
            .order_by(database.DesignSaves.generated_at.desc())
            .limit(12)
            .all()
        )
        equipped = (
            db.query(database.AvatarEquippedItems)
            .filter_by(user_id=self.user_id, category="jewellery")
            .limit(12)
            .all()
        )
        value = {
            "saved_designs": [
                {
                    "design_id": row.design_id,
                    "jewelry_type": row.jewelry_type,
                    "gemstone": row.gemstone,
                    "metal": row.metal,
                    "carat": row.carat,
                    "shape": row.shape,
                    "generated_at": row.generated_at.isoformat() if row.generated_at else None,
                }
                for row in designs
            ],
            "equipped_items": [
                {"slot": row.slot, "name": row.name, "category": row.category}
                for row in equipped
            ],
        }
        has_data = bool(designs or equipped)
        return _slice_available(value, ContextSource.VELARIS) if has_data else _slice_available(value, ContextSource.VELARIS)

    async def _fetch_core(self) -> ContextSlice:
        db = self.db
        inventory = db.query(database.InventoryStates).filter_by(user_id=self.user_id).first()
        slots = inventory.slots if inventory and isinstance(inventory.slots, list) else []
        inventory_items = []
        for entry in slots[:LUNA_CONTEXT_MAX_INVENTORY]:
            if isinstance(entry, dict) and entry.get("label"):
                inventory_items.append({
                    "label": str(entry.get("label"))[:120],
                    "category": str(entry.get("category") or "materials")[:40],
                    "quantity": entry.get("quantity", 1),
                })
        npcs = (
            db.query(database.NpcDepthState)
            .filter_by(user_id=self.user_id)
            .order_by(database.NpcDepthState.last_seen_day.desc().nullslast())
            .limit(12)
            .all()
        )
        value = {
            "inventory": inventory_items,
            "achievements": [],
            "npc_interactions": [
                {
                    "npc_id": row.npc_id,
                    "last_dialogue": row.mood,
                    "interaction_count": row.interactions,
                    "affinity": row.affinity,
                    "last_interaction": row.last_seen_day,
                }
                for row in npcs
            ],
            "world_awareness": {
                "player_location": {
                    "x": getattr(db.query(database.PlayerState).filter_by(user_id=self.user_id).first(), "pos_x", None),
                    "y": getattr(db.query(database.PlayerState).filter_by(user_id=self.user_id).first(), "pos_y", None),
                    "z": getattr(db.query(database.PlayerState).filter_by(user_id=self.user_id).first(), "pos_z", None),
                } if db.query(database.PlayerState).filter_by(user_id=self.user_id).first() else None,
                "current_activity": getattr(db.query(database.GameMissionProgress).filter_by(user_id=self.user_id).first(), "mission_id", None),
                "nearby_npcs": len(npcs),
                "player_relationships": "available",  # Would be fetched from relationship service
                "owned_properties": "available",  # Would be fetched from property service
                "relevant_world_conditions": {
                    "weather": getattr(db.query(database.WorldStates).filter_by(user_id=self.user_id).first(), "weather", None),
                    "season": getattr(db.query(database.WorldStates).filter_by(user_id=self.user_id).first(), "season", None),
                    "time_of_day": getattr(db.query(database.WorldStates).filter_by(user_id=self.user_id).first(), "time_of_day", None),
                },
            },
        }
        return _slice_available(value, ContextSource.GATEWAY_DB)

    async def _fetch_batisse(self) -> ContextSlice:
        try:
            project_id = _resolve_batisse_project_id(self.db, self.user_id)
            if project_id is None:
                return _slice_unavailable("No linked BATISSE project", ContextSource.BATISSE)
            service = get_batisse_service()
            raw = await service.get_geometry(project_id=project_id)
            geometry = raw.get("geometry") if isinstance(raw, dict) and isinstance(raw.get("geometry"), dict) else raw
            if not isinstance(geometry, dict):
                return _slice_unavailable("BATISSE returned no geometry", ContextSource.BATISSE)
            rooms = geometry.get("rooms")
            if not isinstance(rooms, list):
                rooms = [
                    room
                    for floor in geometry.get("floors", []) if isinstance(floor, dict)
                    for room in floor.get("rooms", []) if isinstance(room, dict)
                ]
            current_room = None
            player = self.db.query(database.PlayerState).filter_by(user_id=self.user_id).first()
            player_room = getattr(player, "current_room", None) if player is not None else None
            if player_room:
                matching = next((room for room in rooms if room.get("id") == player_room or room.get("name") == player_room), None)
                current_room = (matching or {}).get("name") or player_room
            if current_room is None and rooms:
                current_room = rooms[0].get("name")
            return _slice_available({
                "project_id": project_id,
                "current_room": current_room,
                "rooms": rooms,
                "room_functions": {},
                "furniture": rooms,
            }, ContextSource.BATISSE)
        except Exception as exc:  # noqa: BLE001 - context fetch must not break chat
            logger.warning("BATISSE context fetch failed: %s", exc)
            return _slice_unavailable(str(exc)[:160], ContextSource.BATISSE)

    async def _fetch_memory(self, query: str = "") -> ContextSlice:
        from .memory import retrieve_relevant_memories
        try:
            facts = retrieve_relevant_memories(self.db, self.user_id, query=query, limit=12).memories
            value = {
                "query": query,
                "relevant_facts": [
                    {
                        "memory_id": row.memory_id,
                        "category": row.category,
                        "content": row.content,
                        "source": row.source,
                        "importance": row.importance,
                        "confidence": row.confidence,
                        "approved": row.approved,
                        "created_at": row.created_at or None,
                    }
                    for row in facts
                ],
                "recent_events": [],
            }
            return _slice_available(value, ContextSource.GATEWAY_DB)
        except Exception:
            logger.exception("unexpected error in %s", "LunaContextEngine._fetch_memory")
            return _slice_available({"relevant_facts": [], "recent_events": [], "query": query}, ContextSource.GATEWAY_DB)

    async def _fetch_npc(self) -> ContextSlice:
        """Nearby NPC/social context for the current user/world state."""
        try:
            now = datetime.now(timezone.utc)
            room = None
            player = self.db.query(database.PlayerState).filter_by(user_id=self.user_id).first()
            world = self.db.query(database.WorldStates).filter_by(user_id=self.user_id).first()
            if world is not None and getattr(world, "active_event", None):
                active_event = world.active_event if isinstance(world.active_event, dict) else {}
            else:
                active_event = {}
            if player is not None:
                room = getattr(player, "current_room", None)
            zone = getattr(player, "zone", None) if player is not None else None
            friendships = (
                self.db.query(NpcFriendship)
                .filter_by(user_id=self.user_id)
                .order_by(NpcFriendship.updated_at.desc())
                .limit(8)
                .all()
            )
            npc_rows = []
            for rel in friendships:
                npc = self.db.query(NpcStates).filter_by(user_id=self.user_id, npc_id=rel.npc_id).first()
                life = self.db.query(NpcLifeState).filter_by(npc_id=rel.npc_id).first()
                npc_rows.append({
                    "npc_id": rel.npc_id,
                    "points": int(rel.points or 0),
                    "last_dialogue": getattr(npc, "last_dialogue", None),
                    "interaction_count": int(getattr(npc, "interaction_count", 0) or 0),
                    "last_interaction": npc.last_interaction.isoformat() if npc is not None and npc.last_interaction else None,
                    "current_activity": getattr(life, "current_activity", None),
                    "current_place": getattr(life, "current_place", None),
                    "mood": getattr(life, "mood", None),
                })
            event_hints = []
            if world is not None and isinstance(getattr(world, "event_hints", None), list):
                event_hints = [str(x)[:120] for x in world.event_hints[-5:] if x]
            value = {
                "room": room,
                "zone": zone,
                "active_event": {k: v for k, v in active_event.items() if k in ("name", "type", "location", "ends_at", "status")} if isinstance(active_event, dict) else {},
                "event_hints": event_hints,
                "relationships": npc_rows,
                "relationship_count": len(npc_rows),
                "as_of": now.isoformat(),
            }
            return _slice_available(value, ContextSource.GATEWAY_DB)
        except Exception:
            logger.warning("unexpected error in %s", "LunaContextEngine._fetch_npc", exc_info=True)
            return _slice_unavailable("npc context unavailable", ContextSource.GATEWAY_DB)


async def build_luna_context(
    user_id: str,
    db: Session,
    wya_token: Optional[str] = None,
    include: Optional[list[str]] = None,
    query: str = "",
) -> LunaContext:
    """Convenience: build a LunaContext for one user."""
    engine = LunaContextEngine(user_id, db, wya_token=wya_token)
    return await engine.aggregate(include=include, query=query)
