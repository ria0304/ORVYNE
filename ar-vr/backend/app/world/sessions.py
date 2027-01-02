"""World runtime server state: destination sessions and journey progress.

The client world runtime (``ar-vr/frontend/src/world``) decides what is on
screen; this module is the server's authoritative record of the things that
must survive a reload or a device change:

- which destination a user entered (and how often), so the world can resume;
- which journey stages are complete, so "Home -> Style -> Shop -> Discover ->
  Drive -> Belong" is cross-device and auditable instead of browser-local.

Both tables are additive additions to the coordination database; no existing
table or endpoint changes. Stage completion is idempotent: a stage is recorded
once, with the world event that completed it.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import database
from ..auth import get_current_user
from ..presence import core as presence
from ..rate_limiter import limiter
from ..services import progression_service, story_service
from . import objects as world_objects

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/world", tags=["world"])

MAX_ID = 80
MAX_SOURCE = 120

# ── Journey model ─────────────────────────────────────────────────────────────
# A stage is completed by something the user actually did in the world, never by
# a timer or by clicking the tracker. Event kinds are world-runtime event kinds
# (see activityBridge.ts) plus a few server-side kinds.
JOURNEY_STAGES: tuple[dict[str, Any], ...] = (
    {"id": "home", "label": "Home", "hint": "Walk around your home"},
    {"id": "style", "label": "Style", "hint": "Open your wardrobe or a fitting room"},
    {"id": "shop", "label": "Shop", "hint": "Step inside the Orvyne Galleria"},
    {"id": "discover", "label": "Discover", "hint": "Visit VELARIS or another district venue"},
    {"id": "drive", "label": "Drive", "hint": "Ride your cruiser"},
    {"id": "belong", "label": "Belong", "hint": "Talk to someone in your neighbourhood"},
)

_STAGE_IDS = tuple(stage["id"] for stage in JOURNEY_STAGES)

# Event kind -> journey stages it can complete.
STAGE_FOR_EVENT: dict[str, tuple[str, ...]] = {
    "destination.entered": ("home", "discover"),
    "home.built": ("home",),
    "room.discovered": ("home",),
    "station.opened": ("style",),
    "outfit.saved": ("style",),
    "garment.tried": ("style",),
    "mall.entered": ("shop",),
    "jewellery.created": ("discover",),
    "vehicle.ridden": ("drive",),
    "presence.player_met": ("belong",),
    "presence.activity_completed": ("belong",),
    "npc.conversation": ("belong",),
    # ActivityBridge progression vocabulary: the frontend bridge sends
    # progressionEvent names (EVENT_XP_RULES keys) to /journey/advance, so
    # both vocabularies must resolve to the same stages or bridge-driven
    # journey progress silently never advances.
    "batisse_home_built": ("home",),
    "room_discovered": ("home",),
    "furniture_placed": ("home",),
    "wardrobe_synced": ("style",),
    "look_saved": ("style",),
    "tryon_generated": ("style",),
    "destination_visited": ("home", "discover"),
    "velaris_design_generated": ("discover",),
    "space_saved": ("discover",),
    "npc_conversation": ("belong",),
    "shared_activity_completed": ("belong",),
    "luna_chat": ("belong",),
}

# Events that only complete a stage in a specific destination context.
_CONTEXT_RULES: dict[str, dict[str, Any]] = {
    "destination.entered": {
        "home": {"destinationKind": "home"},
        "discover": {"destinationKinds": ("interior", "exterior"), "excludeDestinationId": "orvyne-galleria"},
    },
    "destination_visited": {
        "home": {"destinationKind": "home"},
        "discover": {"destinationKinds": ("interior", "exterior"), "excludeDestinationId": "orvyne-galleria"},
    },
}


def stage_ids() -> tuple[str, ...]:
    return _STAGE_IDS


def stages_for_event(event_kind: str, context: Optional[Dict[str, Any]] = None) -> list[str]:
    """Which journey stages one world event completes, honouring context rules."""
    candidates = list(STAGE_FOR_EVENT.get(event_kind, ()))
    rules = _CONTEXT_RULES.get(event_kind)
    if rules and context is not None:
        kept: list[str] = []
        for stage in candidates:
            rule = rules.get(stage)
            if rule is None:
                kept.append(stage)
                continue
            kind = context.get("destinationKind")
            if "destinationKind" in rule and kind != rule["destinationKind"]:
                continue
            if "destinationKinds" in rule and kind not in rule["destinationKinds"]:
                continue
            if "excludeDestinationId" in rule and context.get("destinationId") == rule["excludeDestinationId"]:
                continue
            kept.append(stage)
        return kept
    return candidates


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


# ── Destination sessions ─────────────────────────────────────────────────────

def record_entry(
    db: Session,
    user_id: str,
    destination_id: str,
    *,
    commit: bool = True,
    idempotency_key: str | None = None,
) -> Dict[str, Any]:
    destination = _clean(destination_id, MAX_ID)
    if not destination:
        raise ValueError("destination_id is required")
    key = None
    if idempotency_key is not None:
        key = _clean(idempotency_key, 160)
        if not key:
            raise ValueError("idempotency_key must not be empty")
        previous_key = (
            db.query(database.WorldDestinationEntryKeys)
            .filter_by(idempotency_key=key)
            .first()
        )
        if previous_key is not None:
            if str(previous_key.user_id) != str(user_id) or str(previous_key.destination_id) != destination:
                raise ValueError("idempotency_key belongs to another entry")
            row = db.query(database.WorldDestinationSessions).filter_by(
                user_id=user_id, destination_id=destination,
            ).first()
            if row is not None:
                # Genuine replay: this exact entry key was already processed.
                return _session_payload(row)
        else:
            # Claim the key before touching the visit count so a concurrent
            # replay of the same key cannot increment it twice. The savepoint
            # covers the unique-key conflict without aborting the outer work.
            try:
                with db.begin_nested():
                    db.add(database.WorldDestinationEntryKeys(
                        idempotency_key=key,
                        user_id=user_id,
                        destination_id=destination,
                        created_at=_now(),
                    ))
                    db.flush()
            except IntegrityError:
                previous_key = (
                    db.query(database.WorldDestinationEntryKeys)
                    .filter_by(idempotency_key=key)
                    .first()
                )
                if previous_key is not None:
                    if str(previous_key.user_id) != str(user_id) or str(previous_key.destination_id) != destination:
                        raise ValueError("idempotency_key belongs to another entry") from None
                    row = db.query(database.WorldDestinationSessions).filter_by(
                        user_id=user_id, destination_id=destination,
                    ).first()
                    if row is not None:
                        return _session_payload(row)
    row = db.query(database.WorldDestinationSessions).filter_by(user_id=user_id, destination_id=destination).first()
    if row is None:
        row = database.WorldDestinationSessions(
            user_id=user_id, destination_id=destination, phase="active",
            entered_count=1, last_phase="active", entered_at=_now(),
        )
        db.add(row)
        try:
            with db.begin_nested():
                db.flush()
        except IntegrityError:
            # A concurrent request created the row first; converge on it.
            # The savepoint rollback above already discarded our duplicate.
            row = db.query(database.WorldDestinationSessions).filter_by(
                user_id=user_id, destination_id=destination,
            ).one()
            row.entered_count = int(row.entered_count or 0) + 1
    else:
        row.entered_count = int(row.entered_count or 0) + 1
    row.phase = "active"
    row.last_phase = "active"
    # Only one destination is active per player, so reconnecting/restoring is
    # unambiguous even after a client disconnect without an explicit exit.
    db.query(database.WorldDestinationSessions).filter(
        database.WorldDestinationSessions.user_id == user_id,
        database.WorldDestinationSessions.destination_id != destination,
        database.WorldDestinationSessions.phase == "active",
    ).update({database.WorldDestinationSessions.phase: "idle"}, synchronize_session=False)
    if commit:
        db.commit()
    db.refresh(row)
    return _session_payload(row)


def record_exit(db: Session, user_id: str, destination_id: str, phase: str = "exited", *, commit: bool = True) -> Dict[str, Any]:
    destination = _clean(destination_id, MAX_ID)
    safe_phase = _clean(phase, 16) or "exited"
    row = db.query(database.WorldDestinationSessions).filter_by(user_id=user_id, destination_id=destination).first()
    if row is None:
        # The public route keeps its 404 contract for an unknown session.
        # Internal callers that opt out of committing may treat it as a no-op.
        if commit:
            raise ValueError("No active session for that destination")
        return {"destination_id": destination, "phase": "idle", "last_phase": safe_phase, "entered_count": 0, "entered_at": None, "updated_at": None}
    row.phase = "idle"
    row.last_phase = safe_phase
    if commit:
        db.commit()
    return _session_payload(row)


def _session_payload(row: database.WorldDestinationSessions) -> Dict[str, Any]:
    return {
        "destination_id": row.destination_id,
        "phase": row.phase,
        "last_phase": row.last_phase,
        "entered_count": int(row.entered_count or 0),
        "entered_at": row.entered_at.isoformat() if row.entered_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def list_sessions(db: Session, user_id: str, limit: int = 50) -> list[Dict[str, Any]]:
    rows = (
        db.query(database.WorldDestinationSessions)
        .filter_by(user_id=user_id)
        .order_by(database.WorldDestinationSessions.updated_at.desc())
        .limit(max(1, min(100, limit)))
        .all()
    )
    return [_session_payload(row) for row in rows]


def active_destination(db: Session, user_id: str) -> Optional[str]:
    row = (
        db.query(database.WorldDestinationSessions)
        .filter_by(user_id=user_id, phase="active")
        .order_by(database.WorldDestinationSessions.updated_at.desc())
        .first()
    )
    return row.destination_id if row else None


# ── Journey progress ─────────────────────────────────────────────────────────

def _journey_dedupe_key(user_id: str, event_kind: str, source_event: str, context: Optional[Dict[str, Any]]) -> str:
    """Generate a stable dedupe key for journey progression events.

    Uses user_id + event_kind + source_event (or generated fallback) to ensure
    idempotency across concurrent requests and replays. The key format is
    stable and never changes for the same logical event.
    """
    import hashlib
    raw = f"{user_id}:{event_kind}:{source_event or 'no-source'}"
    if context:
        # Include key context fields so same event in different contexts are separate
        kind = context.get("destinationKind") or context.get("destination_id") or ""
        raw += f":{kind}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def advance_journey(db: Session, user_id: str, event_kind: str, source_event: str = "", context: Optional[Dict[str, Any]] = None, _retry: bool = True, *, commit: bool = True) -> list[str]:
    """Record newly completed journey stages. Returns the stage ids completed now.

    Idempotent under concurrency: a unique (user_id, stage) index means at most
    one row per stage; a losing concurrent insert is retried against the winner.
    Dedupe keys are stable per (user_id, event_kind, source_event, context) tuple,
    so replays never double-award progression.
    """
    wanted = stages_for_event(event_kind, context)
    if not wanted:
        return []
    dedupe_key = _journey_dedupe_key(user_id, event_kind, source_event, context)
    rows = db.query(database.WorldJourneyProgress).filter(
        database.WorldJourneyProgress.user_id == user_id,
        database.WorldJourneyProgress.stage.in_(wanted),
    ).all()
    existing = {row.stage: row for row in rows}
    completed: list[str] = []
    for stage in wanted:
        row = existing.get(stage)
        if row is not None and row.completed:
            continue
        if row is None:
            db.add(database.WorldJourneyProgress(
                user_id=user_id, stage=stage, completed=True,
                completed_at=_now(), source_event=dedupe_key,
            ))
        else:
            row.completed = True
            row.completed_at = _now()
            row.source_event = dedupe_key
        completed.append(stage)
    if not completed:
        return []
    try:
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError:
        if commit:
            db.rollback()
            if _retry:
                return advance_journey(db, user_id, event_kind, source_event, context, _retry=False, commit=commit)
            return []
        # In a caller-managed transaction, let the caller decide (rollback).
        raise
    return completed


def journey_payload(db: Session, user_id: str) -> Dict[str, Any]:
    rows = db.query(database.WorldJourneyProgress).filter_by(user_id=user_id).all()
    by_stage = {row.stage: row for row in rows}
    stages = [
        {
            "id": stage["id"],
            "label": stage["label"],
            "hint": stage["hint"],
            "completed": bool(by_stage.get(stage["id"]) and by_stage[stage["id"]].completed),
            "completed_at": by_stage[stage["id"]].completed_at.isoformat() if by_stage.get(stage["id"]) and by_stage[stage["id"]].completed_at else None,
            "source_event": by_stage[stage["id"]].source_event if by_stage.get(stage["id"]) else None,
        }
        for stage in JOURNEY_STAGES
    ]
    done = sum(1 for stage in stages if stage["completed"])
    next_stage = next((stage for stage in stages if not stage["completed"]), None)
    return {
        "stages": stages,
        "done": done,
        "total": len(stages),
        "percent": round(100 * done / len(stages)) if stages else 0,
        "next": next_stage,
    }


# ── Destination activities ───────────────────────────────────────────────────

def _activity_payload(row: database.WorldActivityCompletions) -> Dict[str, Any]:
    return {
        "destination_id": row.destination_id,
        "activity_id": row.activity_id,
        "shared_with": int(row.shared_with or 0),
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
    }


def _shared_neighbours(destination_id: str, user_id: str) -> int:
    """Count other players currently sharing the same venue scope.

    Presence is process-local by design; when the gateway is distributed the
    count is a best-effort local view rather than a guarantee. It is cosmetic
    metadata, never used to award extra progression.
    """
    try:
        players = presence.get_presence_hub().snapshot(f"venue:{destination_id}")
    except Exception:
        logger.warning("unexpected error in %s", "_shared_neighbours", exc_info=True)
        return 0
    return sum(1 for player in players if player.get("user_id") != user_id)


# Canonical destination-activity catalogue (activity_id -> XP), mirroring the
# frontend `worldDestinations` catalogue + `destinationActivities` slug/mechanic
# rules exactly. The server is authoritative over rewards: a completion is only
# accepted (and only pays XP) when the (destination, activity) pair is in this
# catalogue, so clients cannot mint XP with invented activity ids.
ACTIVITY_XP: Dict[str, int] = {
    "luxury-residences:tour-a-residence": 6, "luxury-residences:decorate-a-room": 6,
    "luxury-residences:host-a-home-visit": 10,
    "apartment-towers:ride-the-elevator": 14, "apartment-towers:visit-the-rooftop": 6,
    "apartment-towers:meet-a-neighbour": 10,
    "waterfront-residences:walk-the-boardwalk": 16, "waterfront-residences:start-the-harbour-ledger": 16,
    "waterfront-residences:photograph-the-harbour": 6,
    "mountain-retreats:hike-the-trail": 14, "mountain-retreats:rest-by-the-fire": 6,
    "mountain-retreats:start-the-long-ascent": 16,
    "countryside-villas:tour-a-villa": 6, "countryside-villas:walk-the-orchard": 16,
    "countryside-villas:garden-at-the-greenhouse": 14,
    "luxury-shopping-avenue:browse-boutiques": 6, "luxury-shopping-avenue:inspect-a-window-display": 14,
    "luxury-shopping-avenue:people-watch-on-a-bench": 10,
    "jewellery-district:visit-the-velaris-atelier": 6, "jewellery-district:inspect-a-gem-display": 14,
    "jewellery-district:attend-a-design-talk": 10,
    "furniture-market:try-a-chair": 6, "furniture-market:compare-materials": 6,
    "furniture-market:collect-a-furniture-design": 6,
    "technology-centre:test-an-avatar-pose": 6, "technology-centre:read-a-tech-display": 14,
    "technology-centre:ride-the-transit-loop": 14,
    "libraries-bookstores:read-a-rare-book": 6, "libraries-bookstores:sit-in-the-reading-room": 6,
    "libraries-bookstores:browse-the-poetry-shelf": 6,
    "food-markets:taste-a-stall": 10, "food-markets:cook-at-the-counter": 14,
    "food-markets:start-the-festival-story": 10,
    "entertainment-complex:play-an-arcade-game": 14, "entertainment-complex:watch-a-short-film": 6,
    "entertainment-complex:ride-the-escalator": 14,
    "orvyne-beach:swim": 14, "orvyne-beach:photograph-the-sunset": 6, "orvyne-beach:walk-the-boardwalk": 16,
    "island-getaway:take-the-ferry": 16, "island-getaway:explore-the-lagoon": 16,
    "island-getaway:picnic-at-the-pavilion": 6,
    "botanical-gardens:walk-the-glasshouse": 16, "botanical-gardens:photograph-a-rare-bloom": 6,
    "botanical-gardens:rest-in-the-shade": 6,
    "theme-parks:ride-the-wheel": 14, "theme-parks:play-a-booth-game": 14, "theme-parks:watch-the-parade": 6,
    "sports-complex:join-a-match": 14, "sports-complex:climb-the-wall": 14,
    "sports-complex:watch-from-the-stands": 6,
    "wellness-centre:soak-in-the-pool": 6, "wellness-centre:rest-in-the-quiet-room": 6,
    "wellness-centre:walk-the-garden": 14,
    "orvyne-museum:attend-an-exhibition": 10, "orvyne-museum:view-a-collection": 6,
    "orvyne-museum:photograph-an-exhibit": 6,
    "art-galleries:view-a-show": 6, "art-galleries:attend-a-talk": 10,
    "art-galleries:leave-a-guestbook-note": 6,
    "historical-quarter:read-a-plaque": 6, "historical-quarter:walk-the-old-streets": 16,
    "historical-quarter:photograph-the-square": 6,
    "concert-venues:watch-a-performance": 14, "concert-venues:tune-the-lights": 14,
    "concert-venues:meet-friends-at-the-stage": 10,
    "theatres:see-a-play": 14, "theatres:read-the-programme": 6, "theatres:explore-the-foyer": 16,
    "cultural-festivals:join-a-seasonal-activity": 6, "cultural-festivals:try-festival-food": 6,
    "cultural-festivals:watch-a-procession": 10,
}


def _activity_dedupe_key(user_id: str, activity_id: str) -> str:
    """Generate a stable dedupe key for activity completions.

    Uses user_id + activity_id to ensure idempotency across concurrent requests
    and replays. The key format matches the progression service's expected format.
    """
    import hashlib
    raw = f"{user_id}:{activity_id}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def complete_activity(db: Session, user_id: str, destination_id: str, activity_id: str) -> Dict[str, Any]:
    """Record one destination activity completion. Idempotent per activity.

    The pair must exist in ACTIVITY_XP (a known destination and one of its
    advertised activities); anything else is rejected so the client cannot
    farm XP with invented ids. XP is awarded server-side, once, at the
    catalogue rate for that activity.
    """
    destination = _clean(destination_id, MAX_ID)
    activity = _clean(activity_id, 120)
    if not destination or not activity:
        raise ValueError("destination_id and activity_id are required")
    xp = ACTIVITY_XP.get(activity)
    if xp is None or not activity.startswith(f"{destination}:"):
        raise ValueError("unknown destination activity")
    dedupe_key = _activity_dedupe_key(user_id, activity)
    existing = (
        db.query(database.WorldActivityCompletions)
        .filter_by(user_id=user_id, activity_id=activity)
        .first()
    )
    if existing is not None:
        return {"activity": _activity_payload(existing), "newly_completed": False}
    row = database.WorldActivityCompletions(
        user_id=user_id, destination_id=destination, activity_id=activity,
        shared_with=_shared_neighbours(destination, user_id),
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent request completed this activity first.
        db.rollback()
        existing = (
            db.query(database.WorldActivityCompletions)
            .filter_by(user_id=user_id, activity_id=activity)
            .first()
        )
        return {"activity": _activity_payload(existing), "newly_completed": False} if existing else {
            "activity": {"destination_id": destination, "activity_id": activity, "shared_with": 0, "completed_at": None},
            "newly_completed": False,
        }
    progression_service.emit_world_event(
        db,
        user_id,
        "destination_activity_completed",
        detail={"destination_id": destination, "activity_id": activity},
        dedupe_key=dedupe_key,
        xp_override=xp,
    )
    db.commit()
    return {"activity": _activity_payload(row), "newly_completed": True}


def list_activity_completions(db: Session, user_id: str, destination_id: Optional[str] = None) -> list[Dict[str, Any]]:
    query = db.query(database.WorldActivityCompletions).filter_by(user_id=user_id)
    destination = _clean(destination_id or "", MAX_ID)
    if destination:
        query = query.filter_by(destination_id=destination)
    rows = query.order_by(database.WorldActivityCompletions.completed_at.desc()).limit(500).all()
    return [_activity_payload(row) for row in rows]


# ── API ──────────────────────────────────────────────────────────────────────

class SessionEnterBody(BaseModel):
    destination_id: str = Field(min_length=1, max_length=MAX_ID)
    destination_kind: str = Field(default="interior", max_length=24)
    category: str = Field(default="recreational", max_length=24)
    idempotency_key: str | None = Field(default=None, max_length=120)


class SessionExitBody(BaseModel):
    destination_id: str = Field(min_length=1, max_length=MAX_ID)
    phase: str = Field(default="exited", max_length=16)
    idempotency_key: str | None = Field(default=None, max_length=120)


class JourneyAdvanceBody(BaseModel):
    event_kind: str = Field(min_length=1, max_length=80)
    source_event: str = Field(default="", max_length=MAX_SOURCE)
    destination_id: str = Field(default="", max_length=MAX_ID)
    destination_kind: str = Field(default="", max_length=24)


class ActivityCompleteBody(BaseModel):
    destination_id: str = Field(min_length=1, max_length=MAX_ID)
    activity_id: str = Field(min_length=1, max_length=120)


@router.post("/sessions/enter", summary="Record entering a world destination")
@limiter.limit("240/minute")
def session_enter(request: Request, response: Response, body: SessionEnterBody, user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = record_entry(db, user_id, body.destination_id, idempotency_key=body.idempotency_key)
        if body.destination_kind:
            advance_journey(
                db, user_id, "destination.entered", source_event="session_enter",
                context={"destinationKind": body.destination_kind, "destinationId": body.destination_id},
            )
        # Product loop: a real entry also banks the destination visit (the
        # discovered-destinations list the world reads back) and advances any
        # commission step waiting on this venue. Best-effort: the session
        # record above must never fail because of these mirrors.
        try:
            world_objects.record_destination_visit(db, user_id, body.destination_id, body.category or "recreational")
            progression_service.emit_world_event(
                db, user_id, "venue_visited",
                detail={"venue_id": body.destination_id},
                dedupe_key=f"venue_visited:{body.destination_id}",
            )
            # Entering a destination is a real "explore" activity for story
            # progression: an active story whose current objective is an
            # explore objective at this landmark advances.
            try:
                story_service.advance_for_activity(db, user_id, "explore", venue_id=body.destination_id)
            except Exception:
                logger.warning("unexpected error in %s", "session_enter", exc_info=True)
                pass
            try:
                story_service.advance_for_activity(db, user_id, "attend", venue_id=body.destination_id)
            except Exception:
                logger.warning("unexpected error in %s", "session_enter", exc_info=True)
                pass
            try:
                # Ambient objectives (location/time/item/relationship) also
                # check on entry: arriving somewhere can be the whole trigger.
                story_service.check_ambient(db, user_id, location_ids=[body.destination_id])
            except Exception:
                logger.warning("unexpected error in %s", "session_enter", exc_info=True)
                pass
            db.commit()
        except Exception:
            logger.warning("unexpected error in %s", "session_enter", exc_info=True)
            db.rollback()
        return result
    finally:
        db.close()


@router.post("/sessions/exit", summary="Record leaving a world destination")
@limiter.limit("240/minute")
def session_exit(request: Request, response: Response, body: SessionExitBody, user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            return record_exit(db, user_id, body.destination_id, body.phase)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
    finally:
        db.close()


@router.get("/sessions", summary="My recent world destination sessions")
def sessions_list(user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"sessions": list_sessions(db, user_id), "active": active_destination(db, user_id)}
    finally:
        db.close()


@router.get("/journey", summary="My journey progress (server-authoritative)")
def journey_get(user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return journey_payload(db, user_id)
    finally:
        db.close()


@router.post("/journey/advance", summary="Advance journey progress from a world event")
@limiter.limit("240/minute")
def journey_advance(request: Request, response: Response, body: JourneyAdvanceBody, user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        completed = advance_journey(
            db, user_id, body.event_kind, source_event=body.source_event,
            context={"destinationId": body.destination_id, "destinationKind": body.destination_kind} if body.destination_id or body.destination_kind else None,
        )
        # XP: most bridge kinds are already recorded (with their own dedupe
        # keys) by the endpoint that performed the action, so emitting here
        # would double-award. batisse_home_built is the exception — no
        # endpoint records it — so it is emitted here, deduped durably by
        # the bridge's source_event (once-ever fallback without one).
        if body.event_kind == "batisse_home_built":
            progression_service.emit_world_event(
                db, user_id, "batisse_home_built",
                detail={"destination_id": body.destination_id},
                dedupe_key=body.source_event.strip() or f"batisse_home_built:{user_id}",
            )
            db.commit()
        return {"completed": completed, "journey": journey_payload(db, user_id)}
    finally:
        db.close()


@router.post("/activities/complete", summary="Record a completed destination activity")
@limiter.limit("240/minute")
def activity_complete(request: Request, response: Response, body: ActivityCompleteBody, user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            return complete_activity(db, user_id, body.destination_id, body.activity_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    finally:
        db.close()


@router.get("/activities", summary="Destination activities the user has completed")
def activities_list(destination_id: str = "", user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"activities": list_activity_completions(db, user_id, destination_id or None)}
    finally:
        db.close()
