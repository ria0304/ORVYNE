"""NPC 2.0 life simulation core.

A deterministic, persistent simulation of an inhabitant's life that does not
depend on the player who happens to be online. The per-NPC state lives in
``npc_life_states`` (world-scoped, see ``models_npc_life``) and every function
here is a pure transformation of that state plus explicit inputs, which keeps
it testable and reproducible.

Implemented here (roadmap sections in brackets):
  - persistent identity + reproducible procedural generation [1, 25]
  - multi-trait personality profile that drives behaviour [2]
  - typed memory with importance, decay, reinforcement, summarisation,
    context retrieval, witness/rumour distinction and sharing privacy [3]
  - emotional state with triggers, thresholds, recovery and contagion [4]
  - NPC-to-NPC and NPC-to-player relationship graph [5, 15]
  - routine-driven day with holidays, weekends and weather adjustments [1]
  - utility-based decision making with hysteresis, cooldowns, feasibility
    filtering and an explainable decision trace [17]
  - offline simulation with a bounded step budget and persisted life events [1, 30]
  - optimistic-concurrency versioning for multi-gateway safety [23]

There is deliberately no randomness: the same state and inputs always produce
the same outcome, so decisions can be replayed for debugging and two gateways
holding the same state converge instead of drifting.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .. import database
from .memory import (
    MAX_MEMORIES as MAX_MEMORIES,
)
from .memory import (
    MEMORY_KINDS,
    decay_memories,
    describe_memory,
    make_memory,
    memory_strength,
    recall,
    reinforce_memory,
    remember,
    remember_event,
    share_memory,
    summarize_memories,
)
from .primitives import _seed, clamp, day_of, hour_of
from .primitives import _unit as _unit
from .psychology import (
    EMOTION_VALENCE,
    EMOTIONS,
    TRAITS,
    baseline_emotions,
    decay_emotions,
    dominant_emotion,
    emotional_contagion,
    emotional_threshold,
    express_emotion,
    extraversion,
    generate_identity,
    generate_personality,
    mood_from_emotions,
    trigger_emotion,
)
from .relationships import (
    MAX_RELATIONSHIP_HISTORY as MAX_RELATIONSHIP_HISTORY,
)
from .relationships import (
    SOCIAL_EVENT_DELTAS,
    apply_social_event,
    decay_relationships,
    personality_compatibility,
    relationship_kind,
    social_network,
)
from .relationships import (
    ensure_relationship as ensure_relationship,
)


class NpcLifeConflict(RuntimeError):
    """Raised when a stale gateway copy tries to overwrite newer NPC state."""

# ── Vocabulary ────────────────────────────────────────────────────────────

MAX_LIFE_HISTORY = 60

# Fast-forward bounds: beyond the hourly step budget a long absence is applied
# in aggregate, so a decade offline costs the same as a week. The daily hook
# (career, money, businesses) still runs for the most recent days so the NPC
# arrives in a coherent present state rather than an untouched past one.
MAX_FAST_FORWARD_DAILY_HOOKS = 30

NEEDS: Tuple[str, ...] = ("energy", "hunger", "social", "hygiene", "fun")

# ── Activity catalogue ────────────────────────────────────────────────────
# need rates are per awake hour; 1.0 means "fully satisfied".
ACTIVITIES: Dict[str, Dict[str, Any]] = {
    "sleep": {"place": "home", "outdoor": False, "rates": {"energy": 0.16, "hunger": -0.010}},
    "eat": {"place": "cafe", "outdoor": False, "rates": {"hunger": 0.60, "fun": 0.03}},
    "work": {"place": "workplace", "outdoor": False, "rates": {"energy": -0.030, "hunger": -0.035, "social": -0.010, "fun": -0.010}},
    "socialize": {"place": "plaza", "outdoor": True, "rates": {"social": 0.28, "fun": 0.12, "energy": -0.020}},
    "leisure": {"place": "park", "outdoor": True, "rates": {"fun": 0.20, "energy": -0.010}},
    "hobby": {"place": "studio", "outdoor": False, "rates": {"fun": 0.22, "energy": -0.015}},
    "shop": {"place": "market", "outdoor": True, "rates": {"fun": 0.08, "energy": -0.020}},
    "chores": {"place": "home", "outdoor": False, "rates": {"hygiene": 0.20, "energy": -0.020}},
    "bathe": {"place": "home", "outdoor": False, "rates": {"hygiene": 0.80, "energy": -0.010}},
    "wander": {"place": "plaza", "outdoor": True, "rates": {"fun": 0.06, "energy": -0.020}},
    "help": {"place": "plaza", "outdoor": True, "rates": {"social": 0.10, "energy": -0.030}},
    "shelter": {"place": "home", "outdoor": False, "rates": {"energy": 0.02}},
    "celebrate": {"place": "plaza", "outdoor": True, "rates": {"fun": 0.15, "social": 0.10, "energy": -0.020}},
    "attend_event": {"place": "plaza", "outdoor": True, "rates": {"fun": 0.10, "social": 0.08}},
    "mourn": {"place": "home", "outdoor": False, "rates": {"fun": -0.020}},
    "idle": {"place": "home", "outdoor": False, "rates": {}},
}

REACTION_ACTIVITIES: Tuple[str, ...] = ("help", "shelter", "celebrate", "attend_event", "mourn")

# Hobbies are things NPCs do for their own sake. Each maps to a base activity
# for need effects, plus the traits it rewards and the feeling it produces.
BASE_NEED_DECAY_PER_HOUR: Dict[str, float] = {
    "energy": -0.008, "hunger": -0.020, "social": -0.012,
    "hygiene": -0.006, "fun": -0.010,
}

OUTDOOR_PLACES = ("plaza", "park", "garden", "market", "lane")

# Opening hours per place: (opens, closes). None means always open.
PLACE_HOURS: Dict[str, Optional[Tuple[float, float]]] = {
    "home": None, "plaza": None, "park": None, "garden": None,
    "cafe": (7.0, 22.0), "boutique": (9.0, 20.0), "market": (8.0, 19.0),
    "studio": (9.0, 21.0), "workplace": (8.0, 18.0), "school": (8.0, 16.0),
}

# ── Routine generation ────────────────────────────────────────────────────

def _seg(start: float, activity: str, place: str) -> Dict[str, Any]:
    return {"from": round(start % 24.0, 2), "activity": activity, "place": place}


def _normalise_plan(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Turn (start, activity, place) anchors into gap-free 0-24 segments."""
    ordered = sorted(events, key=lambda e: e["from"])
    if not ordered or ordered[0]["from"] > 0.0:
        ordered = [_seg(0.0, "sleep", "home")] + ordered
    plan: List[Dict[str, Any]] = []
    for index, event in enumerate(ordered):
        start = event["from"]
        end = ordered[index + 1]["from"] if index + 1 < len(ordered) else 24.0
        if end <= start:
            continue
        plan.append({"from": start, "to": round(end, 2), "activity": event["activity"], "place": event["place"]})
    return plan


