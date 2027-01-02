"""Server-authoritative multiplayer parties, coordinated travel and group bonuses.

Built on the existing presence layer: party state is durable in SQL so a
reload or another gateway instance sees the same roster, readiness and travel
token. A member must explicitly ready up and then arrive; the server validates
the travel token and records the destination session itself.

All party operations run inside an explicit database transaction on the
session (row locks / conditional updates where the dialect supports them),
because the process-local lock cannot coordinate multiple gateway workers.
"""

from __future__ import annotations

import logging
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import database, mall
from ..services import progression_service
from . import destinations as world_destinations
from . import objects as world_objects
from . import sessions as world_sessions

logger = logging.getLogger(__name__)

MAX_PARTY_MEMBERS = 8
PARTY_XP_REWARD = 4
PARTY_CREDIT_REWARD = 2
_DESTINATION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")
_KIND_RE = re.compile(r"^[a-z][a-z0-9_-]{0,23}$")


class PartyError(Exception):
    """A user-correctable party failure carrying an HTTP status."""

    def __init__(self, status_code: int, detail: str, reason: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.reason = reason


@contextmanager
def _db_transaction(db: Session) -> Iterator[Session]:
    """Run inside an explicit DB transaction on the session.

    The process-local party lock cannot coordinate multiple gateway workers,
    so the database is the coordination point. SQLAlchemy 2.0 sessions
    autobegin on first query; in that case we join the active transaction
    and commit on success so writes are durable (callers do not commit).
    """
    if db.in_transaction():
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        return
    with db.begin():
        yield db


def _now_iso(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)


def _display_names(db: Session, user_ids: list[str]) -> dict[str, str]:
    if not user_ids:
        return {}
    rows = db.query(database.Account).filter(database.Account.id.in_(set(user_ids))).all()
    names: dict[str, str] = {}
    for row in rows:
        label = (getattr(row, "full_name", "") or getattr(row, "username", "") or "Player").strip()
        names[str(row.id)] = label[:80] or "Player"
    return names


def _party_or_404(db: Session, party_id: str) -> Any:
    party = db.query(database.WorldParties).filter_by(party_id=party_id).first()
    if party is None:
        raise PartyError(404, "Party not found", "party_not_found")
    return party


def _members(db: Session, party_id: str) -> list[Any]:
    return (
        db.query(database.WorldPartyMembers)
        .filter_by(party_id=party_id)
        .order_by(database.WorldPartyMembers.joined_at.asc(), database.WorldPartyMembers.id.asc())
        .all()
    )


def _member_or_404(db: Session, party_id: str, user_id: str) -> Any:
    member = (
        db.query(database.WorldPartyMembers)
        .filter_by(party_id=party_id, user_id=user_id)
        .first()
    )
    if member is None:
        raise PartyError(403, "You are not a member of that party", "not_member")
    return member


def _leader_or_403(db: Session, party: Any, user_id: str) -> Any:
    member = _member_or_404(db, str(party.party_id), user_id)
    if str(party.leader_id) != user_id or str(member.role) != "leader":
        raise PartyError(403, "Only the party leader can do that", "leader_required")
    return member


def _member_payload(member: Any, names: dict[str, str]) -> dict[str, Any]:
    return {
        "user_id": str(member.user_id),
        "display_name": names.get(str(member.user_id), "Player"),
        "role": str(member.role or "member"),
        "travel_ready": bool(member.travel_ready),
        "arrived": bool(member.arrived),
        "joined_at": _now_iso(member.joined_at),
    }


def _party_payload(db: Session, party: Any) -> dict[str, Any]:
    rows = _members(db, str(party.party_id))
    names = _display_names(db, [str(row.user_id) for row in rows])
    return {
        "party_id": str(party.party_id),
        "name": str(party.name or ""),
        "status": str(party.status or "active"),
        "leader_id": str(party.leader_id),
        "max_members": int(party.max_members or MAX_PARTY_MEMBERS),
        "privacy": str(getattr(party, "privacy", "invite_only") or "invite_only"),
        "destination_id": party.destination_id,
        "destination_kind": str(party.destination_kind or ""),
        "travel_id": party.travel_id,
        "travel_state": str(party.travel_state or "idle"),
        "created_at": _now_iso(party.created_at),
        "updated_at": _now_iso(party.updated_at),
        "members": [_member_payload(row, names) for row in rows],
    }


def _refresh_travel(party: Any, members: list[Any]) -> None:
    if not party.destination_id or party.status != "active":
        party.travel_state = "idle"
        for member in members:
            member.travel_ready = False
            member.arrived = False
        return
    if not members:
        party.travel_state = "idle"
        return
    if all(bool(member.arrived) for member in members):
        party.travel_state = "arrived"
    elif all(bool(member.travel_ready) for member in members):
        party.travel_state = "ready"
    else:
        party.travel_state = "gathering"


def _lock_party_row(db: Session, party_id: str) -> None:
    """Serialize membership changes for one party at the database level.

    The UPDATE takes the party row lock on PostgreSQL and the write lock on
    SQLite, before any membership count or insert runs in this transaction.
    """
    result = db.execute(
        update(database.WorldParties)
        .where(database.WorldParties.party_id == party_id)
        .values(updated_at=func.now())
    )
    if int(getattr(result, "rowcount", 0) or 0) != 1:
        raise PartyError(404, "Party not found", "party_not_found")


def _lock_party_for_invite(db: Session, invite_id: str, user_id: str) -> None:
    """Lock the party behind an invitation as the first statement of the transaction."""
    party_id_subq = (
        select(database.WorldPartyInvites.party_id)
        .where(
            database.WorldPartyInvites.invite_id == invite_id,
            database.WorldPartyInvites.invitee_id == user_id,
        )
        .scalar_subquery()
    )
    db.execute(
        update(database.WorldParties)
        .where(database.WorldParties.party_id == party_id_subq)
        .values(updated_at=func.now())
    )


def _active_membership(db: Session, user_id: str) -> Any:
    return db.query(database.WorldPartyMembers).filter_by(user_id=user_id).first()


def _member_ids(db: Session, party_id: str) -> list[str]:
    return [str(row.user_id) for row in _members(db, party_id)]


def _clean_name(name: str | None) -> str:
    cleaned = " ".join((name or "").split())[:60]
    return cleaned or "Travel Party"


def _clean_destination(destination_id: str) -> str:
    value = (destination_id or "").strip()
    if not _DESTINATION_RE.match(value):
        raise PartyError(422, "A valid destination_id is required", "invalid_destination")
    return value


def _clean_kind(kind: str | None) -> str:
    value = (kind or "interior").strip().lower()
    if not _KIND_RE.match(value) or not world_destinations.is_valid_kind(value):
        raise PartyError(422, "Invalid destination_kind", "invalid_destination_kind")
    return value


HOME_DESTINATION = world_destinations.DestinationInfo(
    id="orvyne-home", name="Home", kind="home", category="home",
    access=world_destinations.ACCESS_PUBLIC,
)


def _destination_info(destination_id: str) -> world_destinations.DestinationInfo:
    if destination_id == HOME_DESTINATION.id:
        return HOME_DESTINATION
    return world_destinations.require(destination_id)


def _validate_travel_destination(
    destination_id: str, destination_kind: str | None, user_id: str | None = None
) -> tuple[str, str]:
    """Validate a travel destination against the authoritative registry."""
    destination = _clean_destination(destination_id)
    if destination != HOME_DESTINATION.id and not world_destinations.is_known(destination):
        raise PartyError(404, f"Unknown destination: {destination}", "destination_not_found")
    info = _destination_info(destination)
    kind = _clean_kind(destination_kind)
    if kind != info.kind:
        raise PartyError(
            422,
            f"Destination '{destination}' is {info.kind}, not {kind}",
            "invalid_destination_kind",
        )
    if not world_destinations.check_access(info, user_id):
        raise PartyError(403, "Destination is not accessible", "destination_access")
    return destination, info.kind


def me(db: Session, user_id: str) -> dict[str, Any]:
    """Return the user's active party and pending invitations."""
    membership = _active_membership(db, user_id)
    party_payload = None
    if membership is not None:
        party = db.query(database.WorldParties).filter_by(party_id=membership.party_id).first()
        if party is not None and party.status == "active":
            party_payload = _party_payload(db, party)
        else:
            db.delete(membership)
            db.commit()

    invites = (
        db.query(database.WorldPartyInvites)
        .filter_by(invitee_id=user_id, status="pending")
        .order_by(database.WorldPartyInvites.created_at.desc())
        .all()
    )
    names = _display_names(db, [str(row.inviter_id) for row in invites])
    invite_payloads: list[dict[str, Any]] = []
    for invite in invites:
        party = db.query(database.WorldParties).filter_by(party_id=invite.party_id).first()
        if party is None or party.status != "active":
            invite.status = "cancelled"
            continue
        count = db.query(database.WorldPartyMembers).filter_by(party_id=party.party_id).count()
        invite_payloads.append(
            {
                "invite_id": str(invite.invite_id),
                "party_id": str(invite.party_id),
                "party_name": str(party.name or ""),
                "inviter_id": str(invite.inviter_id),
                "inviter_name": names.get(str(invite.inviter_id), "Player"),
                "member_count": count,
                "max_members": int(party.max_members or MAX_PARTY_MEMBERS),
                "created_at": _now_iso(invite.created_at),
            }
        )
    db.commit()
    return {"party": party_payload, "invites": invite_payloads}


def set_privacy(db: Session, user_id: str, party_id: str, privacy: str) -> tuple[dict[str, Any], list[str]]:
    value = (privacy or "").strip().lower()
    if value not in {"invite_only", "friends", "public"}:
        raise PartyError(422, "Invalid privacy setting", "invalid_privacy")
    with _db_transaction(db):
        party = _party_or_404(db, party_id)
        _leader_or_403(db, party, user_id)
        party.privacy = value
    return _party_payload(db, party), _member_ids(db, party_id)


def post_message(db: Session, user_id: str, party_id: str, body: str) -> tuple[dict[str, Any], list[str]]:
    text = " ".join((body or "").split())[:500]
    if not text:
        raise PartyError(422, "Message cannot be empty", "empty_message")
    with _db_transaction(db):
        party = _party_or_404(db, party_id)
        _member_or_404(db, party_id, user_id)
        if party.status != "active":
            raise PartyError(409, "That party is no longer active", "party_inactive")
        row = database.WorldPartyMessages(
            message_id=f"pmsg_{uuid.uuid4().hex[:16]}",
            party_id=party_id,
            user_id=user_id,
            kind="chat",
            body=text,
        )
        db.add(row)
    payload = {
        "message_id": row.message_id,
        "party_id": party_id,
        "user_id": user_id,
        "kind": "chat",
        "body": text,
        "created_at": _now_iso(row.created_at),
    }
    return payload, _member_ids(db, party_id)


def list_messages(db: Session, user_id: str, party_id: str, limit: int = 50) -> dict[str, Any]:
    _member_or_404(db, party_id, user_id)
    rows = (
        db.query(database.WorldPartyMessages)
        .filter_by(party_id=party_id)
        .order_by(database.WorldPartyMessages.created_at.desc())
        .limit(max(1, min(200, limit)))
        .all()
    )
    names = _display_names(db, [str(r.user_id) for r in rows])
    items = [
        {
            "message_id": str(r.message_id),
            "party_id": str(r.party_id),
            "user_id": str(r.user_id),
            "display_name": names.get(str(r.user_id), "Player"),
            "kind": str(r.kind or "chat"),
            "body": str(r.body or ""),
            "created_at": _now_iso(r.created_at),
        }
        for r in reversed(rows)
    ]
    return {"party_id": party_id, "messages": items}


def create_party(db: Session, user_id: str, name: str | None = None) -> tuple[dict[str, Any], list[str]]:
    try:
        with _db_transaction(db):
            existing = _active_membership(db, user_id)
            if existing is not None:
                party = db.query(database.WorldParties).filter_by(party_id=existing.party_id).first()
                if party is not None and party.status == "active":
                    raise PartyError(409, "You are already in a party", "already_in_party")
                db.delete(existing)
                db.flush()
            now = datetime.now(timezone.utc)
            party = database.WorldParties(
                party_id=f"prty_{uuid.uuid4().hex[:16]}",
                leader_id=user_id,
                name=_clean_name(name),
                status="active",
                max_members=MAX_PARTY_MEMBERS,
            )
            member = database.WorldPartyMembers(
                party_id=party.party_id,
                user_id=user_id,
                role="leader",
                travel_ready=False,
                arrived=False,
                joined_at=now,
            )
            db.add(party)
            db.add(member)
    except IntegrityError as error:
        raise PartyError(409, "You are already in a party", "already_in_party") from error
    payload = _party_payload(db, party)
    return payload, [user_id]


def invite(db: Session, user_id: str, party_id: str, invitee_id: str) -> tuple[dict[str, Any], list[str]]:
    invitee = (invitee_id or "").strip()
    if not invitee or len(invitee) > 64:
        raise PartyError(422, "A valid invitee user_id is required", "invalid_invitee")
    try:
        with _db_transaction(db):
            _lock_party_row(db, party_id)
            party = _party_or_404(db, party_id)
            if party.status != "active":
                raise PartyError(409, "That party is no longer active", "party_inactive")
            _member_or_404(db, party_id, user_id)
            if invitee == user_id:
                raise PartyError(422, "You cannot invite yourself", "self_invite")
            if db.query(database.Account).filter_by(id=invitee).first() is None:
                raise PartyError(404, "Player not found", "player_not_found")
            existing_membership = _active_membership(db, invitee)
            if existing_membership is not None:
                if str(existing_membership.party_id) == party_id:
                    raise PartyError(409, "That player is already in this party", "already_member")
                raise PartyError(409, "That player is already in another party", "invitee_in_party")
            if len(_members(db, party_id)) >= int(party.max_members or MAX_PARTY_MEMBERS):
                raise PartyError(409, "That party is full", "party_full")

            row = (
                db.query(database.WorldPartyInvites)
                .filter_by(party_id=party_id, invitee_id=invitee)
                .first()
            )
            if row is not None and row.status == "pending":
                return _invite_payload(row, party, user_id), [invitee]
            if row is None:
                row = database.WorldPartyInvites(
                    invite_id=f"pinv_{uuid.uuid4().hex[:16]}",
                    party_id=party_id,
                    inviter_id=user_id,
                    invitee_id=invitee,
                    status="pending",
                )
                db.add(row)
            else:
                row.inviter_id = user_id
                row.status = "pending"
                row.responded_at = None
    except IntegrityError as error:
        raise PartyError(409, "Invitation could not be created", "invite_conflict") from error
    return _invite_payload(row, party, user_id), [invitee]


def _invite_payload(row: Any, party: Any, inviter_id: str) -> dict[str, Any]:
    return {
        "invite_id": str(row.invite_id),
        "party_id": str(row.party_id),
        "party_name": str(party.name or ""),
        "inviter_id": inviter_id,
        "invitee_id": str(row.invitee_id),
        "status": str(row.status),
        "created_at": _now_iso(row.created_at),
    }


def respond_invite(
    db: Session, user_id: str, invite_id: str, accept: bool
) -> tuple[dict[str, Any], list[str]]:
    pending_error: PartyError | None = None
    result: tuple[dict[str, Any], list[str]] | None = None
    try:
        with _db_transaction(db):
            # Acquire the party write lock before reading membership or
            # capacity, so concurrent acceptances serialize and see each
            # other's committed roster. The losing unique-key insert is
            # converted into a controlled 409 below.
            _lock_party_for_invite(db, invite_id, user_id)
            row = (
                db.query(database.WorldPartyInvites)
                .filter_by(invite_id=invite_id, invitee_id=user_id)
                .first()
            )
            if row is None:
                raise PartyError(404, "Invitation not found", "invite_not_found")
            db.refresh(row)
            if row.status != "pending":
                raise PartyError(409, "That invitation is no longer pending", "invite_not_pending")
            party = _party_or_404(db, str(row.party_id))
            if not accept:
                row.status = "declined"
                row.responded_at = datetime.now(timezone.utc)
                result = (
                    {"invite_id": str(row.invite_id), "status": "declined", "party": None},
                    [user_id],
                )
            elif party.status != "active":
                row.status = "cancelled"
                row.responded_at = datetime.now(timezone.utc)
                pending_error = PartyError(409, "That party is no longer active", "party_inactive")
            else:
                membership = _active_membership(db, user_id)
                if membership is not None:
                    if str(membership.party_id) == str(party.party_id):
                        row.status = "accepted"
                        row.responded_at = datetime.now(timezone.utc)
                        payload = _party_payload(db, party)
                        result = (
                            {"invite_id": str(row.invite_id), "status": "accepted", "party": payload},
                            _member_ids(db, party.party_id),
                        )
                    else:
                        pending_error = PartyError(409, "You are already in another party", "already_in_party")
                else:
                    members = _members(db, str(party.party_id))
                    if len(members) >= int(party.max_members or MAX_PARTY_MEMBERS):
                        row.status = "cancelled"
                        row.responded_at = datetime.now(timezone.utc)
                        pending_error = PartyError(409, "That party is full", "party_full")
                    else:
                        db.add(
                            database.WorldPartyMembers(
                                party_id=str(party.party_id),
                                user_id=user_id,
                                role="member",
                                travel_ready=False,
                                arrived=False,
                                joined_at=datetime.now(timezone.utc),
                            )
                        )
                        row.status = "accepted"
                        row.responded_at = datetime.now(timezone.utc)
                        other = (
                            db.query(database.WorldPartyInvites)
                            .filter_by(invitee_id=user_id, status="pending")
                            .filter(database.WorldPartyInvites.invite_id != row.invite_id)
                            .all()
                        )
                        for item in other:
                            item.status = "cancelled"
                        db.flush()
                        payload = _party_payload(db, party)
                        result = (
                            {"invite_id": str(row.invite_id), "status": "accepted", "party": payload},
                            _member_ids(db, party.party_id),
                        )
    except IntegrityError as error:
        raise PartyError(
            409, "Party membership changed concurrently; please retry", "membership_conflict"
        ) from error
    if pending_error is not None:
        raise pending_error
    assert result is not None
    return result


def leave_party(db: Session, user_id: str, party_id: str) -> tuple[dict[str, Any], list[str]]:
    with _db_transaction(db):
        _lock_party_row(db, party_id)
        party = _party_or_404(db, party_id)
        member = _member_or_404(db, party_id, user_id)
        notify_ids = _member_ids(db, party_id)
        db.delete(member)
        db.flush()
        remaining = _members(db, party_id)
        if not remaining:
            party.status = "disbanded"
            party.destination_id = None
            party.destination_kind = ""
            party.travel_id = None
            party.travel_state = "idle"
            pending = db.query(database.WorldPartyInvites).filter_by(party_id=party_id, status="pending").all()
            for item in pending:
                item.status = "cancelled"
            return {"left": True, "disbanded": True, "party": None}, notify_ids
        if str(party.leader_id) == user_id:
            new_leader = remaining[0]
            party.leader_id = str(new_leader.user_id)
            for item in remaining:
                item.role = "leader" if str(item.user_id) == str(new_leader.user_id) else "member"
        _refresh_travel(party, remaining)
    payload = _party_payload(db, party)
    return {"left": True, "disbanded": False, "party": payload}, notify_ids


def kick_member(
    db: Session, user_id: str, party_id: str, target_id: str
) -> tuple[dict[str, Any], list[str]]:
    with _db_transaction(db):
        _lock_party_row(db, party_id)
        party = _party_or_404(db, party_id)
        _leader_or_403(db, party, user_id)
        if target_id == user_id:
            raise PartyError(409, "Leaders should leave the party instead", "cannot_kick_leader")
        target = _member_or_404(db, party_id, target_id)
        notify_ids = _member_ids(db, party_id)
        db.delete(target)
        db.flush()
        _refresh_travel(party, _members(db, party_id))
    return {"kicked": target_id, "party": _party_payload(db, party)}, notify_ids


def promote_member(
    db: Session, user_id: str, party_id: str, target_id: str
) -> tuple[dict[str, Any], list[str]]:
    with _db_transaction(db):
        party = _party_or_404(db, party_id)
        _leader_or_403(db, party, user_id)
        _member_or_404(db, party_id, target_id)
        if target_id == user_id:
            return {"party": _party_payload(db, party)}, _member_ids(db, party_id)
        party.leader_id = target_id
        for member in _members(db, party_id):
            member.role = "leader" if str(member.user_id) == target_id else "member"
    return {"party": _party_payload(db, party)}, _member_ids(db, party_id)


def disband_party(db: Session, user_id: str, party_id: str) -> tuple[dict[str, Any], list[str]]:
    with _db_transaction(db):
        _lock_party_row(db, party_id)
        party = _party_or_404(db, party_id)
        _leader_or_403(db, party, user_id)
        notify_ids = _member_ids(db, party_id)
        db.query(database.WorldPartyMembers).filter_by(party_id=party_id).delete(synchronize_session=False)
        invites = db.query(database.WorldPartyInvites).filter_by(party_id=party_id, status="pending").all()
        for item in invites:
            item.status = "cancelled"
        party.status = "disbanded"
        party.destination_id = None
        party.destination_kind = ""
        party.travel_id = None
        party.travel_state = "idle"
    return {"disbanded": True, "party": None}, notify_ids


def propose_travel(
    db: Session,
    user_id: str,
    party_id: str,
    destination_id: str,
    destination_kind: str = "interior",
) -> tuple[dict[str, Any], list[str]]:
    destination, kind = _validate_travel_destination(destination_id, destination_kind, user_id)
    with _db_transaction(db):
        party = _party_or_404(db, party_id)
        if party.status != "active":
            raise PartyError(409, "That party is no longer active", "party_inactive")
        _leader_or_403(db, party, user_id)
        members = _members(db, party_id)
        for member in members:
            member.travel_ready = str(member.user_id) == user_id
            member.arrived = False
        party.destination_id = destination
        party.destination_kind = kind
        party.travel_id = f"ptrv_{uuid.uuid4().hex[:16]}"
        _refresh_travel(party, members)
    return _party_payload(db, party), _member_ids(db, party_id)


def set_travel_ready(
    db: Session, user_id: str, party_id: str, ready: bool = True, travel_id: str | None = None
) -> tuple[dict[str, Any], list[str]]:
    with _db_transaction(db):
        party = _party_or_404(db, party_id)
        member = _member_or_404(db, party_id, user_id)
        if not party.destination_id or not party.travel_id or party.travel_state == "idle":
            raise PartyError(409, "The party has no active travel plan", "no_active_travel")
        if travel_id and str(travel_id) != str(party.travel_id):
            raise PartyError(409, "That travel plan has been replaced", "stale_travel")
        if bool(member.arrived) and not ready:
            raise PartyError(409, "You have already arrived on this trip", "already_arrived")
        member.travel_ready = bool(ready)
        _refresh_travel(party, _members(db, party_id))
    return _party_payload(db, party), _member_ids(db, party_id)


def cancel_travel(db: Session, user_id: str, party_id: str) -> tuple[dict[str, Any], list[str]]:
    with _db_transaction(db):
        party = _party_or_404(db, party_id)
        _leader_or_403(db, party, user_id)
        members = _members(db, party_id)
        party.destination_id = None
        party.destination_kind = ""
        party.travel_id = None
        _refresh_travel(party, members)
    return _party_payload(db, party), _member_ids(db, party_id)


def _lock_party_travel(db: Session, party_id: str, destination_id: str, travel_id: str) -> None:
    """Lock the party row for the current transaction.

    The conditional UPDATE only matches while the party still carries this
    travel plan; on PostgreSQL it takes the row lock, on SQLite it takes the
    write lock and serializes concurrent writers.
    """
    result = db.execute(
        update(database.WorldParties)
        .where(
            database.WorldParties.party_id == party_id,
            database.WorldParties.destination_id == destination_id,
            database.WorldParties.travel_id == travel_id,
            database.WorldParties.status == "active",
        )
        .values(updated_at=func.now())
    )
    if int(getattr(result, "rowcount", 0) or 0) != 1:
        raise PartyError(409, "That travel plan has been replaced", "stale_travel")


def arrive_travel(
    db: Session, user_id: str, party_id: str, travel_id: str | None = None
) -> tuple[dict[str, Any], list[str]]:
    party = _party_or_404(db, party_id)
    member = _member_or_404(db, party_id, user_id)
    if not party.destination_id or not party.travel_id or party.travel_state == "idle":
        raise PartyError(409, "The party has no active travel plan", "no_active_travel")
    if not travel_id or str(travel_id) != str(party.travel_id):
        raise PartyError(409, "That travel plan has been replaced", "stale_travel")
    if bool(member.arrived):
        return {
            "arrived": True,
            "already": True,
            "party": _party_payload(db, party),
            "world_session": None,
        }, _member_ids(db, party_id)
    if party.travel_state == "gathering":
        raise PartyError(409, "Not every party member is ready yet", "party_not_ready")
    destination = str(party.destination_id)
    info = _destination_info(destination)
    kind = info.kind
    category = info.category
    used_travel_id = str(party.travel_id)

    with _db_transaction(db):
        # Re-lock the party row and revalidate the travel plan, so a plan
        # replaced or cancelled mid-arrival rejects the arrival.
        _lock_party_travel(db, party_id, destination, used_travel_id)
        party = _party_or_404(db, party_id)
        if str(party.travel_id or "") != used_travel_id or not party.destination_id:
            raise PartyError(409, "That travel plan has been replaced", "stale_travel")
        member = _member_or_404(db, party_id, user_id)
        already = bool(member.arrived)
        if not already:
            members = _members(db, party_id)
            if not all(bool(m.travel_ready) for m in members):
                raise PartyError(409, "Not every party member is ready yet", "party_not_ready")
            claimed = db.execute(
                update(database.WorldPartyMembers)
                .where(
                    database.WorldPartyMembers.user_id == user_id,
                    database.WorldPartyMembers.arrived.is_(False),
                )
                .values(arrived=True, travel_ready=True)
            )
            if int(getattr(claimed, "rowcount", 0) or 0) != 1:
                # Lost the claim race: the member is already arrived.
                member = (
                    db.query(database.WorldPartyMembers)
                    .filter_by(party_id=party_id, user_id=user_id)
                    .first()
                )
                if member is None:
                    raise PartyError(403, "You are not a member of that party", "not_member")
                already = bool(member.arrived)
        if already:
            # Idempotent: the arrival was already recorded by another request.
            payload = _party_payload(db, party)
            return {
                "arrived": True,
                "already": True,
                "party": payload,
                "world_session": None,
            }, _member_ids(db, party_id)

        # Claim the arrival exactly once (conditional update) and record the
        # world side effects in the same transaction: a failure rolls back
        # the whole arrival.
        world_session = world_sessions.record_entry(
            db,
            user_id,
            destination,
            idempotency_key=f"world_entry:{used_travel_id}:{user_id}",
            commit=False,
        )
        world_objects.record_destination_visit(db, user_id, destination, category=category, commit=False)
        world_sessions.advance_journey(
            db,
            user_id,
            "destination.entered",
            source_event=f"party:{used_travel_id}",
            context={"destinationId": destination, "destinationKind": kind},
            commit=False,
        )
        members = _members(db, party_id)
        for item in members:
            if str(item.user_id) == user_id:
                item.arrived = True
                item.travel_ready = True
        _refresh_travel(party, members)
        payload = _party_payload(db, party)
        notify_ids = _member_ids(db, party_id)

    return {
        "arrived": True,
        "already": False,
        "party": payload,
        "world_session": world_session,
    }, notify_ids


def settle_shared_activity_rewards(
    activity_id: str, kind: str, participant_ids: list[str]
) -> dict[str, Any]:
    """Grant one small group bonus per member when 2+ joined party members finish together."""
    participants = {str(uid) for uid in participant_ids if uid}
    if not activity_id or len(participants) < 2:
        return {"awarded": [], "party_id": None}
    db = database.get_db_session()
    try:
        memberships = (
            db.query(database.WorldPartyMembers)
            .filter(database.WorldPartyMembers.user_id.in_(participants))
            .all()
        )
        if not memberships:
            return {"awarded": [], "party_id": None}
        groups: dict[str, list[str]] = {}
        for row in memberships:
            groups.setdefault(str(row.party_id), []).append(str(row.user_id))
        eligible: list[tuple[str, list[str]]] = []
        for party_id, user_ids in groups.items():
            if len(set(user_ids)) < 2:
                continue
            party = db.query(database.WorldParties).filter_by(party_id=party_id).first()
            if party is None or party.status != "active":
                continue
            eligible.append((party_id, sorted(set(user_ids))))
        if not eligible:
            return {"awarded": [], "party_id": None}

        awarded: list[dict[str, Any]] = []
        for party_id, user_ids in eligible:
            for uid in user_ids:
                xp_key = f"party-activity:{activity_id}:{uid}"[:120]
                credit_key = f"party-credit:{activity_id}:{uid}"[:120]
                xp_result = progression_service.award_xp(
                    db,
                    uid,
                    "companion",
                    PARTY_XP_REWARD,
                    "party_activity_completed",
                    detail={"activity_id": activity_id, "activity_kind": kind, "party_id": party_id},
                    dedupe_key=xp_key,
                )
                credit_result = mall.apply_credit_delta(
                    db,
                    uid,
                    amount=PARTY_CREDIT_REWARD,
                    kind="party_bonus",
                    description=f"Party bonus: {kind} activity",
                    idempotency_key=credit_key,
                    details={"activity_id": activity_id, "party_id": party_id},
                )
                awarded.append(
                    {
                        "user_id": uid,
                        "party_id": party_id,
                        "xp": PARTY_XP_REWARD if not xp_result.get("replayed") else 0,
                        "credits": PARTY_CREDIT_REWARD if not credit_result.get("replayed") else 0,
                    }
                )
        db.commit()
        return {"awarded": awarded, "party_id": eligible[0][0]}
    finally:
        db.close()
