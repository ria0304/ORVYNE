"""Real-time world presence WebSocket extracted from main.py."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect

from .. import config, creation_studio, database
from ..auth import get_current_user, session_id_from_token, user_id_from_token
from ..gateway_helpers import _record_activity, _require_admin
from ..presence import core as presence
from ..presence import store as presence_store
from ..services import appearance_service
from ..world import parties as world_parties
from ..ws_security import ReplayGuard, SlidingWindowRateLimiter
from .social import _active_home_visit_session, _are_friends, _home_visit_allowed, _is_blocked, _is_muted

router = APIRouter()

logger = logging.getLogger(__name__)

# ── Real-time world presence ──────────────────────────────────────────────────

@router.get("/api/presence/status", tags=["meta"], summary="Presence transport and connection metrics (admin)")
def presence_status(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Aggregate presence health. No user identifiers or broker credentials are returned."""
    _require_admin(auth_user_id)
    hub = presence.get_presence_hub()
    bridge = getattr(request.app.state, "presence_bridge", None)
    return {
        "hub": hub.metrics(),
        "store": presence_store.presence_store_status(),
        "bridge_running": bridge is not None,
    }


SESSION_REVOCATION_CHECK_SECONDS = 0.5
WS_RECEIVE_TIMEOUT_SECONDS = max(10.0, float(os.getenv("ORVYNE_WS_RECEIVE_TIMEOUT_SECONDS", "120.0")))


async def _watch_session_revocation(websocket: WebSocket, session_id: str) -> None:
    """Close an idle socket as soon as its persistent session is revoked.

    The check runs on its own timer rather than inside the receive loop: a
    revoked session must not stay connected just because the client stops
    sending messages. The task is cancelled by the connection's finally block.
    """
    from ..session_manager import get_active_session

    while True:
        await asyncio.sleep(SESSION_REVOCATION_CHECK_SECONDS)
        sess_db = database.get_db_session()
        try:
            active = get_active_session(sess_db, session_id) is not None
        except Exception:
            logger.warning("Session revocation check failed", exc_info=True)
            continue
        finally:
            sess_db.close()
        if not active:
            with contextlib.suppress(Exception):
                await websocket.close(code=1008)
            return


def _server_presence_avatar(user_id: str) -> Dict[str, Any] | None:
    """The avatar other players see: resolved server-side from durable records.

    Presence never trusts the client-sent avatar — the canonical appearance
    resolver is the only source, exactly as for pets/companion visibility.
    Returns None on failure so the caller can fall back to the sanitized
    client payload rather than break the session.
    """
    db = database.get_db_session()
    try:
        raw = appearance_service.presence_avatar(db, user_id)
        return presence.sanitize_avatar(raw)
    except Exception:
        logger.warning("Failed to resolve server presence avatar for %s", user_id, exc_info=True)
        return None
    finally:
        db.close()


@router.websocket("/api/world/presence")
async def world_presence(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    scope: str | None = Query(default=None),
) -> None:
    """Share coarse avatar position/heading with users in the same public space.

    The browser cannot attach an Authorization header to a WebSocket handshake,
    so the ORVYNE JWT travels as the Sec-WebSocket-Protocol value (echoed on
    accept) and is validated exactly like an HTTP request. The legacy
    ``?token=`` query parameter is still accepted for non-browser clients.
    Only allowed public scopes (currently the mall) are shared:
    private homes never enter presence, so home data cannot leak to other users.
    """
    origin = (websocket.headers.get("origin") or "").strip().rstrip("/")
    if origin and origin not in config.CORS_ORIGINS:
        await websocket.close(code=1008)
        return
    header_protocols = [
        part.strip()
        for part in (websocket.headers.get("sec-websocket-protocol") or "").split(",")
        if part.strip()
    ]
    header_token = header_protocols[0] if header_protocols else None
    cookie_token = websocket.cookies.get(config.AUTH_COOKIE_NAME)
    user_id = None
    ws_session_id: str | None = None
    subprotocol_echo: str | None = None
    for candidate, from_header in ((header_token, True), (cookie_token, False), (token, False)):
        if not candidate:
            continue
        try:
            user_id = user_id_from_token(candidate)
            ws_session_id = session_id_from_token(candidate)
            subprotocol_echo = candidate if from_header else None
            break
        except HTTPException:
            continue
    if user_id is None:
        await websocket.close(code=1008)
        return
    safe_scope = presence.sanitize_scope(scope)
    if safe_scope is None:
        await websocket.close(code=1008)
        return

