"""Optional interactive stories and exploration quests.

Stories are data-driven, location-based experiences layered onto the normal
ORVYNE world. They never block ordinary virtual-life activities: a story only
tracks the player's own progress, and can be replayed after completion.

The server owns progression. The 3D client reports a completed objective (a
landmark discovered, a photograph taken, an exhibit attended), and this module
validates that it is the player's *current* objective before advancing.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .. import database
from . import inventory_service, progression_service

logger = logging.getLogger(__name__)

MAX_PROGRESS_ENTRIES = 200

STORIES: tuple[Dict[str, Any], ...] = (
    {
        "story_id": "harbour-ledger",
        "title": "The Harbour Ledger",
        "kind": "mystery",
        "location_id": "waterfront-residences",
        "summary": "A missing shipping ledger surfaces along the waterfront. Follow the clues without disturbing the residents.",
        "chapters": (
            {
                "chapter_id": "arrival",
                "title": "Salt and paper",
                "objectives": (
                    {"objective_id": "visit-archive", "label": "Visit the waterfront archive", "activity": "explore", "target": "waterfront-archive"},
                    {"objective_id": "inspect-desk", "label": "Inspect the archivist's desk", "activity": "interact", "target": "waterfront:desk"},
                ),
            },
            {
                "chapter_id": "clue",
                "title": "A name in the margin",
                "objectives": (
                    {"objective_id": "find-ledger", "label": "Find the hidden ledger page", "activity": "hidden-object", "target": "waterfront:hidden-ledger"},
                    {"objective_id": "photograph-page", "label": "Photograph the page for your album", "activity": "photography", "target": "waterfront:ledger"},
                ),
            },
            {
                "chapter_id": "resolution",
                "title": "Returning the record",
                "objectives": (
                    {"objective_id": "return-ledger", "label": "Return the page to the archive", "activity": "interact", "target": "waterfront-archive"},
                ),
            },
        ),
    },
    {
        "story_id": "gallery-voices",
        "title": "Voices in the Gallery",
        "kind": "cultural-discovery",
        "location_id": "museums",
        "summary": "Three paintings in the ORVYNE gallery each hide a story. Listen closely and piece them together.",
        "chapters": (
            {
                "chapter_id": "first-wall",
                "title": "The first wall",
                "objectives": (
                    {"objective_id": "attend-opening", "label": "Attend the gallery opening", "activity": "attend", "target": "gallery-opening"},
                    {"objective_id": "view-triptych", "label": "View the triptych", "activity": "interact", "target": "gallery:triptych"},
                ),
            },
            {
                "chapter_id": "second-wall",
                "title": "The second wall",
                "objectives": (
                    {"objective_id": "view-portrait", "label": "Study the portrait", "activity": "interact", "target": "gallery:portrait"},
                    {"objective_id": "photograph-plaque", "label": "Photograph the plaque", "activity": "photography", "target": "gallery:plaque"},
                ),
            },
            {
                "chapter_id": "closing",
                "title": "The closing note",
                "objectives": (
                    {"objective_id": "share-finding", "label": "Share your interpretation at the community wall", "activity": "social", "target": "community-wall"},
                ),
            },
        ),
    },
    {
        "story_id": "mountain-trail",
        "title": "The Long Ascent",
        "kind": "personal-adventure",
        "location_id": "mountain-retreats",
        "summary": "A quiet trail above the mountain retreats rewards walkers who stop to look back.",
        "chapters": (
            {
                "chapter_id": "trailhead",
                "title": "Trailhead",
                "objectives": (
                    {"objective_id": "reach-trailhead", "label": "Reach the trailhead", "activity": "explore", "target": "mountain:trailhead"},
                    {"objective_id": "photograph-valley", "label": "Photograph the valley", "activity": "photography", "target": "mountain:valley"},
                ),
            },
            {
                "chapter_id": "summit",
                "title": "Summit",
                "objectives": (
                    {"objective_id": "reach-summit", "label": "Reach the summit shelter", "activity": "explore", "target": "mountain:summit"},
                    {"objective_id": "rest-bench", "label": "Rest on the summit bench", "activity": "interact", "target": "mountain:bench"},
                ),
            },
        ),
    },
    {
        "story_id": "neighbourhood-confidante",
        "title": "The Confidante",
        "kind": "social",
        "location_id": "waterfront-residences",
        "summary": "A neighbour trusts you with a small secret. What you do with it shapes who you become here.",
        "chapters": (
            {
                "chapter_id": "first-hello",
                "title": "First hello",
                "objectives": (
                    {"objective_id": "talk-neighbour", "label": "Talk with a neighbour", "activity": "talk", "target": "npc"},
                ),
            },
            {
                "chapter_id": "confidence",
                "title": "A confidence",
                "objectives": (
                    {
                        "objective_id": "keep-or-share",
                        "label": "Decide what to do with the secret",
                        "activity": "decide",
                        "target": "secret-choice",
                        "choices": (
                            {"choice_id": "keep-secret", "label": "Keep it to yourself"},
                            {"choice_id": "share-secret", "label": "Share it at the community wall"},
                        ),
                    },
                ),
            },
            {
                "chapter_id": "consequence",
                "title": "What follows",
                "objectives": (
                    {"objective_id": "close-loop", "label": "Return to the neighbour", "activity": "talk", "target": "npc"},
                ),
            },
        ),
    },
    {
        "story_id": "market-festival",
        "title": "Festival at the Market",
        "kind": "collaborative",
        "location_id": "food-markets",
        "summary": "The seasonal market festival is best shared: bring a friend and complete the stalls together.",
        "chapters": (
            {
                "chapter_id": "opening",
                "title": "Opening stalls",
                "objectives": (
                    {"objective_id": "visit-market", "label": "Visit the food market", "activity": "explore", "target": "food-markets"},
                    {"objective_id": "taste-stall", "label": "Try a festival stall", "activity": "interact", "target": "market:cooking-stall"},
                ),
            },
            {
                "chapter_id": "shared",
                "title": "Shared table",
                "objectives": (
                    {"objective_id": "invite-friend", "label": "Invite a friend to the festival", "activity": "social", "target": "friend-invite"},
                    {"objective_id": "shared-photo", "label": "Take a shared photograph", "activity": "photography", "target": "market:festival"},
                ),
            },
        ),
    },
    {
        # Ambient story: objectives are advanced by the world itself (where you
        # are, what hour it is, what you carry, who knows you) instead of by a
        # manual "advance" tap. See check_ambient below.
        "story_id": "lantern-watch",
        "title": "The Lantern Watch",
        "kind": "ambient",
        "location_id": "orvyne-museum",
        "summary": "Small cues around the city - a place, an hour, something you carry, someone who knows you - open a quiet evening story.",
        "chapters": (
            {
                "chapter_id": "dusk",
                "title": "Dusk at the museum",
                "objectives": (
                    {
                        "objective_id": "museum-evening", "label": "Be at the ORVYNE Museum in the evening",
                        "activity": "ambient", "target": "orvyne-museum",
                        "when": {"location": "orvyne-museum", "time": "evening"},
                    },
                ),
            },
            {
                "chapter_id": "carry",
                "title": "Carry the record",
                "objectives": (
                    {
                        "objective_id": "carry-ledger-keepsake", "label": "Carry your Harbour Ledger keepsake",
                        "activity": "ambient", "target": "harbour keepsake",
                        "when": {"item": "story-keepsake:harbour-ledger"},
                    },
                ),
            },
            {
                "chapter_id": "company",
                "title": "A familiar face",
                "objectives": (
                    {
                        "objective_id": "greet-ines", "label": "Get to know Ines at the boutique",
                        "activity": "ambient", "target": "ines",
                        "when": {"relationship": {"npc_id": "ines", "min_level": 1}},
                    },
                ),
            },
        ),
    },
)

_STORY_INDEX = {story["story_id"]: story for story in STORIES}

# Narrative voice for each chapter, kept separate from the objective data so a
# story can be re-worded without touching progression logic. The client shows
# the current chapter's narration and the current objective's hint.
CHAPTER_NARRATION: Dict[str, str] = {
    "arrival": "Salt hangs in the air along the waterfront. Somewhere in the archive a ledger is missing a page, and the archivist is pretending not to notice you.",
    "clue": "The page was never filed. It was tucked where no one would look — and now that you have found it, someone will want it back.",
    "resolution": "The record only matters if it returns home. Carry the page back before the tide turns.",
    "first-wall": "The gallery is quiet except for three paintings that seem to be listening. Start with the opening, then meet the first wall.",
    "second-wall": "The portrait's subject and the plaque disagree. One of them is lying, and the triptych is the key.",
    "closing": "You have heard all three voices. The community wall is where interpretations become part of the story.",
    "trailhead": "The path begins where the houses end. Stop at the overlook; the valley is the point of the climb.",
    "summit": "The last stretch is steep and honest. Reach the shelter, then let yourself rest.",
    "opening": "The market is already loud with festival stalls. Begin at the entrance and follow your nose.",
    "shared": "A festival is only half-finished alone. Find a friend, share a table, and leave with a photograph.",
    "first-hello": "Not every door in the neighbourhood is a shop. Some open because someone inside recognised your step.",
    "confidence": "A neighbour lowers their voice. The secret is small and heavy at once, and they are watching what you do with it.",
    "consequence": "The street looks the same, but one person now knows what you chose.",
}

# What the player chose changes what later chapters say: decisions are stored
# in the story progress and read back here, so a story remembers.
CHAPTER_NARRATION_VARIANTS: Dict[str, Dict[str, str]] = {
    "consequence": {
        "keep-secret": "The secret stays between you and the neighbour. Their door is easier to knock on now.",
        "share-secret": "The wall knows now. The neighbour reads it twice before deciding how to greet you.",
    },
}

OBJECTIVE_HINTS: Dict[str, str] = {
    "visit-archive": "The waterfront archive sits by the old harbour wall.",
    "inspect-desk": "Look closely at the archivist's desk before you leave.",
    "find-ledger": "Search the archive shelves for a page that does not belong.",
    "photograph-page": "Use your camera on the ledger page to keep a copy.",
    "return-ledger": "Bring the page back to the waterfront archive.",
    "attend-opening": "Be present at the gallery opening before the first wall.",
    "view-triptych": "Step up to the triptych and study all three panels.",
    "view-portrait": "The portrait hangs on the second wall; give it time.",
    "photograph-plaque": "Photograph the plaque so the wording is preserved.",
    "share-finding": "Post your interpretation at the community wall.",
    "reach-trailhead": "Follow the path until the trailhead marker.",
    "photograph-valley": "Turn around at the overlook and photograph the valley.",
    "reach-summit": "Keep climbing to the summit shelter.",
    "rest-bench": "Sit on the summit bench to finish the ascent.",
    "visit-market": "Enter the food market at the festival entrance.",
    "taste-stall": "Try something from the cooking stall.",
    "invite-friend": "Invite a friend to join you at the festival.",
    "shared-photo": "Take a photograph together at the festival.",
    "talk-neighbour": "Any neighbour on the street will do; they all have something to say.",
    "keep-or-share": "The choice is yours, and the story will remember it.",
    "close-loop": "Find the same neighbour again and see how they greet you.",
}


def _objectives(story: Dict[str, Any]) -> list[Dict[str, Any]]:
    flattened: list[Dict[str, Any]] = []
    for chapter in story["chapters"]:
        for objective in chapter["objectives"]:
            flattened.append({**objective, "chapter_id": chapter["chapter_id"], "chapter_title": chapter["title"]})
    return flattened


class StoryError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _story(story_id: str) -> Dict[str, Any]:
    story = _STORY_INDEX.get((story_id or "").strip())
    if story is None:
        raise StoryError(404, "Story not found")
    return story


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _stored_choices(row: Optional[database.StoryProgress]) -> Dict[str, str]:
    if row is None or not isinstance(row.progress, dict):
        return {}
    raw = row.progress.get("choices")
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(value) for key, value in raw.items()}


def _chapter_narration(chapter_id: str, choices: Dict[str, str]) -> Optional[str]:
    variants = CHAPTER_NARRATION_VARIANTS.get(chapter_id)
    if variants:
        for choice in choices.values():
            if choice in variants:
                return variants[choice]
    return CHAPTER_NARRATION.get(chapter_id)


def _progress_payload(story: Dict[str, Any], row: Optional[database.StoryProgress]) -> Dict[str, Any]:
    objectives = _objectives(story)
    index = int(row.objective_index) if row else 0
    completed = set()
    if row and isinstance(row.progress, dict):
        raw = row.progress.get("completed", [])
        if isinstance(raw, list):
            completed = {str(value) for value in raw}
    choices = _stored_choices(row)
    current = objectives[index] if row is not None and index < len(objectives) else None
    current_chapter = None
    if current is not None:
        chapter = next((item for item in story["chapters"] if item["chapter_id"] == current["chapter_id"]), None)
        if chapter is not None:
            current_chapter = {
                "chapter_id": chapter["chapter_id"],
                "title": chapter["title"],
                "narration": _chapter_narration(chapter["chapter_id"], choices),
            }
    current_payload = None
    if current is not None:
        current_payload = {**current, "hint": OBJECTIVE_HINTS.get(current["objective_id"])}
    # Build Book of Fate chapters summary from fate_chapters store
    fate_entries: Dict[str, Any] = row.fate_chapters if row and isinstance(row.fate_chapters, dict) else {}
    # Compact summary: list of completed story chapter IDs with their narration variants
    fate_summary: List[Dict[str, Any]] = []
    for chapter_id, chapter_data in fate_entries.items():
        if isinstance(chapter_data, dict) and "narration_key" in chapter_data:
            fate_summary.append({
                "chapter_id": chapter_id,
                "title": chapter_data.get("title", ""),
                "narration_key": chapter_data.get("narration_key", ""),
                "completed_at": chapter_data.get("completed_at"),
            })
    return {
        "story_id": story["story_id"],
        "title": story["title"],
        "kind": story["kind"],
        "location_id": story["location_id"],
        "summary": story["summary"],
        "optional": True,
        "total_objectives": len(objectives),
        "objective_index": index,
        "completed_objectives": [item["objective_id"] for item in objectives if item["objective_id"] in completed],
        "current_objective": current_payload,
        "current_chapter": current_chapter,
        "status": row.status if row else "available",
        "started_at": row.started_at.isoformat() if row and row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row and row.completed_at else None,
        "last_played_at": row.last_played_at.isoformat() if row and row.last_played_at else None,
        "choices": choices,
        "replayable": True,
        "fate_summary": fate_summary,
    }


def catalog(db: Session, user_id: str) -> list[Dict[str, Any]]:
    rows = {row.story_id: row for row in db.query(database.StoryProgress).filter_by(user_id=user_id).all()}
    return [_progress_payload(story, rows.get(story["story_id"])) for story in STORIES]


def get_story(db: Session, user_id: str, story_id: str) -> Dict[str, Any]:
    story = _story(story_id)
    row = db.query(database.StoryProgress).filter_by(user_id=user_id, story_id=story["story_id"]).first()
    payload = _progress_payload(story, row)
    payload["chapters"] = [
        {
            "chapter_id": chapter["chapter_id"],
            "title": chapter["title"],
            "narration": _chapter_narration(chapter["chapter_id"], _stored_choices(row)),
            "objectives": [
                {**objective, "hint": OBJECTIVE_HINTS.get(objective["objective_id"])}
                for objective in chapter["objectives"]
            ],
        }
        for chapter in story["chapters"]
    ]
    return payload


def start(db: Session, user_id: str, story_id: str, *, replay: bool = False) -> Dict[str, Any]:
    story = _story(story_id)
    row = db.query(database.StoryProgress).filter_by(user_id=user_id, story_id=story["story_id"]).first()
    if row is not None and row.status == "completed":
        if not replay:
            return _progress_payload(story, row)
        row.status = "active"
        row.objective_index = 0
        row.progress = {"completed": [], "replayed_at": _now().isoformat()}
        row.completed_at = None
        row.started_at = _now()
    elif row is None:
        row = database.StoryProgress(
            user_id=user_id,
            story_id=story["story_id"],
            status="active",
            objective_index=0,
            progress={"completed": []},
        )
        db.add(row)
    row.last_played_at = _now()
    db.commit()
    db.refresh(row)
    return _progress_payload(story, row)


def advance(db: Session, user_id: str, story_id: str, objective_id: str, detail: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    story = _story(story_id)
    row = db.query(database.StoryProgress).filter_by(user_id=user_id, story_id=story["story_id"]).first()
    if row is None or row.status != "active":
        raise StoryError(409, "Start the story before advancing it")
    objectives = _objectives(story)
    index = int(row.objective_index or 0)
    if index >= len(objectives):
        raise StoryError(409, "This story is already complete")
    current = objectives[index]
    if objective_id != current["objective_id"]:
        raise StoryError(409, f"Current objective is '{current['objective_id']}', not '{objective_id}'")
    decision = (detail or {}).get("choice")
    offered = current.get("choices")
    if isinstance(offered, (list, tuple)) and offered:
        allowed = {str(item.get("choice_id")) for item in offered if isinstance(item, dict)}
        if decision is None:
            raise StoryError(422, f"This objective needs a choice: {', '.join(sorted(allowed))}")
        if str(decision) not in allowed:
            raise StoryError(422, f"Unknown choice '{decision}'; use one of {', '.join(sorted(allowed))}")
    # Copy the nested lists before appending: SQLAlchemy compares a JSON column
    # to the value it loaded, so mutating the loaded list in place makes the
    # change invisible and it would be silently dropped on commit.
    progress = dict(row.progress or {})
    completed = list(progress.get("completed")) if isinstance(progress.get("completed"), list) else []
    completed.append(objective_id)
    log = list(progress.get("log")) if isinstance(progress.get("log"), list) else []
    log.append({
        "objective_id": objective_id,
        "activity": current["activity"],
        "target": current["target"],
        "detail": detail or {},
        "at": _now().isoformat(),
    })
    progress["completed"] = completed[-MAX_PROGRESS_ENTRIES:]
    progress["log"] = log[-MAX_PROGRESS_ENTRIES:]
    if decision is not None and isinstance(offered, (list, tuple)) and offered:
        # Persistent consequences: a decision stays in the progress and later
        # chapters read it back (narration variants, future objectives).
        choices = dict(progress.get("choices")) if isinstance(progress.get("choices"), dict) else {}
        choices[current["objective_id"]] = str(decision)
        progress["choices"] = choices
    row.progress = progress
    row.objective_index = index + 1
    row.last_played_at = _now()
    completed_story = row.objective_index >= len(objectives)
    if completed_story:
        row.status = "completed"
        row.completed_at = _now()
    # Story objectives pay into progression, and finishing a story leaves a
    # keepsake: rewards are part of the world record, not a separate checklist.
    try:
        progression_service.emit_world_event(
            db, user_id, "story_objective_completed",
            detail={"story_id": story["story_id"], "objective_id": objective_id},
            dedupe_key=f"story_objective:{story['story_id']}:{objective_id}",
        )
        if completed_story:
            # Emit Book of Fate chapter signal
            _book_of_fate_signal(
                db, user_id, story["story_id"], objective_id,
                detail={"story_id": story["story_id"], "objective_id": objective_id},
            )
            progression_service.emit_world_event(
                db, user_id, "story_completed",
                detail={"story_id": story["story_id"]},
                dedupe_key=f"story_completed:{story['story_id']}",
            )
            inventory_service.record_reward_unlock(
                db, user_id, f"story-keepsake:{story['story_id']}",
                unlock_kind="keepsake", label=f"Keepsake: {story['title']}",
                transaction_id=f"story-completed:{story['story_id']}",
                details={"story_id": story["story_id"]},
            )
    except Exception as exc:
        logger.error(
            "Story reward mirror failed for user %s, story %s, objective %s: %s",
            user_id, story["story_id"], objective_id, exc,
            exc_info=True,
        )
    db.commit()
    db.refresh(row)
    return _progress_payload(story, row)


def _singular(token: str) -> str:
    if token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith("es") and len(token) > 4:
        return token[:-2]
    if token.endswith("s") and len(token) > 3:
        return token[:-1]
    return token


def _tokens(value: str) -> set[str]:
    return {_singular(token) for token in re.split(r"[^a-z0-9]+", (value or "").lower()) if token}


def _meaningful_tokens(value: str) -> set[str]:
    """Tokens longer than 2 chars; short targets fall back to every token."""
    all_tokens = _tokens(value)
    meaningful = {token for token in all_tokens if len(token) > 2}
    return meaningful or all_tokens


def _structured_match(target: str, key: str) -> bool:
    """True when a `venue:object` target lines up with a `venue:object` key.

    Venue segments must agree (when both sides name one) and every
    object-segment token of the target must appear in the key's object
    segment. Mirrors the frontend `storyTargetMatchesInteraction` rule.
    """
    if not target or not key:
        return False
    if target == key:
        return True
    target_parts = target.split(":")
    key_parts = key.split(":")
    if len(target_parts) < 2 or len(key_parts) < 2:
        return False
    if _singular(target_parts[0].lower()) != _singular(key_parts[0].lower()):
        return False
    key_object = _tokens(":".join(key_parts[1:]))
    wanted = _meaningful_tokens(":".join(target_parts[1:]))
    return bool(wanted) and wanted.issubset(key_object)


def target_matches_text(target: str, *texts: str, strict: bool = False) -> bool:
    """True when a story target matches the observed activity text.

    Default (venue/talk objectives): any shared meaningful token — venue
    synonyms legitimately share only one word ('gallery-opening' at
    'art-galleries'). Strict mode (interaction objectives): a structured
    venue:object id match, or EVERY meaningful token of the target present,
    so one-word targets can match and unrelated interactions cannot advance
    a story by sharing a single word.
    """
    wanted = _meaningful_tokens(target)
    if not wanted:
        return False
    if strict:
        # Structured id match is primary (against the object key candidate).
        if any(_structured_match(target, text) for text in texts):
            return True
        observed: set[str] = set()
        for text in texts:
            observed |= _tokens(text)
        return wanted.issubset(observed)
    observed = set()
    for text in texts:
        observed |= _tokens(text)
    return bool(wanted & observed)


def advance_for_activity(
    db: Session,
    user_id: str,
    activity: str,
    *,
    venue_id: str = "",
    object_key: str = "",
    label: str = "",
    text: str = "",
    npc_id: str = "",
) -> list[Dict[str, Any]]:
    """Advance every active story whose current objective this real activity fulfils.

    The gateway stays authoritative: only the *current* objective of an active
    story can advance, and only when the activity and target actually match.
    Returns the updated progress payloads (empty when nothing matched).
    """
    rows = db.query(database.StoryProgress).filter_by(user_id=user_id, status="active").all()
    matches: list[tuple[str, str, Dict[str, Any], Dict[str, Any]]] = []
    for row in rows:
        story = _STORY_INDEX.get(row.story_id)
        if story is None:
            continue
        objectives = _objectives(story)
        index = int(row.objective_index or 0)
        if index >= len(objectives):
            continue
        objective = objectives[index]
        # Interacting with a hidden landmark counts for "hidden-object"
        # objectives too: discovering the object *is* the interaction.
        same_activity = objective["activity"] == activity or (
            activity == "interact" and objective["activity"] == "hidden-object"
        )
        if not same_activity:
            continue
        target = objective["target"]
        if activity in ("explore", "attend"):
            # A real venue entry may also *be* the objective's landmark.
            matched = target_matches_text(target, venue_id) or target == (venue_id or "")
        elif activity == "talk":
            # "Talk to anyone" objectives name no specific person.
            matched = target in ("npc", "neighbour", "any") or target_matches_text(target, npc_id, label)
        elif activity in ("interact", "hidden-object"):
            matched = target_matches_text(target, object_key, label, strict=True) or target == (object_key or "")
        else:
            matched = target_matches_text(target, text, venue_id, strict=True) or target in ((text or ""), (venue_id or ""))
        if matched:
            matches.append((story["story_id"], objective["objective_id"], objective, row.progress or {}))
    if not matches:
        return []
    advanced: list[Dict[str, Any]] = []
    for story_id, objective_id, _objective, _progress in matches:
        try:
            advanced.append(advance(db, user_id, story_id, objective_id, {"source": "activity", "activity": activity}))
        except StoryError:
            continue
    return advanced


# ── Ambient story triggers ──────────────────────────────────────────────
# An objective with `activity: "ambient"` and a `when` block advances by the
# world itself instead of a manual call. Supported conditions:
#   location: a destination id the player is currently inside
#   time: "morning" | "afternoon" | "evening" | "night" (server clock)
#   item: identity text matched against owned items (keepsakes, garments…)
#   relationship: {"npc_id": optional, "min_level": 1..5}
# All declared conditions must hold; the server derives each one from its own
# records, so a client can nudge the check but cannot assert the facts.

TIME_PERIODS = {
    "morning": (5, 12),
    "afternoon": (12, 17),
    "evening": (17, 22),
    "night": (22, 5),
}


def time_period(hour: int) -> str:
    """Map an hour of day to the world's named period (night wraps midnight)."""
    value = int(hour) % 24
    for name, (start, end) in TIME_PERIODS.items():
        if start <= end:
            if start <= value < end:
                return name
        elif value >= start or value < end:
            return name
    return "night"


