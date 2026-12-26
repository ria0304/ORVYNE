"""NPC runtime: gateway leases, idempotent actions, scheduler and dev tools.

ORVYNE is a persistent multi-gateway world, so two gateways must never
simulate the same NPC at the same time or apply the same action twice.

  - simulation ownership uses a DB-level compare-and-set lease with expiry,
    so a crashed gateway's NPC is picked up by another after the TTL [23]
  - actions can be wrapped in idempotency keys: retries replay the stored
    result instead of executing twice [23]
  - the scheduler ranks NPCs by importance and staleness and enforces a
    per-tick budget instead of ticking everyone every frame [30]
  - developer tools expose stuck detection, duplicate detection, decision
    replay and a combined inspection payload [30]

No wall-clock dependency leaks into the simulation: leases take an explicit
``now`` in tests and default to ``time.time()`` in production.
"""
from __future__ import annotations

import hashlib
import heapq
import os
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from sqlalchemy import func, or_

from .. import database
from ..job_worker import register_handler
from . import life as npc_life

DEFAULT_LEASE_SECONDS = 30.0
MAX_IDEMPOTENT_KEYS = 50
NPC_TICK_JOB = "npc_tick_sweep"
NPC_TICK_SCAN_LIMIT = 200
NPC_TICK_MAX_BATCHES = int(os.getenv("ORVYNE_NPC_TICK_MAX_BATCHES", "32"))
NPC_TICK_MAX_SECONDS = float(os.getenv("ORVYNE_NPC_TICK_MAX_SECONDS", "10"))
# Hourly steps per NPC per sweep; older time is fast-forwarded in aggregate so
# one sweep can never spend unbounded work on a single inhabitant.
NPC_TICK_MAX_STEPS_PER_NPC = int(os.getenv("ORVYNE_NPC_TICK_MAX_STEPS", "72"))
NPC_SHOPPING_LIMIT = int(os.getenv("ORVYNE_NPC_SHOPPING_LIMIT", "5"))
NPC_PARTNERSHIP_LIMIT = int(os.getenv("ORVYNE_NPC_PARTNERSHIP_LIMIT", "2"))
NPC_ECONOMY_SENSITIVITY = float(os.getenv("ORVYNE_NPC_ECONOMY_SENSITIVITY", "0.3"))

# ── Financial safety ──────────────────────────────────────────────────
# Prevent NPC wallets from going negative under concurrent transactions.
# Every credit change goes through this guard; the session may apply an
# overdraft flag if genuine deficit funding is intended.
MIN_WALLET_BALANCE = 0.0


def validate_wallet_balance(finances: Dict[str, Any], delta: float) -> bool:
    """Return True if adding delta to finances.balance keeps it >= MIN_WALLET_BALANCE."""
    current = finances.get("balance", MIN_WALLET_BALANCE)
    return current + delta >= MIN_WALLET_BALANCE


# ── Ownership leases ───────────────────────────────────────────────────

def _epoch(now: Optional[float]) -> float:
    return float(now) if now is not None else time.time()


def world_game_time(db: Any, *, real_now: Optional[float] = None) -> float:
    """Canonical NPC game time in days (fractional), shared by every gateway.

    ORVYNE's Lane clock runs ``DAY_SECONDS`` real seconds per game day from the
    moment a player's world was anchored (``game.clock``). NPC life state is
    world-scoped, so the shared clock is derived from the oldest anchor. With
    no anchored player the world has not started yet and time is 0.
    """
    from ..game import clock as game_clock

    if real_now is None:
        moment = datetime.now(timezone.utc)
    else:
        moment = datetime.fromtimestamp(float(real_now), tz=timezone.utc)
    anchor = db.query(func.min(database.WorldStates.game_clock_anchor_at)).scalar()
    anchor_dt = game_clock._as_utc(anchor)
    if anchor_dt is None:
        return 0.0
    elapsed = (moment - anchor_dt).total_seconds() + float(game_clock.START_ELAPSED_SECONDS)
    return max(0.0, elapsed / float(game_clock.DAY_SECONDS))


