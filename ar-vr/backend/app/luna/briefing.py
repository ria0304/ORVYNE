"""Luna's cross-system daily briefing.

Reads only the owner's data from the systems that already own it and
summarises what could use attention: reminders, companion animals, career
projects, community duties and recent memories. It never mutates anything and
never invents an item: an empty section says so.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .. import careers, database
from ..game import clock as game_clock
from ..game import events as game_events
from ..services import memory_service, pet_service
from ..world import signals as world_signals

logger = logging.getLogger(__name__)

MAX_LINES = 5

_SEASON_LABELS = {"spring": "Spring", "summer": "Summer", "autumn": "Autumn", "winter": "Winter"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).isoformat()


def _naive(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo is None else value.astimezone(timezone.utc).replace(tzinfo=None)


def _hour_bucket(hour: int) -> str:
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 22:
        return "Good evening"
    return "Working late"


def build_briefing(db: Session, user_id: str, hour: Optional[int] = None) -> Dict[str, Any]:
    current = _now()
    local_hour = current.hour if hour is None else max(0, min(23, int(hour)))
    sections: List[Dict[str, Any]] = []

    # Reminders: overdue first, then everything due by the end of today.
    today_end = current.replace(hour=23, minute=59, second=59, microsecond=0)
    reminders = (
        db.query(database.LunaReminders)
        .filter(database.LunaReminders.user_id == user_id, database.LunaReminders.completed_at.is_(None))
        .order_by(database.LunaReminders.due_at.asc())
        .limit(20)
        .all()
    )
    overdue = [row for row in reminders if (_naive(row.due_at) or current) <= current]
    due_today = [row for row in reminders if (_naive(row.due_at) or current) <= today_end]
    reminder_lines = [
        f"Overdue: {row.text}" for row in overdue
    ] + [
        f"{row.text} at {(_naive(row.due_at) or current):%H:%M}" for row in due_today if row not in overdue
    ]
    sections.append({
        "key": "reminders", "title": "Reminders", "count": len(due_today),
        "lines": reminder_lines[:MAX_LINES] or ["Nothing due today."],
    })

    # Companion animals that need something.
    pets = pet_service.list_pets(db, user_id)
    needy = [
        pet for pet in pets
        if min(pet["needs"].values()) < 40 or pet["mood"] in ("hungry", "sleepy", "sad")
    ]
    pet_lines = []
    for pet in needy:
        weakest = min(pet["needs"], key=pet["needs"].get)
        pet_lines.append(f"{pet['name']} is {pet['mood']} - {weakest} at {pet['needs'][weakest]}%")
    sections.append({
        "key": "pets", "title": "Companions", "count": len(needy),
        "lines": pet_lines[:MAX_LINES] or (["All companions are content."] if pets else ["No companion animals yet."]),
    })

    # Career projects, with rewards that are already claimable first.
    career_data = careers.payload(db, user_id)
    projects = sorted(career_data["projects"], key=lambda item: (not item["complete"], item["created_at"] or ""))
    career_lines = [
        (f"{project['title']} - reward ready to claim" if project["complete"] else f"{project['title']} - in progress")
        for project in projects
    ]
    sections.append({
        "key": "careers", "title": "Career projects", "count": len(projects),
        "lines": career_lines[:MAX_LINES] or ["No active projects. Pick one in Careers."],
    })

    # Community duties: pending requests in communities you help run, plus invitations.
    staffed = (
        db.query(database.CommunityMembers)
        .filter(
            database.CommunityMembers.user_id == user_id,
            database.CommunityMembers.status == "active",
            database.CommunityMembers.role.in_(("owner", "moderator")),
        )
        .all()
    )
    staffed_ids = [row.community_id for row in staffed]
    invitations = db.query(database.CommunityMembers).filter_by(user_id=user_id, status="invited").all()
    known_ids = set(staffed_ids) | {row.community_id for row in invitations}
    community_names = {
        row.community_id: row.name
        for row in db.query(database.Communities).filter(database.Communities.community_id.in_(known_ids)).all()
    } if known_ids else {}
    pending = (
        db.query(database.CommunityMembers)
        .filter(
            database.CommunityMembers.community_id.in_(staffed_ids),
            database.CommunityMembers.status == "pending",
        )
        .limit(20)
        .all()
    ) if staffed_ids else []
    community_lines = [
        f"{len(pending)} join request(s) waiting in your communities" if pending else "",
        *[f"Invitation to {community_names.get(row.community_id, 'a community')}" for row in invitations[:3]],
    ]
    community_lines = [line for line in community_lines if line]
    sections.append({
        "key": "communities", "title": "Communities", "count": len(pending) + len(invitations),
        "lines": community_lines[:MAX_LINES] or ["Nothing waiting."],
    })

    # Seasonal events: this season's trend plus invitations still worth attending.
    day_index = game_clock.resolve_day(db, user_id, 0)
    season = game_events.season_for_day(day_index)
    trend = game_events.trend_for_day(day_index)
    season_invitations = [item for item in game_events.INVITATIONS if item["season"] == season]
    rsvps = {
        row.invitation_id: row
        for row in db.query(database.GameInvitation).filter_by(user_id=user_id).all()
    }
    upcoming = 0
    event_lines = [f"{season.title()} trend: {trend['label']}."]
    for invitation in season_invitations:
        row = rsvps.get(invitation["id"])
        status = (row.status if row is not None else "invited") or "invited"
        if status == "attended":
            event_lines.append(f"{invitation['title']} — attended")
        else:
            upcoming += 1
            event_lines.append(
                f"{invitation['title']} at {invitation['venue_label']} — {status}; dress: {invitation['dress_code']}"
            )
    sections.append({
        "key": "events", "title": "What's on", "count": upcoming,
        "lines": event_lines[:MAX_LINES],
    })

    # Continuity: the most recent things that happened to this user.
    recent = memory_service.collect_memories(db, user_id, limit=3)
    sections.append({
        "key": "memories", "title": "Recently", "count": len(recent),
        "lines": [entry["title"] for entry in recent] or ["Your timeline is quiet."],
    })

    # Style today: read-only snapshot from the Style Daybook (colour season,
    # Green Score and how many second-hand pieces are in circulation).
    style = db.query(database.StyleProfiles).filter_by(user_id=user_id).first()
    style_lines: List[str] = []
    if style is not None:
        label = _SEASON_LABELS.get(style.colour_season or "")
        if label:
            style_lines.append(f"{label} palette on file - Luna tints wardrobe tips to it.")
        green = int(style.green_score or 0)
        if green:
            style_lines.append(f"Green Score {green} - {int(style.thrift_buys or 0)} thrifted piece(s) kept in circulation.")
        if style.upcycled:
            style_lines.append(f"{len(style.upcycled)} piece(s) upcycled into something new.")
    sections.append({
        "key": "style", "title": "Style today", "count": 0,
        "lines": style_lines[:MAX_LINES] or ["Take the Colour Season Quiz in the Style Daybook (sidebar) to start your palette."],
    })

    # District mood from echoes: bias only, neutral when no echoes exist yet.
    try:
        signals = world_signals.get_world_signals(db, user_id, "lane")
    except Exception:
        logger.warning("unexpected error in %s", "build_briefing", exc_info=True)
        signals = world_signals.neutral_signals("lane")
    sample_size = int(signals.get("sample_size") or 0)
    if signals.get("source") == "echoes-district-trends" and sample_size > 0:
        mood_line = f"Lane mood from echoes: {signals.get('district_mood')} ({sample_size} echo(es) counted)."
        if signals.get("mood_family"):
            mood_line += f" Palette leaning {signals['mood_family']}."
        if signals.get("silhouette"):
            mood_line += f" Silhouette trend: {signals['silhouette']}."
        district_lines = [mood_line]
    else:
        district_lines = ["No echoes in the Lane yet — district mood is neutral."]
    sections.append({
        "key": "district_mood", "title": "District mood", "count": 0,
        "lines": district_lines[:MAX_LINES],
    })

    attention = sum(section["count"] for section in sections[:4])
    return {
        "greeting": _hour_bucket(local_hour),
        "headline": "Everything is quiet." if attention == 0 else f"{attention} thing(s) could use your attention.",
        "sections": sections,
        "world_signals": signals,
        "generated_at": _iso(current),
    }
