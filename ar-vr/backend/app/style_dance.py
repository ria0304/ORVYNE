"""Dance Floor event endpoints (routes unchanged)."""

from __future__ import annotations

import hashlib
import html
import io
import math
import random
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from . import database, image_inputs, mall, progression_service
from .auth import get_current_user
from .game_scoring import classify_colour, colour_key, item_key, look_signature
from .style_core import (_rank_for_xp, day_hash, weather_for_day, season_for_day, _slug, _profile, _grant_coins_once, _spend_coins, _award_xp, _completed_rows, _display_name, _avatar_colours, _favourite_colours, _top_looks, _esc, _stars_for, _slot_of, _palette_match_ratio, _season_suggested_looks, RANK_THRESHOLDS, SEASON_ORDER, SEASON_LABELS, STARTER_LOOKS, STARTER_PIECES, SLOT_FOR_CATEGORY, SEASON_PALETTES, QUIZ_QUESTIONS)

router = APIRouter(prefix="/api/style", tags=["style-dance-floor"])

# --------------------------------------------------------------------------
# 6 · Dance Floor event
# --------------------------------------------------------------------------

DANCE_BPM = 112
DANCE_LANES = [
    {"lane": "left", "key": "A", "label": "←"},
    {"lane": "down", "key": "S", "label": "↓"},
    {"lane": "up", "key": "D", "label": "↑"},
    {"lane": "right", "key": "F", "label": "→"},
]
DANCE_WINDOWS = {"perfect": 90, "good": 180, "ok": 300}


def _dance_chart(day_index: int) -> Dict[str, Any]:
    rng = random.Random(4242 + int(day_index) * 31)
    notes = []
    beat = 4
    index = 0
    while beat <= 31:
        lane = rng.randrange(4)
        notes.append({
            "index": index, "beat": beat, "lane": lane,
            "lane_name": DANCE_LANES[lane]["lane"],
            "key": DANCE_LANES[lane]["key"], "label": DANCE_LANES[lane]["label"],
            "time_ms": round(beat * 60000 / DANCE_BPM),
        })
        index += 1
        beat += rng.choice([1, 1, 2])
    return {"bpm": DANCE_BPM, "notes": notes, "duration_beats": 32,
            "duration_ms": round(32 * 60000 / DANCE_BPM)}


class DanceSessionBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    day_index: int = Field(default=0)
    hour: float = Field(default=20)


class DanceScoreBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hits: List[Dict[str, Any]] = Field(default_factory=list, max_length=64)


def grade_dance_hits(chart_notes: List[Dict[str, Any]], hits: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Forgiving rhythm grading shared by the API (frontend mirrors windows)."""
    best_offset: Dict[int, int] = {}
    for hit in hits or []:
        if not isinstance(hit, dict):
            continue
        try:
            idx = int(hit.get("note_index"))
            offset = int(round(abs(float(hit.get("offset_ms") or 0))))
        except (TypeError, ValueError):
            continue
        if idx not in best_offset or offset < best_offset[idx]:
            best_offset[idx] = offset
    counts = {"perfect": 0, "good": 0, "ok": 0, "miss": 0}
    combo = 0
    max_combo = 0
    points = 0
    for note in chart_notes:
        idx = int(note["index"])
        offset = best_offset.get(idx)
        if offset is None or offset > DANCE_WINDOWS["ok"]:
            counts["miss"] += 1
            combo = 0
            continue
        if offset <= DANCE_WINDOWS["perfect"]:
            counts["perfect"] += 1
            points += 100
        elif offset <= DANCE_WINDOWS["good"]:
            counts["good"] += 1
            points += 70
        else:
            counts["ok"] += 1
            points += 40
        combo += 1
        max_combo = max(max_combo, combo)
    total_notes = len(chart_notes) or 1
    accuracy = points / (total_notes * 100)
    percent = round(accuracy * 100)
    grade = "S" if percent >= 90 else "A" if percent >= 75 else "B" if percent >= 60 else "C" if percent >= 40 else "D"
    return {"percent": percent, "score": int(percent * 10), "grade": grade,
            "counts": counts, "max_combo": max_combo, "total_notes": total_notes,
            "windows_ms": dict(DANCE_WINDOWS)}


@router.post("/dance/session", summary="Start a club-night Dance Floor session")
def start_dance(body: DanceSessionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        chart = _dance_chart(body.day_index)
        session_id = f"dance-{hashlib.sha1(auth_user_id.encode()).hexdigest()[:6]}-d{int(body.day_index)}-{uuid.uuid4().hex[:8]}"
        db.add(database.DanceSessions(user_id=auth_user_id, session_id=session_id,
                                      day_index=int(body.day_index), chart=chart, status="open"))
        db.commit()
        is_night = float(body.hour) >= 18 or float(body.hour) < 6
        return {"success": True, "session_id": session_id, "chart": chart,
                "is_club_night": is_night,
                "luna_line": "Club night on the Lane — tap A S D F (or the arrows) as notes cross the line. Forgiving windows, no failing the groove."}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Dance session failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.post("/dance/session/{session_id}/score", summary="Score a Dance Floor session (forgiving rhythm)")
def score_dance(session_id: str, body: DanceScoreBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = (
            db.query(database.DanceSessions)
            .filter_by(user_id=auth_user_id, session_id=session_id)
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Dance session not found")
        if row.status == "scored" and row.score:
            return {"success": True, "replayed": True, "grade_result": row.score,
                    "rewards": (row.score or {}).get("rewards", {"coins": 0, "xp": 0})}
        chart = row.chart or {}
        result = grade_dance_hits(chart.get("notes") or [], body.hits)
        percent = int(result["percent"])
        # R2 D2: the reward is once per night — later sets the same day are
        # graded (and fun) but pay nothing, so the floor cannot be farmed.
        paid_tonight = db.query(database.DanceSessions).filter_by(
            user_id=auth_user_id, day_index=int(row.day_index), status="scored").first() is not None
        night_key = f"dance:{auth_user_id}:d{int(row.day_index)}"
        if paid_tonight:
            coins = 0
            xp = 0
        else:
            coins = 15 + round(percent / 100 * 45)
            xp = _award_xp(db, auth_user_id, "companion", 5 + round(percent / 20), "dance_floor_scored",
                           night_key, {"grade": result["grade"], "percent": percent})
            coins = _grant_coins_once(db, auth_user_id, coins, night_key,
                                      f"Dance Floor · {result['grade']}")
        result["night_replay"] = paid_tonight
        result["rewards"] = {"coins": coins, "xp": xp}
        result["luna_line"] = (
            f"Grade {result['grade']} — {result['counts']['perfect']} perfect, max combo {result['max_combo']}. "
            f"The Lane floor remembers that one."
        )
        row.score = result
        row.status = "scored"
        row.scored_at = datetime.now(timezone.utc)
        db.commit()
        return {"success": True, "replayed": False, "grade_result": result,
                "rewards": {"coins": coins, "xp": xp}}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Dance scoring failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.get("/dance/history", summary="My Dance Floor history")
def dance_history(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = (
            db.query(database.DanceSessions)
            .filter_by(user_id=auth_user_id)
            .order_by(database.DanceSessions.created_at.desc())
            .limit(10)
            .all()
        )
        sessions = []
        for row in rows:
            score = row.score or {}
            sessions.append({"session_id": row.session_id, "day_index": int(row.day_index or 0),
                             "status": row.status, "grade": score.get("grade"),
                             "percent": score.get("percent"), "created_at": str(row.created_at) if row.created_at else None})
        return {"success": True, "sessions": sessions}
    finally:
        db.close()


# --------------------------------------------------------------------------
