"""HTTP routes for persistent multiplayer parties and coordinated travel."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ...app import database
from ..presence import core as presence
from ..world import parties as world_parties
from ..auth import get_current_user
from ..rate_limiter import limiter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/parties", tags=["parties"])


class PartyCreateRequest(BaseModel):
    name: str = Field(default="", max_length=60)


class PartyInviteRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)


class PartyInviteResponseRequest(BaseModel):
    accept: bool


class PartyTravelRequest(BaseModel):
    destination_id: str = Field(min_length=1, max_length=80)
    destination_kind: str = Field(default="interior", max_length=24)


class PartyTravelReadyRequest(BaseModel):
    ready: bool = True
    travel_id: str | None = Field(default=None, max_length=64)


class PartyTravelArriveRequest(BaseModel):
    travel_id: str = Field(min_length=1, max_length=64)


class PartyPrivacyRequest(BaseModel):
    privacy: str = Field(min_length=1, max_length=16)


class PartyMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=500)


async def _notify(user_ids: list[str], event: str, payload: dict[str, Any] | None) -> None:
    if not user_ids:
        return
    message = {"type": "party", "event": event, "party": payload}
    try:
        await presence.get_presence_hub().notify_party_users(user_ids, message)
    except Exception:
        logger.warning("Party update notification failed", exc_info=True)


def _run(fn: Any, *args: Any) -> Any:
    db = database.get_db_session()
    try:
        return fn(db, *args)
    except world_parties.PartyError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


@router.get("/me", summary="Get your active party and pending invitations")
def party_me(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    return _run(world_parties.me, user_id)


@router.post("", summary="Create a party and become its leader")
@limiter.limit("60/minute")
async def party_create(
    request: Request,
    response: Response,
    body: PartyCreateRequest | None = None,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    payload, notify_ids = _run(
        world_parties.create_party, user_id, body.name if body else ""
    )
    await _notify(notify_ids, "created", payload)
    return {"party": payload}


@router.post("/{party_id}/invite", summary="Invite a player to your party")
@limiter.limit("120/minute")
async def party_invite(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyInviteRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    invite, notify_ids = _run(world_parties.invite, user_id, party_id, body.user_id)
    await _notify(notify_ids, "invited", {"invite": invite})
    return {"invite": invite}


@router.post("/invites/{invite_id}/respond", summary="Accept or decline a party invitation")
@limiter.limit("120/minute")
async def party_invite_respond(
    request: Request,
    response: Response,
    invite_id: str,
    body: PartyInviteResponseRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    result, notify_ids = _run(
        world_parties.respond_invite, user_id, invite_id, body.accept
    )
    await _notify(notify_ids, result.get("status", "responded"), result.get("party"))
    return result


@router.post("/{party_id}/leave", summary="Leave your party; leadership passes to the next member")
@limiter.limit("60/minute")
async def party_leave(
    request: Request,
    response: Response,
    party_id: str,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    result, notify_ids = _run(world_parties.leave_party, user_id, party_id)
    await _notify(notify_ids, "left", result.get("party"))
    return result


@router.post("/{party_id}/kick", summary="Remove a member from your party")
@limiter.limit("60/minute")
async def party_kick(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyInviteRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    result, notify_ids = _run(world_parties.kick_member, user_id, party_id, body.user_id)
    await _notify(notify_ids, "kicked", result.get("party"))
    return result


@router.post("/{party_id}/promote", summary="Transfer party leadership")
@limiter.limit("60/minute")
async def party_promote(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyInviteRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    result, notify_ids = _run(world_parties.promote_member, user_id, party_id, body.user_id)
    await _notify(notify_ids, "promoted", result.get("party"))
    return result


@router.delete("/{party_id}", summary="Disband your party")
@limiter.limit("30/minute")
async def party_disband(
    request: Request,
    response: Response,
    party_id: str,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    result, notify_ids = _run(world_parties.disband_party, user_id, party_id)
    await _notify(notify_ids, "disbanded", None)
    return result


@router.post("/{party_id}/travel", summary="Propose a destination for the party to travel to together")
@limiter.limit("60/minute")
async def party_travel(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyTravelRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    payload, notify_ids = _run(
        world_parties.propose_travel,
        user_id,
        party_id,
        body.destination_id,
        body.destination_kind,
    )
    await _notify(notify_ids, "travel_proposed", payload)
    return {"party": payload}


@router.post("/{party_id}/travel/ready", summary="Mark yourself ready for the coordinated trip")
@limiter.limit("120/minute")
async def party_travel_ready(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyTravelReadyRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    payload, notify_ids = _run(
        world_parties.set_travel_ready, user_id, party_id, body.ready, body.travel_id
    )
    await _notify(notify_ids, "travel_ready", payload)
    return {"party": payload}


@router.post("/{party_id}/travel/arrive", summary="Arrive at the coordinated destination after everyone is ready")
@limiter.limit("120/minute")
async def party_travel_arrive(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyTravelArriveRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    result, notify_ids = _run(
        world_parties.arrive_travel, user_id, party_id, body.travel_id
    )
    await _notify(notify_ids, "travel_arrived", result.get("party"))
    return result


@router.post("/{party_id}/travel/cancel", summary="Cancel the current travel plan")
@limiter.limit("60/minute")
async def party_travel_cancel(
    request: Request,
    response: Response,
    party_id: str,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    payload, notify_ids = _run(world_parties.cancel_travel, user_id, party_id)
    await _notify(notify_ids, "travel_cancelled", payload)
    return {"party": payload}

@router.post("/{party_id}/privacy", summary="Set party privacy")
@limiter.limit("60/minute")
async def party_privacy(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyPrivacyRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    party, notify_ids = _run(world_parties.set_privacy, user_id, party_id, body.privacy)
    await _notify(notify_ids, "privacy", party)
    return {"party": party}


@router.get("/{party_id}/messages", summary="List party messages")
def party_messages(party_id: str, limit: int = 50, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    return _run(world_parties.list_messages, user_id, party_id, limit)


@router.post("/{party_id}/messages", summary="Post a party message")
@limiter.limit("120/minute")
async def party_message_post(
    request: Request,
    response: Response,
    party_id: str,
    body: PartyMessageRequest,
    user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    message, notify_ids = _run(world_parties.post_message, user_id, party_id, body.body)
    await _notify(notify_ids, "message", {"party_id": party_id, "message": message})
    return {"message": message}