def world_environment(db: Any) -> Dict[str, Any]:
    """Read the shared environment NPCs should react to on this sweep.

    NPC life is world-scoped while ``WorldStates`` is per player. The oldest
    anchored world state is the canonical shared clock/environment; events and
    durable player/community hints carried on it (or on the first world row
    when no clock is anchored yet) are surfaced as reaction candidates.
    Weather/season fall back to neutral values when no world exists.
    """
    rows = (
        db.query(database.WorldStates)
        .order_by(database.WorldStates.id.asc())
        .limit(100)
        .all()
    )
    if not rows:
        return {"weather": "clear", "season": "spring", "events": []}
    canonical = rows[0]
    anchored = [row for row in rows if getattr(row, "game_clock_anchor_at", None) is not None]
    if anchored:
        from ..game import clock as game_clock

        canonical = min(
            anchored,
            key=lambda row: game_clock._as_utc(row.game_clock_anchor_at) or datetime.max.replace(tzinfo=timezone.utc),
        )
    events: List[Any] = []
    active_event = getattr(canonical, "active_event", None)
    if isinstance(active_event, dict):
        event_type = active_event.get("type")
        if event_type not in (None, "", "none") and active_event.get("active", True):
            events.append(dict(active_event))
    for hint in getattr(canonical, "event_hints", None) or []:
        if isinstance(hint, dict):
            if hint:
                events.append(dict(hint))
        elif isinstance(hint, str) and hint.strip():
            events.append({"title": hint.strip()})
    return {
        "weather": str(getattr(canonical, "weather", None) or "clear").strip().lower() or "clear",
        "season": str(getattr(canonical, "season", None) or "spring"),
        "events": events,
    }


def acquire_lease(
    db: Any,
    npc_id: str,
    owner: str,
    *,
    now: Optional[float] = None,
    ttl: float = DEFAULT_LEASE_SECONDS,
) -> Dict[str, Any]:
    """Atomically claim simulation ownership of one NPC.

    Succeeds when the lease is free, already ours, or expired. The update is
    conditional in SQL, so two gateways racing for the same NPC cannot both
    win, even on separate processes.
    """
    moment = _epoch(now)
    until = round(moment + max(1.0, float(ttl)), 3)
    table = database.NpcLifeState
    updated = (
        db.query(table)
        .filter(table.npc_id == npc_id)
        .filter(or_(table.sim_owner.is_(None), table.sim_owner == owner, table.sim_lease_until <= moment))
        .update({"sim_owner": owner, "sim_lease_until": until}, synchronize_session=False)
    )
    db.flush()
    # Read the columns straight from the database: the bulk update deliberately
    # skips the ORM identity map, so the cached object may still be stale.
    row = db.query(table.sim_owner, table.sim_lease_until).filter(table.npc_id == npc_id).first()
    acquired = int(updated or 0) == 1
    return {
        "acquired": acquired,
        "gateway": owner,
        "owner": row[0] if row else None,
        "lease_until": row[1] if row else None,
        "reason": None if acquired else "held-by-another-gateway",
    }


def renew_lease(
    db: Any,
    npc_id: str,
    owner: str,
    *,
    now: Optional[float] = None,
    ttl: float = DEFAULT_LEASE_SECONDS,
) -> Dict[str, Any]:
    moment = _epoch(now)
    until = round(moment + max(1.0, float(ttl)), 3)
    table = database.NpcLifeState
    updated = (
        db.query(table)
        .filter(table.npc_id == npc_id, table.sim_owner == owner, table.sim_lease_until > moment)
        .update({"sim_lease_until": until}, synchronize_session=False)
    )
    db.flush()
    return {"renewed": int(updated or 0) == 1, "owner": owner, "lease_until": until}


