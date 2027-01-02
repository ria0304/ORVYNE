# auth_utils.py
import logging
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Optional

import bcrypt
import jwt
from database import get_db
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pydantic import BaseModel

logger = logging.getLogger(__name__)

ALGORITHM = "HS256"
TOKEN_EXPIRE_DAYS = 30
TOKEN_ISSUER = os.getenv("WYA_TOKEN_ISSUER", "wya")
TOKEN_AUDIENCE = os.getenv("WYA_TOKEN_AUDIENCE", "wya-clients")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


# ── Secret resolution (cached so AWS SM is not hit every request) ─────────────

@lru_cache(maxsize=1)
def _load_jwt_secret() -> str:
    """
    Resolve JWT secret once and cache it for the process lifetime.
    Order of precedence:
      1. AWS Secrets Manager  (if USE_SECRETS_MANAGER=true)
      2. JWT_SECRET env var
      3. Raise — never fall back to a hardcoded string in production
    """
    use_sm = os.getenv("USE_SECRETS_MANAGER", "false").lower() == "true"

    if use_sm:
        try:
            from services.secrets_manager import get_jwt_secret
            secret = get_jwt_secret()
            if secret:
                logger.info("JWT secret loaded from AWS Secrets Manager")
                return secret
            logger.warning("Secrets Manager returned empty secret; falling back to env")
        except Exception as exc:
            logger.error("Secrets Manager unavailable: %s", exc, exc_info=True)
            raise RuntimeError("Could not load JWT secret from Secrets Manager") from exc

    secret = os.getenv("JWT_SECRET", "")
    if not secret:
        raise RuntimeError(
            "JWT_SECRET env var is not set. "
            "Set it in .env (dev) or via Secrets Manager (prod)."
        )
    return secret


def get_jwt_secret() -> str:
    return _load_jwt_secret()


# ── Models ────────────────────────────────────────────────────────────────────

class UserProfile(BaseModel):
    user_id: str
    email: str
    full_name: str
    birthday: Optional[str] = None
    gender: str
    location: str
    email_notifications: Optional[int] = 1
    created_at: Optional[str] = None


PUBLIC_USER_FIELDS = (
    "user_id",
    "email",
    "full_name",
    "birthday",
    "gender",
    "location",
    "email_notifications",
    "created_at",
    "updated_at",
)


def public_user(row) -> dict:
    if row is None:
        return {}
    keys = row.keys() if hasattr(row, "keys") else {}
    return {field: row[field] for field in PUBLIC_USER_FIELDS if field in keys}


# ── Password helpers ──────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


_DUMMY_HASH = hash_password("wya-timing-equaliser")


# ── Token creation ────────────────────────────────────────────────────────────

def create_access_token(user_id: str, token_version: int = 0) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=TOKEN_EXPIRE_DAYS)
    return jwt.encode(
        {
            "sub": user_id,
            "exp": expire,
            "iss": TOKEN_ISSUER,
            "aud": TOKEN_AUDIENCE,
            "tv": int(token_version),
        },
        get_jwt_secret(),
        algorithm=ALGORITHM,
    )


# ── Token verification & user resolution ─────────────────────────────────────

async def get_current_user(token: str = Depends(oauth2_scheme)) -> UserProfile:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token or token in ("null", "undefined"):
        raise credentials_error

    try:
        payload = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub"], "verify_aud": False},
        )
        user_id = payload.get("sub")
        if not isinstance(user_id, str) or not user_id.strip():
            raise credentials_error
        if "iss" in payload and payload.get("iss") != TOKEN_ISSUER:
            raise credentials_error
        audience = payload.get("aud")
        if audience is not None:
            audiences = {audience} if isinstance(audience, str) else set(audience or [])
            if TOKEN_AUDIENCE not in audiences:
                raise credentials_error
        token_version = payload.get("tv", 0)
        if isinstance(token_version, bool) or not isinstance(token_version, int) or token_version < 0:
            raise credentials_error
    except InvalidTokenError as exc:
        logger.warning("JWT decode failed: %s", exc)
        raise credentials_error from exc

    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()

    if not row:
        raise credentials_error
    row_data = dict(row)
    if int(row_data.get("token_version") or 0) != token_version:
        raise credentials_error

    return UserProfile(**row_data)
