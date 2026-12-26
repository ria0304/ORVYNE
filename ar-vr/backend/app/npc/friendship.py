"""NPC friendship + outfit memory for the five Lane neighbours (Pack 3, F3.2).

The gateway owns the relationship state (points, level 0-5, talks, topics,
last looks seen per NPC) in the `npc_friendships` table. Dialogue itself is
composed by the existing deterministic `npc_dialogue.build_npc_reply`
(persona + world conditions + familiarity), with one outfit-specific
sentence prepended here so neighbours visibly remember what you wore:
repeats are recognised by look signature, favourite colours earn a bonus,
and a genuinely new combination is called out as new. No LLM is required;
everything works offline and deterministically per (npc, talks, hour, look).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .. import database
from ..game.scoring import classify_colour, item_key, look_signature
from .dialogue import build_npc_reply

MAX_SEEN_LOOKS = 5
MAX_MEMORIES = 12
MAX_REPLY = 640

try:
    get_schedule
except NameError:
    get_schedule = lambda _id: None
try:
    init_npc_schedules
except NameError:
    def init_npc_schedules(): return None
try:
    calculate_reputation
except NameError:
    def calculate_reputation(*a, **k): return None
try:
    get_ambition
except NameError:
    def get_ambition(*a, **k): return None
try:
    update_ambition_progress
except NameError:
    def update_ambition_progress(*a, **k): return None


# Friendship level progression: Acquaintance → Friend → Close Friend → Best Friend → Confidant → Soul Mate
# Each level requires increasing points and unlocks new interactions
FRIENDSHIP_LEVELS = {
    0: {"name": "Acquaintance", "threshold": 0, "description": "Just met, polite conversation"},
    1: {"name": "Friend", "threshold": 1, "description": "Regular conversation, building rapport"},
    2: {"name": "Close Friend", "threshold": 4, "description": "Deep conversations, shared interests"},
    2: {"name": "Best Friend", "threshold": 10, "description": "Intimate friendship, frequent interactions"},
    3: {"name": "Confidant", "threshold": 20, "description": "Trusted companion, personal secrets"},
    4: {"name": "Soul Mate", "threshold": 35, "description": "Deepest bond, life-long friend"},
}

# Level thresholds in friendship points (talk = +1 base via build_npc_reply,
# outfit bonuses on top). Level 0 = not met yet.
LEVEL_THRESHOLDS = ((1, 1), (4, 2), (10, 3), (20, 4), (35, 5))

# Relationship decay constants: points lost per day without interaction
DECAY_RATE_PER_DAY = 0.05
MAX_DECAY_DAYS = 30  # After 30 days of no interaction, max decay applied
# Decay is softened at higher friendship levels
DECAY_MODIFIERS = {
    0: 1.0,  # Acquaintance decays fastest
    1: 0.8,  # Friend
    2: 0.6,  # Close Friend
    3: 0.4,  # Best Friend
    4: 0.2,  # Confidant
    5: 0.1,  # Soul Mate (most resistant)
}


# NPC Schedules & Routines (independent of player)
NPC_SCHEDULES: Dict[str, NPCSchedule] = {}


def init_npc_schedules() -> Dict[str, NPCSchedule]:
    """Initialize schedules for all NPCs based on their personas."""
    global NPC_SCHEDULES
    NPC_SCHEDULES = {}
    
    # PERSONAS is defined in this module; iterate over it directly
    for npc_id, persona in PERSONAS.items():
        schedule = NPCSchedule(npc_id, persona)
        NPC_SCHEDULES[npc_id] = schedule
    
    return NPC_SCHEDULES




def get_schedule(npc_id: str) -> NPCSchedule | None:
    """Get the schedule for a specific NPC."""
    return NPC_SCHEDULES.get(npc_id)


def update_all_schedules(hour: int) -> List[Dict[str, Any]]:
    """Update all NPC schedules for the given hour and return status updates."""
    updates = []
    for npc_id, schedule in NPC_SCHEDULES.items():
        # Get the NPC's relationships from the friendship system
        from ..npc.life import load_or_create as npc_load_or_create
        # Simulate autonomous interactions based on schedule
        updated = schedule.update_status(hour)
        updates.append(updated)
        
        # Autonomous interactions with nearby NPCs
        _autonomous_interactions(npc_id, schedule, hour)
    
    return updates


def _autonomous_interactions(npc_id: str, schedule: NPCSchedule, hour: int) -> None:
    """Handle spontaneous interactions between NPCs based on schedules."""
    from . import PERSONAS
    from .. import database
    
    # Get this NPC's current location and activity
    location = schedule.current_location
    activity = schedule.activity
    
    # Find other NPCs who might be at the same location
    for other_id, other_persona in PERSONAS.items():
        if other_id == npc_id:
            continue
        
        other_schedule = NPC_SCHEDULES.get(other_id)
        if not other_schedule:
            continue
        
        # Check if other NPC is at same or related location
        if other_schedule.current_location == location or _related_locations(location, other_schedule.current_location):
            # Chance-based interaction (simplified)
            if other_schedule.energy > 0.3 and schedule.energy > 0.3:
                # Small chance of interaction based on hour and relationships
                interaction_chance = 0.1 if hour in range(9, 18) else 0.05
                if other_schedule.interactions_today < other_schedule.max_daily_interactions:
                    # Trigger a brief interaction
                    _trigger_autonomous_talk(npc_id, other_id, hour)


def _related_locations(loc1: str, loc2: str) -> bool:
    """Check if two locations are related (same district, nearby, etc.)."""
    related_pairs = {
        ("lane-cafe", "central-park"): True,
        ("jewellery-district", "shopping-district"): True,
        ("entertainment-district", "cafe-street"): True,
        ("residential-district", "cafe-street"): True,
    }
    return related_pairs.get((loc1, loc2) or (loc2, loc1), False)


def _trigger_autonomous_talk(npc_id1: str, npc_id2: str, hour: int) -> None:
    """Trigger a brief autonomous conversation between two NPCs."""
    from .friendship import process_talk
    from .. import database
    
    # Both NPCs should have player-specific friendship records
    # For autonomous interactions, we use a neutral "world" user_id
    world_user_id = "world_social_network"
    
    # Simulate a casual talk between NPCs
    body = {
        "hour": hour,
        "weather": "clear",
        "activity": "autonomous_chat",
        "location_label": f"{PERSONAS[npc_id1]['name']} and {PERSONAS[npc_id2]['name']} chatting",
        "items": [],
        "day_index": hour,  # simplified
    }
    
    # Process talk for both NPCs (they both gain relationship points with "world")
    # This is simplified - in full implementation, each NPC would have their own relationship tracking
    try:
        result1 = process_talk(database.get_db_session(), world_user_id, npc_id1, body)
        result2 = process_talk(database.get_db_session(), world_user_id, npc_id2, body)
        
        # Log the interaction
        print(f"Autonomous talk: {PERSONAS[npc_id1]['name']} <-> {PERSONAS[npc_id2]['name']} at hour {hour}")
    except Exception as e:
        # Log but don't crash
        pass


# NPC Schedules & Routines (independent of player)
SCHEDULE_TIMES = {
    "morning": range(6, 12),
    "afternoon": range(12, 18),
    "evening": range(18, 22),
    "night": range(22, 24),
    "dawn": 6,
    "noon": 13,
    "dusk": 19,
}


class NPCSchedule:
    """Manages an NPC's daily routine operating independently of the player."""
    
    def __init__(self, npc_id: str, persona: Dict[str, Any]):
        self.npc_id = npc_id
        self.persona = persona
        self.current_location = self._initial_location()
        self.current_time = SCHEDULE_TIMES["morning"]
        self.activity = "resting"
        self.energy = 1.0
        self.mood = "neutral"
        self.goals_today = self._daily_goals()
        self.interactions_today = 0
        max_interactions = FRIENDSHIP_LEVELS[4]["threshold"]  # 35 = soul mate max
        self.max_daily_interactions = max_interactions
        
    def _initial_location(self) -> str:
        role_locations = {
            "shop_keeper": "lane-cafe",
            "barista": "lane-cafe",
            "gardener": "botanical-gardens",
            "reader": "library",
            "maker": "lane-boutique",
            "shop_assistant": "jewellery-district",
        }
        return role_locations.get(self.persona.get("role", "resident"), "residential-district")
    
    def _daily_goals(self) -> List[str]:
        interests = self.persona.get("interests", [])
        role = self.persona.get("role", "")
        goals = []
        if "shop" in role or "boutique" in role or "cafe" in role:
            goals = ["serve customers", "keep stock fresh", "chat with regulars"]
        elif role == "gardener":
            goals = ["water plants", "check planters", "grow new varieties"]
        elif role == "reader":
            goals = ["read books", "organize shelf", "recommend titles"]
        elif role == "maker":
            goals = ["create new pieces", "fix repairs", "design patterns"]
        else:
            goals = ["maintain routine", "meet neighbors", "personal time"]
        for interest in interests[:2]:
            goals.append(f"focus on {interest}")
        return goals[:4]
    
    def update_status(self, hour: int, location: str = None, activity: str = None, 
                       interacted_with: List[str] = None) -> Dict[str, Any]:
        changed = False
        if location:
            self.current_location = location
            changed = True
        if activity:
            self.activity = activity
            changed = True
        if hour in SCHEDULE_TIMES["evening"] or hour in SCHEDULE_TIMES["night"]:
            self.energy = min(1.0, self.energy + 0.1)
        elif self.energy > 0:
            self.energy = max(0.0, self.energy - 0.02)
        if self.energy <= 0.2:
            self.mood = "tired"
        elif self.energy <= 0.5 and self.interactions_today > 5:
            self.mood = "stressed"
        elif self.interactions_today >= self.max_daily_interactions:
            self.mood = "socially_exhausted"
        elif self.mood == "neutral" and self.interactions_today > 0:
            self.mood = "content"
        if interacted_with:
            self.interactions_today = len(interacted_with)
        return {
            "npc_id": self.npc_id,
            "current_location": self.current_location,
            "current_time": self._time_label(),
            "activity": self.activity,
            "energy": round(self.energy, 2),
            "mood": self.mood,
            "goals_today": self.goals_today,
            "interactions_today": self.interactions_today,
        }
    
    def _time_label(self) -> str:
        for label, hours in SCHEDULE_TIMES.items():
            if isinstance(hours, range):
                if self.current_time.start if hasattr(self.current_time, 'start') else 0 in hours:
                    return label
            elif hours == self.current_time:
                return label
        return "unknown"

