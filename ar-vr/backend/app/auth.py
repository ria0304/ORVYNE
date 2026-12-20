"""ORVYNE single sign-on.

One login for the whole platform. The user registers / signs in here once;
the gateway then links that account to the user's account inside each
downstream project so nothing else ever asks for a password:

* WYA    - the gateway registers/logs in to WYA with the same email + password
           at ORVYNE sign-in time and stores the resulting WYA JWT.
* TryOn  - TryOn has guest identities only (X-User-Id); the gateway creates one
           and stores its id.
* BATISSE / VELARIS have no per-user accounts; the gateway scopes their data
           through the ORVYNE user id.

Passwords are never stored in plain text and are never persisted for
downstream use: they are forwarded once, during the request that supplied them.
Link status is always reported honestly (linked / unavailable / failed).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import httpx
import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..app import config, database
from .permissions import AuditEvent, log_audit_event
from .rate_limiter import limiter
from .services.tryon_service import get_tryon_service
from .services.wya_service import get_wya_service

logger = logging.getLogger(__name__)

TOKEN_TTL_SECONDS = int(os.getenv("ORVYNE_TOKEN_TTL_SECONDS", str(12 * 3600)))
TOKEN_ISSUER = os.getenv("ORVYNE_TOKEN_ISSUER", "orvyne")
TOKEN_AUDIENCE = os.getenv("ORVYNE_TOKEN_AUDIENCE", "orvyne-gateway")
WYA_TOKEN_FALLBACK_TTL_SECONDS = int(os.getenv("WYA_TOKEN_FALLBACK_TTL_SECONDS", str(3600)))
WYA_TOKEN_SKEW_SECONDS = 30
_PBKDF2_ITERATIONS = 260_000
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login", auto_error=False)
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}



# ── Passwords ─────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        logger.warning("unexpected error in %s", "verify_password", exc_info=True)
        return False


# A real hash to compare against when the email is unknown, so "no such user"
# and "wrong password" take the same time.
_DUMMY_HASH = hash_password("orvyne-timing-equaliser")

# Per-account sign-in protection. IP rate limits stop one source; this stops an
# attacker spread across many addresses from guessing one account's password.
LOGIN_MAX_FAILURES = 5
LOGIN_FAILURE_WINDOW = timedelta(minutes=15)
LOGIN_LOCKOUT_DURATION = timedelta(minutes=15)


# ── Tokens ────────────────────────────────────────────────────────────────────

def create_access_token(user_id: str, token_version: int = 0, *, jti: str | None = None,
                        session_id: str | None = None) -> str:
    now = int(time.time())
    payload: Dict[str, Any] = {
        "sub": user_id,
        "iat": now,
        "exp": now + TOKEN_TTL_SECONDS,
        "iss": TOKEN_ISSUER,
        "aud": TOKEN_AUDIENCE,
        "tv": int(token_version),
        "jti": jti or uuid.uuid4().hex,
    }
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, config.INTEGRATION_JWT_SECRET, algorithm="HS256")


def create_refresh_token(user_id: str, session_id: str, token_version: int) -> str:
    """Create a refresh token bound to a specific session (never an access token).

    The token carries a distinct token-use marker so an access token can never
    be accepted as a refresh token and vice versa.
    """
    now = int(time.time())
    return jwt.encode(
        {
            "sub": user_id,
            "sid": session_id,
            "iat": now,
            "exp": now + 30 * 24 * 3600,
            "iss": TOKEN_ISSUER,
            "aud": TOKEN_AUDIENCE,
            "tv": int(token_version),
            "typ": "refresh",
            "jti": uuid.uuid4().hex,
        },
        config.INTEGRATION_JWT_SECRET,
        algorithm="HS256",
    )


def _credentials_error() -> HTTPException:
    return HTTPException(status_code=401, detail="Invalid or missing credentials")


def user_id_from_token(token: str) -> str:
    """Validate an ORVYNE JWT and resolve it to a real, active account.

    Shared by HTTP dependencies and the world-presence WebSocket (which receives
    its token as a query parameter because browsers cannot set WS auth headers).
    """
    try:
        payload = jwt.decode(
            token,
            config.INTEGRATION_JWT_SECRET,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"], "verify_aud": False},
        )
    except jwt.ExpiredSignatureError as __exc_1:
        raise HTTPException(status_code=401, detail="Token expired") from __exc_1
    except jwt.PyJWTError as __exc_2:
        raise _credentials_error() from __exc_2

    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id.strip():
        raise _credentials_error()
    if "iss" in payload and payload.get("iss") != TOKEN_ISSUER:
        raise _credentials_error()
    audience = payload.get("aud")
    if audience is not None:
        audiences = {audience} if isinstance(audience, str) else set(audience or [])
        if TOKEN_AUDIENCE not in audiences:
            raise _credentials_error()
    token_version = payload.get("tv", 0)
    if isinstance(token_version, bool) or not isinstance(token_version, int) or token_version < 0:
        raise _credentials_error()

    # Access tokens must never be accepted as refresh tokens.
    if payload.get("typ") == "refresh":
        raise _credentials_error()

    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(id=user_id).first()
        if acct is None or not acct.is_active or int(acct.token_version or 0) != token_version:
            raise _credentials_error()

        # Every modern access token carries a session id (sid) and jti. Verify
        # the persistent session exists, is active/unexpired and that this
        # exact token jti is the one currently bound to it. A token whose jti
        # no longer matches (rotated out or session revoked) is rejected.
        sid = payload.get("sid")
        jti = payload.get("jti")
        if sid is not None:
            from .session_manager import get_active_session

            session = get_active_session(db, sid)
            if session is None or session.user_id != user_id:
                raise _credentials_error()
            if session.token_version != token_version:
                raise _credentials_error()
            if isinstance(jti, str) and jti:
                if not session.access_jti or not hmac.compare_digest(str(session.access_jti), jti):
                    raise _credentials_error()
    finally:
        db.close()
    return user_id


def session_id_from_token(token: str) -> str | None:
    """Extract the session id (sid) claim from a token without full validation.

    Only used by the WebSocket layer to bind a connection to its persistent
    session for revocation propagation. The token itself is already validated
    by user_id_from_token() before this is called.
    """
    try:
        payload = jwt.decode(token, options={"verify_signature": False})
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
    sid = payload.get("sid")
    return sid if isinstance(sid, str) and sid.strip() else None


def _wants_cookie_session(request: Request) -> bool:
    return request.headers.get("X-ORVYNE-SESSION", "").strip().lower() == "cookie"


def _set_auth_cookie(response: Response, token: str) -> None:
    kwargs: Dict[str, Any] = {
        "key": config.AUTH_COOKIE_NAME,
        "value": token,
        "max_age": TOKEN_TTL_SECONDS,
        "path": "/",
        "httponly": True,
        "secure": config.AUTH_COOKIE_SECURE,
        "samesite": config.AUTH_COOKIE_SAMESITE,
    }
    if config.AUTH_COOKIE_DOMAIN:
        kwargs["domain"] = config.AUTH_COOKIE_DOMAIN
    response.set_cookie(**kwargs)


def _clear_auth_cookie(response: Response) -> None:
    kwargs: Dict[str, Any] = {
        "key": config.AUTH_COOKIE_NAME,
        "path": "/",
        "secure": config.AUTH_COOKIE_SECURE,
        "httponly": True,
        "samesite": config.AUTH_COOKIE_SAMESITE,
    }
    if config.AUTH_COOKIE_DOMAIN:
        kwargs["domain"] = config.AUTH_COOKIE_DOMAIN
    response.delete_cookie(**kwargs)


def get_current_user(
    request: Request,
    token: Optional[str] = Depends(oauth2_scheme),
) -> str:
    """Validate a Bearer token or the httpOnly session cookie.

    Cookie-authenticated state-changing requests also require the custom CSRF
    header so cross-site form posts cannot act with the browser session.
    """
    if token:
        return user_id_from_token(token)
    cookie_token = request.cookies.get(config.AUTH_COOKIE_NAME)
    if not cookie_token:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if request.method.upper() in _UNSAFE_METHODS:
        if request.headers.get("X-ORVYNE-CSRF", "").strip() != "1":
            raise HTTPException(status_code=403, detail="CSRF validation failed")
        origin = (request.headers.get("origin") or "").strip().rstrip("/")
        if origin and origin not in config.CORS_ORIGINS:
            raise HTTPException(status_code=403, detail="Origin not allowed")
    return user_id_from_token(cookie_token)


# ── Downstream links ──────────────────────────────────────────────────────────

def _get_link(db, user_id: str, service: str):
    return db.query(database.DownstreamLink).filter_by(user_id=user_id, service=service).first()


def _upsert_link(db, user_id: str, service: str, **fields: Any) -> None:
    link = _get_link(db, user_id, service)
    if link is None:
        link = database.DownstreamLink(user_id=user_id, service=service)
        db.add(link)
    for key, value in fields.items():
        setattr(link, key, value)
    db.commit()


def _token_expiry(token: str) -> datetime:
    """Conservative expiry for a WYA JWT; missing/invalid exp gets a bounded TTL."""
    fallback = datetime.now(timezone.utc) + timedelta(seconds=WYA_TOKEN_FALLBACK_TTL_SECONDS)
    try:
        exp = jwt.decode(token, options={"verify_signature": False}).get("exp")
        if isinstance(exp, bool) or not isinstance(exp, (int, float)):
            return fallback
        return datetime.fromtimestamp(exp, tz=timezone.utc)
    except Exception:
        logger.warning("unexpected error in %s", "_token_expiry", exc_info=True)
        return fallback


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _wya_token_valid(link) -> bool:
    if link is None or not link.token:
        return False
    expires = _as_utc(link.token_expires_at)
    if expires is None:
        return False
    return expires > datetime.now(timezone.utc) + timedelta(seconds=WYA_TOKEN_SKEW_SECONDS)


def _classify(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return "rate_limited" if exc.response.status_code == 429 else "failed"
    if isinstance(exc, (httpx.TransportError, httpx.TimeoutException)):
        return "unavailable"
    return "failed"


async def _link_wya_background(user_id: str, email: str, password: str, full_name: str) -> None:
    """Background-safe WYA linking: creates its own DB session."""
    from ..app import database
    db = database.get_db_session()
    try:
        await _link_wya_inner(db, user_id, email, password, full_name)
    finally:
        db.close()


async def _link_wya_inner(db: Session, user_id: str, email: str, password: str, full_name: str) -> str:
    """Core WYA linking logic with a passed DB session."""
    svc = get_wya_service()
    try:
        try:
            data = await svc.login({"email": email, "password": password})
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 401:
                raise
            # No WYA account with these credentials yet: create it.
            data = await svc.register({"email": email, "password": password, "full_name": full_name or email})
        token = data.get("access_token")
        if not token:
            return "failed"
        _upsert_link(
            db, user_id, "wya",
            token=token,
            token_expires_at=_token_expiry(token),
            external_user_id=(data.get("user") or {}).get("user_id"),
        )
        return "linked"
    except Exception as e:
        logger.warning("WYA link failed for %s: %s", user_id, e, exc_info=True)
        return _classify(e)


async def link_wya(db: Session, user_id: str, email: str, password: str, full_name: str) -> str:
    """Ensure a WYA identity exists for this user (public alias of the inner linker)."""
    return await _link_wya_inner(db, user_id, email, password, full_name)


async def link_tryon_background(user_id: str) -> None:
    """Background-safe TryOn linking: creates its own DB session."""
    from ..app import database
    db = database.get_db_session()
    try:
        await _link_tryon_inner(db, user_id)
    finally:
        db.close()


async def _link_tryon_inner(db: Session, user_id: str) -> str:
    """Core TryOn linking logic with a passed DB session."""
    link = _get_link(db, user_id, "tryon")
    if link and link.external_user_id:
        return "linked"
    try:
        data = await get_tryon_service().create_user()
        tryon_id = data.get("id")
        if not tryon_id:
            return "failed"
        _upsert_link(db, user_id, "tryon", external_user_id=tryon_id)
        return "linked"
    except Exception as e:
        logger.warning("TryOn link failed for %s: %s", user_id, e, exc_info=True)
        return _classify(e)


async def link_tryon(db, user_id: str, force: bool = False) -> str:
    """Ensure a TryOn guest identity exists for this user."""
    link = _get_link(db, user_id, "tryon")
    if link and link.external_user_id and not force:
        return "linked"
    try:
        data = await get_tryon_service().create_user()
        tryon_id = data.get("id")
        if not tryon_id:
            return "failed"
        _upsert_link(db, user_id, "tryon", external_user_id=tryon_id)
        return "linked"
    except Exception as e:
        logger.warning("TryOn link failed for %s: %s", user_id, e, exc_info=True)
        return _classify(e)


def get_wya_token(user_id: str) -> str:
    """Stored WYA JWT for the signed-in ORVYNE user, or a clear 424."""
    db = database.get_db_session()
    try:
        link = _get_link(db, user_id, "wya")
        if not _wya_token_valid(link):
            raise HTTPException(
                status_code=424,
                detail="Your WYA account is not linked or its session expired. Sign in to ORVYNE again (WYA must be running).",
            )
        return link.token
    finally:
        db.close()


def clear_wya_token(user_id: str) -> None:
    db = database.get_db_session()
    try:
        link = _get_link(db, user_id, "wya")
        if link:
            link.token = None
            link.token_expires_at = None
            db.commit()
    finally:
        db.close()


def revoke_all_user_sessions(user_id: str) -> None:
    """Revoke all active sessions for a user (logout from all devices).

    Increments the account's token_version so any JWT issued before the
    revocation is immediately rejected. This is the backend-equivalent of
    clearing every device's session cookie. Also clears the stored session_ids.
    """
    db = database.get_db_session()
    try:
        from .session_manager import revoke_all_sessions

        revoke_all_sessions(db, user_id)
        acct = db.query(database.Account).filter_by(id=user_id).first()
        if acct is not None:
            acct.token_version = int(acct.token_version or 0) + 1
            acct.session_ids = {}
            db.commit()
    finally:
        db.close()


def revoke_user_session(db: Session, user_id: str, session_id: str) -> None:
    """Revoke a specific user session via the authoritative session store."""
    from .session_manager import revoke_session

    revoke_session(db, user_id, session_id)


def _issue_session_tokens(db, user_id: str, token_version: int, device_info: dict[str, Any] | None = None):
    """Create a persistent session and bind access+refresh tokens to it.

    Returns (access_token, refresh_token, session_id). The refresh token raw
    value is returned to the caller; only its hash is persisted.
    """
    from .session_manager import bind_access_token, bind_refresh_token, create_session

    session = create_session(db, user_id, token_version=token_version, device_info=device_info)
    access_token = create_access_token(user_id, token_version, jti=uuid.uuid4().hex,
                                       session_id=session.session_id)
    refresh_token = create_refresh_token(user_id, session.session_id, token_version)
    payload = jwt.decode(access_token, options={"verify_signature": False})
    bind_access_token(db, session.session_id, payload.get("jti"))
    bind_refresh_token(db, session.session_id, refresh_token)
    return access_token, refresh_token, session.session_id


def _device_info_from_request(request: Request) -> dict[str, Any]:
    return {
        "user_agent": (request.headers.get("user-agent") or "")[:300],
        "ip": (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()[:64],
    }


async def get_tryon_user_id(user_id: str, force_new: bool = False) -> str:
    """TryOn guest id for this user, creating the guest identity if needed."""
    db = database.get_db_session()
    try:
        status = await link_tryon(db, user_id, force=force_new)
        if status != "linked":
            raise HTTPException(status_code=503 if status == "unavailable" else 502,
                                detail=f"TryOn account could not be linked ({status})")
        return _get_link(db, user_id, "tryon").external_user_id
    finally:
        db.close()


# ── Schemas ───────────────────────────────────────────────────────────────────

class RegisterBody(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=255)
    avatar_image: str = Field(default="", description="Base64 data URL of full-body photo for 3D avatar")


class LoginBody(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=1, max_length=128)
    avatar_image: str = Field(default="", description="Base64 data URL of full-body photo for 3D avatar (optional on login)")


class AccountDeleteBody(BaseModel):
    """Explicit confirmation so a stray request can never erase an account."""
    confirm: str = Field(max_length=16)


def _public_user(acct) -> Dict[str, Any]:
    return {"id": acct.id, "email": acct.email, "full_name": acct.full_name}


def _services_status(db, user_id: str) -> Dict[str, str]:
    wya = _get_link(db, user_id, "wya")
    tryon = _get_link(db, user_id, "tryon")
    return {
        "wya": "linked" if _wya_token_valid(wya) else "not_linked",
        "tryon": "linked" if tryon and tryon.external_user_id else "not_linked",
    }


# ── Routes ────────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", status_code=201, summary="Create the ORVYNE account (the only sign-up)")
@limiter.limit("100/minute")
async def register(
    request: Request,
    response: Response,
    body: RegisterBody,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    email = body.email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="A valid email address is required")
    avatar_image = body.avatar_image.strip() if body.avatar_image else ""
    db = database.get_db_session()
    try:
        if db.query(database.Account).filter_by(email=email).first():
            raise HTTPException(status_code=409, detail="An account with this email already exists")
        # The username is public (profiles, friend discovery); never reuse the
        # private email as the handle.
        base = "".join(ch for ch in body.full_name.strip().lower().replace(" ", "_") if ch.isalnum() or ch in "_-")
        handle = f"{base[:24] or 'user'}_{uuid.uuid4().hex[:6]}"
        acct = database.Account(
            id=uuid.uuid4().hex,
            email=email,
            full_name=body.full_name.strip(),
            username=handle,
            password_hash=hash_password(body.password),
        )
        db.add(acct)
        try:
            db.commit()
        except Exception:
            logger.warning("unexpected error in %s", "register", exc_info=True)
            db.rollback()
            acct.username = f"user_{uuid.uuid4().hex}"
            db.add(acct)
            db.commit()
        # Generate avatar spec from full-body photo if provided
        avatar_spec: Dict[str, Any] = {}
        if avatar_image:
            try:
                from .avatar import generation as avatar_generation
                avatar_spec = avatar_generation.generate_avatar_spec(avatar_image, seed=acct.id)
                # Store avatar spec fingerprint for cross-service consistency
                acct.avatar_fingerprint = avatar_spec.get("fingerprint", "")
                db.commit()
            except Exception as e:
                logger.warning("Avatar generation failed during register for %s: %s", acct.id, e, exc_info=True)
        # Anchor the server game clock at registration so per-day rewards
        # derive their day server-side from the very first session.
        try:
            from .game import clock as game_clock

            game_clock.anchor_clock(db, acct.id)
            db.commit()
        except Exception as e:
            db.rollback()
            logger.warning("Game clock anchor failed during register for %s: %s", acct.id, e, exc_info=True)
        # Link downstream services (WYA, TryOn) in the background so registration
        # completes immediately. These may take time if the services are cold-started.
        background_tasks.add_task(_link_wya_background, acct.id, email, body.password, acct.full_name)
        background_tasks.add_task(link_tryon_background, acct.id)
        linked = {
            "wya": "linking",
            "tryon": "linking",
        }
        access_token, refresh_token, session_id = _issue_session_tokens(
            db, acct.id, acct.token_version, _device_info_from_request(request)
        )
        payload: Dict[str, Any] = {
            "user": _public_user(acct), "services": linked, "avatar_spec": avatar_spec,
            "session_id": session_id,
        }
        if _wants_cookie_session(request):
            # Browser session: the JWT lives only in the httpOnly cookie, never
            # in the JSON body where an XSS bug could read it.
            _set_auth_cookie(response, access_token)
        else:
            payload["access_token"] = access_token
            payload["refresh_token"] = refresh_token
            payload["token_type"] = "bearer"  # noqa: S105  (OAuth token type, not a password)
        return payload
    finally:
        db.close()


@router.post("/login", summary="Sign in once; downstream projects are linked automatically")
@limiter.limit("20/minute")
async def login(request: Request, response: Response, body: LoginBody) -> Dict[str, Any]:
    email = body.email.strip().lower()
    avatar_image = body.avatar_image.strip() if body.avatar_image else ""
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(email=email).first()
        now = datetime.now(timezone.utc)
        if acct is not None and acct.locked_until is not None:
            locked_until = _as_utc(acct.locked_until)
            if locked_until is not None and locked_until > now:
                retry_after = max(1, int((locked_until - now).total_seconds()))
                raise HTTPException(
                    status_code=429,
                    detail="Too many failed sign-in attempts. Try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            # The lockout has expired: start a fresh window.
            acct.locked_until = None
            acct.failed_login_attempts = 0
            acct.last_failed_login_at = None
        ok = verify_password(body.password, acct.password_hash if acct else _DUMMY_HASH)
        if not acct or not ok:
            if acct is not None:
                last_failed = _as_utc(acct.last_failed_login_at)
                attempts = int(acct.failed_login_attempts or 0)
                if last_failed is None or now - last_failed > LOGIN_FAILURE_WINDOW:
                    attempts = 0
                attempts += 1
                if attempts >= LOGIN_MAX_FAILURES:
                    acct.locked_until = now + LOGIN_LOCKOUT_DURATION
                    acct.failed_login_attempts = 0
                    acct.last_failed_login_at = None
                    outcome, reason = "failure", "locked_out"
                else:
                    acct.failed_login_attempts = attempts
                    acct.last_failed_login_at = now
                    outcome, reason = "failure", "bad_credentials"
                db.commit()
                log_audit_event(AuditEvent(
                    event_type="login",
                    user_id=acct.id,
                    details={"reason": reason},
                    outcome=outcome,
                ), db=db)
            raise HTTPException(status_code=401, detail="Invalid email or password")
        # A good sign-in clears any earlier failed-attempt window.
        if acct.failed_login_attempts or acct.last_failed_login_at or acct.locked_until:
            acct.failed_login_attempts = 0
            acct.last_failed_login_at = None
            acct.locked_until = None
        acct.last_login_at = now
        db.commit()
        # Anchor the server game clock on first credential login too, so
        # legacy accounts cannot keep farming per-day rewards with invented
        # day_index values. Idempotent: existing anchors are preserved.
        try:
            from .game import clock as game_clock

            game_clock.anchor_clock(db, acct.id)
            db.commit()
        except Exception as e:
            db.rollback()
            logger.warning("Game clock anchor failed during login for %s: %s", acct.id, e, exc_info=True)
        # Re-generate avatar spec if a new photo was provided
        avatar_spec: Dict[str, Any] = {}
        if avatar_image:
            try:
                from .avatar import generation as avatar_generation
                avatar_spec = avatar_generation.generate_avatar_spec(avatar_image, seed=acct.id)
                acct.avatar_fingerprint = avatar_spec.get("fingerprint", "")
                db.commit()
            except Exception as e:
                logger.warning("Avatar regeneration failed during login for %s: %s", acct.id, e, exc_info=True)
        wya_link = _get_link(db, acct.id, "wya")
        linked = {
            # Refresh the WYA session whenever it is missing/expired; the
            # password is only available in this request, so do it now.
            "wya": "linked" if _wya_token_valid(wya_link) else await link_wya(db, acct.id, email, body.password, acct.full_name),
            "tryon": await link_tryon(db, acct.id),
        }
        if linked["wya"] == "rate_limited":
            raise HTTPException(status_code=429, detail="WYA sign-in is rate limited; try again shortly")
        access_token, refresh_token, session_id = _issue_session_tokens(
            db, acct.id, acct.token_version, _device_info_from_request(request)
        )
        payload: Dict[str, Any] = {
            "user": _public_user(acct), "services": linked, "avatar_spec": avatar_spec,
            "session_id": session_id,
        }
        if _wants_cookie_session(request):
            # Browser session: the JWT lives only in the httpOnly cookie, never
            # in the JSON body where an XSS bug could read it.
            _set_auth_cookie(response, access_token)
        else:
            payload["access_token"] = access_token
            payload["refresh_token"] = refresh_token
            payload["token_type"] = "bearer"  # noqa: S105  (OAuth token type, not a password)
        return payload
    finally:
        db.close()


class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/password", summary="Change password while signed in; signs out every other device")
@limiter.limit("5/minute")
def change_password(
    request: Request,
    response: Response,
    body: ChangePasswordBody,
    token: Optional[str] = Depends(oauth2_scheme),
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Change the password after re-checking the current one.

    The device that asks keeps its session. Every other session is revoked,
    and unused recovery links stop working.
    """
    from .session_manager import revoke_other_sessions, session_belongs_to_user

    raw_token = token or request.cookies.get(config.AUTH_COOKIE_NAME)
    sid = session_id_from_token(raw_token) if raw_token else None
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(id=user_id).first()
        if acct is None or not acct.is_active:
            raise HTTPException(status_code=401, detail="Account no longer exists")
        if not verify_password(body.current_password, acct.password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect")
        if verify_password(body.new_password, acct.password_hash):
            raise HTTPException(status_code=422, detail="New password must be different from the current password")
        acct.password_hash = hash_password(body.new_password)
        acct.failed_login_attempts = 0
        acct.last_failed_login_at = None
        acct.locked_until = None
        db.query(database.PasswordResetToken).filter_by(account_id=acct.id).delete()
        keep = sid if sid and session_belongs_to_user(db, sid, user_id) else None
        revoked = revoke_other_sessions(db, user_id, keep)
        db.commit()
        log_audit_event(
            AuditEvent(
                event_type="account_password_changed",
                user_id=user_id,
                details={"other_sessions_revoked": revoked, "current_session_kept": bool(keep)},
                outcome="success",
            )
        )
        return {"success": True, "revoked_other_sessions": revoked, "current_session_kept": bool(keep)}
    finally:
        db.close()


@router.get("/me", summary="Current ORVYNE user and downstream link status")
@limiter.limit("60/minute")
def me(request: Request, response: Response, user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(id=user_id).first()
        if not acct:
            raise HTTPException(status_code=401, detail="Account no longer exists")
        return {"user": _public_user(acct), "services": _services_status(db, user_id)}
    finally:
        db.close()


class LogoutBody(BaseModel):
    session_id: Optional[str] = None


@router.get("/sessions", summary="List this user's active and recent sessions")
@limiter.limit("30/minute")
def list_sessions(
    request: Request,
    response: Response,
    token: Optional[str] = Depends(oauth2_scheme),
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """List sessions for the authenticated user (no tokens returned)."""
    from .session_manager import list_user_sessions

    raw_token = token or request.cookies.get(config.AUTH_COOKIE_NAME)
    sid = session_id_from_token(raw_token) if raw_token else None
    db = database.get_db_session()
    try:
        return {"sessions": list_user_sessions(db, user_id, current_session_id=sid)}
    finally:
        db.close()


@router.post("/sessions/revoke", summary="Revoke a specific session (must belong to the user)")
@limiter.limit("30/minute")
def revoke_session_endpoint(
    request: Request, response: Response, body: LogoutBody, user_id: str = Depends(get_current_user)
) -> Dict[str, Any]:
    from .session_manager import revoke_session

    if not body.session_id:
        raise HTTPException(status_code=422, detail="session_id is required")
    db = database.get_db_session()
    try:
        revoked = revoke_session(db, user_id, body.session_id)
        if not revoked:
            raise HTTPException(status_code=403, detail="Session does not belong to this user")
        return {"success": True, "session_id": body.session_id}
    finally:
        db.close()


@router.post("/logout", summary="Sign out: revoke this session or all sessions when requested")
@limiter.limit("30/minute")
def logout(
    request: Request,
    response: Response,
    body: LogoutBody | None = None,
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Revoke the intended session only. When no session_id is provided,
    revokes every active session (global logout)."""
    from .session_manager import revoke_all_sessions, revoke_session

    db = database.get_db_session()
    try:
        if body and body.session_id:
            # Never trust a client-supplied session id for ownership: verify
            # the session actually belongs to the authenticated user.
            revoked = revoke_session(db, user_id, body.session_id)
            if not revoked:
                raise HTTPException(status_code=403, detail="Session does not belong to this user")
            scope = "single"
        else:
            revoke_all_sessions(db, user_id)
            # Bump token_version so pre-session legacy tokens are also revoked,
            # but the persistent UserSession table is the session authority.
            acct = db.query(database.Account).filter_by(id=user_id).first()
            if acct is not None:
                acct.token_version = int(acct.token_version or 0) + 1
                db.commit()
            scope = "all"
    finally:
        db.close()
    _clear_auth_cookie(response)
    log_audit_event(
        AuditEvent(
            event_type="logout",
            user_id=user_id,
            details={"scope": scope},
            outcome="success",
        )
    )
    return {"success": True, "scope": scope}


def _decode_refresh_token(token: str) -> Dict[str, Any]:
    """Validate a refresh token fully and independently of any access token.

    Access tokens are rejected via the explicit ``typ=refresh`` marker.
    Signature, expiry, issuer and audience are all verified.
    """
    try:
        payload = jwt.decode(
            token,
            config.INTEGRATION_JWT_SECRET,
            algorithms=["HS256"],
            audience=TOKEN_AUDIENCE,
            issuer=TOKEN_ISSUER,
            options={"require": ["exp", "sub", "iat", "typ", "sid"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise HTTPException(status_code=401, detail="Refresh token expired") from e
    except jwt.PyJWTError as e:
        raise _credentials_error() from e
    if payload.get("typ") != "refresh":
        # An access token (or any non-refresh token) is never accepted here.
        raise _credentials_error()
    sid = payload.get("sid")
    if not isinstance(sid, str) or not sid.strip():
        raise _credentials_error()
    tv = payload.get("tv")
    if isinstance(tv, bool) or not isinstance(tv, int) or tv < 0:
        raise _credentials_error()
    return payload


class RefreshTokenBody(BaseModel):
    """Refresh request. The refresh token alone authenticates the request."""
    refresh_token: str = Field(min_length=1, max_length=4096)


@router.post("/token/refresh", summary="Rotate a refresh token and issue a new access token")
@limiter.limit("60/minute")
def refresh_token(request: Request, response: Response, body: RefreshTokenBody) -> Dict[str, Any]:
    """Refresh with ONLY a valid refresh token — no access token is required.

    The refresh token is validated (type/signature/expiry/issuer/audience), its
    persistent session is confirmed active, its stored hash is verified, and
    it is rotated atomically with reuse detection. Raw tokens are never stored
    or logged.
    """
    from .session_manager import bind_access_token, get_active_session, rotate_refresh_token

    payload = _decode_refresh_token(body.refresh_token)
    token_user = payload.get("sub")
    sid = payload.get("sid")
    if not isinstance(token_user, str) or not token_user.strip():
        raise _credentials_error()

    db = database.get_db_session()
    try:
        session = get_active_session(db, sid)
        if session is None or session.user_id != token_user:
            # Revoked/expired/unknown session is never a valid refresh source.
            raise _credentials_error()
        acct = db.query(database.Account).filter_by(id=token_user).first()
        if acct is None or not acct.is_active:
            raise _credentials_error()
        if int(payload.get("tv", 0)) != int(session.token_version):
            raise _credentials_error()

        # The raw refresh token is passed only for hashing/comparison; only
        # its hash is stored (rotate_refresh_token handles this).
        new_refresh = create_refresh_token(token_user, sid, session.token_version)
        outcome = rotate_refresh_token(db, sid, body.refresh_token, new_refresh)
        if outcome == "reuse_detected":
            # No sensitive token information in the response.
            raise HTTPException(status_code=401, detail="Refresh token reuse detected; session revoked")
        if outcome != "ok":
            raise _credentials_error()

        jti = uuid.uuid4().hex
        new_access = create_access_token(token_user, session.token_version, jti=jti, session_id=sid)
        bind_access_token(db, sid, jti)
        log_audit_event(AuditEvent(
            event_type="token_refresh", user_id=token_user,
            details={"mode": "rotation", "session_id": sid},
            outcome="success",
        ), db=db)
        return {
            "access_token": new_access,
            "refresh_token": new_refresh,
            "token_type": "bearer",
        }
    finally:
        db.close()


@router.get("/account/export", summary="Download a portable JSON export of your gateway data")
@limiter.limit("10/minute")
def export_account(
    request: Request,
    response: Response,
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    from ..app import account_deletion

    db = database.get_db_session()
    try:
        payload = account_deletion.export_account(db, user_id)
    finally:
        db.close()
    response.headers["Content-Disposition"] = 'attachment; filename="orvyne-account-export.json"'
    return payload


@router.delete("/account", summary="Permanently delete your account, avatar photos and personal world data")
@limiter.limit("5/minute")
def delete_account(
    request: Request,
    response: Response,
    body: AccountDeleteBody,
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if body.confirm.strip().upper() != "DELETE":
        raise HTTPException(status_code=400, detail="Type DELETE to confirm account deletion")
    from ..app import account_deletion

    db = database.get_db_session()
    try:
        result = account_deletion.delete_account(db, user_id)
    finally:
        db.close()
    return result

# ── Account recovery (password reset) ────────────────────────────────────────

_RECOVERY_GENERIC_MESSAGE = "If that email is registered, a recovery link has been sent."


class RecoveryRequestBody(BaseModel):
    email: str = Field(max_length=255)


class RecoveryConfirmBody(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


def _recovery_delivery_configured() -> bool:
    return bool(config.SMTP_HOST and config.SMTP_FROM)


def _deliver_recovery_email(to_email: str, reset_link: str) -> None:
    """Send the recovery email through the configured SMTP server.

    Tests replace this function; production uses a real SMTP connection. A
    delivery failure raises, and the caller removes the token and reports 503
    rather than pretending the email was sent.
    """
    import smtplib
    import ssl
    from email.message import EmailMessage

    message = EmailMessage()
    message["Subject"] = "Reset your ORVYNE password"
    message["From"] = config.SMTP_FROM
    message["To"] = to_email
    message.set_content(
        "A password reset was requested for your ORVYNE account.\n\n"
        f"Open this link to choose a new password:\n{reset_link}\n\n"
        f"The link expires in {config.ACCOUNT_RECOVERY_TTL_MINUTES} minutes and works once. "
        "If you did not request this, ignore this email — your password stays the same."
    )
    mode = config.SMTP_TLS_MODE
    if mode == "ssl":
        with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=15,
                              context=ssl.create_default_context()) as smtp:
            if config.SMTP_USERNAME:
                smtp.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            smtp.send_message(message)
        return
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as smtp:
        if mode == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if config.SMTP_USERNAME:
            smtp.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
        smtp.send_message(message)


@router.post(
    "/recover/request",
    status_code=202,
    summary="Request a password-recovery email (generic response; no account enumeration)",
)
@limiter.limit("5/minute")
def request_recovery(
    request: Request,
    response: Response,
    body: RecoveryRequestBody,
) -> Dict[str, Any]:
    import secrets as _secrets
    from urllib.parse import quote

    email = body.email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="A valid email address is required")
    if not _recovery_delivery_configured():
        raise HTTPException(
            status_code=503,
            detail="Account recovery email delivery is not configured on this gateway",
        )
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(email=email).first()
        if acct is None or not acct.is_active:
            # Same response as a known account: never reveal whether it exists.
            return {"success": True, "message": _RECOVERY_GENERIC_MESSAGE}
        now = datetime.now(timezone.utc)
        # Only the newest link works: invalidate older unused tokens first.
        db.query(database.PasswordResetToken).filter_by(account_id=acct.id).delete()
        token = _secrets.token_urlsafe(32)
        row = database.PasswordResetToken(
            account_id=acct.id,
            token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
            expires_at=now + timedelta(minutes=max(1, int(config.ACCOUNT_RECOVERY_TTL_MINUTES))),
        )
        db.add(row)
        db.commit()
        reset_link = f"{config.ORVYNE_PUBLIC_URL}/?recovery_token={quote(token)}"
        try:
            _deliver_recovery_email(email, reset_link)
        except Exception:
            logger.warning("Account recovery email delivery failed", exc_info=True)
            db.query(database.PasswordResetToken).filter_by(id=row.id).delete()
            db.commit()
            raise HTTPException(
                status_code=503,
                detail="The recovery email could not be sent; try again later",
            ) from None
        log_audit_event(
            AuditEvent(
                event_type="account_recovery_requested",
                user_id=acct.id,
                details={"expires_in_minutes": int(config.ACCOUNT_RECOVERY_TTL_MINUTES)},
                outcome="success",
            )
        )
        return {"success": True, "message": _RECOVERY_GENERIC_MESSAGE}
    finally:
        db.close()


@router.post(
    "/recover/confirm",
    summary="Set a new password with a single-use recovery token (revokes all sessions)",
)
@limiter.limit("10/minute")
def confirm_recovery(
    request: Request,
    response: Response,
    body: RecoveryConfirmBody,
) -> Dict[str, Any]:
    token_hash = hashlib.sha256(body.token.encode("utf-8")).hexdigest()
    db = database.get_db_session()
    try:
        now = datetime.now(timezone.utc)
        row = db.query(database.PasswordResetToken).filter_by(token_hash=token_hash).first()
        if row is None or row.used_at is not None:
            raise HTTPException(status_code=422, detail="Invalid or expired recovery token")
        expires = row.expires_at
        if expires is not None and expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires is None or expires < now:
            raise HTTPException(status_code=422, detail="Invalid or expired recovery token")
        acct = db.query(database.Account).filter_by(id=row.account_id).first()
        if acct is None or not acct.is_active:
            raise HTTPException(status_code=422, detail="Invalid or expired recovery token")
        # Atomic single-use consume: a concurrent request cannot reuse the token.
        consumed = (
            db.query(database.PasswordResetToken)
            .filter(database.PasswordResetToken.id == row.id,
                    database.PasswordResetToken.used_at.is_(None))
            .update({"used_at": now}, synchronize_session=False)
        )
        if not consumed:
            db.rollback()
            raise HTTPException(status_code=422, detail="Invalid or expired recovery token")
        acct.password_hash = hash_password(body.new_password)
        acct.token_version = int(acct.token_version or 0) + 1
        acct.session_ids = {}
        db.query(database.PasswordResetToken).filter_by(account_id=acct.id).delete()
        from .session_manager import revoke_all_sessions

        # Revoke every device session; bumping token_version also invalidates
        # any access/refresh token issued before the reset.
        revoke_all_sessions(db, acct.id)
        db.commit()
        log_audit_event(
            AuditEvent(
                event_type="account_recovery_completed",
                user_id=acct.id,
                outcome="success",
            )
        )
        return {"success": True, "message": "Password updated. Sign in with your new password."}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()
