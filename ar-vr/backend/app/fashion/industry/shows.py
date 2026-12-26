"""Runway show sessions, casting, audience and replays."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ..common import FashionSystemError, clean_text, enum_value, normalise_items, utcnow
from ..wardrobe import rate_outfit
from .support import _day, _iso, _new_id

REACTIONS = ("applause", "cheer", "gasp", "critique")


WALK_STYLES = ("editorial", "fierce", "soft", "commercial", "couture")


def _show_payload(row: database.FashionShowSession) -> Dict[str, Any]:
    return {
        "show_id": row.show_id, "venue_id": row.venue_id,
        "stage": dict(row.stage or {}), "schedule_day": int(row.schedule_day or 0),
        "soundtrack": row.soundtrack, "lighting": row.lighting,
        "seating": dict(row.seating or {}), "judges": list(row.judges or []),
        "audience": list(row.audience or []), "reactions": dict(row.reactions or {}),
        "awards": list(row.awards or []), "replay": dict(row.replay or {}),
        "status": row.status, "created_at": _iso(row.created_at),
    }


def _show_row(db: Session, show_id: str) -> database.FashionShowSession:
    row = db.query(database.FashionShowSession).filter_by(show_id=clean_text(show_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Show session not found")
    return row


def open_show_session(
    db: Session,
    user_id: str,
    *,
    title: Any,
    venue_id: Any = "",
    stage: Any = None,
    soundtrack: Any = "",
    lighting: Any = "spotlight",
    judges: Any = None,
    schedule_day: Any = 0,
    show_id: Optional[str] = None,
    kind: Any = "public",
) -> Dict[str, Any]:
    target_show = clean_text(show_id, 64)
    if target_show:
        show = db.query(database.FashionRunwayShow).filter_by(show_id=target_show).first()
        if show is None:
            raise FashionSystemError(404, "Runway show not found")
        if show.host_user_id != user_id:
            brand = db.query(database.FashionBrand).filter_by(brand_id=show.brand_id).first() if show.brand_id else None
            if brand is None or brand.owner_id != user_id:
                raise FashionSystemError(403, "Only the host or the label's owner can open this show.")
    else:
        target_show = _new_id("show")
    existing = db.query(database.FashionShowSession).filter_by(show_id=target_show).first()
    if existing is not None:
        return _show_payload(existing)
    judge_entries: List[Dict[str, Any]] = []
    for raw in (judges or [])[:5]:
        entry = raw if isinstance(raw, dict) else {"user_id": raw}
        judge_id = clean_text(entry.get("user_id"), 64)
        if judge_id and judge_id != user_id and judge_id not in {item["user_id"] for item in judge_entries}:
            judge_entries.append({"user_id": judge_id, "role": clean_text(entry.get("role"), 24) or "judge"})
    stage_doc = stage if isinstance(stage, dict) else {}
    stage_doc = {
        "title": clean_text(title, 120) or "Fashion show",
        "kind": enum_value(kind, ("public", "private", "brand", "seasonal", "themed"), "kind", "public"),
        "cast": [],
        "prepared": [],
        "runway": stage_doc.get("runway") if isinstance(stage_doc.get("runway"), dict) else {"length_m": 18, "theme": clean_text(stage_doc.get("theme"), 80)},
    }
    row = database.FashionShowSession(
        show_id=target_show,
        host_id=user_id,
        venue_id=clean_text(venue_id, 80),
        stage=stage_doc,
        schedule_day=_day(schedule_day),
        soundtrack=clean_text(soundtrack, 120),
        lighting=enum_value(lighting, ("spotlight", "wash", "candle", "neon", "daylight"), "lighting", "spotlight"),
        seating={"vip": 10, "front_row": 20, "general": 60},
        judges=judge_entries,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def cast_show_models(db: Session, user_id: str, show_id: str, models: Any) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the show's host can cast models.")
    stage = dict(row.stage or {})
    cast = list(stage.get("cast") or [])
    if not isinstance(models, list) or not models:
        raise FashionSystemError(422, "Provide at least one model to cast.")
    for raw in models[:20]:
        entry = raw if isinstance(raw, dict) else {"user_id": raw}
        model_id = clean_text(entry.get("user_id"), 64)
        if not model_id or model_id in {item.get("user_id") for item in cast}:
            continue
        look = normalise_items(entry.get("look")) if entry.get("look") else []
        cast.append({"user_id": model_id, "look": look, "walk_style": "editorial"})
    stage["cast"] = cast[:20]
    row.stage = stage
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def prepare_show_model(
    db: Session,
    user_id: str,
    show_id: str,
    model_user_id: str,
    walk_style: Any = "editorial",
) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the show's host can prepare models.")
    stage = dict(row.stage or {})
    cast = list(stage.get("cast") or [])
    target = next((entry for entry in cast if entry.get("user_id") == model_user_id), None)
    if target is None:
        raise FashionSystemError(404, "That model has not been cast.")
    target["walk_style"] = enum_value(walk_style, WALK_STYLES, "walk_style", "editorial")
    prepared = [entry for entry in (stage.get("prepared") or []) if entry.get("user_id") != model_user_id]
    prepared.append({"user_id": model_user_id, "walk_style": target["walk_style"], "at": _iso(utcnow())})
    stage["cast"] = cast
    stage["prepared"] = prepared
    row.stage = stage
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def join_show_audience(db: Session, user_id: str, show_id: str, seat: Any = "general") -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id == user_id:
        raise FashionSystemError(422, "The host is backstage, not in the audience.")
    seat_key = enum_value(seat, ("vip", "front_row", "general"), "seat", "general")
    seating = dict(row.seating or {})
    audience = list(row.audience or [])
    audience = [entry for entry in audience if entry.get("user_id") != user_id]
    occupied = sum(1 for entry in audience if entry.get("seat") == seat_key)
    if occupied >= int(seating.get(seat_key, 0)):
        raise FashionSystemError(409, "That seating section is full.")
    audience.append({"user_id": user_id, "seat": seat_key, "joined_at": _iso(utcnow())})
    row.audience = audience
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def react_to_show(db: Session, user_id: str, show_id: str, reaction: Any) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if user_id not in {entry.get("user_id") for entry in (row.audience or [])}:
        raise FashionSystemError(403, "Join the audience before reacting.")
    kind = enum_value(reaction, REACTIONS, "reaction", "applause")
    reactions = dict(row.reactions or {})
    counts = dict(reactions.get("counts") or {})
    counts[kind] = int(counts.get(kind, 0)) + 1
    recent = list(reactions.get("recent") or [])
    recent.append({"user_id": user_id, "reaction": kind, "at": _iso(utcnow())})
    row.reactions = {"counts": counts, "recent": recent[-50:]}
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def run_show(db: Session, user_id: str, show_id: str) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the show's host can run it.")
    if row.status not in ("preparing", "open"):
        raise FashionSystemError(409, "That show has already run.")
    stage = dict(row.stage or {})
    cast = list(stage.get("cast") or [])
    if not cast:
        raise FashionSystemError(409, "Cast at least one model before running the show.")
    prepared = {entry.get("user_id"): entry for entry in (stage.get("prepared") or [])}
    rankings = []
    for entry in cast:
        look = entry.get("look") or []
        rating = rate_outfit(look, {"occasion": "evening", "theme": stage.get("title", "")})
        readiness = 1.0 if entry["user_id"] in prepared else 0.85
        score = round(rating["total"] * 100 * readiness, 2)
        rankings.append({
            "user_id": entry["user_id"], "score": score,
            "walk_style": (prepared.get(entry["user_id"]) or {}).get("walk_style", entry.get("walk_style", "editorial")),
            "stars": rating["stars"],
        })
    rankings.sort(key=lambda item: (-item["score"], item["user_id"]))
    awards = [
        {"place": index + 1, **entry}
        for index, entry in enumerate(rankings[:3])
    ]
    reaction_counts = dict((row.reactions or {}).get("counts") or {})
    row.awards = awards
    row.replay = {
        "generated_at": _iso(utcnow()),
        "rankings": rankings,
        "awards": awards,
        "audience": len(row.audience or []),
        "reactions": reaction_counts,
        "deterministic": True,
        "note": "Scores come from the transparent multi-criteria outfit rating; audience reactions are recorded separately.",
    }
    row.status = "completed"
    db.commit()
    db.refresh(row)
    return _show_payload(row)


def show_replay(db: Session, show_id: str) -> Dict[str, Any]:
    row = _show_row(db, show_id)
    if not row.replay:
        raise FashionSystemError(404, "That show has no replay yet.")
    return {"show_id": row.show_id, **dict(row.replay)}