def level_for_points(points: int) -> int:
    level = 0
    for threshold, lvl in LEVEL_THRESHOLDS:
        if int(points or 0) >= threshold:
            level = lvl
    return level


def relationship_decay(points: int, talks_last_day: int, level: int) -> int:
    """Apply relationship decay based on days since last interaction.
    
    Returns the adjusted points after decay.
    Higher friendship levels decay more slowly.
    """
    import math
    modifier = DECAY_MODIFIERS.get(level, 1.0)
    # Decay increases with days since last talk; talks_last_day = 0 means no interaction
    if talks_last_day <= 0:
        # No interaction today - apply decay
        decay_amount = DECAY_RATE_PER_DAY * modifier
    else:
        # Recent interaction - no decay, possibly slight recovery
        decay_amount = -0.02 * modifier  # slight positive drift
    
    # Cap decay over maximum days
    effective_decay = min(decay_amount, 0.5 * modifier)  # max 50% of modifier per call
    
    new_points = max(0, int(points or 0) + effective_decay)
    return new_points


PERSONAS: Dict[str, Dict[str, Any]] = {
    "ines": {
        "birthday_day": 3,
        "name": "Ines",
        "role": "shop_keeper",
        "interests": ["Studio 12", "first impressions", "warm neutrals"],
        "fav_tags": ["warm"],
        "fav_label": "warm camel and cream tones",
        "relationships": {
            "mara": "Mara|the heart of the café table by the window",
            "theo": "Theo|the keeper of the Lane planters",
            "suki": "Suki|the photographer with the sharpest eye on the Lane",
        },
    },
    "mara": {
        "birthday_day": 11,
        "name": "Mara",
        "role": "barista",
        "interests": ["café gossip", "jewel tones", "slow mornings"],
        "fav_tags": ["bright"],
        "fav_label": "rich jewel colour",
        "relationships": {
            "ines": "Ines|the keeper of Studio 12",
            "jun": "Jun|the quiet writer at the corner table",
        },
    },
    "theo": {
        "birthday_day": 18,
        "name": "Theo",
        "role": "gardener",
        "interests": ["planters", "seasonal colour", "morning markets", "photography", "hidden corners"],
        "fav_tags": ["warm", "bright"],
        "fav_label": "sun-warmed colour",
        "relationships": {
            "ines": "Ines|the keeper of Studio 12",
            "suki": "Suki|the photographer who shoots his planters every spring",
            "noor": "Noor|who saves him the corner table after a morning in the planters",
        },
    },
    "jun": {
        "birthday_day": 22,
        "name": "Jun",
        "role": "reader",
        "interests": ["quiet corners", "autumn light", "good sentences"],
        "fav_tags": ["neutral"],
        "fav_label": "quiet, considered neutrals",
        "relationships": {
            "mara": "Mara|the heart of the café",
            "theo": "Theo|the keeper of the Lane planters",
        },
    },
    "suki": {
        "birthday_day": 7,
        "name": "Suki",
        "role": "maker",
        "interests": ["portraits", "monochrome", "golden hour"],
        "fav_tags": ["neutral", "bright"],
        "fav_label": "a clean palette with one bright accent",
        "relationships": {
            "ines": "Ines|the keeper of Studio 12",
            "mara": "Mara|the heart of the café table",
            "bea": "Bea|the jewellery apprentice who raids the boutique returns rail",
            "theo": "Theo|whose planters she photographs every spring",
        },
    },
    "petra": {
        "birthday_day": 15,
        "name": "Petra",
        "role": "shop_keeper",
        "interests": ["new-season rails", "brave silhouettes", "window dressing"],
        "fav_tags": ["warm"],
        "fav_label": "deep warm tones like burgundy and camel",
        "relationships": {
            "ines": "Ines|who launches her season in Petra's boutique window",
            "bea": "Bea|the Saturday fitting regular who buys the brave things",
            "mara": "Mara|who sends Petra her gift-buyers with a wink",
        },
    },
    "omar": {
        "birthday_day": 27,
        "name": "Omar",
        "role": "shop_assistant",
        "interests": ["market mornings", "honey grades", "delivery routes"],
        "fav_tags": ["warm"],
        "fav_label": "sun-baked rust and cream",
        "relationships": {
            "theo": "Theo|who grows half of Omar's market stall",
            "mara": "Mara|whose coffee runs Omar's market mornings",
            "otto": "Otto|who checks Omar's stall locks on the night round",
        },
    },
    "bea": {
        "birthday_day": 9,
        "name": "Bea",
        "role": "maker",
        "interests": ["clasps and chains", "vintage silver", "hemline debates"],
        "fav_tags": ["neutral", "bright"],
        "fav_label": "a small bright accent done perfectly",
        "relationships": {
            "petra": "Petra|the boutique keeper who feeds Bea's bench from the returns rail",
            "suki": "Suki|Bea's Friday outfit critic — merciless and usually right",
            "mara": "Mara|whose corner table is Bea's second workbench",
        },
    },
    "otto": {
        "birthday_day": 21,
        "name": "Otto",
        "role": "reader",
        "interests": ["quiet rounds", "lock checks", "dawn light"],
        "fav_tags": ["neutral"],
        "fav_label": "quiet, considered neutrals",
        "relationships": {
            "jun": "Jun|whose dawn run times perfectly with Otto's finished round",
            "omar": "Omar|whose stall locks Otto checks last every night",
        },
    },
    "rhea": {
        "birthday_day": 12,
        "name": "Rhea",
        "role": "maker",
        "interests": ["pattern cutting", "open-studio Saturdays", "market sketching"],
        "fav_tags": ["bright"],
        "fav_label": "confident bright colour",
        "relationships": {
            "ines": "Ines|keeper of Studio 12, whose light Rhea teaches in",
            "theo": "Theo|whose planters are Rhea's colour theory final exam",
            "suki": "Suki|who photographs Rhea's students' best work",
        },
    },
}