def _owned_item_matches(db: Session, user_id: str, wanted: Any) -> bool:
    text = str(wanted or "").strip()
    if not text:
        return True
    wanted_tokens = _meaningful_tokens(text)
    rows = db.query(database.OwnedItems).filter_by(user_id=user_id).all()
    for row in rows:
        if text == str(row.item_id or ""):
            return True
        haystack = _tokens(f"{row.item_id or ''} {row.name or ''}")
        if wanted_tokens and wanted_tokens.issubset(haystack):
            return True
    return False


def _relationship_level(db: Session, user_id: str, npc_id: Any) -> int:
    from ..npc.friendship import level_for_points

    query = db.query(database.NpcFriendship).filter_by(user_id=user_id)
    if npc_id:
        query = query.filter_by(npc_id=str(npc_id))
    return max((level_for_points(int(row.points or 0)) for row in query.all()), default=0)


def _active_location_ids(db: Session, user_id: str) -> set[str]:
    rows = (
        db.query(database.WorldDestinationSessions)
        .filter_by(user_id=user_id, phase="active")
        .all()
    )
    return {str(row.destination_id) for row in rows}


def ambient_conditions_met(
    db: Session,
    user_id: str,
    when: Any,
    *,
    location_ids: Optional[List[str]] = None,
    hour: Optional[int] = None,
) -> bool:
    """True when every declared ambient condition holds right now."""
    if not isinstance(when, dict) or not when:
        return False
    locations = {str(value) for value in (location_ids or [])} | _active_location_ids(db, user_id)
    if "location" in when:
        wanted = str(when.get("location") or "")
        if not wanted or wanted not in locations:
            return False
    if "time" in when:
        wanted = str(when.get("time") or "").lower()
        current = time_period(hour if hour is not None else datetime.now().hour)
        if wanted and wanted != current:
            return False
    if "item" in when:
        if not _owned_item_matches(db, user_id, when.get("item")):
            return False
    if "relationship" in when:
        spec = when.get("relationship") or {}
        if isinstance(spec, dict):
            needed = int(spec.get("min_level") or 0)
            if _relationship_level(db, user_id, spec.get("npc_id")) < needed:
                return False
    return True