def release_lease(db: Any, npc_id: str, owner: str) -> Dict[str, Any]:
    table = database.NpcLifeState
    updated = (
        db.query(table)
        .filter(table.npc_id == npc_id, table.sim_owner == owner)
        .update({"sim_owner": None, "sim_lease_until": None}, synchronize_session=False)
    )
    db.flush()
    return {"released": int(updated or 0) == 1, "owner": owner}


def lease_status(db: Any, npc_id: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    moment = _epoch(now)
    table = database.NpcLifeState
    row = db.query(table.sim_owner, table.sim_lease_until).filter(table.npc_id == npc_id).first()
    if row is None:
        return {"npc_id": npc_id, "owner": None, "active": False, "expires_in": None}
    owner, until = row[0], row[1]
    active = bool(owner) and until is not None and float(until) > moment
    return {
        "npc_id": npc_id,
        "owner": owner,
        "active": active,
        "expires_in": round(float(until) - moment, 3) if until is not None else None,
    }


# ── Idempotent actions ────────────────────────────────────────────────

def run_idempotent(
    state: Any,
    key: str,
    action: Callable[[], Any],
) -> Dict[str, Any]:
    """Execute ``action`` at most once per key; retries replay its result.

    The result is persisted on the NPC's runtime record, so a retry after a
    network failure or a gateway restart returns the original outcome instead
    of duplicating a purchase, wage or transfer.
    """
    runtime = dict(state.runtime or {})
    actions = dict(runtime.get("actions") or {})
    if key in actions:
        return {"replayed": True, "key": key, "result": actions[key]}
    result = action()
    actions[key] = result
    runtime["actions"] = dict(list(actions.items())[-MAX_IDEMPOTENT_KEYS:])
    state.runtime = runtime
    return {"replayed": False, "key": key, "result": result}


def action_log(state: Any) -> Dict[str, Any]:
    return dict((state.runtime or {}).get("actions") or {})


# ── Scheduler ─────────────────────────────────────────────────────────

def importance_score(state: Any) -> float:
    """How much attention an NPC deserves this tick (0..1)."""
    relationships = len(state.relationships or {})
    standing = float(((state.reputation or {}).get("self") or {}).get("standing", 0.5))
    arcs = len((state.story or {}).get("arcs") or [])
    memories = len(state.memories or [])
    business = 1.0 if (state.career or {}).get("business") else 0.0
    activity = 0.0 if str(state.current_activity) in ("idle", "sleep") else 1.0
    return round(
        npc_life.clamp(
            0.25 * min(1.0, relationships / 10.0)
            + 0.25 * standing
            + 0.20 * min(1.0, arcs / 2.0)
            + 0.15 * min(1.0, memories / 50.0)
            + 0.10 * business
            + 0.05 * activity
        ),
        4,
    )


def adaptive_interval(importance: float, *, base_hours: float = 1.0) -> float:
    """Important NPCs are simulated more often; background ones less."""
    return round(base_hours * (2.0 - npc_life.clamp(importance)), 3)


def plan_tick(states: Sequence[Any], *, now: float, budget: int = 8) -> List[str]:
    """Rank NPCs by importance and staleness, then take the budget.

    Uses a bounded heap selection (O(n log k)) instead of sorting the whole
    population, and only keeps the top ``budget`` ids in memory.
    """
    requested = max(0, int(budget))
    if requested == 0:
        return []
    ranked: List[tuple] = []
    for state in states:
        importance = importance_score(state)
        stale = max(0.0, float(now) - float(state.simulated_until or 0.0))
        interval = max(0.25, adaptive_interval(importance))
        score = importance + min(1.0, stale / interval)
        ranked.append((-round(score, 6), str(state.npc_id)))
    best = heapq.nsmallest(requested, ranked)
    return [npc_id for _, npc_id in best]


def simulate_batch(
    states: Sequence[Any],
    *,
    now: float,
    budget: int = 8,
    weather: str = "clear",
    daily_hook: Optional[Callable[[Any, float], None]] = None,
) -> Dict[str, Any]:
    """Simulate a bounded selection of NPCs for one tick."""
    selected = plan_tick(states, now=now, budget=budget)
    by_id = {str(state.npc_id): state for state in states}
    steps_per_npc = max(1, int(24 / max(1, len(selected)))) if selected else 1
    results: List[Dict[str, Any]] = []
    total_steps = 0
    for npc_id in selected:
        state = by_id[npc_id]
        outcome = npc_life.simulate(
            state, now=now, weather=weather, max_steps=steps_per_npc, daily_hook=daily_hook,
        )
        total_steps += int(outcome["steps"])
        results.append({
            "npc_id": npc_id, "hours": outcome["hours"], "steps": outcome["steps"],
            "fast_forwarded": outcome["fast_forwarded"], "importance": importance_score(state),
        })
    return {"now": now, "budget": budget, "selected": selected, "results": results, "total_steps": total_steps}


def _society_daily_hook(state: Any, now: float) -> None:
    """Advance career, money, family, study and NPC-owned business each day."""
    from . import society as npc_society
    npc_society.society_day(state, now)


def simulate_with_lease(
    db: Any,
    npc_id: str,
    gateway_id: str,
    *,
    game_time: float,
    now: Optional[float] = None,
    weather: Optional[str] = None,
    daily_hook: Optional[Callable[[Any, float], None]] = None,
    ttl: float = DEFAULT_LEASE_SECONDS,
    state: Optional[Any] = None,
    max_steps: int = 336,
    environment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Lease-guarded simulation: exactly one gateway advances an NPC at a time.

    The lease is acquired with a DB compare-and-set, the simulation runs and is
    persisted, and the lease is released in ``finally`` so a crash inside the
    step cannot strand the NPC (the TTL expires it otherwise). ``max_steps``
    bounds the hourly detail; the remainder of a long gap is fast-forwarded.
    """
    lease = acquire_lease(db, npc_id, gateway_id, now=now, ttl=ttl)
    if not lease["acquired"]:
        return {"simulated": False, "reason": lease["reason"], "owner": lease["owner"]}
    try:
        if environment is None:
            environment = world_environment(db)
        resolved_weather = (
            str(weather).strip()
            if weather is not None and str(weather).strip()
            else str(environment.get("weather") or "clear")
        )
        if state is None or str(getattr(state, "npc_id", "")) != str(npc_id):
            state = npc_life.load_or_create(db, npc_id)
        expected_version = int(state.version or 0)
        outcome = npc_life.simulate(
            state, now=game_time, weather=resolved_weather, daily_hook=daily_hook, max_steps=max_steps,
        )
        from . import reactions as npc_reactions

        environment_reactions = npc_reactions.apply_world_environment(
            state,
            weather=resolved_weather,
            events=environment.get("events") or (),
            now=game_time,
        )
        try:
            version = npc_life.save(db, state, expected_version=expected_version)
        except npc_life.NpcLifeConflict:
            # A writer that bypassed the lease advanced the row: discard this
            # simulation instead of silently overwriting their state.
            db.rollback()
            return {"simulated": False, "reason": "version-conflict", "gateway": gateway_id}
        db.commit()
        return {
            "simulated": True, "gateway": gateway_id, "version": version,
            "hours": outcome["hours"], "steps": outcome["steps"],
            "weather": resolved_weather,
            "environment_reactions": len(environment_reactions),
        }
    finally:
        release_lease(db, npc_id, gateway_id)
        db.commit()


# ── Background simulation tick ─────────────────────────────────────────

def gateway_identity() -> str:
    """Stable owner name for leases held by this gateway process."""
    from ..world.framework.durable_events import local_gateway_id

    return local_gateway_id()


def run_npc_tick(
    db: Any,
    gateway_id: str,
    *,
    now: Optional[float] = None,
    lease_now: Optional[float] = None,
    budget: int = 8,
    weather: Optional[str] = None,
    scan_limit: int = NPC_TICK_SCAN_LIMIT,
    max_batches: int = 1,
    max_seconds: Optional[float] = None,
    max_steps: int = NPC_TICK_MAX_STEPS_PER_NPC,
) -> Dict[str, Any]:
    """Advance a bounded, importance-ranked sweep of the NPC population.

    Each batch reads only the stalest ``scan_limit`` rows that are actually
    due (``simulated_until < now``), ranks them with a bounded heap, and
    simulates at most ``budget`` under gateway leases. Simulated rows move to
    ``simulated_until == now``, so the next batch naturally pages to the next
    unprocessed NPCs without loading the whole population at once. ``budget``
    bounds one transaction burst; ``max_batches`` / ``max_seconds`` bound the
    whole sweep (the daily job requests multiple batches so a population
    larger than one scan window still advances in a single sweep).

    ``now`` is NPC game time in days. When omitted it is derived from the
    shared world clock (``world_game_time``). ``lease_now`` is the real clock
    used for lease expiry: it follows an explicit ``now`` (simulation/tests)
    and otherwise uses real time, because game days and wall-clock seconds are
    different scales and must never be compared as lease timestamps.
    """
    moment = float(now) if now is not None else world_game_time(db)
    environment = world_environment(db)
    resolved_weather = (
        str(weather).strip()
        if weather is not None and str(weather).strip()
        else str(environment.get("weather") or "clear")
    )
    environment = {**environment, "weather": resolved_weather}
    lease_moment = (
        float(lease_now)
        if lease_now is not None
        else (float(now) if now is not None else time.time())
    )
    started = time.perf_counter()
    batch_limit = max(1, int(max_batches))
    results: List[Dict[str, Any]] = []
    selected: List[str] = []
    batches = 0
    attempted: set[str] = set()
    for _ in range(batch_limit):
        if max_seconds is not None and (time.perf_counter() - started) >= max(0.0, float(max_seconds)):
            break
        states = (
            db.query(database.NpcLifeState)
            .filter(database.NpcLifeState.simulated_until < moment)
            .order_by(database.NpcLifeState.simulated_until.asc())
            .limit(max(1, int(scan_limit)))
            .all()
        )
        candidates = [state for state in states if str(state.npc_id) not in attempted]
        if not candidates:
            break
        batch_selected = plan_tick(candidates, now=moment, budget=budget)
        if not batch_selected:
            break
        batches += 1
        by_id = {str(state.npc_id): state for state in candidates}
        for npc_id in batch_selected:
            attempted.add(npc_id)
            selected.append(npc_id)
            outcome = simulate_with_lease(
                db,
                npc_id,
                gateway_id,
                game_time=moment,
                now=lease_moment,
                weather=resolved_weather,
                daily_hook=_society_daily_hook,
                state=by_id.get(npc_id),
                max_steps=max_steps,
                environment=environment,
            )
            results.append({"npc_id": npc_id, **outcome})
        if max_seconds is not None and (time.perf_counter() - started) >= max(0.0, float(max_seconds)):
            break
    simulated = sum(1 for row in results if row.get("simulated"))
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
    return {
        "now": moment,
        "gateway": gateway_id,
        "weather": resolved_weather,
        "selected": selected,
        "simulated": simulated,
        "skipped": len(results) - simulated,
        "batches": batches,
        "remaining_due": (
            db.query(database.NpcLifeState)
            .filter(database.NpcLifeState.simulated_until < moment)
            .count()
        ),
        "elapsed_ms": elapsed_ms,
        "results": results,
    }


@register_handler(NPC_TICK_JOB)
def handle_npc_tick(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Worker entry point for the background NPC simulation tick."""
    payload = payload or {}
    gateway = str(payload.get("gateway_id") or gateway_identity())
    outcome = run_npc_tick(
        db,
        gateway,
        now=payload.get("now"),
        budget=int(payload.get("budget") or 8),
        weather=payload.get("weather"),
        max_batches=int(payload.get("max_batches") or 1),
        max_seconds=payload.get("max_seconds"),
        max_steps=int(payload.get("max_steps") or NPC_TICK_MAX_STEPS_PER_NPC),
    )
    try:
        from . import player_economy as npc_player_economy
        outcome["shopping"] = npc_player_economy.shop_local_boutiques(
            db, gateway, now=outcome["now"], limit=NPC_SHOPPING_LIMIT,
        )
    except Exception as exc:  # noqa: BLE001 - shopping must not fail the simulation tick
        outcome["shopping"] = {"error": str(exc)[:160]}
    try:
        from . import enterprise as npc_enterprise
        outcome["partnerships"] = npc_enterprise.emergent_partnerships(
            db, gateway, now=outcome["now"], limit=NPC_PARTNERSHIP_LIMIT,
        )
    except Exception as exc:  # noqa: BLE001 - partnerships must not fail the simulation tick
        outcome["partnerships"] = {"error": str(exc)[:160]}
    return outcome


POPULATION_SEED_JOB = "npc_population_seed"


def population_roster() -> List[Dict[str, Any]]:
    from . import depth as npc_depth

    return npc_depth.personas()


def seed_population(db: Any) -> Dict[str, Any]:
    """Materialise the Lane roster as persistent world NPCs.

    Without this a fresh world has no ``npc_life_states`` rows and the
    background sweep has nothing to simulate until a player happens to visit
    each inhabitant. Idempotent: existing rows are left untouched.
    """
    existing = {str(row.npc_id) for row in db.query(database.NpcLifeState.npc_id).all()}
    created: List[str] = []
    for persona in population_roster():
        npc_id = str(persona.get("id") or "")
        if not npc_id or npc_id in existing:
            continue
        npc_life.load_or_create(
            db,
            npc_id,
            name=str(persona.get("name") or npc_id),
            archetype=str(persona.get("archetype") or "resident"),
            home_place=str(persona.get("home_place") or "plaza"),
        )
        created.append(npc_id)
    db.commit()
    return {"created": created, "total": len(existing) + len(created)}


@register_handler(POPULATION_SEED_JOB)
def handle_population_seed(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return seed_population(db)


def population_seed_key() -> str:
    """Idempotency key that changes only when the roster does."""
    roster = ",".join(sorted(str(persona.get("id")) for persona in population_roster()))
    digest = hashlib.sha256(roster.encode("utf-8")).hexdigest()[:12]
    return f"npc-population-seed:{digest}"


NPC_SINGLE_TICK_JOB = "npc_tick"


@register_handler(NPC_SINGLE_TICK_JOB)
def handle_single_npc_tick(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Worker entry point for one NPC's requested game-hour advancement."""
    payload = payload or {}
    npc_id = str(payload.get("npc_id") or "")
    if not npc_id:
        raise RuntimeError("npc_tick requires npc_id")
    hours = max(0.0, float(payload.get("duration_hours") or 24.0))
    state = npc_life.load_or_create(db, npc_id)
    # Advance from whichever is later: the NPC's own progress or the shared
    # world clock. A never-simulated NPC otherwise starts at day 0 and has to
    # catch up through the whole world history.
    base = max(float(state.simulated_until or 0.0), world_game_time(db))
    target = base + hours / 24.0
    outcome = simulate_with_lease(
        db,
        npc_id,
        str(payload.get("gateway_id") or gateway_identity()),
        game_time=target,
    )
    return {"npc_id": npc_id, "duration_hours": hours, **outcome}


# ── Metrics and developer tools ────────────────────────────────────────

def record_metric(state: Any, name: str, value: Any) -> None:
    runtime = dict(state.runtime or {})
    metrics = dict(runtime.get("metrics") or {})
    metrics[name] = value
    runtime["metrics"] = metrics
    state.runtime = runtime


def metrics_summary(state: Any) -> Dict[str, Any]:
    return dict((state.runtime or {}).get("metrics") or {})


def detect_stuck(state: Any, *, now: float) -> Dict[str, Any]:
    """Cheap invariants that catch broken NPCs before they become visible."""
    issues: List[str] = []
    movement = state.movement or {}
    journey = movement.get("journey") or {}
    if journey:
        started = float(journey.get("started_at", now))
        if float(journey.get("elapsed", 0.0)) <= 0.0 and now - started > 0.5:
            issues.append("journey-not-progressing")
        if not journey.get("path"):
            issues.append("journey-without-path")
    if float(now) - float(state.activity_started_at or 0.0) > 12.0 and str(state.current_activity) == "idle":
        issues.append("idle-too-long")
    if state.current_activity not in npc_life.ACTIVITIES:
        issues.append("invalid-activity")
    if not -1.0 <= float(state.mood or 0.0) <= 1.0:
        issues.append("invalid-mood")
    needs = state.needs or {}
    if any(not 0.0 <= float(value) <= 1.0 for value in needs.values()):
        issues.append("invalid-need")
    return {"npc_id": str(state.npc_id), "stuck": bool(issues), "issues": issues}


def detect_duplicates(db: Any) -> List[Dict[str, Any]]:
    """Find rows that share a personality signature (duplicate identities)."""
    groups: Dict[str, List[str]] = {}
    for row in db.query(database.NpcLifeState).all():
        signature = hashlib.sha256(
            str(sorted((row.personality or {}).items())).encode("utf-8")
        ).hexdigest()[:16]
        groups.setdefault(signature, []).append(str(row.npc_id))
    return [
        {"signature": signature, "npc_ids": ids}
        for signature, ids in sorted(groups.items()) if len(ids) > 1
    ]


def _decision_snapshot(state: Any) -> Dict[str, Any]:
    return {
        "current_activity": state.current_activity,
        "current_place": state.current_place,
        "activity_started_at": state.activity_started_at,
        "activity_until": state.activity_until,
        "last_decision": dict(state.last_decision or {}),
        "decision_cooldowns": dict(state.decision_cooldowns or {}),
    }


def _devtools() -> Any:
    from . import devtools as npc_devtools
    return npc_devtools


def _presence() -> Any:
    from . import presence as npc_presence
    return npc_presence


def replay_decision(state: Any, *, now: float, weather: str = "clear") -> Dict[str, Any]:
    """Recompute a decision without mutating state, then compare with the record."""
    recorded = dict(state.last_decision or {})
    snapshot = _decision_snapshot(state)
    try:
        replayed = npc_life.decide(state, now=now, weather=weather)
    finally:
        for key, value in snapshot.items():
            setattr(state, key, value)
    matches = (
        recorded.get("activity") == replayed.get("activity")
        and recorded.get("at") == replayed.get("at")
    )
    return {"matches_recorded": matches, "recorded": recorded, "replayed": replayed}


def inspect_npc(state: Any, *, now: float = 0.0) -> Dict[str, Any]:
    """One payload that pulls every subsystem's view of an NPC together."""
    from . import society as npc_society
    from . import story as npc_story
    from . import world as npc_world

    return {
        "life": npc_life.state_payload(state, now=now),
        "society": npc_society.society_payload(state, now=now),
        "story": npc_story.story_payload(state, now=now),
        "world": npc_world.movement_payload(state),
        "stuck": detect_stuck(state, now=now),
        "schedule": _devtools().inspect_schedule(state, now=now),
        "importance": importance_score(state),
        "metrics": metrics_summary(state),
        "actions": action_log(state),
        "events": _devtools().event_history(state),
        "ai_budget": _devtools().ai_budget(state, now=now),
        "presence": _presence().presence_list(state, now=now),
    }


__all__ = [
    "DEFAULT_LEASE_SECONDS", "acquire_lease", "action_log", "adaptive_interval", "detect_duplicates", "detect_stuck",
    "importance_score", "inspect_npc", "lease_status", "metrics_summary", "plan_tick", "record_metric",
    "release_lease", "renew_lease", "replay_decision", "run_idempotent", "simulate_batch", "simulate_with_lease",
]