# Venue and home identities share the same durable friendship table as the
# Lane neighbours. A conversation started in a shop, gallery or the player's
# home therefore continues on the street (and vice versa) instead of creating
# a second relationship under a venue-only id.
PERSONAS.update({
    "lumi": {
        "birthday_day": 5,
        "name": "Lumi",
        "role": "gardener",
        "interests": ["the garden", "the weather", "quiet mornings", "herb cuttings"],
        "fav_tags": ["warm"],
        "fav_label": "soft green and sun-warmed tones",
        "relationships": {
            "orin": "Orin|an old friend from the reading circle",
            "mia": "Mia|she supplies the flowers for the studio",
            "noor": "Noor|she brings me tea on long afternoons",
        },
    },
    "orin": {
        "birthday_day": 13,
        "name": "Orin",
        "role": "reader",
        "interests": ["books", "tea", "rainy days", "vinyl records"],
        "fav_tags": ["neutral"],
        "fav_label": "quiet, considered neutrals",
        "relationships": {
            "lumi": "Lumi|an old friend from the reading circle",
            "mia": "Mia|she borrows my art books",
            "juno": "Juno|who saves me the art-section arrivals",
        },
    },
    "mia": {
        "birthday_day": 19,
        "name": "Mia",
        "role": "maker",
        "interests": ["fabric", "colour", "design sketches", "handmade gifts"],
        "fav_tags": ["bright"],
        "fav_label": "a confident colour story",
        "relationships": {
            "juno": "Juno|we trade materials more often than stories",
            "sora": "Sora|she models my new pieces when I finish them",
        },
    },
    "sora": {
        "birthday_day": 2,
        "name": "Sora",
        "role": "shop_assistant",
        "interests": ["new arrivals", "shoes", "accessories", "mall events"],
        "fav_tags": ["bright"],
        "fav_label": "a fresh, bright accent",
        "relationships": {
            "juno": "Juno|she runs the shop and keeps us all in order",
            "noor": "Noor|we share lunch breaks when the shops are quiet",
        },
    },
    "noor": {
        "birthday_day": 24,
        "name": "Noor",
        "role": "barista",
        "interests": ["coffee", "rainy afternoons", "pastries", "quiet corners"],
        "fav_tags": ["warm"],
        "fav_label": "warm, coffee-house tones",
        "relationships": {
            "lumi": "Lumi|she grows the herbs I use behind the counter",
            "theo": "Theo|he orders the same thing every visit",
            "sora": "Sora|who knows the exact hour the lunch rush ends",
        },
    },
    "juno": {
        "birthday_day": 16,
        "name": "Juno",
        "role": "shop_keeper",
        "interests": ["displays", "pricing", "collectors", "window design"],
        "fav_tags": ["warm"],
        "fav_label": "a sharp, warm statement",
        "relationships": {
            "mia": "Mia|my favourite local maker",
            "sora": "Sora|my best shop assistant",
            "orin": "Orin|who notices every window change first",
        },
    },
})


