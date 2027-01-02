"""NPC 2.0 life-simulation endpoints.

The simulation itself lives in ``npc_life`` and is world-scoped; these routes
only resolve the authoritative game time, call the pure functions and persist
the result with optimistic versioning.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .. import database
from ..auth import get_current_user
from ..game import clock as game_clock
from ..job_worker import submit_job
from ..npc import conversation as npc_conversation
from ..npc import life as npc_life
from ..npc import player_economy as npc_player_economy
from ..npc import population as npc_population
from ..npc import runtime as npc_runtime
from ..npc import society as npc_society
from ..npc import story as npc_story
from ..npc import world as npc_world

router = APIRouter()


def _game_time(db: Any, user_id: str, day: Optional[int], hour: Optional[float]) -> float:
    """Authoritative game time as day + fraction.

    Explicit day/hour win (used by tests and tooling); otherwise the user's
    anchored world clock supplies the day and its stored fraction the hour.
    """
    world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if day is None:
        anchor = getattr(world, "game_clock_anchor_at", None) if world is not None else None
        day = game_clock.derived_day(anchor) if anchor is not None else 0
    if hour is None:
        fraction = float(world.time_of_day) if world is not None and world.time_of_day is not None else 0.35
        hour = (fraction * 24.0) % 24.0
    if not math.isfinite(float(hour)) or not 0.0 <= float(hour) <= 24.0:
        raise HTTPException(status_code=422, detail="hour must be between 0 and 24")
    return max(0.0, float(day)) + min(float(hour), 23.99) / 24.0


class SimulateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: Optional[int] = None
    hour: Optional[float] = None
    weather: Optional[str] = None
    nearby: list[str] = Field(default_factory=list)


class DecideBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: Optional[int] = None
    hour: Optional[float] = None
    weather: str = "clear"
    nearby: list[str] = Field(default_factory=list)


class InteractBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str = "chat"
    note: str = ""
    gift: Optional[str] = None
    day: Optional[int] = None
    hour: Optional[float] = None


class NpcPairBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    other_npc_id: str
    kind: str = "chat"
    note: str = ""
    day: Optional[int] = None
    hour: Optional[float] = None


class ConverseBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    other_npc_id: str
    day: Optional[int] = None
    hour: Optional[float] = None
    weather: str = "clear"
    place: str = "plaza"
    max_turns: int = Field(default=6, ge=2, le=12)
    allow_gossip: bool = True


class GroupConverseBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    npc_ids: list[str] = Field(min_length=2, max_length=6)
    day: Optional[int] = None
    hour: Optional[float] = None
    place: str = "plaza"
    max_turns: int = Field(default=8, ge=2, le=12)


class SocietyDayBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: Optional[int] = None
    hour: Optional[float] = None


class WorkBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    hours: float = Field(default=6.0, ge=0.0, le=12.0)
    day: Optional[int] = None
    hour: Optional[float] = None


class MoneyBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    action: str = "earn"  # earn | spend | loan | repay | transfer
    amount: float = Field(gt=0)
    reason: str = ""
    other_npc_id: Optional[str] = None
    day: Optional[int] = None
    hour: Optional[float] = None


class EducationBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    action: str = "study"  # enrol | study
    programme: str = "certificate"
    hours: float = Field(default=2.0, ge=0.0, le=8.0)
    day: Optional[int] = None
    hour: Optional[float] = None


class BusinessBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    action: str = "open"  # open | hire | price | close
    name: str = ""
    kind: str = "shop"
    capital: float = 80.0
    employee_npc_id: Optional[str] = None
    price_index: float = 1.0
    day: Optional[int] = None
    hour: Optional[float] = None


class BusinessPatronageBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    amount: int = Field(default=25, ge=1, le=npc_player_economy.MAX_PATRONAGE_CREDITS)
    idempotency_key: Optional[str] = Field(default=None, max_length=80)
    day: Optional[int] = None
    hour: Optional[float] = None


class StoryAdvanceBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: Optional[int] = None
    hour: Optional[float] = None


class WitnessBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    actor_npc_id: str
    action: str = "helpful"
    severity: float = Field(default=1.0, ge=0.1, le=3.0)
    community: Optional[str] = None
    day: Optional[int] = None
    hour: Optional[float] = None


class ReactBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stimulus: str = "greeting"
    context: str = ""
    day: Optional[int] = None
    hour: Optional[float] = None


class JourneyBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    destination: str
    mode: Optional[str] = None
    weather: str = "clear"
    avoid: list[str] = Field(default_factory=list)
    advance_hours: float = Field(default=0.0, ge=0.0, le=24.0)
    day: Optional[int] = None
    hour: Optional[float] = None


class ShareMemoryBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    target_npc_id: str
    memory_id: str
    as_rumour: bool = True


def _load(db: Any, npc_id: str) -> Any:
    return npc_life.load_or_create(db, npc_id)


@router.get("/api/npc-life/businesses", tags=["npc"], summary="NPC-owned business directory")
def npc_life_businesses(
    query: str = "",
    limit: int = Query(default=50, ge=1, le=100),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, **npc_player_economy.list_businesses(db, query=query, limit=limit)}
    finally:
        db.close()


@router.get("/api/npc-life/social-bonds", tags=["npc"], summary="Your relationship summary with several NPCs")
def npc_life_social_bonds(
    npc_ids: str = Query(default=""),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """One bounded read for the Lane friends panel: kind, warmth and milestones."""
    ids: list[str] = []
    for raw in str(npc_ids or "").split(","):
        cleaned = raw.strip()[:80]
        if cleaned and cleaned not in ids:
            ids.append(cleaned)
    ids = ids[:32]
    db = database.get_db_session()
    try:
        from ..npc import state as npc_state

        rows = db.query(database.NpcLifeState).filter(database.NpcLifeState.npc_id.in_(ids)).all() if ids else []
        by_id = {str(row.npc_id): row for row in rows}
        depth_by_id = {
            str(row.npc_id): row
            for row in (db.query(database.NpcDepthState).filter(
                database.NpcDepthState.user_id == auth_user_id,
                database.NpcDepthState.npc_id.in_(ids),
            ).all() if ids else [])
        }
        legacy_by_id = {
            str(row.npc_id): row
            for row in (db.query(database.NpcStates).filter(
                database.NpcStates.user_id == auth_user_id,
                database.NpcStates.npc_id.in_(ids),
            ).all() if ids else [])
        }
        friendship_by_id = {
            str(row.npc_id): row
            for row in (db.query(database.NpcFriendship).filter(
                database.NpcFriendship.user_id == auth_user_id,
                database.NpcFriendship.npc_id.in_(ids),
            ).all() if ids else [])
        }
        bonds = []
        for npc_id in ids:
            state = by_id.get(npc_id)
            record = dict(((state.relationships or {}) if state is not None else {}).get(auth_user_id) or {})
            deep = npc_state.deep_state_from_rows(
                user_id=auth_user_id, npc_id=npc_id, life_state=state,
                depth_row=depth_by_id.get(npc_id),
                legacy_row=legacy_by_id.get(npc_id),
                friendship_row=friendship_by_id.get(npc_id),
                now=float(getattr(state, "simulated_until", 0.0) or 0.0) if state is not None else None,
            )
            bonds.append({
                "npc_id": npc_id,
                "name": state.name if state is not None else npc_id,
                "kind": str(record.get("kind") or "stranger"),
                "trust": round(float(record.get("trust", 0.0)), 3),
                "affection": round(float(record.get("affection", 0.0)), 3),
                "respect": round(float(record.get("respect", 0.0)), 3),
                "interactions": int(record.get("interactions", 0)),
                "milestones": list(record.get("milestones") or [])[-5:],
                "deep_state": npc_state.summarize_deep_state(deep),
            })
        return {"success": True, "bonds": bonds}
    finally:
        db.close()


@router.get("/api/npc-life/{npc_id}", tags=["npc"], summary="World-scoped NPC life state")
def npc_life_state(npc_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        return {"success": True, "npc": npc_life.state_payload(npc, now=float(npc.simulated_until or 0.0))}
    finally:
        db.close()


def _integrated_daily_hook(state: Any, moment: float) -> None:
    """One simulated day across every NPC subsystem (used by simulate)."""
    npc_society.society_day(state, moment)
    npc_story.ensure_reputation(state)
    npc_story.ensure_story(state, now=moment)
    npc_story.advance_stories(state, now=moment)
    npc_story.detect_milestones(state, now=moment)
    npc_world.advance_movement(state, hours=1.0, now=moment)


@router.post("/api/npc-life/{npc_id}/simulate", tags=["npc"], summary="Advance an NPC's independent life")
def npc_life_simulate(npc_id: str, body: SimulateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        weather = body.weather
        if not weather:
            world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
            weather = str(getattr(world, "weather", "clear") or "clear") if world is not None else "clear"
        outcome = npc_life.simulate(npc, now=now, weather=weather, nearby=body.nearby, daily_hook=_integrated_daily_hook)
        version = npc_life.save(db, npc)
        db.commit()
        return {"success": True, "version": version, "outcome": outcome, "npc": npc_life.state_payload(npc, now=now)}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/decide", tags=["npc"], summary="Explainable next-activity decision")
def npc_life_decide(npc_id: str, body: DecideBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        decision = npc_life.decide(npc, now=now, weather=body.weather, nearby=body.nearby)
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "decision": decision}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/tick", tags=["npc"], summary="Submit an NPC tick job (background life advancement)")
def npc_life_tick(npc_id: str, db: Any = Depends(database.get_db_session), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Submit a background NPC tick job.

    Payload defaults to 24 game hours of advancement. The job is idempotent
    per (npc_id, date) and will be retried with backoff if the dependent
    services are temporarily unavailable.
    """
    import time
    job = submit_job(
        db,
        job_id=f"npc-tick:{npc_id}:{time.strftime('%Y-%m-%d')}",
        job_type="npc_tick",
        payload={"npc_id": npc_id, "duration_hours": 24.0},
        max_retries=3,
    )
    return {"success": True, "job_id": job["job_id"], "status": job.get("status")}


