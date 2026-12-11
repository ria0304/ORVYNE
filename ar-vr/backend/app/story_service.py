"""Optional interactive stories and exploration quests.

Stories are data-driven, location-based experiences layered onto the normal
ORVYNE world. They never block ordinary virtual-life activities: a story only
tracks the player's own progress, and can be replayed after completion.

The server owns progression. The 3D client reports a completed objective (a
landmark discovered, a photograph taken, an exhibit attended), and this module
validates that it is the player's *current* objective before advancing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from . import database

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
)

_STORY_INDEX = {story["story_id"]: story for story in STORIES}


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


def _progress_payload(story: Dict[str, Any], row: Optional[database.StoryProgress]) -> Dict[str, Any]:
    objectives = _objectives(story)
    index = int(row.objective_index) if row else 0
    completed = set()
    if row and isinstance(row.progress, dict):
        raw = row.progress.get("completed", [])
        if isinstance(raw, list):
            completed = {str(value) for value in raw}
    current = objectives[index] if row is not None and index < len(objectives) else None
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
        "current_objective": current,
        "status": row.status if row else "available",
        "started_at": row.started_at.isoformat() if row and row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row and row.completed_at else None,
        "last_played_at": row.last_played_at.isoformat() if row and row.last_played_at else None,
        "replayable": True,
    }


def catalog(db: Session, user_id: str) -> list[Dict[str, Any]]:
    rows = {row.story_id: row for row in db.query(database.StoryProgress).filter_by(user_id=user_id).all()}
    return [_progress_payload(story, rows.get(story["story_id"])) for story in STORIES]


def get_story(db: Session, user_id: str, story_id: str) -> Dict[str, Any]:
    story = _story(story_id)
    row = db.query(database.StoryProgress).filter_by(user_id=user_id, story_id=story["story_id"]).first()
    payload = _progress_payload(story, row)
    payload["chapters"] = [
        {"chapter_id": chapter["chapter_id"], "title": chapter["title"], "objectives": list(chapter["objectives"])}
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
    progress = dict(row.progress or {})
    completed = progress.get("completed") if isinstance(progress.get("completed"), list) else []
    completed.append(objective_id)
    log = progress.get("log") if isinstance(progress.get("log"), list) else []
    log.append({
        "objective_id": objective_id,
        "activity": current["activity"],
        "target": current["target"],
        "detail": detail or {},
        "at": _now().isoformat(),
    })
    progress["completed"] = completed[-MAX_PROGRESS_ENTRIES:]
    progress["log"] = log[-MAX_PROGRESS_ENTRIES:]
    row.progress = progress
    row.objective_index = index + 1
    row.last_played_at = _now()
    if row.objective_index >= len(objectives):
        row.status = "completed"
        row.completed_at = _now()
    db.commit()
    db.refresh(row)
    return _progress_payload(story, row)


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
