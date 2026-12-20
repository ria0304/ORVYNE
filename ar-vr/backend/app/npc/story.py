"""NPC reputation, life events, personal stories and player reactions.

Builds on ``npc_life`` (state, memory, emotions, relationships) and
``npc_society`` (career, business, family) to give every inhabitant:

  - a reputation that differs per community and per observer [18]
  - milestones and public events derived from real state changes [19]
  - personal story arcs that progress, branch and conclude without a player [27]
  - opportunities NPCs can offer the player [27]
  - reactions to player behaviour that persist as memories [14]

Everything is deterministic and idempotent per day: snapshots make milestone
detection exactly-once, arcs are persisted, and no function invents facts the
NPC did not live through.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Tuple

from ...app import database
from ..npc import life as npc_life

REPUTATION_COMMUNITIES: Tuple[str, ...] = ("lane", "market", "studio", "cafe", "plaza", "garden")
REPUTATION_BASELINE = 0.5

ACTION_DELTAS: Dict[str, Tuple[float, float, float]] = {
    # (standing, trust, admiration)
    "heroic": (0.20, 0.22, 0.18),
    "generous": (0.10, 0.08, 0.12),
    "honest": (0.12, 0.15, 0.06),
    "helpful": (0.09, 0.10, 0.08),
    "promise_kept": (0.10, 0.13, 0.05),
    "rude": (-0.14, -0.12, -0.10),
    "dishonest": (-0.22, -0.25, -0.12),
    "betrayal": (-0.38, -0.40, -0.28),
    "promise_broken": (-0.16, -0.20, -0.10),
    "public_failure": (-0.08, -0.12, -0.14),
}

ACTION_TO_SOCIAL: Dict[str, str] = {
    "heroic": "help", "generous": "gift", "honest": "chat", "helpful": "help",
    "promise_kept": "promise_kept", "rude": "insult", "dishonest": "conflict",
    "betrayal": "betrayal", "promise_broken": "promise_broken", "public_failure": "ignore",
}

MAX_MILESTONES = 60
MAX_ARCS = 5
MAX_OPPORTUNITIES = 6
MAX_REPUTATION_HISTORY = 30


# ── Helpers ──────────────────────────────────────────────────────────────

def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _unit(*parts: Any) -> float:
    return (_seed(*parts) % 1_000_000) / 1_000_000.0


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def _record_rep(state: Any, entry: Dict[str, Any]) -> None:
    reputation = dict(state.reputation or {})
    history = list(reputation.get("history") or [])
    history.append(entry)
    reputation["history"] = history[-MAX_REPUTATION_HISTORY:]
    state.reputation = reputation


def _record_milestone(state: Any, milestone: Dict[str, Any]) -> None:
    story = dict(state.story or {})
    milestones = list(story.get("milestones") or [])
    if any(existing.get("key") == milestone.get("key") for existing in milestones):
        return
    milestones.append(milestone)
    story["milestones"] = milestones[-MAX_MILESTONES:]
    state.story = story


def community_for_place(place: Optional[str]) -> str:
    value = str(place or "").lower()
    for community in REPUTATION_COMMUNITIES:
        if community in value:
            return community
    if "shop" in value or "boutique" in value:
        return "market"
    if "home" in value:
        return "lane"
    return "lane"


# ── Reputation ───────────────────────────────────────────────────────────

def ensure_reputation(state: Any) -> None:
    """Lazily create the reputation profile (idempotent, deterministic)."""
    if state.reputation:
        return
    career = state.career or {}
    professional = round(_clamp(float(career.get("reputation", 0.4))), 4)
    state.reputation = {
        "self": {
            "standing": REPUTATION_BASELINE,
            "public_trust": REPUTATION_BASELINE,
            "popularity": 0.0,
            "notoriety": 0.0,
            "influence": 0.0,
        },
        "communities": {community: REPUTATION_BASELINE for community in REPUTATION_COMMUNITIES},
        "workplace": professional,
        "professional": professional,
        "history": [],
    }


def _opinion_of(state: Any, target_id: str) -> Dict[str, float]:
    record = (state.relationships or {}).get(target_id) or {}
    return {
        "trust": float(record.get("trust", 0.3)),
        "respect": float(record.get("respect", 0.3)),
        "affection": float(record.get("affection", 0.2)),
    }


def record_witnessed_action(
    observer: Any,
    actor: Any,
    action: str,
    *,
    day: float,
    severity: float = 1.0,
    community: Optional[str] = None,
) -> Dict[str, Any]:
    """An NPC sees another do something; opinion and reputation both move.

    Each observer keeps their own opinion (so two NPCs can disagree about the
    same person), while the actor's aggregate reputation moves by a small,
    credibility-weighted amount.
    """
    if action not in ACTION_DELTAS:
        action = "honest"
    ensure_reputation(observer)
    ensure_reputation(actor)
    social = npc_life.apply_social_event(
        observer, str(actor.npc_id), ACTION_TO_SOCIAL[action],
        magnitude=max(0.1, float(severity)), now=day, note=f"witnessed {action}",
        other_personality=actor.personality or {},
    )
    observer_p = observer.personality or {}
    credibility = 0.5 + 0.5 * float(observer_p.get("honesty", 0.5))
    standing_delta, trust_delta, admire_delta = ACTION_DELTAS[action]
    reputation = dict(actor.reputation)
    self_rep = dict(reputation.get("self") or {})
    weight = 0.04 * float(severity) * credibility
    self_rep["standing"] = round(_clamp(float(self_rep.get("standing", 0.5)) + standing_delta * weight), 4)
    self_rep["public_trust"] = round(_clamp(float(self_rep.get("public_trust", 0.5)) + trust_delta * weight), 4)
    if standing_delta > 0:
        self_rep["popularity"] = round(_clamp(float(self_rep.get("popularity", 0.0)) + 0.02 * weight), 4)
    else:
        self_rep["notoriety"] = round(_clamp(float(self_rep.get("notoriety", 0.0)) - standing_delta * weight), 4)
    reputation["self"] = self_rep
    communities = dict(reputation.get("communities") or {})
    where = community or community_for_place(getattr(actor, "current_place", None))
    communities[where] = round(_clamp(float(communities.get(where, REPUTATION_BASELINE)) + standing_delta * weight), 4)
    reputation["communities"] = communities
    actor.reputation = reputation
    _record_rep(actor, {"day": round(float(day), 3), "kind": "witnessed", "action": action,
                        "by": str(observer.npc_id), "community": where})
    npc_life.remember_event(
        observer, kind="social", content=f"Saw {actor.name} being {action.replace('_', ' ')}.",
        day=day, subject=str(actor.npc_id), participants=[str(actor.npc_id)],
        importance=0.5 + 0.2 * float(severity), valence=0.4 if standing_delta > 0 else -0.4,
        shareable=True,
    )
    return {
        "action": action, "observer_opinion": _opinion_of(observer, str(actor.npc_id)),
        "actor_standing": float((actor.reputation["self"] or {}).get("standing", 0.5)),
        "community": where, "relationship": social,
    }


def spread_reputation(
    speaker: Any,
    listener: Any,
    about_id: str,
    *,
    now: float,
    community: Optional[str] = None,
    about: Any = None,
) -> Dict[str, Any]:
    """Pass on an opinion as a rumour; the listener forms their own partial view."""
    ensure_reputation(listener)
    opinion = _opinion_of(speaker, about_id)
    adjective = (
        "a good sort" if opinion["trust"] > 0.6 else
        ("a bit difficult" if opinion["trust"] < 0.3 else "someone I'm still deciding about")
    )
    claim = f"I heard from {speaker.name} that {about_id} is {adjective}."
    memory = npc_life.make_memory(
        kind="social", content=claim, day=now, subject=about_id,
        participants=[str(speaker.npc_id)], importance=0.45,
        valence=0.3 if opinion["trust"] >= 0.5 else -0.3, source="rumour", shareable=False,
    )
    npc_life.remember(listener, memory, now=now)
    npc_life.apply_social_event(
        listener, about_id, "gossip", now=now, note="heard a reputation rumour",
    )
    target_standing = None
    if about is not None and str(about.npc_id) == about_id:
        ensure_reputation(about)
        reputation = dict(about.reputation)
        self_rep = dict(reputation.get("self") or {})
        direction = 0.1 if opinion["trust"] >= 0.5 else -0.1
        weight = 0.01 * (0.5 + opinion["trust"])
        self_rep["standing"] = round(_clamp(float(self_rep.get("standing", 0.5)) + direction * weight), 4)
        self_rep["public_trust"] = round(_clamp(float(self_rep.get("public_trust", 0.5)) + direction * weight * 0.8), 4)
        reputation["self"] = self_rep
        where = community or community_for_place(getattr(about, "current_place", None))
        communities = dict(reputation.get("communities") or {})
        communities[where] = round(_clamp(float(communities.get(where, REPUTATION_BASELINE)) + direction * weight), 4)
        reputation["communities"] = communities
        about.reputation = reputation
        _record_rep(about, {"day": round(float(now), 3), "kind": "rumour", "by": str(speaker.npc_id), "community": where})
        target_standing = self_rep["standing"]
    return {"claim": claim, "opinion": opinion, "memory_id": memory["id"], "target_standing": target_standing}


def recover_reputation(state: Any, *, now: float, amount: float = 0.05, reason: str = "") -> Dict[str, Any]:
    """Reputation repair through good behaviour, apologies or community service."""
    ensure_reputation(state)
    reputation = dict(state.reputation)
    self_rep = dict(reputation.get("self") or {})
    step = max(0.0, float(amount))
    self_rep["standing"] = round(_clamp(float(self_rep.get("standing", 0.5)) + step), 4)
    self_rep["public_trust"] = round(_clamp(float(self_rep.get("public_trust", 0.5)) + step * 0.8), 4)
    self_rep["notoriety"] = round(max(0.0, float(self_rep.get("notoriety", 0.0)) - step), 4)
    reputation["self"] = self_rep
    state.reputation = reputation
    _record_rep(state, {"day": round(float(now), 3), "kind": "recovery", "amount": step, "reason": reason})
    npc_life.remember_event(
        state, kind="event", content=f"Reputation recovered: {reason or 'a fresh start'}.",
        day=now, importance=0.5, valence=0.4,
    )
    npc_life.trigger_emotion(state, "gratitude", 0.15, reason="a second chance", now=now)
    return {"standing": self_rep["standing"], "public_trust": self_rep["public_trust"], "notoriety": self_rep["notoriety"]}


def decay_reputation(state: Any, now: float, *, days: float = 1.0) -> Dict[str, Any]:
    """Reputation fades toward the baseline; notoriety fades fastest."""
    ensure_reputation(state)
    reputation = dict(state.reputation)
    self_rep = dict(reputation.get("self") or {})
    for key in ("standing", "public_trust"):
        value = float(self_rep.get(key, REPUTATION_BASELINE))
        self_rep[key] = round(value + (REPUTATION_BASELINE - value) * min(1.0, 0.002 * days), 4)
    for key in ("popularity", "notoriety", "influence"):
        self_rep[key] = round(max(0.0, float(self_rep.get(key, 0.0)) - 0.005 * days), 4)
    reputation["self"] = self_rep
    communities = dict(reputation.get("communities") or {})
    for name, value in communities.items():
        communities[name] = round(
            float(value) + (REPUTATION_BASELINE - float(value)) * min(1.0, 0.003 * days), 4,
        )
    reputation["communities"] = communities
    state.reputation = reputation
    return {"standing": self_rep["standing"], "communities": communities}


def reputation_modifier(state: Any, community: Optional[str] = None) -> float:
    """A -1..1 modifier other systems (hiring, invitations) can consume."""
    ensure_reputation(state)
    reputation = state.reputation or {}
    self_rep = reputation.get("self") or {}
    where = community or community_for_place(getattr(state, "current_place", None))
    local = float((reputation.get("communities") or {}).get(where, REPUTATION_BASELINE))
    standing = float(self_rep.get("standing", REPUTATION_BASELINE))
    trust = float(self_rep.get("public_trust", REPUTATION_BASELINE))
    notoriety = float(self_rep.get("notoriety", 0.0))
    return round(_clamp((standing + trust + local) / 3.0 * 2.0 - 1.0 - notoriety * 0.5, -1.0, 1.0), 4)


def reputation_payload(state: Any) -> Dict[str, Any]:
    ensure_reputation(state)
    return dict(state.reputation or {})


# ── Milestones and events ───────────────────────────────────────────────

def _snapshot(state: Any) -> Dict[str, Any]:
    career = state.career or {}
    family = state.family or {}
    education = state.education or {}
    housing = state.housing or {}
    finances = state.finances or {}
    relationship_kinds = {
        other: str(record.get("kind"))
        for other, record in (state.relationships or {}).items() if isinstance(record, dict)
    }
    return {
        "career_level": int(career.get("level", 0)),
        "career_status": str(career.get("status", "")),
        "career_title": str(career.get("title", "")),
        "business": (career.get("business") or {}).get("name"),
        "certifications": len(education.get("certifications") or []),
        "housing": str(housing.get("place", "")),
        "life_stage": str(family.get("life_stage", "")),
        "partner": family.get("partner"),
        "children": len(family.get("children") or []),
        "friends": sum(1 for kind in relationship_kinds.values() if kind in ("friend", "close_friend")),
        "enemies": sum(1 for kind in relationship_kinds.values() if kind == "enemy"),
        "debt_band": int(float(finances.get("debt", 0.0)) // 50),
        "wallet_band": int(float(finances.get("wallet", 0.0)) // 50),
        "relationship_kinds": relationship_kinds,
    }


def ensure_story(state: Any, *, now: float = 0.0) -> None:
    if state.story:
        story = dict(state.story)
        story.setdefault("arcs", [])
        story.setdefault("milestones", [])
        story.setdefault("opportunities", [])
        story.setdefault("last_snapshot", _snapshot(state))
        story.setdefault("last_checked_day", 0)
        state.story = story
        return
    state.story = {
        "arcs": [],
        "milestones": [],
        "opportunities": [],
        "last_snapshot": _snapshot(state),
        "last_checked_day": 0,
    }
    _open_arc(state, now=now)


def _arc_kind(state: Any) -> str:
    career = state.career or {}
    family = state.family or {}
    if career.get("business"):
        return "business"
    if family.get("partner") or family.get("children"):
        return "family"
    friends = sum(1 for record in (state.relationships or {}).values()
                  if isinstance(record, dict) and record.get("kind") in ("friend", "close_friend"))
    if friends >= 2:
        return "friendship"
    if int(career.get("level", 1)) >= 3:
        return "craft"
    return "career"


_ARC_TITLES = {
    "career": "Building a working life",
    "business": "Making a business of my own",
    "family": "Keeping my people close",
    "friendship": "Finding my circle",
    "craft": "Mastering the craft",
}


def _open_arc(state: Any, *, now: float) -> Dict[str, Any]:
    story = dict(state.story or {})
    arcs = list(story.get("arcs") or [])
    kind = _arc_kind(state)
    index = len(arcs)
    arc = {
        "id": f"{state.npc_id}:{kind}:{index}",
        "title": _ARC_TITLES.get(kind, "A life in progress"),
        "kind": kind,
        "stage": 0,
        "progress": 0.0,
        "status": "active",
        "branch": None,
        "opened_day": round(float(now), 3),
        "concluded_day": None,
        "history": [],
        "involved": [],
    }
    arcs.append(arc)
    story["arcs"] = arcs[-MAX_ARCS:]
    state.story = story
    return arc


def _arc_progress(state: Any, arc: Dict[str, Any]) -> float:
    kind = str(arc.get("kind", "career"))
    career = state.career or {}
    family = state.family or {}
    education = state.education or {}
    relationships = [r for r in (state.relationships or {}).values() if isinstance(r, dict)]
    if kind == "career":
        return _clamp(0.6 * (int(career.get("level", 1)) / 5.0) + 0.4 * float(career.get("performance", 0.5)))
    if kind == "business":
        business = career.get("business") or {}
        if not business:
            return 0.15
        return _clamp(0.5 * float(business.get("reputation", 0.5)) + 0.5 * min(1.0, float(business.get("revenue_total", 0.0)) / 300.0))
    if kind == "family":
        return _clamp(0.4 * (1.0 if family.get("partner") else 0.0) + 0.2 * len(family.get("children") or [])
                      + 0.2 * (1.0 if family.get("events") else 0.0) + 0.2 * (1.0 if family.get("parents") else 0.0))
    if kind == "friendship":
        friends = sum(1 for record in relationships if record.get("kind") in ("friend", "close_friend"))
        return _clamp(friends / 3.0)
    skills = career.get("skills") or {}
    average = sum(float(value) for value in skills.values()) / len(skills) if skills else 0.0
    return _clamp(0.6 * average + 0.4 * min(1.0, len(education.get("certifications") or []) / 2.0))


def _arc_branch(state: Any, arc: Dict[str, Any]) -> str:
    kind = str(arc.get("kind"))
    career = state.career or {}
    finances = state.finances or {}
    if kind in ("business", "career"):
        if float(finances.get("debt", 0.0)) > 100.0:
            return "resilient"
        return "thriving" if float(career.get("reputation", 0.4)) >= 0.5 else "steady"
    if kind == "family":
        return "close" if family_kind(state) == "close" else "distant"
    return "blooming"


def family_kind(state: Any) -> str:
    family = state.family or {}
    return "close" if family.get("partner") or family.get("children") else "distant"


def advance_stories(state: Any, *, now: float) -> Dict[str, Any]:
    """Advance every active arc from real state; may conclude and open a new one."""
    ensure_story(state, now=now)
    story = dict(state.story)
    arcs = [dict(arc) for arc in (story.get("arcs") or [])]
    advanced: List[Dict[str, Any]] = []
    concluded: List[Dict[str, Any]] = []
    for arc in arcs:
        if arc.get("status") != "active":
            continue
        progress = round(_arc_progress(state, arc), 4)
        stage = min(2, int(progress * 3))
        if progress > float(arc.get("progress", 0.0)):
            arc["progress"] = progress
        if stage > int(arc.get("stage", 0)):
            arc["stage"] = stage
            history = list(arc.get("history") or [])
            history.append({"day": round(float(now), 3), "kind": "stage", "stage": stage})
            arc["history"] = history[-20:]
            advanced.append({"arc_id": arc["id"], "stage": stage})
        if progress >= 0.9 and arc.get("status") == "active":
            arc["status"] = "concluded"
            arc["branch"] = _arc_branch(state, arc)
            arc["concluded_day"] = round(float(now), 3)
            history = list(arc.get("history") or [])
            history.append({"day": round(float(now), 3), "kind": "concluded", "branch": arc["branch"]})
            arc["history"] = history[-20:]
            concluded.append({"arc_id": arc["id"], "branch": arc["branch"]})
            _record_milestone(state, {
                "key": f"story-concluded:{arc['id']}",
                "day": round(float(now), 3),
                "kind": "story_concluded",
                "title": f"{arc['title']} concluded ({arc['branch']})",
                "public": True,
            })
            npc_life.remember_event(
                state, kind="event", content=f"My story '{arc['title']}' reached a turning point: {arc['branch']}.",
                day=now, importance=0.7, valence=0.5,
            )
    story["arcs"] = arcs[-MAX_ARCS:]
    state.story = story
    if not any(arc.get("status") == "active" for arc in story["arcs"]):
        story = dict(state.story)
        last = max((float(arc.get("concluded_day") or 0.0) for arc in story["arcs"]), default=0.0)
        if now - last >= 7.0:
            _open_arc(state, now=now)
            advanced.append({"opened": True})
    return {"advanced": advanced, "concluded": concluded}


def detect_milestones(state: Any, *, now: float) -> List[Dict[str, Any]]:
    """Exactly-once milestone detection from a persisted snapshot."""
    ensure_story(state, now=now)
    story = dict(state.story)
    previous = dict(story.get("last_snapshot") or {})
    current = _snapshot(state)
    found: List[Dict[str, Any]] = []

    def add(kind: str, key: str, title: str, public: bool = False) -> None:
        milestone = {"key": f"{kind}:{key}", "day": round(float(now), 3), "kind": kind,
                     "title": title, "public": public}
        _record_milestone(state, milestone)
        found.append(milestone)

    if int(current["career_level"]) > int(previous.get("career_level", 0)):
        add("promotion", f"level-{current['career_level']}", f"Promoted to {current['career_title']}", True)
    if current["career_status"] != previous.get("career_status"):
        add("job_change", f"{previous.get('career_status')}->{current['career_status']}",
            f"Career changed: {previous.get('career_status') or 'none'} to {current['career_status']}", True)
    if current["business"] and current["business"] != previous.get("business"):
        add("business", str(current["business"]), f"Opened {current['business']}", True)
    elif previous.get("business") and not current["business"]:
        add("business_closed", str(previous["business"]), f"Closed {previous['business']}", True)
    if int(current["certifications"]) > int(previous.get("certifications", 0)):
        add("education", f"cert-{current['certifications']}", "Completed a study programme", True)
    if current["housing"] != previous.get("housing"):
        add("housing", str(current["housing"]), f"Moved to {current['housing']}")
    if current["life_stage"] != previous.get("life_stage"):
        add("life_stage", str(current["life_stage"]), f"Became {current['life_stage']}", True)
    if current["partner"] and current["partner"] != previous.get("partner"):
        add("family", "partner", "Found a partner", True)
    if int(current["children"]) > int(previous.get("children", 0)):
        add("family", f"child-{current['children']}", "Family grew", True)
    if int(current["friends"]) > int(previous.get("friends", 0)):
        add("social", f"friends-{current['friends']}", "Made a new friend")
    if int(current["enemies"]) > int(previous.get("enemies", 0)):
        add("social", f"enemy-{current['enemies']}", "Made an enemy")
    if int(current["debt_band"]) > int(previous.get("debt_band", 0)):
        add("setback", f"debt-{current['debt_band']}", "Financial setback")
    elif int(current["debt_band"]) < int(previous.get("debt_band", 0)):
        add("recovery", f"debt-{current['debt_band']}", "Financial recovery")
    story = dict(state.story)
    story["last_snapshot"] = current
    story["last_checked_day"] = int(now)
    state.story = story
    for milestone in found:
        npc_life.remember_event(
            state, kind="event", content=str(milestone["title"]), day=now,
            importance=0.7 if milestone["public"] else 0.5,
            valence=0.5 if milestone["kind"] not in ("setback", "social") else -0.2,
        )
    return found


# ── Opportunities ───────────────────────────────────────────────────────

def offer_opportunities(state: Any, *, now: float) -> List[Dict[str, Any]]:
    """Deterministic, state-driven opportunities the NPC could offer a player."""
    ensure_story(state, now=now)
    story = dict(state.story)
    opportunities = [dict(item) for item in (story.get("opportunities") or [])]
    open_kinds = {item.get("kind") for item in opportunities if item.get("status") == "open"}
    day = int(now)
    wanted: List[Tuple[str, str, str]] = []
    career = state.career or {}
    if career.get("status") == "unemployed":
        wanted.append(("job", "A shop is hiring", "I could use a hand finding work."))
    if career.get("business"):
        wanted.append(("supplier", "A supplier offers a deal", "My shop could use a reliable supplier."))
    if float((state.finances or {}).get("debt", 0.0)) > 50.0:
        wanted.append(("errand", "An odd job needs doing", "I am behind on bills and could use extra hands."))
    arcs = (state.story or {}).get("arcs") or []
    if arcs and float(arcs[-1].get("progress", 0.0)) > 0.5:
        wanted.append(("celebration", "A small celebration", "Something good is happening and I want to share it."))
    if npc_life.extraversion(state.personality or {}) > 0.6:
        wanted.append(("invite", "An invitation", "Come by the café later, I am inviting people."))
    friends = [
        record for record in (state.relationships or {}).values()
        if isinstance(record, dict) and record.get("kind") in ("friend", "close_friend")
    ]
    if friends:
        wanted.append(("introduction", "Meet a friend", "You should meet someone I know."))
    if career.get("business") and float((career.get("business") or {}).get("reputation", 0.0)) > 0.5:
        wanted.append(("partnership", "A partnership offer", "My business could use a partner."))
    created: List[Dict[str, Any]] = []
    for kind, title, description in wanted:
        if kind in open_kinds:
            continue
        opportunity = {
            "id": f"{state.npc_id}:{kind}:{day}",
            "kind": kind,
            "title": title,
            "description": description,
            "status": "open",
            "offered_day": day,
            "expires_day": day + 2,
            "player_id": None,
        }
        opportunities.append(opportunity)
        created.append(opportunity)
    story["opportunities"] = opportunities[-MAX_OPPORTUNITIES:]
    state.story = story
    return created


def opportunity_payload(state: Any, *, now: float) -> List[Dict[str, Any]]:
    ensure_story(state, now=now)
    story = state.story or {}
    return [
        item for item in (story.get("opportunities") or [])
        if item.get("status") == "open" and int(item.get("expires_day", 0)) >= int(now)
    ]


def resolve_opportunity(
    state: Any,
    opportunity_id: str,
    *,
    accepted: bool,
    now: float,
    player_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Accepting or declining has persistent consequences and memories."""
    ensure_story(state, now=now)
    story = dict(state.story)
    opportunities = [dict(item) for item in (story.get("opportunities") or [])]
    target = next((item for item in opportunities if item.get("id") == opportunity_id), None)
    if target is None:
        return {"resolved": False, "reason": "unknown-opportunity"}
    if target.get("status") != "open":
        return {"resolved": False, "reason": "already-resolved", "status": target.get("status")}
    if int(target.get("expires_day", 0)) < int(now):
        target["status"] = "expired"
        story["opportunities"] = opportunities
        state.story = story
        return {"resolved": False, "reason": "expired"}
    target["status"] = "accepted" if accepted else "declined"
    target["resolved_day"] = int(now)
    target["player_id"] = player_id
    story["opportunities"] = opportunities
    state.story = story
    kind = str(target.get("kind"))
    if accepted:
        if kind == "job":
            npc_life.trigger_emotion(state, "gratitude", 0.3, reason="help finding work", now=now)
        elif kind == "supplier":
            npc_life.trigger_emotion(state, "excitement", 0.2, reason="a good supplier", now=now)
        elif kind == "errand":
            npc_life.trigger_emotion(state, "gratitude", 0.25, reason="help with bills", now=now)
        elif kind in ("celebration", "invite"):
            npc_life.trigger_emotion(state, "happiness", 0.25, reason="sharing good news", now=now)
        if player_id:
            npc_life.apply_social_event(state, player_id, "help", now=now, note=f"accepted {kind}", entity_type="player")
    else:
        npc_life.trigger_emotion(state, "disappointment", 0.15, reason="a declined offer", now=now)
        if player_id:
            npc_life.apply_social_event(state, player_id, "ignore", now=now, note=f"declined {kind}", entity_type="player")
    npc_life.remember_event(
        state, kind="event", content=f"{'Accepted' if accepted else 'Declined'} an opportunity: {target.get('title')}.",
        day=now, subject=player_id or "", participants=[player_id] if player_id else [],
        importance=0.5, valence=0.4 if accepted else -0.2, shareable=False,
    )
    return {"resolved": True, "status": target["status"], "kind": kind}