def _row(db: Any, user_id: str, npc_id: str):
    return (
        db.query(database.NpcFriendship)
        .filter_by(user_id=user_id, npc_id=npc_id)
        .first()
    )


def outfit_comment(persona: Dict[str, Any], items: List[Dict[str, Any]], seen: List[Dict[str, Any]]):
    """(sentence, bonus_points, kind) for this look vs what the NPC has seen."""
    rows = [item for item in (items or []) if isinstance(item, dict)]
    if not rows:
        return "", 0, "none"
    signature = look_signature(rows)
    for entry in seen or []:
        if entry.get("sig") == signature:
            label = entry.get("label") or "that look"
            day = entry.get("day")
            where = f" on day {day}" if isinstance(day, int) else ""
            return f"That {label} again — you wore it to see me{where}. Consistency suits you.", 0, "repeat"
    fav_tags = set(persona.get("fav_tags") or [])
    for item in rows:
        if classify_colour(item.get("color")) & fav_tags:
            name = item.get("name") or item.get("slot") or "that piece"
            return (
                f"Oh — the {name} in {persona.get('fav_label')}. You know my weakness.",
                2,
                "favourite",
            )
    first = rows[0].get("name") or rows[0].get("slot") or "that piece"
    second = rows[1].get("name") if len(rows) > 1 else None
    combo = f"the {first} with the {second}" if second else f"the {first}"
    return f"That's new — {combo} is a fresh combination on you.", 1, "new"