def generate_routine(
    identity: Dict[str, Any],
    personality: Dict[str, Any],
) -> Dict[str, Any]:
    """Weekly routine with wake/sleep, work, errands, leisure and social time."""
    wake = float(identity["wake_hour"])
    sleep = float(identity["sleep_hour"]) % 24.0
    work_start = float(identity["work_start"])
    work_end = min(21.0, float(identity["work_end"]))
    fav_place = str(identity["preferences"]["favourite_place"])
    ext = extraversion(personality)

    def weekday() -> List[Dict[str, Any]]:
        events = [
            _seg(0, "sleep", "home"),
            _seg(wake, "chores", "home"),
            _seg(wake + 1.0, "leisure", fav_place),
            _seg(work_start, "work", "workplace"),
            _seg(work_start + 4.0, "eat", "cafe"),
            _seg(work_start + 5.0, "work", "workplace"),
            _seg(work_end, "shop", "market"),
            _seg(work_end + 1.0, "eat", "cafe"),
            _seg(work_end + 2.0, "socialize" if ext > 0.5 else "leisure", "plaza" if ext > 0.5 else "park"),
            _seg(max(sleep - 1.5, work_end + 3.0), "leisure", "home"),
            _seg(sleep, "sleep", "home"),
        ]
        return _normalise_plan(events)

    def weekend() -> List[Dict[str, Any]]:
        events = [
            _seg(0, "sleep", "home"),
            _seg(wake + 0.5, "eat", "cafe"),
            _seg(wake + 1.5, "hobby", "studio"),
            _seg(wake + 4.0, "leisure", fav_place),
            _seg(wake + 6.0, "eat", "cafe"),
            _seg(wake + 7.0, "socialize" if ext > 0.4 else "leisure", "plaza" if ext > 0.4 else "park"),
            _seg(max(sleep - 2.0, wake + 9.0), "chores", "home"),
            _seg(sleep, "sleep", "home"),
        ]
        return _normalise_plan(events)

    def holiday() -> List[Dict[str, Any]]:
        return _normalise_plan([
            _seg(0, "sleep", "home"),
            _seg(wake + 1.0, "eat", "cafe"),
            _seg(wake + 2.0, "socialize", "plaza"),
            _seg(wake + 5.0, "leisure", "park"),
            _seg(wake + 7.0, "socialize", "plaza"),
            _seg(max(sleep - 1.5, wake + 9.0), "eat", "cafe"),
            _seg(sleep, "sleep", "home"),
        ])

    return {
        "weekday": weekday(),
        "weekend": weekend(),
        "holiday": holiday(),
        "weekend_days": [5, 6],
        "wake_hour": wake,
        "sleep_hour": sleep,
    }


def is_weekend(day_index: int, routine: Dict[str, Any]) -> bool:
    return (int(day_index) % 7) in {int(d) for d in routine.get("weekend_days", [5, 6])}


def is_holiday(day_index: int, identity: Dict[str, Any]) -> bool:
    return int(day_index) % 28 == int(identity.get("birthday_day", -1))


def _weather_adjust(segment: Dict[str, Any], weather: str) -> Dict[str, Any]:
    place = str(segment.get("place") or "home")
    activity = str(segment.get("activity") or "idle")
    if place not in OUTDOOR_PLACES:
        return segment
    if weather == "storm":
        return {**segment, "place": "home", "activity": "leisure" if activity in ("socialize", "wander") else activity}
    if weather == "rain":
        indoor = "cafe" if activity == "socialize" else "home"
        return {**segment, "place": indoor}
    return segment