# ── Player reactions ────────────────────────────────────────────────────

_KIND_MAP: Dict[str, str] = {
    "greeting": "chat", "gift": "gift", "insult": "insult", "help": "help",
    "ignored_request": "ignore", "promise_broken": "promise_broken",
    "promise_kept": "promise_kept", "purchase": "chat", "public_misbehaviour": "insult",
    "work_visit": "chat", "private_visit": "chat", "hosted_event": "help",
    "shared_activity": "chat",
}


def recognize_player(state: Any, player_id: str, *, now: float) -> Dict[str, Any]:
    """Recognition tiers from real memories and relationship state."""
    encounters = sum(
        1 for memory in (state.memories or [])
        if isinstance(memory, dict) and memory.get("subject") == player_id
    )
    record = (state.relationships or {}).get(player_id) or {}
    kind = str(record.get("kind", "stranger"))
    if kind in ("friend", "close_friend") or encounters >= 6:
        tier = "friend"
    elif encounters >= 3:
        tier = "familiar"
    elif encounters >= 1:
        tier = "acquaintance"
    else:
        tier = "stranger"
    return {
        "tier": tier, "encounters": encounters, "kind": kind,
        "trust": round(float(record.get("trust", 0.0)), 3),
        "affection": round(float(record.get("affection", 0.0)), 3),
    }