@router.post("/api/npc-life/{npc_id}/interact", tags=["npc"], summary="Player interacts with an NPC")
def npc_life_interact(npc_id: str, body: InteractBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        result = npc_life.player_interaction(
            npc, player_id=auth_user_id, kind=body.kind, note=body.note, now=now, gift=body.gift,
        )
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, **result, "npc": npc_life.state_payload(npc, now=now)}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/interact-npc", tags=["npc"], summary="NPC-to-NPC autonomous interaction")
def npc_life_interact_npc(npc_id: str, body: NpcPairBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        first = _load(db, npc_id)
        second = _load(db, body.other_npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        result = npc_life.npc_interaction(first, second, kind=body.kind, now=now, note=body.note)
        npc_life.save(db, first)
        npc_life.save(db, second)
        db.commit()
        return {"success": True, **result}
    finally:
        db.close()


@router.get("/api/npc-life/{npc_id}/memories", tags=["npc"], summary="Context retrieval over an NPC's memories")
def npc_life_memories(
    npc_id: str,
    context: str = Query(default=""),
    limit: int = Query(default=5, ge=1, le=20),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, None, None)
        recalled = npc_life.recall(npc, context, now=now, limit=limit)
        return {"success": True, "memories": [{**memory, "spoken": npc_life.describe_memory(memory)} for memory in recalled]}
    finally:
        db.close()


@router.get("/api/npc-life/{npc_id}/relationships", tags=["npc"], summary="NPC social network")
def npc_life_relationships(npc_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        return {"success": True, "network": npc_life.social_network(npc)}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/share-memory", tags=["npc"], summary="Share a memory with another NPC (privacy enforced)")
def npc_life_share_memory(npc_id: str, body: ShareMemoryBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        source = _load(db, npc_id)
        target = _load(db, body.target_npc_id)
        now = _game_time(db, auth_user_id, None, None)
        shared = npc_life.share_memory(source, target, body.memory_id, now=now, as_rumour=body.as_rumour)
        if shared is None:
            raise HTTPException(status_code=403, detail="memory is private or unknown")
        npc_life.save(db, target)
        db.commit()
        return {"success": True, "shared": shared}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/converse", tags=["npc"], summary="Two NPCs have a contextual conversation")
def npc_life_converse(npc_id: str, body: ConverseBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        speaker = _load(db, npc_id)
        listener = _load(db, body.other_npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        outcome = npc_conversation.converse(
            speaker, listener, now=now, weather=body.weather, place=body.place,
            max_turns=body.max_turns, allow_gossip=body.allow_gossip,
        )
        npc_life.save(db, speaker)
        npc_life.save(db, listener)
        db.commit()
        return {"success": True, "conversation": outcome}
    finally:
        db.close()


@router.post("/api/npc-life/group-converse", tags=["npc"], summary="Small group conversation with interruption and exclusion")
def npc_life_group_converse(body: GroupConverseBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        people = [_load(db, npc_id) for npc_id in dict.fromkeys(body.npc_ids)]
        now = _game_time(db, auth_user_id, body.day, body.hour)
        outcome = npc_conversation.group_converse(people, now=now, place=body.place, max_turns=body.max_turns)
        for person in people:
            npc_life.save(db, person)
        db.commit()
        return {"success": True, "conversation": outcome}
    finally:
        db.close()


@router.get("/api/npc-life/{npc_id}/society", tags=["npc"], summary="Career, money, home, family and education")
def npc_life_society(npc_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, None, None)
        return {"success": True, "society": npc_society.society_payload(npc, now=now)}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/society/day", tags=["npc"], summary="Run one society day")
def npc_life_society_day(npc_id: str, body: SocietyDayBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        outcome = npc_society.society_day(npc, now)
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "outcome": outcome, "society": npc_society.society_payload(npc, now=now)}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/society/work", tags=["npc"], summary="Work a shift")
def npc_life_society_work(npc_id: str, body: WorkBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        outcome = npc_society.work_shift(npc, body.hours, day=now)
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "outcome": outcome, "career": dict(npc.career or {})}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/society/money", tags=["npc"], summary="Earn, spend, borrow or transfer")
def npc_life_society_money(npc_id: str, body: MoneyBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        if body.action == "earn":
            outcome: Dict[str, Any] = {"wallet": npc_society.earn(npc, body.amount, day=now, reason=body.reason or "income")}
        elif body.action == "spend":
            outcome = {"spent": npc_society.spend(npc, body.amount, day=now, reason=body.reason or "expense")}
        elif body.action == "loan":
            outcome = npc_society.take_loan(npc, body.amount, day=now)
        elif body.action == "repay":
            outcome = {"repaid": npc_society.repay_loan(npc, body.amount, day=now)}
        elif body.action == "transfer":
            if not body.other_npc_id:
                raise HTTPException(status_code=422, detail="other_npc_id is required for a transfer")
            other = _load(db, body.other_npc_id)
            moved = npc_society.transfer(npc, other, body.amount, day=now, reason=body.reason or "transfer")
            npc_life.save(db, other)
            outcome = {"transferred": moved}
        else:
            raise HTTPException(status_code=422, detail="unknown money action")
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "outcome": outcome, "finances": {k: v for k, v in (npc.finances or {}).items() if k != "transactions"}}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/society/family/seed", tags=["npc"], summary="Create persistent family members")
def npc_life_society_family_seed(npc_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, None, None)
        outcome = npc_society.seed_family(db, npc, now=now)
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "outcome": outcome, "family": dict(npc.family or {})}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/society/education", tags=["npc"], summary="Enrol or study")
def npc_life_society_education(npc_id: str, body: EducationBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        if body.action == "enrol":
            outcome = npc_society.enrol(npc, body.programme, day=now)
        elif body.action == "study":
            outcome = npc_society.study(npc, body.hours, day=now)
        else:
            raise HTTPException(status_code=422, detail="unknown education action")
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "outcome": outcome, "education": dict(npc.education or {})}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/society/business", tags=["npc"], summary="Open, staff, price or close a business")
def npc_life_society_business(npc_id: str, body: BusinessBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        owner = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        if body.action == "open":
            outcome = npc_society.open_business(owner, name=body.name or f"{owner.name}'s shop", kind=body.kind, day=now, capital=body.capital)
        elif body.action == "hire":
            if not body.employee_npc_id:
                raise HTTPException(status_code=422, detail="employee_npc_id is required")
            employee = _load(db, body.employee_npc_id)
            outcome = npc_society.hire_employee(owner, employee, day=now)
            npc_life.save(db, employee)
        elif body.action == "price":
            outcome = npc_society.set_business_price(owner, body.price_index)
        elif body.action == "close":
            employees = [
                _load(db, entry["npc_id"])
                for entry in ((owner.career or {}).get("business") or {}).get("employees") or []
                if entry.get("npc_id")
            ]
            outcome = npc_society.close_business(owner, day=now, employee_states=employees)
            for employee in employees:
                npc_life.save(db, employee)
        else:
            raise HTTPException(status_code=422, detail="unknown business action")
        npc_life.save(db, owner)
        db.commit()
        return {"success": True, "outcome": outcome, "career": dict(owner.career or {})}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/business/patronize", tags=["npc"], summary="Spend ORV at an NPC-owned business")
def npc_life_business_patronize(npc_id: str, body: BusinessPatronageBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        now = _game_time(db, auth_user_id, body.day, body.hour)
        outcome = npc_player_economy.patronize_business(
            db, auth_user_id, npc_id,
            amount=body.amount, day=now, idempotency_key=body.idempotency_key,
        )
        if not outcome.get("patronized"):
            raise HTTPException(status_code=int(outcome.get("status_code") or 409), detail=str(outcome.get("detail") or "Patronage failed"))
        return {"success": True, "outcome": outcome}
    finally:
        db.close()


@router.get("/api/npc-life/{npc_id}/story", tags=["npc"], summary="Reputation, story arcs, milestones and opportunities")
def npc_life_story(npc_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, None, None)
        npc_story.ensure_reputation(npc)
        npc_story.ensure_story(npc, now=now)
        return {"success": True, "story": npc_story.story_payload(npc, now=now)}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/story/advance", tags=["npc"], summary="Advance stories and detect milestones")
def npc_life_story_advance(npc_id: str, body: StoryAdvanceBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        npc_story.ensure_reputation(npc)
        npc_story.ensure_story(npc, now=now)
        story = npc_story.advance_stories(npc, now=now)
        milestones = npc_story.detect_milestones(npc, now=now)
        opportunities = npc_story.offer_opportunities(npc, now=now)
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "story": story, "milestones": milestones, "opportunities": opportunities,
                "payload": npc_story.story_payload(npc, now=now)}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/story/witness", tags=["npc"], summary="An NPC witnesses another NPC's action")
def npc_life_story_witness(npc_id: str, body: WitnessBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        observer = _load(db, npc_id)
        actor = _load(db, body.actor_npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        npc_story.ensure_reputation(observer)
        npc_story.ensure_reputation(actor)
        outcome = npc_story.record_witnessed_action(
            observer, actor, body.action, day=now, severity=body.severity, community=body.community,
        )
        npc_life.save(db, observer)
        npc_life.save(db, actor)
        db.commit()
        return {"success": True, **outcome}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/story/react", tags=["npc"], summary="NPC reacts to a player stimulus")
def npc_life_story_react(npc_id: str, body: ReactBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        outcome = npc_story.react_to_player(
            npc, player_id=auth_user_id, stimulus=body.stimulus, now=now, context=body.context,
        )
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, **outcome}
    finally:
        db.close()


@router.post("/api/npc-life/{npc_id}/journey", tags=["npc"], summary="Start (and optionally advance) a journey")
def npc_life_journey(npc_id: str, body: JourneyBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, body.day, body.hour)
        started = npc_world.begin_journey(
            npc, body.destination, now=now, mode=body.mode, weather=body.weather, avoid=body.avoid,
        )
        advanced = None
        if started.get("started") and body.advance_hours:
            advanced = npc_world.advance_movement(npc, hours=body.advance_hours, now=now)
        npc_life.save(db, npc)
        db.commit()
        return {"success": True, "journey": started, "movement": advanced,
                "world": npc_world.movement_payload(npc)}
    finally:
        db.close()


@router.get("/api/npc-life/{npc_id}/debug", tags=["npc"], summary="Combined inspection payload for one NPC")
def npc_life_debug(npc_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        npc = _load(db, npc_id)
        now = _game_time(db, auth_user_id, None, None)
        return {"success": True, "inspection": npc_runtime.inspect_npc(npc, now=now)}
    finally:
        db.close()


@router.get("/api/npc-life/population/plan", tags=["npc"], summary="Population plan and home distribution")
def npc_life_population_plan(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        now = _game_time(db, auth_user_id, None, None)
        hour = (now % 1.0) * 24.0
        day = int(now)
        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        event = None
        active = getattr(world, "active_event", None) if world is not None else None
        if isinstance(active, dict) and active.get("active"):
            event = active.get("type")
        rows = db.query(database.NpcLifeState).all()
        plan = npc_population.population_plan(hour=hour, day=day, event=event)
        return {"success": True, "plan": plan, "population": npc_population.population_snapshot(rows)}
    finally:
        db.close()
