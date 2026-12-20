"""Runway show endpoints: host, submit, vote and judge."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ...app import database, runway_shows
from ..auth import get_current_user

router = APIRouter(prefix="/api/runway", tags=["runway"])


class ShowCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1, max_length=120)
    theme: str = Field(default="", max_length=120)
    venue_id: str = Field(default="", max_length=80)
    brand_id: Optional[str] = Field(default=None, max_length=64)
    max_entries: int = Field(default=12, ge=2, le=24)


class EntryBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    note: str = Field(default="", max_length=80)


class VoteBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    entry_user_id: str = Field(min_length=1, max_length=64)


@router.post("/shows", summary="Open a runway show")
def create_show(body: ShowCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        show = runway_shows.create_show(
            db, auth_user_id,
            title=body.title, theme=body.theme, venue_id=body.venue_id,
            brand_id=body.brand_id, max_entries=body.max_entries,
        )
        return {"success": True, "show": show}
    finally:
        db.close()


@router.get("/shows", summary="Discover runway shows or list your own")
def list_shows(
    mine: bool = Query(default=False),
    status: Optional[str] = Query(default=None, max_length=16),
    limit: int = Query(default=20, ge=1, le=50),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        shows = runway_shows.list_shows(db, auth_user_id, mine=mine, status=status, limit=limit)
        return {"success": True, "shows": shows, "count": len(shows)}
    finally:
        db.close()


@router.get("/shows/{show_id}", summary="One runway show with its line-up")
def get_show(show_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "show": runway_shows.get_show(db, auth_user_id, show_id)}
    finally:
        db.close()


@router.post("/shows/{show_id}/entries", summary="Walk the runway: submit or replace your look")
def submit_entry(
    show_id: str,
    body: EntryBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        show = runway_shows.submit_entry(
            db, auth_user_id, show_id, items=body.items, note=body.note,
        )
        return {"success": True, "show": show}
    finally:
        db.close()


@router.post("/shows/{show_id}/votes", summary="Cast or change your one audience vote")
def cast_vote(
    show_id: str,
    body: VoteBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        show = runway_shows.cast_vote(db, auth_user_id, show_id, body.entry_user_id)
        return {"success": True, "show": show}
    finally:
        db.close()


@router.post("/shows/{show_id}/close", summary="Judge and close the show (host or label manager)")
def close_show(show_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        show = runway_shows.close_show(db, auth_user_id, show_id)
        return {"success": True, "show": show}
    finally:
        db.close()