def routine_at(state: Any, t: float) -> Dict[str, Any]:
    """Scheduled segment for a game time (day + fraction)."""
    routine = state.routine or {}
    day_index = day_of(t)
    hour = hour_of(t)
    plan: List[Dict[str, Any]]
    if is_holiday(day_index, state.identity or {}):
        plan = list(routine.get("holiday") or routine.get("weekend") or [])
        kind = "holiday"
    elif is_weekend(day_index, routine):
        plan = list(routine.get("weekend") or routine.get("weekday") or [])
        kind = "weekend"
    else:
        plan = list(routine.get("weekday") or [])
        kind = "weekday"
    current: Dict[str, Any] = plan[0] if plan else {"from": 0.0, "to": 24.0, "activity": "idle", "place": "home"}
    for segment in plan:
        if float(segment.get("from", 0.0)) <= hour:
            current = segment
    adjusted = _weather_adjust(current, str(getattr(state, "_weather", "clear") or "clear"))
    return {
        "activity": adjusted.get("activity", "idle"),
        "place": adjusted.get("place", "home"),
        "segment_start": float(current.get("from", 0.0)),
        "segment_end": float(current.get("to", 24.0)),
        "day_kind": kind,
    }


# ── Needs ────────────────────────────────────────────────────────────────

def initial_needs() -> Dict[str, float]:
    return {"energy": 0.8, "hunger": 0.7, "social": 0.6, "hygiene": 0.8, "fun": 0.6}


def apply_activity_effects(state: Any, activity: str, hours: float) -> None:
    """Advance needs for ``hours`` of an activity (deterministic)."""
    spec = ACTIVITIES.get(activity, ACTIVITIES["idle"])
    rates: Dict[str, float] = {name: BASE_NEED_DECAY_PER_HOUR[name] for name in NEEDS}
    if activity == "sleep":
        rates = {"energy": -0.005, "hunger": -0.010, "social": -0.002, "hygiene": -0.002, "fun": 0.0}
    for need, rate in (spec.get("rates") or {}).items():
        rates[need] = rates.get(need, 0.0) + float(rate)
    needs = dict(state.needs or {})
    for need in NEEDS:
        needs[need] = round(clamp(float(needs.get(need, 0.5)) + rates.get(need, 0.0) * hours), 4)
    state.needs = needs


def _chosen_hobby(state: Any, *, now: float, weather: str = "clear") -> str:
    from . import hobbies as npc_hobbies
    return npc_hobbies.choose_hobby(state, now=now, weather=weather)