_REACTION_LINES: Dict[str, List[str]] = {
    "friend": ["You again — good.", "There you are. I was hoping you'd pass by."],
    "familiar": ["Nice to see a familiar face.", "Back again? Good."],
    "acquaintance": ["Hello again.", "Oh, hi."],
    "stranger": ["Hello there.", "Can I help you?"],
}


def react_to_player(
    state: Any,
    *,
    player_id: str,
    stimulus: str,
    now: float,
    context: str = "",
) -> Dict[str, Any]:
    """React to what a player actually did, with persistent consequences."""
    recognition = recognize_player(state, player_id, now=now)
    kind = _KIND_MAP.get(stimulus, "chat")
    reaction = npc_life.player_interaction(
        state, player_id=player_id, kind=kind,
        note=f"{stimulus.replace('_', ' ')} ({context})" if context else stimulus.replace("_", " "),
        now=now,
        gift="a gift" if stimulus == "gift" else None,
    )
    expression = npc_life.express_emotion(state)
    line = _REACTION_LINES.get(recognition["tier"], _REACTION_LINES["stranger"])[
        _seed(state.npc_id, player_id, int(now * 24), stimulus) % 2
    ]
    if stimulus == "gift":
        line = f"{line} Thank you for this."
    elif stimulus == "insult":
        line = "That was unkind. I will remember it."
    elif stimulus == "promise_broken":
        line = "You said you would come through. I believed you."
    elif stimulus == "promise_kept":
        line = "You kept your word. That matters to me."
    elif stimulus == "ignored_request":
        line = "You walked past me when I asked for help."
    elif stimulus == "public_misbehaviour":
        line = "People saw that. I saw that."
    elif stimulus == "private_visit":
        line = "Come in, then." if recognition["tier"] in ("friend", "familiar") else "I would rather we talked out here."
    elif stimulus == "hosted_event":
        line = f"{line} Your gathering was well put together."
    elif stimulus == "work_visit":
        line = f"{line} Seeing you at my work is strange and nice."
    consequence = {
        "persistent": True,
        "memory_recorded": True,
        "trust_after": float((state.relationships.get(player_id) or {}).get("trust", 0.0)),
        "kind_after": str((state.relationships.get(player_id) or {}).get("kind", "stranger")),
    }
    return {
        "player_id": player_id,
        "stimulus": stimulus,
        "recognition": recognition,
        "emotion": reaction.get("emotion"),
        "expression": expression,
        "text": line,
        "relationship": reaction.get("relationship"),
        "consequence": consequence,
    }