# Studio editing sessions are private to a creation's owner, editors and
    # viewers; a stranger is rejected before the handshake completes.
    if safe_scope.startswith("studio:"):
        access_db = database.get_db_session()
        try:
            row = creation_studio._creation_row(access_db, safe_scope[7:])
            allowed = creation_studio._role(access_db, row, user_id) is not None
        except creation_studio.StudioError:
            allowed = False
        finally:
            access_db.close()
        if not allowed:
            await websocket.close(code=1008)
            return
    elif safe_scope and safe_scope.startswith("home:"):
        # Home sessions require explicit permission checks
        home_id = safe_scope[5:]
        home_db = database.get_db_session()
        try:
            # Check: owner, collaborator, invited visitor or policy-allowed guest
            can_access = False
            # Owner always has access
            from ..permissions import user_can_access_home, user_is_owner
            can_access = user_is_owner(home_db, user_id, "home", home_id)
            if not can_access:
                # Collaborator or visitor with an explicit grant
                can_access = user_can_access_home(home_db, user_id, home_id)
            if not can_access and home_id != user_id:
                # Friends/public hosts (or an accepted invite) may join too.
                has_active = _active_home_visit_session(home_db, home_id, user_id) is not None
                can_access = _home_visit_allowed(home_db, home_id, user_id, has_accepted_invite=has_active)
            if not can_access:
                await websocket.close(code=1008)
                return
        finally:
            home_db.close()

    db = database.get_db_session()
    companion_shared = True
    my_pets: list[Dict[str, Any]] = []
    server_avatar: Dict[str, Any] | None = None
    try:
        try:
            server_avatar = presence.sanitize_avatar(appearance_service.presence_avatar(db, user_id))
        except Exception:
            logger.warning("Failed to resolve server presence avatar for %s", user_id, exc_info=True)
            server_avatar = None
        account = db.query(database.Account).filter_by(id=user_id).first()
        pet_rows = db.query(database.Pets).filter_by(user_id=user_id).order_by(database.Pets.id.asc()).limit(2).all()
        my_pets = [
            {"species": row.species, "name": row.name, "coat_color": row.coat_color, "accessory": row.accessory}
            for row in pet_rows
        ]
        display_name = ((account.full_name if account else "") or "").strip()
        companion = db.query(database.LunaCompanion).filter_by(user_id=user_id).first()
        if companion is not None:
            companion_shared = bool(companion.share_in_presence)
        if safe_scope.startswith("home:"):
            host_user_id = safe_scope[5:]
            if host_user_id != user_id:
                if _is_blocked(db, user_id, host_user_id) or _is_blocked(db, host_user_id, user_id):
                    await websocket.close(code=1008)
                    return
                has_active = _active_home_visit_session(db, host_user_id, user_id) is not None
                if not _home_visit_allowed(db, host_user_id, user_id, has_accepted_invite=has_active):
                    await websocket.close(code=1008)
                    return
    finally:
        db.close()

    await websocket.accept(subprotocol=subprotocol_echo)
    hub = presence.get_presence_hub()
    try:
        self_payload, others = await hub.join(
            user_id, websocket, display_name=display_name, scope=safe_scope
        )
    except RuntimeError:
        await websocket.close(code=1013)
        return
    except Exception as e:
        logger.error("Presence join failed: %s", e, exc_info=True)
        await websocket.close(code=1011)
        return

    # Remote Luna/pet state is server-enriched: pets come from the owner's rows,
    # never from the client payload. The avatar is likewise server-resolved
    # (and overrides any resumed client-asserted session avatar).
    await hub.set_pets(user_id, my_pets)
    self_payload["pets"] = my_pets
    if server_avatar is not None:
        await hub.set_avatar(user_id, server_avatar)
        self_payload["avatar"] = server_avatar
    last_client_avatar_sig: str | None = None
    last_chat_at = 0.0
    last_emote_at = 0.0
    last_update_at = 0.0

    # Add friend information to welcome payloads. The pre-accept session was
    # already closed, so use a short-lived session here instead of reusing it
    # (reusing a closed Session leaks a pooled connection).
    friend_db = database.get_db_session()
    try:
        self_payload_with_friend = {**self_payload, "is_friend": _are_friends(friend_db, user_id, user_id)}
        others_with_friend = [
            {**player, "is_friend": _are_friends(friend_db, user_id, player["user_id"])} for player in others
        ]
    finally:
        friend_db.close()

    try:
        await websocket.send_json({
            "type": "welcome",
            "self": self_payload_with_friend,
            "players": others_with_friend,
            "activities": hub.activities_in_scope(safe_scope),
        })
        await hub.publish({"type": "join", "player": self_payload}, exclude=user_id, scope=safe_scope, kind="join")
    except Exception as e:
        logger.error("Presence welcome/broadcast failed: %s", e, exc_info=True)
        with contextlib.suppress(Exception):
            await hub.leave(user_id, websocket)
        await websocket.close(code=1011)
        return

    # Message validation, replay protection and rate limiting.
    rate_limiter = SlidingWindowRateLimiter(max_per_second=10)
    replay_guard = ReplayGuard()
    # Revocation propagation runs independently of client traffic, so an idle
    # socket is closed too (not only when its next message arrives).
    session_watch: asyncio.Task | None = None
    if ws_session_id:
        session_watch = asyncio.create_task(_watch_session_revocation(websocket, ws_session_id))

    try:
        while True:
            try:
                text = await asyncio.wait_for(websocket.receive_text(), timeout=WS_RECEIVE_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                logger.info("Closing idle WS connection for %s in scope %s", user_id, safe_scope)
                with contextlib.suppress(Exception):
                    await websocket.close(code=1000)
                return
            # Message size limit
            if len(text) > 8192:
                logger.warning("Oversized WS message from %s", user_id)
                await websocket.close(code=1009)
                return
            message = presence.parse_client_message(text)
            if not message:
                continue
            # Message type allowlist
            known_types = {
                "ping", "pong", "chat", "emote", "studio", "object",
                "activity_start", "activity_join", "activity_leave", "activity_finish",
                "update",
            }
            kind = message.get("type")
            if kind not in known_types:
                logger.warning("Unknown WS message type %s from %s in scope %s", kind, user_id, safe_scope)
                continue
            # Replay protection (message identity + scoped, bounded memory)
            acceptable, reason = replay_guard.check(message, safe_scope, user_id)
            if not acceptable:
                logger.debug("WS %s rejected for %s in %s", reason, user_id, safe_scope)
                continue
            # True sliding-window rate limit per (user, scope)
            if not rate_limiter.allow(safe_scope, user_id):
                logger.warning("Rate limit exceeded for %s in scope %s", user_id, safe_scope)
                continue

            if safe_scope.startswith("home:"):
                host_user_id = safe_scope[5:]
                if host_user_id != user_id:
                    # Home session: check permissions and active visit status
                    home_db = database.get_db_session()
                    try:
                        from ..permissions import user_can_access_home, user_is_owner
                        has_active = _active_home_visit_session(home_db, host_user_id, user_id) is not None
                        if user_is_owner(home_db, user_id, "home", host_user_id):
                            allowed = True  # Owner can always send
                        elif user_can_access_home(home_db, user_id, host_user_id):
                            allowed = True  # Collaborator/visitor with an explicit grant
                        else:
                            prof = home_db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
                            policy = (prof.home_visit_policy if prof else "friends") or "friends"
                            if policy == "invite":
                                allowed = has_active
                            else:
                                allowed = _home_visit_allowed(home_db, host_user_id, user_id, has_accepted_invite=has_active)
                        if not allowed:
                            await websocket.close(code=1008)
                            return
                    finally:
                        home_db.close()
            if kind == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if kind == "chat":
                if time.time() - last_chat_at < 0.5:
                    continue
                last_chat_at = time.time()
                chat_text = presence.sanitize_chat(message.get("text"))
                if chat_text is not None:
                    # Deliver chat message with block/mute checks
                    chat_msg = {"type": "chat", "user_id": user_id, "display_name": display_name or "Neighbour", "text": chat_text, "at": time.time()}
                    recipients = await hub.recipients(scope=safe_scope)
                    dead: list[str] = []
                    for rid, _ws in recipients:
                        db2 = database.get_db_session()
                        try:
                            if _is_blocked(db2, rid, user_id) or _is_muted(db2, rid, user_id, "chat"):
                                continue
                        finally:
                            db2.close()
                    for rid in dead:
                        removed_d, ds, _ = await hub.leave(rid)
                        if removed_d and ds is not None:
                            await hub.broadcast({"type": "leave", "user_id": rid}, scope=ds)
                    await hub.publish(chat_msg, scope=safe_scope, kind="chat")
                continue
            if kind == "emote":
                if time.time() - last_emote_at < 0.3:
                    continue
                last_emote_at = time.time()
                emote = presence.sanitize_emote(message.get("emote"))
                if emote is not None:
                    emote_msg = {"type": "emote", "user_id": user_id, "display_name": display_name or "Neighbour", "emote": emote, "at": time.time()}
                    recipients = await hub.recipients(scope=safe_scope)
                    dead_emote: list[str] = []
                    for rid, _ws in recipients:
                        db2 = database.get_db_session()
                        try:
                            if _is_blocked(db2, rid, user_id) or _is_muted(db2, rid, user_id, "chat"):
                                continue
                        finally:
                            db2.close()
                    for rid in dead_emote:
                        removed_d, ds, _ = await hub.leave(rid)
                        if removed_d and ds is not None:
                            await hub.broadcast({"type": "leave", "user_id": rid}, scope=ds)
                    await hub.publish(emote_msg, scope=safe_scope, kind="emote")
                continue
            if kind == "studio":
                payload = presence.sanitize_studio_message(message)
                if payload is not None:
                    # Check studio access permission
                    if safe_scope.startswith("studio:"):
                        access_db = database.get_db_session()
                        try:
                            row = creation_studio._creation_row(access_db, safe_scope[7:])
                            allowed = creation_studio._role(access_db, row, user_id) is not None
                        except creation_studio.StudioError:
                            allowed = False
                        finally:
                            access_db.close()
                        if not allowed:
                            continue
                    await hub.publish(
                        {"type": "studio", **payload, "user_id": user_id, "at": time.time()},
                        exclude=user_id, scope=safe_scope, kind="studio",
                    )
                continue
            if kind == "object":
                update = presence.sanitize_object_update(message)
                if update is not None:
                    # Validate object update has transformation data
                    if "position" not in update and "rotation" not in update and "scale" not in update:
                        logger.warning("Object update missing transformation data from %s", user_id)
                        continue
                    await hub.publish(
                        {"type": "object", **update, "user_id": user_id, "at": time.time()},
                        exclude=user_id, scope=safe_scope, kind="object",
                    )
                continue
            if kind == "activity_start":
                payload, error = await hub.start_activity(user_id, message.get("activity") or "", safe_scope)
                if payload is not None:
                    _activity_msg = {"type": "activity", "event": "started", "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                elif error and error not in ("invalid_kind", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "start", "error": error})
                continue
            if kind == "activity_join":
                payload, error = await hub.join_activity(user_id, message.get("activity_id") or "")
                if payload is not None:
                    event = "started" if (payload.get("state") == "active" and payload.get("started_at")) else "joined"
                    _activity_msg = {"type": "activity", "event": event, "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                elif error and error not in ("invalid_activity", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "join", "error": error})
                continue
            if kind == "activity_leave":
                payload, error = await hub.leave_activity(user_id, message.get("activity_id") or "")
                if payload is not None:
                    _activity_msg = {"type": "activity", "event": error or "left", "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                elif error and error not in ("invalid_activity", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "leave", "error": error})
                continue
            if kind == "activity_finish":
                payload, error, newly_completed = await hub.finish_activity(user_id, message.get("activity_id") or "")
                if payload is not None:
                    _activity_msg = {"type": "activity", "event": "completed", "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                    participant_ids = [
                        str(p.get("user_id") or "")
                        for p in payload.get("participants", [])
                        if isinstance(p, dict) and p.get("user_id")
                    ]
                    if newly_completed:
                        for participant_id in participant_ids:
                            _record_activity(
                                participant_id,
                                "shared_activity_completed",
                                {
                                    "activity_id": payload.get("activity_id"),
                                    "kind": payload.get("kind"),
                                    "participants": participant_ids,
                                },
                                dedupe_key=f"shared-{payload.get('activity_id')}-{participant_id}",
                            )
                        try:
                            world_parties.settle_shared_activity_rewards(
                                str(payload.get("activity_id") or ""),
                                str(payload.get("kind") or ""),
                                participant_ids,
                            )
                        except Exception:
                            logger.warning("Party group reward settlement failed", exc_info=True)
                elif error and error not in ("invalid_activity", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "finish", "error": error})
                continue
            if kind != "update":
                continue
            # Flood guard: legitimate clients report at ~150 ms cadence;
            # faster than 20 ms per socket is dropped (first frame passes).
            if time.time() - last_update_at < 0.02:
                continue
            last_update_at = time.time()
            if not companion_shared:
                # The owner's saved privacy setting decides what leaves the server.
                message = {key: value for key, value in message.items() if key != "companion"}
            # Remote avatar is server-resolved: ignore the client-sent avatar.
            # Recompute only when the client avatar payload changes (an outfit
            # or profile save), not on bare movement updates.
            client_avatar_sig = (
                json.dumps(message.get("avatar"), sort_keys=True, default=str)
                if "avatar" in message else None
            )
            if client_avatar_sig is not None and client_avatar_sig != last_client_avatar_sig:
                last_client_avatar_sig = client_avatar_sig
                refreshed = _server_presence_avatar(user_id)
                if refreshed is not None:
                    server_avatar = refreshed
            if server_avatar is not None:
                message = {**message, "avatar": server_avatar}
            player = await hub.update(user_id, message)
            if player is not None:
                friend_db = database.get_db_session()
                try:
                    is_friend = _are_friends(friend_db, user_id, player["user_id"])
                finally:
                    friend_db.close()
                player_with_friend = {**player, "is_friend": is_friend}
                await hub.publish(
                    {"type": "update", "player": player_with_friend}, exclude=user_id, scope=safe_scope, kind="update"
                )
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("world presence socket closed unexpectedly", exc_info=True)
    finally:
        if session_watch is not None:
            session_watch.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await session_watch
        # Clean up per-connection rate/replay tracking state.
        rate_limiter.drop(safe_scope, user_id)
        replay_guard.drop_scope(safe_scope, user_id)
        activity_updates = await hub.detach_user_activities(user_id)
        for activity_scope, activity_payload, activity_event in activity_updates:
            _activity_msg = {"type": "activity", "event": activity_event, "activity": activity_payload}
            await hub.broadcast(_activity_msg, scope=activity_scope)
            await hub.publish_event("activity", activity_scope, _activity_msg)
        removed, left_scope, shared_closed = await hub.leave(user_id, websocket)
        if removed and left_scope is not None:
            await hub.broadcast({"type": "leave", "user_id": user_id}, scope=left_scope)
            if shared_closed:
                await hub.publish_event("leave", left_scope, {"type": "leave", "user_id": user_id})