def _active_objectives(state: Any, *, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    from . import goals as npc_goals
    return npc_goals.active_objectives(state, kind=kind)


def _habit_entries(state: Any) -> List[Dict[str, Any]]:
    from . import habits as npc_habits
    return npc_habits._habit_entries(state)


def _current_intention(state: Any) -> Optional[Dict[str, Any]]:
    from . import goals as npc_goals
    return npc_goals.current_intention(state)


# ── Decision making ─────────────────────────────────────────────────────

def _place_available(place: str, hour: float) -> bool:
    hours = PLACE_HOURS.get(place)
    if hours is None:
        return True
    opens, closes = hours
    return opens <= hour < closes


def _hour_in_range(hour: float, start: float, end: float) -> bool:
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


def _default_place(state: Any, activity: str) -> str:
    if activity in ("sleep", "chores", "bathe", "idle"):
        return str(state.home_place or "home")
    return str(ACTIVITIES.get(activity, {}).get("place", "plaza"))


def _need_urgency(needs: Dict[str, Any], activity: str) -> float:
    mapping = {
        "eat": 1.0 - float(needs.get("hunger", 1.0)),
        "sleep": 1.0 - float(needs.get("energy", 1.0)),
        "socialize": 1.0 - float(needs.get("social", 1.0)),
        "bathe": 1.0 - float(needs.get("hygiene", 1.0)),
        "leisure": 1.0 - float(needs.get("fun", 1.0)),
    }
    return max(0.0, mapping.get(activity, 0.0))


def _personality_bias(personality: Dict[str, Any], activity: str) -> float:
    p = personality
    ext = extraversion(p)
    if activity == "work":
        return 0.50 * float(p.get("ambition", 0.5)) + 0.30 * float(p.get("discipline", 0.5))
    if activity == "socialize":
        return 0.60 * ext + 0.20 * float(p.get("friendliness", 0.5))
    if activity == "hobby":
        return 0.40 * float(p.get("curiosity", 0.5)) + 0.10 * float(p.get("independence", 0.5))
    if activity == "leisure":
        return 0.20 * (1.0 - float(p.get("ambition", 0.5))) + 0.20 * (1.0 - float(p.get("discipline", 0.5)))
    if activity == "chores":
        return 0.35 * float(p.get("discipline", 0.5))
    if activity == "shop":
        return 0.25 * float(p.get("impulsiveness", 0.5))
    if activity == "wander":
        return 0.25 * float(p.get("adaptability", 0.5)) + 0.15 * float(p.get("curiosity", 0.5))
    if activity == "eat":
        return 0.10 * float(p.get("impulsiveness", 0.5))
    return 0.0


def _emotion_bias(emotions: Dict[str, Any], activity: str) -> float:
    e = lambda name: float(emotions.get(name, 0.0))  # noqa: E731
    score = 0.0
    if activity == "socialize":
        score += 0.45 * e("loneliness") + 0.25 * e("excitement") + 0.15 * e("affection")
        score -= 0.25 * e("anxiety") + 0.20 * e("anger")
    elif activity in ("sleep", "idle"):
        score += 0.55 * e("exhaustion") + 0.20 * e("anxiety") + 0.15 * e("sadness")
    elif activity == "work":
        score += 0.20 * e("confidence") + 0.15 * e("frustration")
        score -= 0.35 * e("exhaustion")
    elif activity == "hobby":
        score += 0.35 * e("curiosity") + 0.20 * e("excitement")
        score -= 0.15 * e("sadness")
    elif activity == "wander":
        score += 0.25 * e("frustration") + 0.15 * e("curiosity")
    elif activity == "eat":
        score += 0.10 * e("happiness")
    elif activity == "leisure":
        score += 0.20 * e("sadness") + 0.10 * e("exhaustion")
    return score


def _relationship_pull(state: Any, activity: str, nearby: Sequence[str]) -> float:
    if activity != "socialize" or not nearby:
        return 0.0
    best = 0.0
    for other_id in nearby:
        record = (state.relationships or {}).get(other_id)
        if not isinstance(record, dict):
            continue
        affection = float(record.get("affection", 0.0))
        trust = float(record.get("trust", 0.0))
        if record.get("kind") in ("enemy", "rival"):
            best -= 0.25
        else:
            best = max(best, 0.4 * affection + 0.2 * trust)
    return best


def _weather_bias(activity: str, place: str, weather: str) -> float:
    if weather == "clear":
        return 0.0
    outdoor = place in OUTDOOR_PLACES or bool(ACTIVITIES.get(activity, {}).get("outdoor"))
    if not outdoor:
        return 0.05 if weather in ("rain", "storm") else 0.0
    if weather == "storm":
        return -1.0
    if weather == "rain":
        return -0.35
    return -0.1


def _activity_duration(activity: str, personality: Dict[str, Any]) -> float:
    base = {
        "sleep": 7.0, "work": 3.0, "eat": 1.0, "socialize": 2.0, "leisure": 2.0,
        "hobby": 2.0, "shop": 1.0, "chores": 1.0, "bathe": 1.0, "wander": 1.5, "idle": 1.0,
    }.get(activity, 1.0)
    focus = 0.75 + 0.5 * float(personality.get("discipline", 0.5))
    return round(base * focus, 3)


def decide(
    state: Any,
    *,
    now: float,
    weather: str = "clear",
    nearby: Sequence[str] = (),
) -> Dict[str, Any]:
    """Choose the next activity with utility AI and an explainable trace.

    Hysteresis, cooldowns and feasibility filtering prevent the classic
    NPC failure modes: flip-flopping every tick, choosing impossible actions
    and getting stuck forever on a failed one.
    """
    hour = hour_of(now)
    personality = state.personality or {}
    needs = state.needs or {}
    emotions = state.emotions or {}
    state._weather = weather
    scheduled = routine_at(state, now)

    candidates: Dict[str, Dict[str, Any]] = {}

    def add(activity: str, place: str, source: str, urgency: float = 0.0) -> None:
        if activity not in ACTIVITIES:
            return
        entry = candidates.get(activity)
        if entry is None or urgency > entry.get("urgency", 0.0):
            candidates[activity] = {"place": place, "source": source, "urgency": urgency}

    add(str(scheduled["activity"]), str(scheduled["place"]), "routine")
    for activity in ("eat", "sleep", "socialize", "bathe", "leisure"):
        urgency = _need_urgency(needs, activity)
        if urgency >= 0.35:
            add(activity, _default_place(state, activity), "need", urgency)
    if nearby:
        add("socialize", "plaza", "social", 0.3)
    add("wander", "plaza", "fallback")
    add("hobby", "studio", "fallback")

    # ── Need conflict resolution ────────────────────────────────────────
    # When multiple needs are urgent, resolve conflicts by considering
    # interdependencies and time-of-day preferences. This prevents NPCs
    # from repeatedly choosing between equally urgent needs.
    urgent_activities: List[str] = []
    for activity, entry in candidates.items():
        if entry.get("urgency", 0.0) >= 0.35:
            urgent_activities.append(activity)
    
    if len(urgent_activities) > 1:
        # Resolve conflicts: prefer needs that are time-sensitive
        # (eat during meal hours, sleep during night hours)
        hour_of_day = hour % 24
        time_preference: Dict[str, int] = {
            "eat": 6 if 7 <= hour_of_day <= 19 else 0,
            "sleep": 1 if 22 <= hour_of_day or hour_of_day <= 5 else 0,
            "socialize": 3 if 18 <= hour_of_day <= 23 else 1,
        }
        # Sort by time preference relevance, then by urgency
        urgent_activities.sort(
            key=lambda a: (time_preference.get(a, 0), candidates[a].get("urgency", 0.0)),
            reverse=True,
        )
        # Apply conflict penalty: the second-most-urgent need gets reduced score
        if len(urgent_activities) >= 2:
            second_idx = urgent_activities.index(urgent_activities[1])
            # Reduce the urgency of the second-most-urgent need by 20%
            # to prevent flip-flopping, but only if the gap is small
            first_urgency = candidates[urgent_activities[0]].get("urgency", 0.0)
            second_urgency = candidates[urgent_activities[1]].get("urgency", 0.0)
            if first_urgency - second_urgency < 0.20:
                candidates[urgent_activities[1]] = {
                    **candidates[urgent_activities[1]],
                    "urgency": max(0.0, second_urgency * 0.8),
                }
    # -----------------------------------------------------------

    # Hard constraints: exhaustion forces rest; home activities work at any hour.
    energy = float(needs.get("energy", 1.0))
    if energy < 0.12:
        candidates = {name: entry for name, entry in candidates.items() if name == "sleep"} or {
            "sleep": {"place": "home", "source": "exhaustion", "urgency": 1.0}
        }

    current = str(state.current_activity or "idle")
    current_age = max(0.0, now - float(state.activity_started_at or now))
    cooldowns = state.decision_cooldowns or {}

    scored: List[Dict[str, Any]] = []
    for activity, entry in candidates.items():
        place = str(entry["place"])
        reasons: List[str] = []
        score = 0.0
        if entry["source"] == "routine":
            bonus = 1.20 + 0.40 * float(personality.get("discipline", 0.5))
            score += bonus
            reasons.append(f"routine +{bonus:.2f}")
        if entry.get("urgency"):
            bonus = float(entry["urgency"]) * 2.0
            score += bonus
            reasons.append(f"need +{bonus:.2f}")
        bias = _personality_bias(personality, activity)
        score += bias
        if bias:
            reasons.append(f"personality +{bias:.2f}")
        emotion_bias = _emotion_bias(emotions, activity)
        score += emotion_bias
        if abs(emotion_bias) > 0.01:
            reasons.append(f"emotion {emotion_bias:+.2f}")
        pull = _relationship_pull(state, activity, nearby)
        score += pull
        if abs(pull) > 0.01:
            reasons.append(f"relationships {pull:+.2f}")
        weather_bias = _weather_bias(activity, place, weather)
        score += weather_bias
        if abs(weather_bias) > 0.01:
            reasons.append(f"weather {weather_bias:+.2f}")
        from . import habits as npc_habits
        habit = npc_habits.habit_strength(state, activity, hour)
        if habit > 0.01:
            habit_bonus = 0.25 * habit
            score += habit_bonus
            reasons.append(f"habit +{habit_bonus:.2f}")
        from . import goals as npc_goals
        goal_bias = npc_goals._objective_bias(state, activity, place)
        if abs(goal_bias) > 0.01:
            score += goal_bias
            reasons.append(f"goal {goal_bias:+.2f}")
        memory_bias = npc_goals._memory_bias(state, activity, now)
        if abs(memory_bias) > 0.01:
            score += memory_bias
            reasons.append(f"memory {memory_bias:+.2f}")
        if nearby:
            crowd = min(10, len(nearby))
            ext = extraversion(personality)
            if activity == "socialize":
                crowd_bias = 0.06 * crowd * (ext - 0.5) * 2.0
                score += crowd_bias
                reasons.append(f"crowd {crowd_bias:+.2f}")
            elif activity in ("leisure", "hobby"):
                crowd_bias = 0.04 * crowd * (float(personality.get("introversion", 0.5)) - 0.5) * 2.0
                score += crowd_bias
                if abs(crowd_bias) > 0.01:
                    reasons.append(f"crowd {crowd_bias:+.2f}")
        finances = getattr(state, "finances", None)
        if isinstance(finances, dict) and finances:
            pressure = clamp(
                float(finances.get("debt", 0.0) or 0.0) / 200.0
                + max(0.0, 50.0 - float(finances.get("wallet", 0.0) or 0.0)) / 100.0
            )
            if pressure > 0.0:
                money_bias = 0.0
                if activity == "work":
                    money_bias = 0.30 * pressure
                elif activity == "shop":
                    money_bias = -0.35 * pressure
                elif activity == "socialize":
                    money_bias = -0.10 * pressure
                score += money_bias
                if abs(money_bias) > 0.01:
                    reasons.append(f"money {money_bias:+.2f}")
        if not _place_available(place, hour) and place != "home":
            score = -1.0
            reasons.append("unavailable")
        if activity == current:
            score += 0.30
            reasons.append("already doing +0.30")
        elif current_age < 2.0:
            score -= 0.25
            reasons.append("just switched -0.25")
        cooldown_until = float(cooldowns.get(activity, -1.0) or -1.0)
        if cooldown_until > now:
            score -= 0.50
            reasons.append("cooldown -0.50")
        scored.append({"activity": activity, "place": place, "score": round(score, 4), "reasons": reasons})

    scored.sort(key=lambda item: (-item["score"], item["activity"]))
    best = scored[0]
    current_entry = next((item for item in scored if item["activity"] == current), None)
    chosen = best
    committed = False
    if current_entry is not None and current_age < 3.0 and current_entry["score"] >= best["score"] - 0.15:
        chosen = current_entry
        committed = True

    activity = str(chosen["activity"])
    place = str(chosen["place"])
    changed = activity != current
    cooldown_map = dict(cooldowns)
    if changed and current != "idle":
        cooldown_map[current] = round(now + 2.0 / 24.0, 5)
    # Drop expired cooldowns so the map stays bounded.
    cooldown_map = {key: value for key, value in cooldown_map.items() if float(value) > now - 1.0}

    decision = {
        "activity": activity,
        "place": str(chosen["place"]),
        "score": float(chosen["score"]),
        "changed": changed,
        "committed": committed,
        "hobby": _chosen_hobby(state, now=now, weather=weather) if activity == "hobby" else None,
        "reason": ", ".join(chosen["reasons"]) or "default",
        "at": round(float(now), 4),
        "candidates": scored[:6],
    }
    if changed:
        state.activity_started_at = float(now)
    state.current_activity = activity
    state.current_place = str(chosen["place"])
    state.activity_until = round(float(now) + _activity_duration(activity, personality) / 24.0, 4)
    state.decision_cooldowns = cooldown_map
    state.last_decision = decision
    return decision


# ── Offline simulation ──────────────────────────────────────────────────

def _daily_life(state: Any, t: float) -> List[Dict[str, Any]]:
    """Deterministic once-a-day life beats (birthdays, milestones, random encounters)."""
    events: List[Dict[str, Any]] = []
    day = day_of(t)
    identity = state.identity or {}
    if is_holiday(day, identity):
        remember_event(
            state, kind="event", content="It was my birthday today.",
            day=t, importance=0.8, valence=0.8,
        )
        trigger_emotion(state, "happiness", 0.3, reason="my birthday", now=t)
        events.append({"day": day, "kind": "birthday", "label": "Birthday"})
    from . import goals as npc_goals
    from . import habits as npc_habits
    for dropped in npc_goals.review_objectives(state, now=t):
        events.append({"day": day, "kind": "goal_abandoned", "objective": dropped.get("objective_id")})
    npc_goals.resolve_objective_conflicts(state, now=t)
    npc_habits.decay_habits(state, days=1.0, now=t)
    # Random encounter check (deterministic based on state)
    _check_random_encounters(state, day, events, t)
    return events


def _check_random_encounters(state: Any, day: int, events: List[Dict[str, Any]], t: float) -> None:
    """Check for deterministic random encounters based on NPC state."""
    # Encounter chance based on social need and time of day
    social_need = float(state.needs.get("social", 0.6))
    hour = hour_of(t)
    # Higher social need and evening hours increase encounter chance
    encounter_chance = min(0.15, social_need * 0.05 + (1.0 if 18 <= hour % 24 <= 22 else 0.0))
    if encounter_chance > 0.0 and day % 7 in (0, 3):  # Every week, on specific days
        # Choose nearby NPC based on relationships
        nearby = list((state.relationships or {}).keys())[:4]
        if nearby and social_need > 0.5:
            # Deterministic encounter: two NPCs meeting
            event_kind = "random_encounter"
            encounter_partner = nearby[day % len(nearby)]
            events.append({
                "day": day,
                "kind": event_kind,
                "label": f"Met {state.name}'s acquaintance {encounter_partner}",
                "participant": encounter_partner,
            })
            # Record the encounter memory
            remember_event(
                state, kind="social", content=f"Random encounter with {encounter_partner}",
                day=t, importance=0.2, valence=0.1,
            )


def simulate(
    state: Any,
    *,
    now: float,
    weather: str = "clear",
    nearby: Sequence[str] = (),
    max_steps: int = 336,
    daily_hook: Optional[Callable[[Any, float], None]] = None,
) -> Dict[str, Any]:
    """Advance the NPC's life from ``simulated_until`` to ``now``.

    Simulation runs one game hour per step up to a budget. Beyond the budget,
    the remaining time is fast-forwarded with aggregate decay so an NPC that
    was offline for a month does not cost a month of ticks. Important beats
    are recorded in ``history`` (bounded), everything else in memories.
    """
    start = float(state.simulated_until or 0.0)
    if now <= start:
        return {"from": start, "to": now, "hours": 0.0, "steps": 0, "events": [], "fast_forwarded": False}
    state._weather = weather
    events: List[Dict[str, Any]] = []
    step = 1.0 / 24.0
    t = start
    steps = 0
    last_day = day_of(start)
    while t < now and steps < max_steps:
        next_t = min(now, t + step)
        hours = (next_t - t) * 24.0
        if steps % 3 == 0:
            previous_place = str(state.current_place or "")
            decision = decide(state, now=t, weather=weather, nearby=nearby)
            if decision.get("changed"):
                from . import goals as npc_goals
                from . import habits as npc_habits
                npc_habits.record_habit(
                    state, str(decision["activity"]), hour=hour_of(t),
                    place=str(decision["place"]), now=t,
                )
                if str(decision["place"]) != previous_place:
                    npc_goals.remember_location_visit(state, str(decision["place"]), now=t)
            if decision.get("changed") and decision["activity"] != "sleep":
                events.append({
                    "day": round(t, 3), "kind": "activity_change",
                    "activity": decision["activity"], "reason": decision.get("reason", ""),
                })
        apply_activity_effects(state, str(state.current_activity or "idle"), hours)
        decay_emotions(state, hours)
        if day_of(next_t) > last_day:
            last_day = day_of(next_t)
            events.extend(_daily_life(state, next_t))
            if daily_hook is not None:
                daily_hook(state, next_t)
            for change in decay_relationships(state, next_t, days_since=1.0):
                events.append({"day": last_day, "kind": "relationship_change", **change})
        steps += 1
        t = next_t

    fast_forwarded = False
    if t < now:
        fast_forwarded = True
        hours = (now - t) * 24.0
        apply_activity_effects(state, "idle", hours)
        decay_emotions(state, hours)
        # Days whose daily hook has not run yet. Counted on whole-day
        # boundaries, because ``t`` lands a hair past an integer after the
        # hourly steps (72 * 1/24 > 3.0) and a plain ``(now - t) // 1`` would
        # skip the first missed day.
        end_day = day_of(now)
        base_day = day_of(t)
        missed_days = max(0, end_day - base_day)
        if missed_days > 0:
            # One aggregate decay instead of one call per missed day: the
            # drift is linear in ``days_since`` and this bounds the work for
            # arbitrarily long absences.
            decay_relationships(state, t, days_since=float(missed_days))
            if daily_hook is not None:
                hook_days = min(missed_days, MAX_FAST_FORWARD_DAILY_HOOKS)
                for day in range(end_day - hook_days + 1, end_day + 1):
                    daily_hook(state, float(day))
        t = now

    decay_memories(state, now)
    summaries = summarize_memories(state, now)
    if summaries:
        events.append({"day": round(now, 3), "kind": "memory_summary", "count": len(summaries)})
    state.simulated_until = round(float(now), 5)
    state.mood = mood_from_emotions(state.emotions or {})
    if events:
        history = list(state.history or [])
        history.extend(events)
        state.history = history[-MAX_LIFE_HISTORY:]
    return {
        "from": start, "to": now, "hours": round((now - start) * 24.0, 2),
        "steps": steps, "events": events[-20:], "fast_forwarded": fast_forwarded,
    }


# ── Interactions ────────────────────────────────────────────────────────

def player_interaction(
    state: Any,
    *,
    player_id: str,
    kind: str = "chat",
    note: str = "",
    now: float,
    gift: Optional[str] = None,
) -> Dict[str, Any]:
    """Record a player interaction: memory, emotion and relationship."""
    event = {
        "chat": "chat", "gift": "gift", "help": "help", "insult": "insult",
        "apology": "apology", "promise_kept": "promise_kept",
        "promise_broken": "promise_broken", "betrayal": "betrayal",
        "ignore": "ignore",
    }.get(kind, "chat")
    relation = apply_social_event(state, player_id, event, now=now, note=note, entity_type="player")
    emotion_map = {
        "chat": ("happiness", 0.08), "gift": ("gratitude", 0.25),
        "help": ("gratitude", 0.30), "insult": ("anger", 0.35),
        "apology": ("gratitude", 0.10), "promise_kept": ("confidence", 0.15),
        "promise_broken": ("disappointment", 0.30), "betrayal": ("anger", 0.45),
        "ignore": ("frustration", 0.15),
    }
    emotion, amount = emotion_map.get(event, ("happiness", 0.05))
    emotional = trigger_emotion(state, emotion, amount, reason=f"the player {event.replace('_', ' ')}", now=now)
    content = note or f"Player {event.replace('_', ' ')}"
    if gift:
        content = f"Player gave me {gift}"
    remember_event(
        state, kind="interaction", content=content, day=now,
        subject=player_id, participants=[player_id],
        importance=0.5 + abs(amount), valence=EMOTION_VALENCE.get(emotion, 0.0),
        shareable=False,
    )
    return {"relationship": relation, "emotion": emotional, "memory": "recorded"}


def npc_interaction(
    first: Any,
    second: Any,
    *,
    kind: str = "chat",
    now: float,
    note: str = "",
) -> Dict[str, Any]:
    """One NPC-to-NPC interaction, applied symmetrically and remembered."""
    event = (SOCIAL_EVENT_DELTAS.get(kind) is not None and kind) or "chat"
    first_side = apply_social_event(
        first, str(second.npc_id), event, now=now, note=note,
        other_personality=second.personality or {},
    )
    second_side = apply_social_event(
        second, str(first.npc_id), event, now=now, note=note,
        other_personality=first.personality or {},
    )
    positive = sum(SOCIAL_EVENT_DELTAS.get(event, (0, 0, 0))) >= 0
    valence = 0.4 if positive else -0.4
    for speaker, listener in ((first, second), (second, first)):
        remember_event(
            speaker, kind="social", content=f"{event.replace('_', ' ').capitalize()} with {listener.name}",
            day=now, subject=str(listener.npc_id), participants=[str(listener.npc_id)],
            importance=0.45, valence=valence, shareable=positive,
        )
        trigger_emotion(
            speaker, "affection" if positive else "frustration", 0.2 if positive else 0.25,
            reason=f"an interaction with {listener.name}", now=now,
        )
    return {"first": first_side, "second": second_side, "event": event}


# ── Persistence ─────────────────────────────────────────────────────────

def load_or_create(
    db: Any,
    npc_id: str,
    *,
    name: Optional[str] = None,
    archetype: str = "resident",
    home_place: str = "plaza",
) -> Any:
    """Load the world-level row for an NPC, creating it reproducibly once."""
    row = db.query(database.NpcLifeState).filter_by(npc_id=npc_id).first()
    if row is not None:
        return row
    personality = generate_personality(npc_id)
    identity = generate_identity(npc_id, archetype=archetype, home_place=home_place, personality=personality)
    emotions = baseline_emotions(personality)
    row = database.NpcLifeState(
        npc_id=npc_id,
        name=name or str(identity["display_name"]),
        archetype=archetype,
        home_place=home_place,
        seed=_seed("npc-life", npc_id) % (2**31),
        personality=personality,
        identity=identity,
        needs=initial_needs(),
        emotions=emotions,
        mood=mood_from_emotions(emotions),
        relationships={},
        memories=[],
        routine=generate_routine(identity, personality),
        objectives=[],
        history=[],
        current_activity="idle",
        current_place=home_place,
        activity_started_at=0.0,
        activity_until=0.0,
        last_decision={},
        decision_cooldowns={},
        simulated_until=0.0,
        version=0,
    )
    db.add(row)
    db.flush()
    return row


def save(db: Any, state: Any, *, expected_version: Optional[int] = None, commit: bool = False) -> int:
    """Persist state with an atomic compare-and-set version bump.

    With ``expected_version`` the conditional UPDATE fails when another gateway
    has already advanced the row, preventing silent lost updates on JSON state.
    """
    if expected_version is not None:
        next_version = int(expected_version) + 1
        values = {
            column.name: getattr(state, column.name)
            for column in database.NpcLifeState.__table__.columns
            if column.name not in {"id", "npc_id", "created_at", "updated_at", "version"}
        }
        values["version"] = next_version
        updated = (
            db.query(database.NpcLifeState)
            .filter(
                database.NpcLifeState.npc_id == state.npc_id,
                database.NpcLifeState.version == int(expected_version),
            )
            .update(values, synchronize_session="fetch")
        )
        if not updated:
            persisted = db.query(database.NpcLifeState.version).filter_by(npc_id=state.npc_id).scalar()
            raise NpcLifeConflict(
                f"npc {state.npc_id} is at version {persisted}, expected {expected_version}"
            )
        state.version = next_version
    else:
        state.version = int(state.version or 0) + 1
        db.add(state)
    if commit:
        db.commit()
    else:
        db.flush()
    return int(state.version)


def state_payload(state: Any, *, now: Optional[float] = None) -> Dict[str, Any]:
    """Inspectable snapshot used by routes and debugging tools."""
    moment = float(now if now is not None else state.simulated_until or 0.0)
    state._weather = "clear"
    routine = routine_at(state, moment)
    return {
        "npc_id": state.npc_id,
        "name": state.name,
        "archetype": state.archetype,
        "version": int(state.version or 0),
        "personality": dict(state.personality or {}),
        "identity": dict(state.identity or {}),
        "needs": dict(state.needs or {}),
        "emotions": {k: v for k, v in (state.emotions or {}).items() if float(v or 0.0) > 0.05},
        "mood": round(float(state.mood or 0.0), 4),
        "dominant_emotion": dominant_emotion(state),
        "expression": express_emotion(state),
        "relationship": dict(state.relationships or {}).get("__player__", {}),
        "network": social_network(state),
        "current_activity": state.current_activity,
        "current_place": state.current_place,
        "activity_until": float(state.activity_until or 0.0),
        "routine_now": routine,
        "objectives": _active_objectives(state),
        "habits": _habit_entries(state),
        "intention": _current_intention(state),
        "last_decision": dict(state.last_decision or {}),
        "simulated_until": float(state.simulated_until or 0.0),
        "memory_count": len(state.memories or []),
        "top_memories": [
            {k: m.get(k) for k in ("id", "kind", "content", "importance", "source", "day")}
            for m in sorted(
                (m for m in state.memories or [] if isinstance(m, dict)),
                key=lambda m: -float(m.get("importance", 0.0)),
            )[:5]
        ],
        "history": list(state.history or [])[-10:],
    }


__all__ = [
    "ACTIVITIES",
    "EMOTIONS",
    "MEMORY_KINDS",
    "TRAITS",
    "NpcLifeConflict",
    "apply_activity_effects",
    "apply_social_event",
    "baseline_emotions",
    "decay_emotions",
    "decay_memories",
    "decay_relationships",
    "decide",
    "describe_memory",
    "dominant_emotion",
    "emotional_contagion",
    "emotional_threshold",
    "express_emotion",
    "extraversion",
    "generate_identity",
    "generate_personality",
    "generate_routine",
    "hour_of",
    "load_or_create",
    "make_memory",
    "memory_strength",
    "mood_from_emotions",
    "npc_interaction",
    "personality_compatibility",
    "player_interaction",
    "recall",
    "reinforce_memory",
    "relationship_kind",
    "remember",
    "remember_event",
    "routine_at",
    "save",
    "share_memory",
    "simulate",
    "social_network",
    "state_payload",
    "summarize_memories",
    "trigger_emotion",
]
