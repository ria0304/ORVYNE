"""Virtual pet ecosystem.

Pets are long-lived inhabitants of a user's home. This module owns their
server-authoritative needs model so the browser can never grant itself care
effects:

- needs decay from the last care time using real elapsed time (no worker);
- each care action restores specific needs and has its own cooldown;
- every action is written to an append-only event log;
- all lookups are scoped to the authenticated owner.

The 3D behaviour (wandering, following, animation) is client-side and works
without this service, but only this service can change a pet's needs.
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from . import database

SPECIES = ("dog", "cat", "bird")
ACCESSORIES = ("none", "collar", "bandana", "hat")
MAX_PETS = 2

NEED_KEYS = ("fullness", "happiness", "energy", "hygiene", "bond")

DEFAULT_NEEDS = {"fullness": 85, "happiness": 80, "energy": 85, "hygiene": 85, "bond": 15}

# Points lost per real hour. Bond is slow so a beloved pet keeps its relationship.
DECAY_PER_HOUR = {"fullness": 5.0, "happiness": 3.0, "energy": 4.0, "hygiene": 2.0, "bond": 0.5}
MAX_DECAY_HOURS = 72.0

# Each action has a cooldown in seconds and clamped effects.
ACTIONS: Dict[str, Dict[str, Any]] = {
    "feed": {"label": "Feed", "cooldown": 120, "effects": {"fullness": 24, "happiness": 4}},
    "play": {"label": "Play", "cooldown": 60, "effects": {"happiness": 18, "bond": 6, "energy": -10, "fullness": -4}},
    "groom": {"label": "Groom", "cooldown": 180, "effects": {"hygiene": 26, "happiness": 4}},
    "rest": {"label": "Rest", "cooldown": 300, "effects": {"energy": 28, "happiness": 2}},
    "walk": {"label": "Walk", "cooldown": 120, "effects": {"happiness": 12, "bond": 8, "energy": -12, "hygiene": -8, "fullness": -6}},
    "train": {"label": "Train", "cooldown": 180, "effects": {"bond": 10, "happiness": 5, "energy": -8}},
}

DEFAULT_COAT = {"dog": "#c9a96e", "cat": "#8d99ae", "bird": "#7fbfa8"}
MAX_NAME_LENGTH = 40

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class PetError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _user_lock(user_id: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(user_id, threading.RLock())


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive_utc(value: Optional[datetime]) -> datetime:
    if value is None:
        return _now()
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _clamp(value: float) -> int:
    return int(round(max(0.0, min(100.0, value))))


def _json_dict(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def compute_needs(row: database.Pets, now: Optional[datetime] = None) -> Dict[str, int]:
    """Needs after real-time decay since the last care action."""
    current = _now() if now is None else now
    stored = _json_dict(row.needs)
    needs = {key: float(stored.get(key, DEFAULT_NEEDS[key])) for key in NEED_KEYS}
    elapsed_hours = max(0.0, (current - _naive_utc(row.last_cared_at)).total_seconds() / 3600.0)
    elapsed_hours = min(elapsed_hours, MAX_DECAY_HOURS)
    for key in NEED_KEYS:
        needs[key] = max(0.0, min(100.0, needs[key] - DECAY_PER_HOUR[key] * elapsed_hours))
    return {key: _clamp(value) for key, value in needs.items()}


def mood_for(needs: Dict[str, int]) -> str:
    """One prioritised mood label shared by the UI and the 3D behaviour."""
    if needs.get("energy", 0) <= 20:
        return "sleepy"
    if needs.get("fullness", 0) <= 20:
        return "hungry"
    if needs.get("happiness", 0) >= 70 and needs.get("hygiene", 0) >= 40:
        return "happy"
    average = sum(needs.values()) / max(1, len(needs))
    if average < 35:
        return "sad"
    return "content"


def cooldown_remaining(row: database.Pets, action: str, now_epoch: Optional[float] = None) -> int:
    current = time.time() if now_epoch is None else now_epoch
    cooldowns = _json_dict(row.cooldowns)
    last = cooldowns.get(action)
    if not isinstance(last, (int, float)):
        return 0
    remaining = float(last) + float(ACTIONS[action]["cooldown"]) - current
    return int(max(0, remaining))


def serialize_pet(row: database.Pets, now: Optional[datetime] = None, now_epoch: Optional[float] = None) -> Dict[str, Any]:
    needs = compute_needs(row, now)
    return {
        "pet_id": row.pet_id,
        "species": row.species,
        "name": row.name,
        "coat_color": row.coat_color,
        "accessory": row.accessory,
        "needs": needs,
        "mood": mood_for(needs),
        "cooldowns": {action: cooldown_remaining(row, action, now_epoch) for action in ACTIONS},
        "adopted_at": row.created_at.isoformat() if row.created_at else None,
        "last_cared_at": _naive_utc(row.last_cared_at).isoformat(),
    }


def list_pets(db: Session, user_id: str) -> list[Dict[str, Any]]:
    rows = (
        db.query(database.Pets)
        .filter_by(user_id=user_id)
        .order_by(database.Pets.id.asc())
        .all()
    )
    return [serialize_pet(row) for row in rows]


def get_pet(db: Session, user_id: str, pet_id: str) -> database.Pets:
    row = db.query(database.Pets).filter_by(user_id=user_id, pet_id=pet_id).first()
    if row is None:
        # 404, not 403: never reveal that another user's pet exists.
        raise PetError(404, "Pet not found")
    return row


def adopt(
    db: Session,
    user_id: str,
    species: str,
    name: str,
    coat_color: Optional[str] = None,
) -> Dict[str, Any]:
    species = (species or "").strip().lower()
    if species not in SPECIES:
        raise PetError(422, f"Unsupported species: {species or '(missing)'}")
    cleaned_name = " ".join((name or "").split())[:MAX_NAME_LENGTH]
    if not cleaned_name:
        raise PetError(422, "Pet name must contain at least one visible character")

    with _user_lock(user_id):
        count = db.query(database.Pets).filter_by(user_id=user_id).count()
        if count >= MAX_PETS:
            raise PetError(409, f"You can adopt at most {MAX_PETS} pets")

        row = database.Pets(
            user_id=user_id,
            pet_id=f"pet_{uuid.uuid4().hex[:16]}",
            species=species,
            name=cleaned_name,
            coat_color=coat_color or DEFAULT_COAT[species],
            accessory="none",
            needs=dict(DEFAULT_NEEDS),
            cooldowns={},
            last_cared_at=_now(),
        )
        db.add(row)
        db.add(database.PetEvents(user_id=user_id, pet_id=row.pet_id, action="adopt", detail={"species": species}))
        db.commit()
        db.refresh(row)
        return serialize_pet(row)


def update_pet(
    db: Session,
    user_id: str,
    pet_id: str,
    *,
    name: Optional[str] = None,
    coat_color: Optional[str] = None,
    accessory: Optional[str] = None,
) -> Dict[str, Any]:
    row = get_pet(db, user_id, pet_id)
    if name is not None:
        cleaned = " ".join(name.split())[:MAX_NAME_LENGTH]
        if not cleaned:
            raise PetError(422, "Pet name must contain at least one visible character")
        row.name = cleaned
    if coat_color is not None:
        row.coat_color = coat_color.strip().lower()
    if accessory is not None:
        if accessory not in ACCESSORIES:
            raise PetError(422, f"Unsupported accessory: {accessory}")
        row.accessory = accessory
    db.commit()
    db.refresh(row)
    return serialize_pet(row)


def care(db: Session, user_id: str, pet_id: str, action: str) -> Dict[str, Any]:
    action = (action or "").strip().lower()
    if action not in ACTIONS:
        raise PetError(422, f"Unsupported care action: {action or '(missing)'}")

    with _user_lock(user_id):
        row = get_pet(db, user_id, pet_id)
        now = _now()
        now_epoch = time.time()
        remaining = cooldown_remaining(row, action, now_epoch)
        if remaining > 0:
            raise PetError(429, f"{ACTIONS[action]['label']} is on cooldown for {remaining}s")

        # Apply decay first so care restores from the true current state.
        needs = {key: float(value) for key, value in compute_needs(row, now).items()}
        for key, delta in ACTIONS[action]["effects"].items():
            needs[key] = max(0.0, min(100.0, needs.get(key, 0.0) + float(delta)))
        row.needs = {key: _clamp(value) for key, value in needs.items()}
        row.last_cared_at = now
        cooldowns = _json_dict(row.cooldowns)
        cooldowns[action] = now_epoch
        row.cooldowns = cooldowns
        db.add(database.PetEvents(
            user_id=user_id,
            pet_id=pet_id,
            action=action,
            detail={"needs": row.needs, "mood": mood_for(row.needs)},
        ))
        db.commit()
        db.refresh(row)
        return serialize_pet(row, now, now_epoch)