def _clean_world_event(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    label = str(raw.get("label") or raw.get("content") or raw.get("summary") or "").strip()
    if not label:
        return None
    kind = str(raw.get("kind") or raw.get("type") or "moment").strip().lower()[:40] or "moment"
    day = raw.get("day") if isinstance(raw.get("day"), int) else raw.get("day_index")
    location = str(raw.get("location") or raw.get("location_label") or "").strip()[:120]
    return {
        "kind": kind,
        "label": label[:200],
        "day": day if isinstance(day, int) else None,
        "location": location,
    }


def _remember_world_events(row: Any, body: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Add bounded, de-duplicated world-event memories to one friendship.

    Explicit events come from the game shell (purchases, furniture placed,
    venue visits, festival moments). A plain location-aware conversation is
    also remembered once per day/place so neighbours can recall where you
    last met, even when the client sends no event list.
    """
    memories = [entry for entry in (row.memories or []) if isinstance(entry, dict)]
    incoming: List[Any] = []
    if isinstance(body.get("world_events"), list):
        incoming.extend(body["world_events"])
    location_label = str(body.get("location_label") or "").strip()
    if location_label:
        incoming.append({
            "kind": "meeting",
            "label": f"Talked at {location_label}",
            "day": body.get("day_index") if isinstance(body.get("day_index"), int) else None,
            "location": location_label,
        })
    fresh: List[Dict[str, Any]] = []
    seen = {
        (str(entry.get("kind") or ""), str(entry.get("label") or "").lower(), entry.get("day"))
        for entry in memories
    }
    for raw in incoming[:12]:
        event = _clean_world_event(raw)
        if event is None:
            continue
        key = (event["kind"], event["label"].lower(), event["day"])
        if key in seen:
            continue
        seen.add(key)
        event["remembered_at"] = datetime.now(timezone.utc).isoformat()
        fresh.append(event)
    if fresh:
        row.memories = (memories + fresh)[-MAX_MEMORIES:]
    return fresh


def _memory_ack(events: List[Dict[str, Any]]) -> str:
    for event in reversed(events):
        kind = str(event.get("kind") or "")
        label = str(event.get("label") or "").strip()
        if not label:
            continue
        if kind in ("purchase", "shopping"):
            return f"And you picked up {label} — I noticed."
        if kind in ("home", "decor", "furniture"):
            return f"I remember you {label} at home. It sounded like you."
        if kind in ("festival", "event", "venue_visit"):
            return f"I remember {label}. The whole Lane was talking about it."
        if kind not in ("meeting", "conversation"):
            return f"I remember {label}."
    return ""


def _record_friendship_activity(db: Any, row: Any, npc_id: str, activity: str, day_index: Optional[int]) -> None:
    """Record a friendship activity for tracking and progression."""
    from ..npc.life import remember_event
    
    activity_types = {
        "coffee": "Had coffee together",
        "shopping": "Went shopping together",
        "photograph": "Took photographs together",
        "house_visit": "Visited each other's houses",
        "event": "Attended an event together",
        "gift": "Exchanged gifts",
    }
    
    activity_label = activity_types.get(activity, activity)
    
    # Remember the activity event
    remember_event(
        row, kind="friendship_activity", content=activity_label, day=day_index if isinstance(day_index, int) else None,
        importance=0.3, valence=0.1,
    )
    
    # Update memories bound to the friendship row
    memories = row.memories or []
    new_entry = {
        "kind": "friendship_activity",
        "label": activity_label,
        "day": day_index if isinstance(day_index, int) else None,
    }
    # Check for duplicate
    is_duplicate = any(
        str(e.get("kind") or "") == "friendship_activity" and str(e.get("label") or "") == activity_label
        for e in memories
    )
    if not is_duplicate:
        memories = memories + [new_entry]
        row.memories = memories[-MAX_MEMORIES:]


def _apply_decay_and_check_conflicts(row: Any, current_hour: int) -> Dict[str, Any]:
    """Apply relationship decay and detect conflict/resolution opportunities.
    
    Returns dict with updated points, conflict status, and resolution suggestions.
    """
    from ..npc.life import load_or_create as npc_load_or_create
    
    # Get days since last interaction (simplified: use talks count as proxy)
    talks = int(row.talks or 0)
    points = int(row.points or 0)
    level = level_for_points(points)
    
    # Apply decay based on interaction frequency
    if talks > 0:
        # Decay based on how long since last talk (approximate)
        days_since_last = max(1, 7 - (talks % 7))  # rough estimate
        points = relationship_decay(points, talks, level)
    else:
        # First interaction or no talks - no decay
        points = max(0, points)
    
    # Check for conflict opportunities based on level
    conflict_status = "none"
    resolution_suggestions = []
    
    if level <= 1:  # Acquaintance or Friend - minor misunderstandings
        conflict_status = "minor_misunderstanding"
        resolution_suggestions = [
            "Share more about your interests",
            "Find common activities",
        ]
    elif level <= 3:  # Close Friend or Best Friend - relationship tests
        conflict_status = "relationship_test"
        resolution_suggestions = [
            "Talk about your feelings openly",
            "Plan a special activity together",
        ]
    elif level >= 4:  # Confidant or Soul Mate - deep conflicts rare
        conflict_status = "deep_conflict"
        resolution_suggestions = [
            "Write a letter expressing your thoughts",
            "Plan a significant shared experience",
        ]
    
    # Decay softening at higher levels already applied in relationship_decay()
    # but we ensure points never go below 0
    points = max(0, points)
    
    return {
        "points": points,
        "level": level,
        "conflict_status": conflict_status,
        "resolution_suggestions": resolution_suggestions,
    }


def process_talk(db: Any, user_id: str, npc_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    persona = PERSONAS[npc_id]
    row = _row(db, user_id, npc_id)
    if row is None:
        row = database.NpcFriendship(user_id=user_id, npc_id=npc_id, points=0, talks=0, topics=[], seen_looks=[], memories=[])
        db.add(row)
        db.flush()
    items = body.get("items") or []
    seen = list(row.seen_looks or [])
    sentence, bonus, kind = outfit_comment(persona, items, seen)
    # Pack 10 birthdays: remembering earns a little warmth (never guilt for forgetting).
    day_index = body.get("day_index")
    birthday_day = persona.get("birthday_day")
    if isinstance(day_index, int) and isinstance(birthday_day, int) and day_index % 28 == birthday_day:
        sentence = f"Today is my birthday — you remembered. That counts for a lot. {sentence}".strip()
        bonus += 2
        kind = "birthday" if kind == "none" else kind

    # Track friendship activities
    activity = body.get("activity")
    if activity:
        _record_friendship_activity(db, row, npc_id, activity, day_index)

    # Apply decay and check for conflicts
    decay_info = _apply_decay_and_check_conflicts(row, float(body.get("hour") or 12))
    points_after_decay = decay_info["points"]
    conflict_status = decay_info["conflict_status"]
    resolution_suggestions = decay_info["resolution_suggestions"]

    npc_payload = {
        "npc_id": npc_id,
        "name": persona["name"],
        "role": persona["role"],
        "interests": persona["interests"],
        "relationships": persona["relationships"],
    }
    history = [{"topic": row.topics[-1], "activity": ""}] if row.topics else []
    base = build_npc_reply(
        npc_payload,
        hour=float(body.get("hour") or 12),
        weather=str(body.get("weather") or "clear"),
        activity=str(body.get("activity") or "on the Lane"),
        interaction_count=int(row.talks or 0),
        familiarity=int(points_after_decay),
        affinity=int(points_after_decay),
        topics=list(row.topics or []),
        luna_present=True,
        history=history,
        dialogue=str(body.get("scheduled_line") or ""),
    )
    fresh_events = _remember_world_events(row, body)
    memory_ack = _memory_ack(fresh_events)
    reply = f"{sentence} {base['reply']}" if sentence else base["reply"]
    if memory_ack:
        reply = f"{reply} {memory_ack}"

    row.points = points_after_decay + bonus
    row.talks = int(row.talks or 0) + 1
    row.topics = list(base.get("topics") or [])

    if items:
        sig = look_signature(items)
        if not any(entry.get("sig") == sig for entry in seen):
            seen = (seen + [{
                "sig": sig,
                "label": (items[0].get("name") or items[0].get("slot") or "look") if items else "look",
                "day": body.get("day_index") if isinstance(body.get("day_index"), int) else None,
                "location": str(body.get("location_label") or body.get("location_id") or ""),
                "keys": sorted(item_key(i) for i in items if isinstance(i, dict)),
            }])[-MAX_SEEN_LOOKS:]
            row.seen_looks = seen
    db.flush()
    return {
        "npc_id": npc_id,
        "name": persona["name"],
        "reply": reply[:MAX_REPLY],
        "kind": kind,
        "bonus_points": bonus,
        "points": int(row.points),
        "level": level_for_points(int(row.points)),
        "level_name": FRIENDSHIP_LEVELS.get(level_for_points(int(row.points)), FRIENDSHIP_LEVELS[0])["name"],
        "talks": int(row.talks),
        "tier": base.get("tier"),
        "conflict_status": conflict_status,
        "resolution_suggestions": resolution_suggestions,
        "memories": [
            {key: entry.get(key) for key in ("kind", "label", "day", "location")}
            for entry in (row.memories or [])[-MAX_MEMORIES:]
            if isinstance(entry, dict)
        ],
        "remembered": fresh_events,
    }


def friendships_payload(db: Any, user_id: str) -> List[Dict[str, Any]]:
    rows = {
        row.npc_id: row
        for row in db.query(database.NpcFriendship).filter_by(user_id=user_id).all()
    }
    payload = []
    for npc_id, persona in PERSONAS.items():
        row = rows.get(npc_id)
        points = int(row.points or 0) if row else 0
        payload.append({
            "npc_id": npc_id,
            "name": persona["name"],
            "role": persona["role"],
            "points": points,
            "level": level_for_points(points),
            "talks": int(row.talks or 0) if row else 0,
            "seen_looks": [
                {"label": e.get("label"), "day": e.get("day"), "location": e.get("location")}
                for e in (row.seen_looks or []) if isinstance(e, dict)
            ] if row else [],
            "memories": [
                {"kind": e.get("kind"), "label": e.get("label"), "day": e.get("day"), "location": e.get("location")}
                for e in (row.memories or [])[-MAX_MEMORIES:] if isinstance(e, dict)
            ] if row else [],
        })
    return payload
# Remaining NPC personas added via update (populated after initial dict)
PERSONAS.update({
    "petra": {
        "birthday_day": 15,
        "name": "Petra",
        "role": "shop_keeper",
        "interests": ["new-season rails", "brave silhouettes", "window dressing"],
        "fav_tags": ["warm"],
        "fav_label": "deep warm tones like burgundy and camel",
        "relationships": {
            "ines": "Ines|who launches her season in Petra's boutique window",
            "bea": "Bea|the Saturday fitting regular who buys the brave things",
            "mara": "Mara|who sends Petra her gift-buyers with a wink",
        },
    },
    "omar": {
        "birthday_day": 27,
        "name": "Omar",
        "role": "shop_assistant",
        "interests": ["market mornings", "honey grades", "delivery routes"],
        "fav_tags": ["warm"],
        "fav_label": "sun-baked rust and cream",
        "relationships": {
            "theo": "Theo|who grows half of Omar's market stall",
            "mara": "Mara|whose coffee runs Omar's market mornings",
            "otto": "Otto|who checks Omar's stall locks on the night round",
        },
    },
    "bea": {
        "birthday_day": 9,
        "name": "Bea",
        "role": "maker",
        "interests": ["clasps and chains", "vintage silver", "hemline debates"],
        "fav_tags": ["neutral", "bright"],
        "fav_label": "a small bright accent done perfectly",
        "relationships": {
            "petra": "Petra|the boutique keeper who feeds Bea's bench from the returns rail",
            "suki": "Suki|Bea's Friday outfit critic — merciless and usually right",
            "mara": "Mara|whose corner table is Bea's second workbench",
        },
    },
    "otto": {
        "birthday_day": 21,
        "name": "Otto",
        "role": "reader",
        "interests": ["quiet rounds", "lock checks", "dawn light"],
        "fav_tags": ["neutral"],
        "fav_label": "quiet, considered neutrals",
        "relationships": {
            "jun": "Jun|whose dawn run times perfectly with Otto's finished round",
            "omar": "Omar|whose stall locks Otto checks last every night",
        },
    },
    "rhea": {
        "birthday_day": 12,
        "name": "Rhea",
        "role": "maker",
        "interests": ["pattern cutting", "open-studio Saturdays", "market sketching"],
        "fav_tags": ["bright"],
        "fav_label": "confident bright colour",
        "relationships": {
            "ines": "Ines|keeper of Studio 12, whose light Rhea teaches in",
            "theo": "Theo|whose planters are Rhea's colour theory final exam",
            "suki": "Suki|who photographs Rhea's students' best work",
        },
    },
    "lumi": {
        "birthday_day": 5,
        "name": "Lumi",
        "role": "gardener",
        "interests": ["the garden", "the weather", "quiet mornings", "herb cuttings"],
        "fav_tags": ["warm"],
        "fav_label": "soft green and sun-warmed tones",
        "relationships": {
            "orin": "Orin|an old friend from the reading circle",
            "mia": "Mia|she supplies the flowers for the studio",
            "noor": "Noor|she brings me tea on long afternoons",
        },
    },
    "orin": {
        "birthday_day": 13,
        "name": "Orin",
        "role": "reader",
        "interests": ["books", "tea", "rainy days", "vinyl records"],
        "fav_tags": ["neutral"],
        "fav_label": "quiet, considered neutrals",
        "relationships": {
            "lumi": "Lumi|an old friend from the reading circle",
            "mia": "Mia|she borrows my art books",
            "juno": "Juno|who saves me the art-section arrivals",
        },
    },
    "mia": {
        "birthday_day": 19,
        "name": "Mia",
        "role": "maker",
        "interests": ["fabric", "colour", "design sketches", "handmade gifts"],
        "fav_tags": ["bright"],
        "fav_label": "a confident colour story",
        "relationships": {
            "juno": "Juno|we trade materials more often than stories",
            "sora": "Sora|she models my new pieces when I finish them",
        },
    },
    "sora": {
        "birthday_day": 2,
        "name": "Sora",
        "role": "shop_assistant",
        "interests": ["new arrivals", "shoes", "accessories", "mall events"],
        "fav_tags": ["bright"],
        "fav_label": "a fresh, bright accent",
        "relationships": {
            "juno": "Juno|she runs the shop and keeps us all in order",
            "noor": "Noor|we share lunch breaks when the shops are quiet",
        },
    },
    "noor": {
        "birthday_day": 24,
        "name": "Noor",
        "role": "barista",
        "interests": ["coffee", "rainy afternoons", "pastries", "quiet corners"],
        "fav_tags": ["warm"],
        "fav_label": "warm, coffee-house tones",
        "relationships": {
            "lumi": "Lumi|she grows the herbs I use behind the counter",
            "theo": "Theo|he orders the same thing every visit",
            "sora": "Sora|who knows the exact hour the lunch rush ends",
        },
    },
    "juno": {
        "birthday_day": 16,
        "name": "Juno",
        "role": "shop_keeper",
        "interests": ["displays", "pricing", "collectors", "window design"],
        "fav_tags": ["warm"],
        "fav_label": "a sharp, warm statement",
        "relationships": {
            "mia": "Mia|my favourite local maker",
            "sora": "Sora|my best shop assistant",
            "orin": "Orin|who notices every window change first",
        },
    },
})

# NPC Ambitions & Personal Goals
AMBITIONS: Dict[str, Dict[str, Any]] = {
    "ines": {
        "category": "social",
        "goal": "become the Lane's most-connected social hub",
        "progress": 0,
        "target": 100,
        "description": "Hosting events, knowing everyone's stories, being the heart of the community",
    },
    "mara": {
        "category": "creative",
        "goal": "master the perfect coffee art",
        "progress": 0,
        "target": 100,
        "description": "Latte art competitions, signature drinks, impressing the regulars",
    },
    "theo": {
        "category": "explorer",
        "goal": "document every season's changes in Lane planters",
        "progress": 0,
        "target": 100,
        "description": "Photography project, seasonal records, sharing findings with interested players",
    },
    "jun": {
        "category": "practical",
        "goal": "maintain the quietest corner of the library",
        "progress": 0,
        "target": 100,
        "description": "Organizing shelves, recommending perfect reads, peaceful atmosphere",
    },
    "bea": {
        "category": "creative",
        "goal": "launch a signature jewelry collection",
        "progress": 0,
        "target": 100,
        "description": "Design pieces that become Lane signatures, boutique collaborations",
    },
    "suki": {
        "category": "creative",
        "goal": "win the photography competition",
        "progress": 0,
        "target": 100,
        "description": "Capturing Lane's beauty, exhibition opportunities, recognition",
    },
}

def get_ambition(npc_id: str) -> Dict[str, Any] | None:
    """Get the ambition/goals for a specific NPC."""
    return AMBITIONS.get(npc_id)


def update_ambition_progress(npc_id: str, amount: int) -> Dict[str, Any] | None:
    """Update an NPC's ambition progress. Returns updated ambition state."""
    if npc_id not in AMBITIONS:
        return None
    
    ambition = AMBITIONS[npc_id]
    ambition["progress"] = min(ambition["target"], ambition.get("progress", 0) + amount)
    
    # Check if ambition is complete
    if ambition["progress"] >= ambition["target"]:
        ambition["completed"] = True
        ambition["description"] += " — GOAL ACHIEVED!"
    else:
        ambition["completed"] = False
    
    return ambition

def calculate_reputation(npc_id: str, db: Any) -> Dict[str, Any]:
    """Calculate an NPC's reputation across the social network.
    
    Reputation is based on their relationship points with all other NPCs.
    """
    from .friendship import friendships_payload
    
    # Get all friendships for this NPC (as the "user")
    # In the world context, we look at who has relationships with this NPC
    # This is a simplified calculation
    total_points = 0
    positive_interactions = 0
    total_npcs = 0
    
    from . import PERSONAS
    for other_id, persona in PERSONAS.items():
        if other_id == npc_id:
            continue
        total_npcs += 1
        # Check if user has friendship with this NPC
        row = db.query(database.NpcFriendship).filter_by(user_id=other_id, npc_id=npc_id).first()
        if row:
            points = int(row.points or 0)
            total_points += points
            if points > 0:
                positive_interactions += 1
    
    # Calculate reputation score
    if total_npcs == 0:
        reputation_score = 0
    else:
        reputation_score = round(total_points / total_npcs, 2)
    
    # Determine reputation level
    reputation_level = "unknown"
    if reputation_score >= 200:
        reputation_level = "legendary"
    elif reputation_score >= 100:
        reputation_level = "community_favorite"
    elif reputation_score >= 50:
        reputation_level = "local_hero"
    
    return {
        "npc_id": npc_id,
        "reputation_score": reputation_score,
        "reputation_level": reputation_level,
        "total_npcs_known": total_npcs,
        "positive_interactions": positive_interactions,
        "description": _reputation_description(reputation_level),
    }


def _reputation_description(level: str) -> str:
    descriptions = {
        "legendary": "Everyone in Lane loves and respects this NPC",
        "community_favorite": "Most NPCs have positive feelings about this person",
        "local_hero": "Several NPCs hold this person in high regard",
        "unknown": "Not enough interaction data yet",
    }
    return descriptions.get(level, "Unknown reputation level")


# NPC Expressions & Gestures
# Each NPC has a set of expressions and gestures they can display based on
# their relationship level, mood, and situation
NPC_EXPRESSIONS: Dict[str, Dict[int, List[str]]] = {
    # Expressions by level: 0=Acquaintance, 1=Friend, 2=Close Friend, 3=Best Friend, 4=Confidant, 5=Soul Mate
    "ines": {
        0: ["neutral", "polite", "observant"],
        1: ["friendly", "interested", "warm"],
        2: ["engaged", "attentive", "curious"],
        3: ["enthusiastic", "deeply_connect", "intimate"],
        4: ["profound", "trusted", "soulful"],
        5: ["transcendent", "eternal", "bonded"],
    },
    "mara": {
        0: ["neutral", "reserved", "focused"],
        1: ["bright", "engaging", "warm"],
        2: ["enthusiastic", "playful", "interested"],
        3: ["charmed", "deeply_care", "connected"],
        4: ["mesmerized", "soulfully_care", "bonded"],
        5: [" eternally_care", "destined", "one_with"],
    },
    # ... (other NPCs would follow the same pattern)
}

# NPC Gestures by level
NPC_GESTURES: Dict[str, Dict[int, List[str]]] = {
    "ines": {
        0: ["nod", "smile", "eye_contact"],
        1: ["warm_handshake", "friendly_arm_around", "shared_laugh"],
        2: ["deep_conversation", "shared_secret", "inside_joke"],
        3: ["heartfelt_hug", "life_sharing", "spiritual_connection"],
        4: ["lifetime_commitment", "eternal_partner", "soul_bond"],
        5: ["transcendental_union", "forever_bond", "one_with"],
    },
    # ... (other NPCs)
}

# Mood-based expression selection
MOOD_EXPRESSIONS: Dict[str, Dict[str, List[str]]] = {
    "happy": {
        "ines": ["bright", "beaming", "joyful"],
        "mara": ["smiling", "laughing", "energetic"],
    },
    "sad": {
        "ines": ["downcast", "melancholy", "quiet"],
        "mara": ["sad", "teary", "withdrawn"],
    },
    "excited": {
        "ines": ["eager", "animated", "spontaneous"],
        "mara": ["bubbly", "animated", "eager"],
    },
    "neutral": {
        "ines": ["calm", "composed", "balanced"],
        "mara": ["relaxed", "content", "at_ease"],
    },
    "angry": {
        "ines": ["frustrated", "impatient", "sharp"],
        "mara": ["cross", "testy", "short_fused"],
    },
    "surprised": {
        "ines": ["startled", "wide_eyed", "astonished"],
        "mara": ["shocked", " amazed", "taken_aback"],
    },
}
