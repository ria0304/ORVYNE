"""Reusable interactive world objects.

The ORVYNE world contains doors, elevators, vending machines, benches and
streetlights. Instead of writing one handler per object, every object declares
a *kind*; a kind owns a small, validated state machine and a list of actions.
This module is the single server-authoritative implementation of that
behaviour, and it persists only the state bag in
``interactive_object_states``.

Interaction is scoped to the authenticated user by default (your home door is
yours alone). Public venue objects may opt into *shared* state
(``shared=True``, never for the ``home`` location): they persist once under a
deterministic ``shared:<location>`` owner, every visitor's transitions apply
to that one row under its lock, and listing a venue merges the shared rows
over any legacy per-user rows — so two people in the same room, and anyone
who joins later, see the same lights/climate/doors. ``interaction_count`` is
the row's monotonic version: clients apply peer broadcasts in version order.
Object keys are stable identifiers chosen by the scene (for example
``home:kitchen:door``), so state survives reloads.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import database

logger = logging.getLogger(__name__)

MAX_OBJECT_KEY = 120
MAX_LOCATION = 80

# One declarative definition per object kind. ``actions`` maps an action to the
# state transition it performs. Keeping transitions here means a new object
# only needs a definition, not new endpoint or persistence code.
OBJECT_KINDS: Dict[str, Dict[str, Any]] = {
    "door": {
        "label": "Door",
        "default_state": {"open": False, "locked": False},
        "actions": ("open", "close", "lock", "unlock", "inspect"),
    },
    "elevator": {
        "label": "Elevator",
        "default_state": {"floor": 0, "max_floor": 3, "doors_open": False},
        "actions": ("call", "ride_up", "ride_down", "open_doors", "close_doors", "inspect"),
    },
    "escalator": {
        "label": "Escalator",
        "default_state": {"direction": "up"},
        "actions": ("ride_up", "ride_down", "inspect"),
    },
    "furniture": {
        "label": "Interactive furniture",
        "default_state": {"occupied": False, "mode": "idle"},
        "actions": ("sit", "stand", "inspect"),
    },
    "info_display": {
        "label": "Public information display",
        "default_state": {"page": 0},
        "actions": ("read", "next", "inspect"),
    },
    "vending_machine": {
        "label": "Vending machine",
        "default_state": {"dispensed": 0, "last_item": None},
        "actions": ("browse", "dispense", "inspect"),
    },
    "atm": {
        "label": "Virtual-credit ATM",
        "default_state": {"last_action": None},
        "actions": ("balance", "inspect"),
    },
    "bench": {
        "label": "Bench",
        "default_state": {"occupied": False},
        "actions": ("sit", "stand", "inspect"),
    },
    "sign": {
        "label": "Interactive sign",
        "default_state": {"reads": 0},
        "actions": ("read", "inspect"),
    },
    "streetlight": {
        "label": "Streetlight",
        "default_state": {"on": True},
        "actions": ("toggle", "inspect"),
    },
    "decoration": {
        "label": "Decorative object",
        "default_state": {"rotation": 0},
        "actions": ("rotate", "inspect"),
    },
    "transit_interface": {
        "label": "Public transport interface",
        "default_state": {"route": "orvyne-loop"},
        "actions": ("routes", "depart", "inspect"),
    },
    "environmental_control": {
        "label": "Environmental controls",
        "default_state": {"preset": "day"},
        "actions": ("cycle", "inspect"),
    },
    "activity": {
        "label": "Shared activity point",
        "default_state": {
            "participants": [],
            "max_participants": 8,
            "activity": "gathering",
            "started": False,
        },
        "actions": ("join", "leave", "start", "end", "inspect"),
    },
}

ENVIRONMENT_PRESETS = ("day", "evening", "night", "rain", "clear")

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class WorldObjectError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _user_lock(user_id: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(user_id, threading.RLock())


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _clean_key(value: str) -> str:
    key = (value or "").strip()
    if not key:
        raise WorldObjectError(422, "object_key is required")
    if len(key) > MAX_OBJECT_KEY:
        raise WorldObjectError(422, f"object_key must be at most {MAX_OBJECT_KEY} characters")
    return key


def _definition(kind: str) -> Dict[str, Any]:
    definition = OBJECT_KINDS.get((kind or "").strip().lower())
    if definition is None:
        raise WorldObjectError(422, f"Unsupported object kind: {kind or '(missing)'}")
    return definition


def kinds() -> list[Dict[str, Any]]:
    return [
        {"kind": key, "label": value["label"], "actions": list(value["actions"]), "default_state": dict(value["default_state"])}
        for key, value in OBJECT_KINDS.items()
    ]


def _row_payload(row: database.InteractiveObjectStates) -> Dict[str, Any]:
    version = int(row.interaction_count or 0)
    return {
        "object_key": row.object_key,
        "location_id": row.location_id,
        "kind": row.kind,
        "state": dict(row.state or {}),
        "interaction_count": version,
        "version": version,
        "shared": str(row.user_id or "").startswith("shared:"),
        "last_interacted_at": row.last_interacted_at.isoformat() if row.last_interacted_at else None,
    }


def _owner_id(user_id: str, location_id: str, shared: bool) -> str:
    """Row owner for one object: the user, or the venue-wide shared owner.

    Sharing never applies to the ``home`` location — a home door stays
    per-user no matter what a client asks for.
    """
    location = (location_id or "home").strip()[:MAX_LOCATION] or "home"
    if shared and location != "home":
        return f"shared:{location}"
    return user_id


def get_or_create(db: Session, user_id: str, object_key: str, kind: str, location_id: str = "home", *, shared: bool = False) -> database.InteractiveObjectStates:
    key = _clean_key(object_key)
    definition = _definition(kind)
    location = (location_id or "home").strip()[:MAX_LOCATION] or "home"
    owner = _owner_id(user_id, location, shared)
    row = db.query(database.InteractiveObjectStates).filter_by(user_id=owner, object_key=key).first()
    if row is None:
        row = database.InteractiveObjectStates(
            user_id=owner,
            object_key=key,
            location_id=location,
            kind=kind.strip().lower(),
            state=dict(definition["default_state"]),
            interaction_count=0,
        )
        db.add(row)
        try:
            with db.begin_nested():
                db.flush()
            db.commit()
            db.refresh(row)
        except IntegrityError:
            # Another process created the same object row first; converge on it.
            db.rollback()
            row = db.query(database.InteractiveObjectStates).filter_by(
                user_id=owner, object_key=key,
            ).one()
    if row.kind != kind.strip().lower():
        raise WorldObjectError(409, f"Object '{key}' is registered as {row.kind}, not {kind}")
    return row


def inspect(db: Session, user_id: str, object_key: str, kind: str, location_id: str = "home", *, shared: bool = False) -> Dict[str, Any]:
    row = get_or_create(db, user_id, object_key, kind, location_id, shared=shared)
    definition = _definition(row.kind)
    return {
        **_row_payload(row),
        "label": definition["label"],
        "available_actions": list(definition["actions"]),
    }


def _transition(kind: str, state: Dict[str, Any], action: str, payload: Optional[Dict[str, Any]]) -> tuple[Dict[str, Any], Dict[str, Any]]:
    extra: Dict[str, Any] = {}
    if kind == "door":
        if action == "open":
            if state.get("locked"):
                raise WorldObjectError(409, "The door is locked")
            state["open"] = True
        elif action == "close":
            state["open"] = False
        elif action == "lock":
            state["locked"] = True
            state["open"] = False
        elif action == "unlock":
            state["locked"] = False
    elif kind == "elevator":
        floor = int(state.get("floor", 0))
        top = int(state.get("max_floor", 3))
        if action == "call":
            state["doors_open"] = True
        elif action == "ride_up":
            floor = min(top, floor + 1)
        elif action == "ride_down":
            floor = max(0, floor - 1)
        elif action == "open_doors":
            state["doors_open"] = True
        elif action == "close_doors":
            state["doors_open"] = False
        state["floor"] = floor
    elif kind == "escalator":
        state["direction"] = "up" if action == "ride_up" else "down"
    elif kind in ("furniture", "bench"):
        state["occupied"] = action == "sit"
        if kind == "furniture":
            state["mode"] = "seated" if action == "sit" else "idle"
    elif kind == "info_display":
        state["page"] = int(state.get("page", 0)) + (1 if action == "next" else 0)
    elif kind == "vending_machine":
        if action == "dispense":
            item = str((payload or {}).get("item") or "").strip()[:60]
            if not item:
                raise WorldObjectError(422, "Choose an item to dispense")
            state["dispensed"] = int(state.get("dispensed", 0)) + 1
            state["last_item"] = item
    elif kind == "atm":
        if action == "balance":
            state["last_action"] = "balance"
            extra["note"] = "Virtual Orvyne credits only; the wallet balance is read from the mall wallet API."
    elif kind == "sign":
        state["reads"] = int(state.get("reads", 0)) + 1
    elif kind == "streetlight":
        state["on"] = not bool(state.get("on", True))
    elif kind == "decoration":
        state["rotation"] = (int(state.get("rotation", 0)) + 90) % 360
    elif kind == "transit_interface":
        if action == "depart":
            state["last_departure"] = time.time()
            extra["note"] = "Record the destination with /api/world/destinations/{id}/visit."
    elif kind == "environmental_control":
        current = state.get("preset", "day")
        index = ENVIRONMENT_PRESETS.index(current) if current in ENVIRONMENT_PRESETS else 0
        state["preset"] = ENVIRONMENT_PRESETS[(index + 1) % len(ENVIRONMENT_PRESETS)]
    elif kind == "activity":
        # Collaborative activity: many players share one object state. The
        # compare-and-swap version below serialises joins/leaves, so the
        # participant list is never lost to a concurrent update.
        participants = [str(p) for p in (state.get("participants") or [])]
        actor = str((payload or {}).get("user_id") or "")
        limit = max(1, int(state.get("max_participants") or 8))
        if action in ("join", "leave", "start", "end") and not actor:
            raise WorldObjectError(422, "An authenticated user is required for this activity action")
        if action == "join":
            if actor not in participants:
                if len(participants) >= limit:
                    raise WorldObjectError(409, "This activity is full")
                participants.append(actor)
        elif action == "leave":
            participants = [p for p in participants if p != actor]
            if not participants:
                state["started"] = False
        elif action == "start":
            if len(participants) < 2:
                raise WorldObjectError(409, "At least two participants are needed to start")
            if actor not in participants:
                raise WorldObjectError(409, "Join the activity before starting it")
            state["started"] = True
        elif action == "end":
            if actor not in participants:
                raise WorldObjectError(409, "Only participants can end this activity")
            state["started"] = False
        state["participants"] = participants
        extra["participants"] = participants
    return state, extra


def interact(
    db: Session,
    user_id: str,
    object_key: str,
    kind: str,
    action: str,
    *,
    location_id: str = "home",
    payload: Optional[Dict[str, Any]] = None,
    shared: bool = False,
) -> Dict[str, Any]:
    """Apply one action to an object and persist the resulting state.

    Unknown actions are rejected. State transitions are deterministic, so two
    clients observing the same object converge on the same state after an
    interaction. The write is an atomic compare-and-swap on the row's version
    (``interaction_count``), so concurrent interactions — including from other
    gateway processes — serialise instead of silently losing a transition.
    """
    action = (action or "").strip().lower()
    definition = _definition(kind)
    if action not in definition["actions"]:
        raise WorldObjectError(422, f"Unsupported action '{action}' for {kind}; use one of {', '.join(definition['actions'])}")

    owner = _owner_id(user_id, location_id, shared)
    # The acting user is part of the state transition for multi-user objects
    # (e.g. collaborative activities); never mutate the caller's payload.
    effective_payload = {**(payload or {}), "user_id": user_id}
    with _user_lock(owner):
        for _ in range(8):
            row = get_or_create(db, user_id, object_key, kind, location_id, shared=shared)
            db.refresh(row)
            state = {**definition["default_state"], **(row.state or {})}
            state, extra = _transition(row.kind, state, action, effective_payload)
            expected_version = int(row.interaction_count or 0)
            result = db.execute(
                update(database.InteractiveObjectStates)
                .where(
                    database.InteractiveObjectStates.id == row.id,
                    database.InteractiveObjectStates.interaction_count == expected_version,
                )
                .values(
                    state=state,
                    interaction_count=expected_version + 1,
                    last_interacted_at=_now(),
                )
            )
            if int(result.rowcount or 0) == 1:
                db.commit()
                db.refresh(row)
                try:
                    from . import history

                    history.enqueue_world_change(
                        db, owner, "object",
                        {
                            "object_key": row.object_key,
                            "kind": row.kind,
                            "state": dict(row.state or {}),
                            "version": int(row.interaction_count or 0),
                        },
                        changed_by=user_id,
                        reason=f"action:{action}",
                    )
                except Exception:  # history is best-effort, never blocks interaction
                    logger.warning("object history enqueue skipped", exc_info=True)
                return {**_row_payload(row), "action": action, "available_actions": list(definition["actions"]), **extra}
            db.rollback()
        raise WorldObjectError(409, "The object changed concurrently; please retry")


def list_objects(db: Session, user_id: str, location_id: Optional[str] = None) -> list[Dict[str, Any]]:
    """The user's rows, with shared venue rows merged in for that location.

    A late joiner of a public venue therefore loads the room's current shared
    lights/climate/doors even if they never touched them (shared rows win
    over any legacy per-user row for the same object).
    """
    query = db.query(database.InteractiveObjectStates).filter_by(user_id=user_id)
    if location_id:
        query = query.filter_by(location_id=location_id)
    rows = query.order_by(database.InteractiveObjectStates.id.asc()).all()
    if location_id and location_id != "home":
        shared_rows = (
            db.query(database.InteractiveObjectStates)
            .filter_by(user_id=_owner_id(user_id, location_id, True), location_id=location_id)
            .order_by(database.InteractiveObjectStates.id.asc())
            .all()
        )
        if shared_rows:
            by_key = {row.object_key: row for row in rows}
            for row in shared_rows:
                by_key[row.object_key] = row
            rows = sorted(by_key.values(), key=lambda r: r.id)
    return [_row_payload(row) for row in rows]


def record_destination_visit(
    db: Session, user_id: str, destination_id: str, category: str = "recreational", *, commit: bool = True,
) -> Dict[str, Any]:
    dest = (destination_id or "").strip()[:80]
    if not dest:
        raise WorldObjectError(422, "destination_id is required")
    row = db.query(database.WorldDestinationVisits).filter_by(user_id=user_id, destination_id=dest).first()
    if row is None:
        row = database.WorldDestinationVisits(
            user_id=user_id,
            destination_id=dest,
            category=(category or "recreational")[:24],
            visit_count=1,
        )
        db.add(row)
        try:
            with db.begin_nested():
                db.flush()
        except IntegrityError:
            # Another process recorded the first visit; converge and increment.
            row = db.query(database.WorldDestinationVisits).filter_by(
                user_id=user_id, destination_id=dest,
            ).one()
            db.execute(
                update(database.WorldDestinationVisits)
                .where(database.WorldDestinationVisits.id == row.id)
                .values(
                    visit_count=database.WorldDestinationVisits.visit_count + 1,
                    last_visited_at=_now(),
                )
            )
        else:
            if commit:
                db.commit()
                db.refresh(row)
            return {
                "destination_id": row.destination_id,
                "category": row.category,
                "visit_count": row.visit_count,
                "first_visited_at": row.first_visited_at.isoformat() if row.first_visited_at else None,
                "last_visited_at": row.last_visited_at.isoformat() if row.last_visited_at else None,
            }
    else:
        # Atomic increment so concurrent visits from two devices are not lost.
        db.execute(
            update(database.WorldDestinationVisits)
            .where(database.WorldDestinationVisits.id == row.id)
            .values(
                visit_count=database.WorldDestinationVisits.visit_count + 1,
                last_visited_at=_now(),
            )
        )
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return {
        "destination_id": row.destination_id,
        "category": row.category,
        "visit_count": row.visit_count,
        "first_visited_at": row.first_visited_at.isoformat() if row.first_visited_at else None,
        "last_visited_at": row.last_visited_at.isoformat() if row.last_visited_at else None,
    }


def list_destination_visits(db: Session, user_id: str) -> list[Dict[str, Any]]:
    rows = db.query(database.WorldDestinationVisits).filter_by(user_id=user_id).order_by(database.WorldDestinationVisits.last_visited_at.desc()).all()
    return [
        {
            "destination_id": row.destination_id,
            "category": row.category,
            "visit_count": row.visit_count,
            "first_visited_at": row.first_visited_at.isoformat() if row.first_visited_at else None,
            "last_visited_at": row.last_visited_at.isoformat() if row.last_visited_at else None,
        }
        for row in rows
    ]