# ── Celebrations, festivals, disappointments and community events ──────

FESTIVALS: Dict[int, Dict[str, str]] = {
    3: {"name": "Lantern Day", "place": "plaza"},
    10: {"name": "Harvest Market", "place": "market"},
    17: {"name": "Studio Open Night", "place": "studio"},
    24: {"name": "Riverside Picnic", "place": "riverside"},
}

MAX_EVENT_RSVPS = 20


def local_festival(day: float) -> Optional[Dict[str, Any]]:
    """The festival on this calendar day, if any (28-day cycle)."""
    index = int(day) % 28
    spec = FESTIVALS.get(index)
    if spec is None:
        return None
    return {
        "day": int(day), "name": spec["name"], "place": spec["place"],
        "cycle": int(day) // 28, "key": f"festival:{int(day) // 28}:{index}",
    }


def celebrate(state: Any, occasion: str, *, now: float, importance: float = 0.7) -> Dict[str, Any]:
    """A private celebration recorded as a public milestone and a memory."""
    ensure_story(state, now=now)
    milestone = {
        "key": f"celebration:{occasion}:{int(now)}", "day": round(float(now), 3),
        "kind": "celebration", "title": f"Celebrated {occasion}", "public": True,
    }
    _record_milestone(state, milestone)
    npc_life.trigger_emotion(state, "happiness", 0.3, reason=occasion, now=now)
    npc_life.trigger_emotion(state, "gratitude", 0.15, reason=occasion, now=now)
    npc_life.remember_event(
        state, kind="event", content=f"Celebrated {occasion}.", day=now,
        importance=float(importance), valence=0.8,
    )
    return {"celebrated": True, "occasion": occasion, "milestone": milestone}


