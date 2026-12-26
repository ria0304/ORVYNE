import logging
import uuid
from datetime import datetime

from auth_utils import (
    _DUMMY_HASH,
    create_access_token,
    get_current_user,
    hash_password,
    public_user,
    verify_password,
)
from database import get_db
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from rate_limiter import limiter
from schemas import UserLogin, UserRegister

router = APIRouter(prefix="/api/auth", tags=["auth"])
logger = logging.getLogger("uvicorn.error")


@router.post("/register")
@limiter.limit("3/minute")
async def register(request: Request, response: Response, data: UserRegister):
    conn = get_db()
    try:
        user_id = str(uuid.uuid4())
        hashed = hash_password(data.password)
        now = datetime.utcnow().isoformat()
        conn.execute(
            "INSERT INTO users (user_id, email, full_name, birthday, gender, location, hashed_password, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (user_id, data.email, data.full_name, data.birthday or '', data.gender or 'Female', data.location or 'Global', hashed, now)
        )
        conn.commit()
        user_row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        token = create_access_token(user_id, int(dict(user_row).get("token_version") or 0))
        return {"access_token": token, "user": public_user(user_row)}
    except Exception as e:
        logger.error("Registration failed for %s: %s", data.email, type(e).__name__, exc_info=True)
        raise HTTPException(status_code=400, detail="Registration failed.") from e
    finally:
        conn.close()


@router.post("/login")
@limiter.limit("5/minute")
async def login(request: Request, response: Response, credentials: UserLogin):
    conn = get_db()
    try:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (credentials.email,)).fetchone()
        ok = verify_password(credentials.password, user["hashed_password"] if user else _DUMMY_HASH)
        if not user or not ok:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        token = create_access_token(user["user_id"], int(dict(user).get("token_version") or 0))
        return {"access_token": token, "user": public_user(user)}
    finally:
        conn.close()


@router.post("/logout")
async def logout(user=Depends(get_current_user)):
    conn = get_db()
    try:
        conn.execute(
            "UPDATE users SET token_version = COALESCE(token_version, 0) + 1 WHERE user_id = ?",
            (user.user_id,),
        )
        conn.commit()
    finally:
        conn.close()
    return {"success": True}