def check_ambient(
    db: Session,
    user_id: str,
    *,
    location_ids: Optional[List[str]] = None,
    hour: Optional[int] = None,
) -> list[Dict[str, Any]]:
    """Advance every active ambient objective whose conditions now hold.

    Called on destination entry and from the ambient-check endpoint. Returns
    the updated progress payloads (empty when nothing triggered).
    """
    rows = db.query(database.StoryProgress).filter_by(user_id=user_id, status="active").all()
    ready: list[tuple[str, str]] = []
    for row in rows:
        story = _STORY_INDEX.get(row.story_id)
        if story is None:
            continue
        objectives = _objectives(story)
        index = int(row.objective_index or 0)
        if index >= len(objectives):
            continue
        objective = objectives[index]
        if objective.get("activity") != "ambient":
            continue
        if ambient_conditions_met(db, user_id, objective.get("when"), location_ids=location_ids, hour=hour):
            ready.append((story["story_id"], objective["objective_id"]))
    advanced: list[Dict[str, Any]] = []
    for story_id, objective_id in ready:
        try:
            advanced.append(advance(db, user_id, story_id, objective_id, {"source": "ambient"}))
        except StoryError:
            continue
    # Emit Book of Fate ambient signals for each advanced ambient objective
    for story_id, objective_id in ready:
        try:
            _book_of_fate_signal(
                db, user_id, story_id, objective_id,
                detail={"source": "ambient", "story_id": story_id, "objective_id": objective_id},
            )
        except Exception as e:  # noqa: BLE001 - one bad signal must not stop the rest
            logger.warning(f"Story signal failed: {e}")
    return advanced