def relationship_milestone(state: Any, other_id: str, *, years: int, now: float) -> Dict[str, Any]:
    """An anniversary or friendship milestone with another person."""
    outcome = celebrate(state, f"{years} year(s) with {other_id}", now=now)
    npc_life.apply_social_event(state, other_id, "gift", now=now, note="an anniversary")
    npc_life.trigger_emotion(state, "affection", 0.25, reason="an anniversary", now=now)
    return {**outcome, "other_id": other_id, "years": years}


def record_disappointment(state: Any, what: str, *, now: float, severity: float = 0.5) -> Dict[str, Any]:
    """A personal disappointment kept in the life record, not just an emotion."""
    ensure_story(state, now=now)
    severity = _clamp(severity)
    milestone = {
        "key": f"disappointment:{what}:{int(now)}", "day": round(float(now), 3),
        "kind": "setback", "title": f"Disappointed: {what}", "public": False,
    }
    _record_milestone(state, milestone)
    npc_life.trigger_emotion(state, "disappointment", 0.3 * severity, reason=what, now=now)
    npc_life.trigger_emotion(state, "sadness", 0.2 * severity, reason=what, now=now)
    npc_life.remember_event(
        state, kind="emotional", content=f"Was disappointed: {what}.", day=now,
        importance=round(0.4 + 0.3 * severity, 4), valence=-0.6,
    )
    return {"recorded": True, "what": what, "severity": severity, "milestone": milestone}


