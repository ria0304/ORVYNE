"""Fashion professional API: licences, awards, agencies, styling, live media, auctions.

Authentication is required for every write and for personal reads. Public
discovery reads (agencies, awards by player, livestreams, NPC businesses,
auction lots) are intentionally open. Business rules live in the fashion
services; this router only resolves the player and passes bounded inputs.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query

from .. import database
from ..auth import get_current_user
from ..fashion import industry as fashion_industry
from ..fashion import society as fashion_society
from .fashion_system import FashionBody

router = APIRouter(prefix="/api/fashion", tags=["fashion-professional"])


def _db():
    session = database.get_db_session()
    try:
        yield session
    finally:
        session.close()


# ── Design licensing ──────────────────────────────────────────────────


@router.post("/licences", summary="Grant a licence for your design")
def grant_licence(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "licence": fashion_industry.grant_design_licence(
        db, auth_user_id, data.get("design_id", ""), data.get("licensee_id", ""),
        scope=data.get("scope", "personal"), royalty_percent=data.get("royalty_percent", 0),
        terms=data.get("terms"),
    )}


@router.get("/licences", summary="Licences you granted or received")
def list_licences(
    design_id: Optional[str] = Query(default=None),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "licences": fashion_industry.list_design_licences(db, auth_user_id, design_id)}


@router.delete("/licences/{licence_id}", summary="Revoke a licence you granted")
def revoke_licence(licence_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "licence": fashion_industry.revoke_design_licence(db, auth_user_id, licence_id)}


# ── Awards and career rewards ───────────────────────────────────────


@router.post("/awards", summary="Grant an award (admin or event/competition host)")
def grant_award(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "award": fashion_industry.grant_award(
        db, auth_user_id, data.get("recipient_id", ""),
        title=data.get("title", ""), category=data.get("category", "design"),
        year=data.get("year", 0), rank=data.get("rank", 1),
        event_id=data.get("event_id"), competition_id=data.get("competition_id"),
        details=data.get("details"),
    )}


@router.get("/awards/{user_id}", summary="A player's awards")
def list_awards(
    user_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "awards": fashion_industry.list_awards(db, user_id, limit)}


@router.get("/careers/{role}/rewards", summary="Career reward items for a role")
def career_rewards(role: str) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.career_reward_table(role)}


@router.post("/careers/{role}/rewards/claim", summary="Claim the reward for your current rank")
def claim_career_reward(role: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.claim_career_reward(db, auth_user_id, role)}


# ── Modelling agencies ─────────────────────────────────────────────


@router.post("/agencies", summary="Open a modelling agency")
def open_agency(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "agency": fashion_industry.open_agency(
        db, auth_user_id, name=data.get("name"), commission=data.get("commission", 15),
    )}


@router.get("/agencies", summary="Discover modelling agencies")
def list_agencies(
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "agencies": fashion_industry.list_agencies(db, q, limit)}


@router.get("/agencies/{agency_id}", summary="One agency with roster and applications")
def agency_profile(agency_id: str, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "agency": fashion_industry.agency_profile(db, agency_id)}


@router.post("/agencies/{agency_id}/apply", summary="Apply to an agency as a model")
def apply_agency(agency_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "application": fashion_industry.apply_to_agency(
        db, auth_user_id, agency_id, portfolio=data.get("portfolio"),
    )}


@router.post("/agencies/{agency_id}/applications/{application_id}/review", summary="Approve or decline an application")
def review_agency_application(
    agency_id: str,
    application_id: int,
    body: FashionBody,
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "application": fashion_industry.review_agency_application(
        db, auth_user_id, agency_id, application_id, approve=bool(data.get("approve", True)),
    )}


@router.post("/agencies/{agency_id}/bookings", summary="Book a rostered model")
def agency_booking(agency_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, **fashion_industry.agency_booking(
        db, auth_user_id, agency_id, data.get("model_id", ""),
        title=data.get("title", ""), fee=data.get("fee", 0),
    )}


# ── Styling requests ───────────────────────────────────────────────


@router.post("/styling-requests", summary="Create a styling request")
def create_styling_request(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "request": fashion_industry.create_styling_request(
        db, auth_user_id, kind=data.get("kind", "personal"), title=data.get("title", ""),
        brief=data.get("brief"), budget=data.get("budget", 0), stylist_id=data.get("stylist_id"),
    )}


@router.get("/styling-requests", summary="Your styling requests as client or stylist")
def list_styling_requests(
    role: str = Query(default="client"),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "requests": fashion_industry.list_styling_requests(
        db, auth_user_id, role=role, status=status, limit=limit,
    )}


@router.get("/styling-requests/{request_id}", summary="One styling request")
def get_styling_request(request_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "request": fashion_industry.get_styling_request(db, auth_user_id, request_id)}


@router.post("/styling-requests/{request_id}/accept", summary="Accept an open styling request as stylist")
def accept_styling_request(request_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "request": fashion_industry.accept_styling_request(db, auth_user_id, request_id)}


@router.post("/styling-requests/{request_id}/submit", summary="Submit the styled look")
def submit_styling(request_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "request": fashion_industry.submit_styling(
        db, auth_user_id, request_id, deliverable=data.get("deliverable"),
    )}


@router.post("/styling-requests/{request_id}/review", summary="Client approves or asks for a revision")
def review_styling(request_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "request": fashion_industry.review_styling(
        db, auth_user_id, request_id, approve=bool(data.get("approve", True)),
        feedback=data.get("feedback", ""), rating=data.get("rating", 0),
    )}


@router.post("/styling-requests/{request_id}/cancel", summary="Cancel your styling request")
def cancel_styling_request(request_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "request": fashion_industry.cancel_styling_request(db, auth_user_id, request_id)}


# ── Influencer analytics and livestreams ──────────────────────────


@router.get("/influencer/analytics", summary="Audience estimate, engagement and rank")
def influencer_analytics(auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.influencer_analytics(db, auth_user_id)}


@router.post("/livestreams", summary="Go live with a fashion product showcase")
def start_livestream(body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "stream": fashion_society.start_livestream(
        db, auth_user_id, title=data.get("title"), products=data.get("products"),
        sponsorship=data.get("sponsorship"), day=data.get("day", 0),
    )}


@router.get("/livestreams", summary="Discover livestreams")
def list_livestreams(
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "streams": fashion_society.list_livestreams(db, status, limit)}


@router.post("/livestreams/{stream_id}/join", summary="Join a livestream")
def join_livestream(stream_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "stream": fashion_society.join_livestream(db, auth_user_id, stream_id)}


@router.post("/livestreams/{stream_id}/end", summary="End your livestream")
def end_livestream(stream_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "stream": fashion_society.end_livestream(db, auth_user_id, stream_id)}


# ── NPC-owned fashion businesses ─────────────────────────────────


@router.get("/npc-businesses", summary="Snapshot of NPC-run boutiques, shows and collections")
def npc_businesses(db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.npc_business_snapshot(db)}


@router.post("/npcs/{npc_id}/boutique", summary="An NPC opens a boutique")
def npc_boutique(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "business": fashion_society.npc_open_boutique(db, npc_id, body.model_dump().get("name"))}


@router.post("/npcs/{npc_id}/shows", summary="An NPC hosts a runway show")
def npc_show(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "business": fashion_society.npc_host_show(db, npc_id, body.model_dump().get("day", 0))}


@router.post("/npcs/{npc_id}/collections", summary="An NPC publishes a collection")
def npc_collection(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "business": fashion_society.npc_create_collection(db, npc_id, body.model_dump().get("season", "spring"))}


@router.post("/npcs/{npc_id}/business-day", summary="Advance an NPC's fashion businesses one day")
def npc_business_day(npc_id: str, body: FashionBody, db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_society.npc_business_day(db, npc_id, body.model_dump().get("day", 0))}


# ── Event auctions ────────────────────────────────────────────────


@router.post("/events/{event_id}/auction-lots", summary="Add a listing to an event auction")
def create_auction_lot(event_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = body.model_dump()
    return {"success": True, "lot": fashion_industry.create_auction_lot(
        db, auth_user_id, event_id=event_id, listing_id=data.get("listing_id", ""),
        reserve_price=data.get("reserve_price", 0),
    )}


@router.get("/events/{event_id}/auction-lots", summary="Auction lots for an event")
def list_auction_lots(
    event_id: str,
    status: Optional[str] = Query(default=None),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"success": True, "lots": fashion_industry.list_auction_lots(db, event_id=event_id, status=status)}


@router.post("/auction-lots/{lot_id}/bids", summary="Bid on an auction lot")
def bid_auction(lot_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "lot": fashion_industry.bid_auction(db, auth_user_id, lot_id, body.model_dump().get("amount", 0))}


@router.post("/auction-lots/{lot_id}/close", summary="Close a lot and settle the winner")
def close_auction(lot_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_industry.close_auction(db, auth_user_id, lot_id)}


# ── Purchase holds for stolen-account review ─────────────────────


@router.post("/market/listings/{listing_id}/hold", summary="Moderator hold on a completed purchase")
def hold_purchase(listing_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "listing": fashion_industry.hold_market_purchase(
        db, auth_user_id, listing_id, reason=body.model_dump().get("reason", ""),
    )}


@router.post("/market/listings/{listing_id}/release", summary="Release or refund-mark a held purchase")
def release_purchase(listing_id: str, body: FashionBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "listing": fashion_industry.release_market_purchase(
        db, auth_user_id, listing_id, release=bool(body.model_dump().get("release", True)),
    )}