def _book_of_fate_signal(
    db: Session,
    user_id: str,
    story_id: str,
    objective_id: str,
    *,
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    """Emit a Book of Fate signal when a story objective is completed.

    The Book of Fate records the player's journey across all ORVYNE services:
    wardrobe (WYA), fitting (TryOn), home design (BATISSE), jewellery (VELARIS),
    and Luna AI companionship. Each story completion writes a chapter to the
    player's personal Book of Fate, which is visible on their profile and
    contributes to the Stories & Book of Fate feature signal.
    """
    story = _story(story_id)
    # Read current user's fate chapters
    row = db.query(database.StoryProgress).filter_by(user_id=user_id, story_id=story["story_id"]).first()
    fate_entries: Dict[str, Any] = row.fate_chapters if row and isinstance(row.fate_chapters, dict) else {}
    # Add this objective as a completed chapter entry
    chapter_key = objective_id
    # Determine the chapter title from the story
    story_obj = _STORY_INDEX.get(story_id)
    chapter_title = story_obj.get("title", "") if story_obj else ""
    # Find the chapter narration key for this objective
    objectives = _objectives(story_obj) if story_obj else []
    narration_key = ""
    for obj in objectives:
        if obj.get("objective_id") == objective_id:
            narration_key = obj.get("activity", "")
            break
    # Store the entry
    fate_entries[chapter_key] = {
        "title": chapter_title,
        "narration_key": narration_key,
        "completed_at": detail.get("completed_at") if detail else _now().isoformat(),
    }
    # Update the row's fate_chapters field
    if row is not None:
        row.fate_chapters = fate_entries
        db.merge(row)
    # Record the signal in the world events system
    progression_service.emit_world_event(
        db, user_id, "book_of_fate_chapter",
        detail=detail or {
            "story_id": story["story_id"],
            "story_title": story["title"],
            "objective_id": objective_id,
            "kind": story["kind"],
        },
        dedupe_key=f"book_of_fate:{story['story_id']}:{objective_id}",
    )


def reset(db: Session, user_id: str, story_id: str) -> Dict[str, Any]:
    story = _story(story_id)
    row = db.query(database.StoryProgress).filter_by(user_id=user_id, story_id=story["story_id"]).first()
    if row is not None:
        db.delete(row)
        db.commit()
    return _progress_payload(story, None)


def achievements(db: Session, user_id: str) -> list[Dict[str, Any]]:
    rows = db.query(database.StoryProgress).filter_by(user_id=user_id, status="completed").all()
    completed = {row.story_id: row for row in rows}
    return [
        {
            "achievement_id": f"story:{story['story_id']}",
            "title": f"Completed: {story['title']}",
            "kind": story["kind"],
            "earned_at": completed[story["story_id"]].completed_at.isoformat() if story["story_id"] in completed and completed[story["story_id"]].completed_at else None,
        }
        for story in STORIES
        if story["story_id"] in completed
    ]