def community_event(
    state: Any,
    *,
    title: str,
    place: str,
    attendees: Sequence[Any] = (),
    now: float,
) -> Dict[str, Any]:
    """Host or take part in a community event with other real NPCs."""
    ensure_story(state, now=now)
    people = [person for person in attendees if person is not None and person is not state]
    milestone = {
        "key": f"community:{title}:{int(now)}", "day": round(float(now), 3),
        "kind": "community_event", "title": title, "place": place, "public": True,
    }
    _record_milestone(state, milestone)
    for person in people:
        npc_life.npc_interaction(state, person, kind="chat", now=now, note=f"{title} at {place}")
    npc_life.trigger_emotion(state, "happiness", 0.2, reason=title, now=now)
    npc_life.remember_event(
        state, kind="event", content=f"Joined {title} at {place}.", day=now,
        participants=[str(person.npc_id) for person in people], importance=0.6, valence=0.6,
    )
    return {"hosted": True, "title": title, "place": place, "attendees": [str(person.npc_id) for person in people]}


def public_celebration(state: Any, *, reason: str, now: float, crowd: int = 0) -> Dict[str, Any]:
    """A public celebration scaled by the NPC's standing in the community."""
    ensure_reputation(state)
    standing = float(((state.reputation or {}).get("self") or {}).get("standing", 0.5))
    outcome = celebrate(state, reason, now=now, importance=0.6 + 0.3 * standing)
    reputation = dict(state.reputation)
    self_rep = dict(reputation.get("self") or {})
    self_rep["popularity"] = round(_clamp(float(self_rep.get("popularity", 0.0)) + 0.03 + 0.02 * min(5, int(crowd))), 4)
    reputation["self"] = self_rep
    state.reputation = reputation
    _record_rep(state, {"day": round(float(now), 3), "kind": "public_celebration", "crowd": int(crowd)})
    return {**outcome, "standing": standing, "crowd": int(crowd)}


def consider_event(state: Any, event: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """Attend or skip a local event, then persist the choice."""
    ensure_story(state, now=now)
    title = str(event.get("title") or event.get("name") or "a local event")
    place = str(event.get("place") or "plaza")
    hour = float(event.get("hour", npc_life.hour_of(now)))
    personality = state.personality or {}
    needs = state.needs or {}
    career = state.career or {}
    interest = (
        0.45 * npc_life.extraversion(personality)
        + 0.25 * float(personality.get("curiosity", 0.5))
        + 0.30 * (1.0 - float(needs.get("social", 1.0)))
    )
    conflict = 0.0
    contract = (career.get("contract") or {}).get("hours") or []
    if career.get("status") == "employed" and len(contract) == 2 and float(contract[0]) <= hour < float(contract[1]):
        conflict = 0.5
    attend = interest - conflict >= 0.45
    story = dict(state.story or {})
    rsvps = list(story.get("event_rsvps") or [])
    rsvps.append({"day": round(float(now), 3), "title": title, "attend": attend, "interest": round(interest, 4)})
    story["event_rsvps"] = rsvps[-MAX_EVENT_RSVPS:]
    state.story = story
    if attend:
        npc_life.remember_intention(state, activity="attend_event", place=place, reason=title, now=now)
        npc_life.trigger_emotion(state, "excitement", 0.12, reason=title, now=now)
    else:
        npc_life.trigger_emotion(state, "disappointment", 0.05, reason=f"skipping {title}", now=now, remember=False)
    return {"title": title, "attend": attend, "interest": round(interest, 4), "conflict": conflict}


def missed_event(state: Any, event: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """Consequences of not showing up to something that mattered."""
    title = str(event.get("title") or event.get("name") or "an event")
    public = bool(event.get("public", False))
    outcome = record_disappointment(state, f"missed {title}", now=now, severity=0.4 + (0.3 if public else 0.0))
    if public:
        reputation = dict(state.reputation or {})
        self_rep = dict(reputation.get("self") or {})
        self_rep["public_trust"] = round(_clamp(float(self_rep.get("public_trust", 0.5)) - 0.02), 4)
        reputation["self"] = self_rep
        state.reputation = reputation
    return {**outcome, "public": public}


# ── Player reactions to reputation, businesses and homes ───────────────

def react_to_player_reputation(state: Any, *, player_id: str, reputation: Any, now: float) -> Dict[str, Any]:
    """Treat the player differently because of what the player is known for."""
    standing = float(reputation.get("standing", 0.5)) if isinstance(reputation, dict) else float(reputation)
    trust = float(((state.relationships or {}).get(player_id) or {}).get("trust", 0.3))
    admiration = _clamp(0.5 * standing + 0.5 * trust)
    stimulus = "help" if standing >= 0.6 else ("insult" if standing <= 0.25 else "greeting")
    outcome = react_to_player(state, player_id=player_id, stimulus=stimulus, now=now, context="your reputation")
    return {**outcome, "perceived_standing": round(standing, 4), "admiration": round(admiration, 4)}


def react_to_player_business(state: Any, *, player_id: str, business: Dict[str, Any], now: float) -> Dict[str, Any]:
    """An NPC visits and judges a player-owned business."""
    name = str(business.get("name") or "the player's business")
    reputation = float(business.get("reputation", 0.5))
    outcome = react_to_player(state, player_id=player_id, stimulus="work_visit", now=now, context=f"at {name}")
    opinion = (
        f"I stopped by {name}. It was lovely."
        if reputation >= 0.5 else f"I stopped by {name}. It could use a little care."
    )
    npc_life.remember_event(
        state, kind="location", content=f"Visited the player's business {name}.", day=now,
        subject=player_id, participants=[player_id], importance=0.4,
    )
    return {**outcome, "text": f"{opinion} {outcome['text']}", "business": name, "business_reputation": reputation}


def react_to_player_home(state: Any, *, player_id: str, home: Dict[str, Any], now: float) -> Dict[str, Any]:
    """An NPC reacts to the player's home, its comfort and its welcome."""
    place = str(home.get("place") or "the player's home")
    condition = float(home.get("condition", 0.7))
    trust = float(((state.relationships or {}).get(player_id) or {}).get("trust", 0.3))
    stimulus = "private_visit" if trust >= 0.5 and condition >= 0.4 else "greeting"
    outcome = react_to_player(state, player_id=player_id, stimulus=stimulus, now=now, context=f"at {place}")
    comfort = _clamp(0.6 * condition + 0.4 * trust)
    npc_life.remember_event(
        state, kind="location", content=f"Saw the player's home at {place}.", day=now,
        subject=player_id, participants=[player_id], importance=0.35,
    )
    return {**outcome, "home": place, "comfort": round(comfort, 4)}


# ── Player-independent stories the player can influence ───────────────

def personal_story_objectives(state: Any) -> List[Dict[str, Any]]:
    """The NPC's own goals, visible to a player without becoming quests."""
    return npc_life.active_objectives(state)


def introduce_player_to(state: Any, *, player_id: str, friend_id: str, now: float) -> Dict[str, Any]:
    """An NPC decides to introduce the player to someone they know."""
    npc_life.apply_social_event(
        state, player_id, "help", now=now, entity_type="player", note="introduced a friend",
    )
    npc_life.remember_event(
        state, kind="social", content=f"Introduced the player to {friend_id}.", day=now,
        subject=player_id, participants=[friend_id], importance=0.5,
    )
    return {"introduced": True, "friend_id": friend_id, "player_id": player_id}


INFLUENCE_EFFECTS: Dict[str, float] = {
    "encourage": 0.15, "discourage": -0.12, "invest": 0.12, "warn": 0.05, "ignore": 0.0,
}


def player_influence_story(
    state: Any,
    *,
    player_id: str,
    choice: str,
    now: float,
    arc_id: Optional[str] = None,
) -> Dict[str, Any]:
    """A player's advice changes an NPC's ongoing story, for better or worse."""
    ensure_story(state, now=now)
    story = dict(state.story)
    arcs = [dict(arc) for arc in (story.get("arcs") or [])]
    target = None
    if arc_id:
        target = next((arc for arc in arcs if arc.get("id") == arc_id and arc.get("status") == "active"), None)
    if target is None:
        target = next((arc for arc in reversed(arcs) if arc.get("status") == "active"), None)
    if target is None:
        return {"influenced": False, "reason": "no-active-arc"}
    delta = INFLUENCE_EFFECTS.get(str(choice), 0.0)
    target["progress"] = round(_clamp(float(target.get("progress", 0.0)) + delta), 4)
    history = list(target.get("history") or [])
    history.append({"day": round(float(now), 3), "kind": "player_influence", "player_id": player_id, "choice": choice})
    target["history"] = history[-20:]
    for index, arc in enumerate(arcs):
        if arc.get("id") == target["id"]:
            arcs[index] = target
    story["arcs"] = arcs
    state.story = story
    npc_life.apply_social_event(
        state, player_id, "help" if delta > 0 else "ignore", now=now, entity_type="player",
        note=f"player chose to {choice}",
    )
    npc_life.remember_event(
        state, kind="social", content=f"The player {choice}d my plans.", day=now,
        subject=player_id, participants=[player_id], importance=0.5,
        valence=0.4 if delta > 0 else -0.3,
    )
    return {"influenced": True, "arc_id": target["id"], "choice": choice, "progress": target["progress"], "delta": delta}


# ── Advanced: emergent events and individual AI identities ────────────

def emergent_community_event(states: Sequence[Any], *, day: float) -> Dict[str, Any]:
    """Let the community organise something on its own initiative.

    The festival calendar supplies the occasion when there is one; otherwise
    the most respected inhabitant hosts an ordinary gathering. Attendance is
    decided by each NPC's own personality and obligations.
    """
    people = sorted([state for state in states if state is not None], key=lambda state: str(state.npc_id))
    if not people:
        return {"held": False, "reason": "empty-population"}
    host = max(
        people,
        key=lambda state: (
            float(((state.reputation or {}).get("self") or {}).get("standing", 0.5)),
            str(state.npc_id),
        ),
    )
    festival = local_festival(day)
    if festival:
        title, place = festival["name"], festival["place"]
    else:
        title, place = f"A gathering at {host.current_place or 'plaza'}", str(host.current_place or "plaza")
    event = {"title": title, "place": place, "hour": 18.0, "public": True}
    attendees = [
        person for person in people
        if person is not host and consider_event(person, event, now=day)["attend"]
    ][:5]
    outcome = community_event(host, title=title, place=place, attendees=attendees, now=day)
    return {"held": True, "festival": bool(festival), "host": str(host.npc_id), **outcome}


def ai_identity(state: Any, *, now: float) -> Dict[str, Any]:
    """A consistent, context-sensitive identity an AI dialogue layer can use.

    Everything is drawn from persisted state, so the same NPC sounds like the
    same person across sessions and gateways.
    """
    ensure_reputation(state)
    ensure_story(state, now=now)
    identity = state.identity or {}
    communication = identity.get("communication_style") or {}
    highlights = sorted(
        (memory for memory in (state.memories or []) if isinstance(memory, dict)),
        key=lambda memory: (-float(memory.get("importance", 0.0)), str(memory.get("id"))),
    )[:3]
    active_arcs = [arc for arc in ((state.story or {}).get("arcs") or []) if arc.get("status") == "active"]
    return {
        "npc_id": str(state.npc_id),
        "name": str(state.name),
        "occupation": (state.career or {}).get("occupation") or identity.get("occupation"),
        "persona": {
            "values": list(identity.get("values") or []),
            "beliefs": list(identity.get("beliefs") or []),
            "fears": list(identity.get("fears") or []),
            "interests": list(identity.get("interests") or []),
            "culture": identity.get("culture"),
            "backstory": identity.get("backstory"),
        },
        "voice": {
            "directness": communication.get("directness"),
            "warmth": communication.get("warmth"),
            "humour": communication.get("humour"),
            "formality": communication.get("formality"),
        },
        "memory_highlights": [str(memory.get("content")) for memory in highlights],
        "goals": npc_life.active_objectives(state),
        "story": {
            "active_arcs": [arc.get("title") for arc in active_arcs],
            "milestones": len((state.story or {}).get("milestones") or []),
            "standing": float(((state.reputation or {}).get("self") or {}).get("standing", 0.5)),
        },
        "context_sensitive": True,
    }


# ── Inspection ─────────────────────────────────────────────────────────

def world_history(db: Any, *, limit: int = 50, since_day: Optional[float] = None) -> List[Dict[str, Any]]:
    """Collective world history: public life events from every NPC, merged.

    There is no separate world-history table; history is the union of what
    actually happened to the inhabitants, so it can never disagree with them.
    """
    entries: List[Dict[str, Any]] = []
    for row in db.query(database.NpcLifeState).all():
        for milestone in (row.story or {}).get("milestones") or []:
            if not isinstance(milestone, dict) or not milestone.get("public"):
                continue
            entries.append({
                "day": milestone.get("day"), "kind": milestone.get("kind"),
                "title": milestone.get("title"), "npc_id": str(row.npc_id),
            })
        for event in row.history or []:
            if not isinstance(event, dict):
                continue
            if event.get("kind") not in ("promotion", "business_opened", "business_closed", "life_stage", "moved_home"):
                continue
            entries.append({
                "day": event.get("day"), "kind": event.get("kind"),
                "title": str(event.get("kind")).replace("_", " "), "npc_id": str(row.npc_id),
            })
    if since_day is not None:
        entries = [entry for entry in entries if float(entry.get("day") or 0.0) >= float(since_day)]
    entries.sort(key=lambda entry: (float(entry.get("day") or 0.0), entry["npc_id"], str(entry.get("title"))))
    return entries[-max(1, int(limit)):]


def story_payload(state: Any, *, now: float = 0.0) -> Dict[str, Any]:
    ensure_reputation(state)
    ensure_story(state, now=now)
    story = state.story or {}
    return {
        "npc_id": str(state.npc_id),
        "reputation": dict(state.reputation or {}),
        "arcs": list(story.get("arcs") or []),
        "milestones": list(story.get("milestones") or [])[-10:],
        "opportunities": opportunity_payload(state, now=now) if now else list(story.get("opportunities") or []),
        "reputation_modifier": reputation_modifier(state),
    }


__all__ = [
    "ACTION_DELTAS", "FESTIVALS", "REPUTATION_COMMUNITIES", "advance_stories", "ai_identity", "celebrate",
    "community_event", "community_for_place", "consider_event", "decay_reputation",
    "detect_milestones", "emergent_community_event", "ensure_reputation", "ensure_story", "introduce_player_to",
    "local_festival", "missed_event", "offer_opportunities", "opportunity_payload",
    "personal_story_objectives", "player_influence_story", "public_celebration",
    "react_to_player", "react_to_player_business", "react_to_player_home",
    "react_to_player_reputation", "recognize_player", "record_disappointment",
    "record_witnessed_action", "recover_reputation", "relationship_milestone",
    "reputation_modifier", "reputation_payload", "resolve_opportunity", "spread_reputation",
    "story_payload", "world_history",
]
