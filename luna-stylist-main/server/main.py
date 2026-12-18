import os
from typing import Any, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from intent import classify_intent
from luna_context import build_luna_context
from pydantic import BaseModel, Field
from smart_reply import get_instant_reply, get_llm_reply

try:  # optional: only importable when deployed alongside the ORVYNE gateway
    import database
except ImportError:  # standalone deployment as __exc: no persistence layer
    database = None

try:  # optional: autonomy speech helpers ship with the ORVYNE gateway
    from luna_autonomy import context_speech
except ImportError:  # standalone deployment as __exc: no autonomy speech
    context_speech = None

app = FastAPI(title="Luna API", version="1.0.0", root_path="/luna-api")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    }.items():
        response.headers.setdefault(name, value)
    return response


WYA_API_URL = os.getenv("WYA_API_URL", "http://localhost:8000").rstrip("/")
if not WYA_API_URL.endswith("/api"):
    WYA_API_URL += "/api"


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = []
    for error in exc.errors():
        errors.append({
            "loc": error.get("loc", []),
            "msg": error.get("msg", ""),
            "type": error.get("type", ""),
        })
    return JSONResponse(status_code=422, content={"detail": errors})


# ---------- Models ----------

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    token: Optional[str] = None

class ChatResponse(BaseModel):
    reply: str
    intent: str
    data: Optional[Any] = None

class LoginRequest(BaseModel):
    email: str
    password: str

class LoginResponse(BaseModel):
    access_token: str
    token_type: str


# ---------- Helpers ----------

def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}

async def call_wya(method: str, path: str, token: str, **kwargs) -> Any:
    async with httpx.AsyncClient() as client:
        try:
            response = await client.request(
                method,
                f"{WYA_API_URL}{path}",
                headers=auth_headers(token),
                timeout=15.0,
                **kwargs
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                detail = "WYA credentials were rejected"
            else:
                detail = "WYA request failed"
            raise HTTPException(status_code=e.response.status_code, detail=detail) from e
        except httpx.RequestError as __exc_1:
            raise HTTPException(status_code=503, detail="WYA backend unreachable") from __exc_1


def _request_token(request: Request, body_token: Optional[str]) -> str:
    header = request.headers.get("authorization", "")
    token = None
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
    if not token:
        token = body_token
    if not token or token in ("null", "undefined"):
        raise HTTPException(status_code=401, detail="Invalid or missing credentials")
    return token


async def authenticate(token: str) -> str:
    try:
        profile = await call_wya("GET", "/user/profile", token)
    except HTTPException as exc:
        if exc.status_code in (401, 403):
            raise HTTPException(status_code=401, detail="Invalid or missing credentials") from None
        raise
    user_id = profile.get("user_id") if isinstance(profile, dict) else None
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid or missing credentials")
    return str(user_id)


# ---------- Routes ----------

@app.get("/health")
async def health():
    return {"status": "ok", "service": "luna-api"}


@app.post("/auth/login", response_model=LoginResponse)
async def login(body: LoginRequest):
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                f"{WYA_API_URL}/auth/login",
                json={"email": body.email, "password": body.password},
                timeout=10.0,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            raise HTTPException(status_code=e.response.status_code, detail="Login failed") from e
        except httpx.RequestError as __exc_2:
            raise HTTPException(status_code=503, detail="WYA backend unreachable") from __exc_2


@app.post("/chat", response_model=ChatResponse)
async def chat(request: Request, body: ChatRequest):
    token = _request_token(request, body.token)
    auth_user_id = await authenticate(token)

    intent = classify_intent(body.message)
    ctx_dict: dict = {}

    if intent == "outfit_suggestion":
        data = await call_wya("POST", "/outfits/generate", token, json={"prompt": body.message})
        reply = format_outfits(data)

    elif intent == "wardrobe_search":
        query = extract_search_query(body.message)
        data = await call_wya("GET", "/wardrobe/search", token, params={"q": query})
        reply = format_wardrobe(data)

    elif intent == "gap_analysis":
        data = await call_wya("GET", "/wardrobe/gaps", token)
        reply = format_gaps(data)

    elif intent == "style_explanation":
        data = await call_wya("GET", "/style/profile", token)
        reply = format_style(data)

    else:
        instant = get_instant_reply(body.message)
        if instant:
            data = None
            reply = instant
        else:
            db = database.get_db_session() if database is not None else None
            wya_token = token  # token is already authenticated
            ctx = await build_luna_context(auth_user_id, db, wya_token=wya_token)
            ctx_dict = ctx.to_dict()

            # Fetch conversation history from LunaMessage (gateway persistence only)
            history = []
            if db is not None:
                hist = db.query(database.LunaMessage).filter_by(user_id=auth_user_id).order_by(database.LunaMessage.id.desc()).limit(8).all()
                history = [
                    {"role": h.role, "content": h.text[:1000]}
                    for h in reversed(hist)
                    if h.role in ("user", "assistant")
                ]

            # Extract key fields from context for behaviour/speech
            world_ctx = ctx_dict.get("world", {}) or {}
            activity = str(world_ctx.get("activity") or ctx_dict.get("activity") or "on_foot")
            location = str(world_ctx.get("room") or world_ctx.get("location") or "lane")
            driving = activity == "driving"

            # Determine Luna's physical behaviour mode from context
            if driving:
                mode = "ride"
                reason = "Luna rides along while you drive; she waits at the parked spot on exit."
            elif activity in ("shopping", "venue", "home_visit"):
                mode = "follow_interior" if ctx_dict.get("same_place") else "wait_at_threshold"
                reason = "Luna follows indoors when she is in the same place, otherwise waits at the threshold."
                if mode == "wait_at_threshold":
                    reason = "Luna waits at the door/threshold until you are back in her place."
            elif activity == "home":
                dist = float(ctx_dict.get("distance") or 0)
                mode = "follow" if dist > 1.2 else "stay"
                reason = "At home Luna stays near you and comes closer when you move away."
            else:
                dist = float(ctx_dict.get("distance") or 0)
                mode = "approach" if dist > 4.0 else "follow"
                reason = "Luna follows at shoulder distance and approaches when far behind."

            # Extract social awareness facts from context
            core_ctx = ctx_dict.get("core", {}) or {}
            npc_interactions = core_ctx.get("npc_interactions", []) or []
            remote_players = core_ctx.get("remote_players", []) or []  # may be populated by presence

            # Check for eligible proactive suggestions from real state.
            # The proactive engine lives in the ORVYNE gateway; skip it cleanly
            # in a standalone deployment.
            suggestion_texts: list[str] = []
            proactive_api = None
            if db is not None:
                try:
                    from luna_proactive import (
                        COOLDOWN_SECONDS,
                        _category_enabled,
                        _recently_delivered,
                        get_proactive_config,
                    )
                except ImportError:
                    proactive_api = None
                else:
                    proactive_api = (get_proactive_config, COOLDOWN_SECONDS, _recently_delivered, _category_enabled)
            if proactive_api is not None:
                get_proactive_config, COOLDOWN_SECONDS, _recently_delivered, _category_enabled = proactive_api
                from dataclasses import dataclass

                @dataclass
                class _FakeContext:
                    jewellery: Any
                    activity: Any
                    wardrobe: Any

                fake = _FakeContext(
                    jewellery=ctx_dict.get("jewellery", {}),
                    activity=core_ctx.get("activity", {}),
                    wardrobe=ctx_dict.get("wardrobe", {}),
                )
                config = get_proactive_config(db, auth_user_id)

                # unfinished_design: user has saved jewellery design with no recent activity
                if _category_enabled(config, "unfinished_design"):
                    j = fake.jewellery
                    value = j.value if isinstance(j, object) and hasattr(j, "value") else None
                    designs = (value or {}).get("saved_designs", []) if isinstance(value, dict) else []
                    if designs and not _recently_delivered(db, auth_user_id, "unfinished_design", COOLDOWN_SECONDS["unfinished_design"]):
                        suggestion_texts.append(f"You have {len(designs)} saved jewellery design(s). Would you like to resume one?")

                # completed_craft: a crafting job is ready
                if _category_enabled(config, "completed_craft"):
                    a = fake.activity
                    val = a.value if isinstance(a, object) and hasattr(a, "value") else None
                    crafting = val.get("crafting", []) if isinstance(val, dict) else []
                    ready = [c for c in crafting if c.get("status") == "ready"]
                    if ready and not _recently_delivered(db, auth_user_id, "completed_craft", COOLDOWN_SECONDS["completed_craft"]):
                        recipe = ready[0].get("recipe") if isinstance(ready[0], dict) else "item"
                        suggestion_texts.append(f"A crafting job ({recipe}) is ready to collect.")

                # saved_outfit: a saved outfit may suit the current room/activity
                if _category_enabled(config, "saved_outfit"):
                    w = fake.wardrobe
                    val = w.value if isinstance(w, object) and hasattr(w, "value") else None
                    outfits = (val or {}).get("saved_outfits", []) if isinstance(val, dict) else []
                    if outfits and not _recently_delivered(db, auth_user_id, "saved_outfit", COOLDOWN_SECONDS["saved_outfit"]):
                        suggestion_texts.append(f"You have {len(outfits)} saved outfit(s). Would you like to see one?")

                # returned_to_room / venue_entry need more room context; not checked here.

                # unfinished_objective: crafting jobs in progress
                if _category_enabled(config, "unfinished_objective"):
                    a = fake.activity
                    val = a.value if isinstance(a, object) and hasattr(a, "value") else None
                    crafting = val.get("crafting", []) if isinstance(val, dict) else []
                    running = [c for c in crafting if c.get("status") == "running"]
                    if running and not _recently_delivered(db, auth_user_id, "unfinished_objective", COOLDOWN_SECONDS["unfinished_objective"]):
                        suggestion_texts.append(f"You have {len(running)} crafting job(s) in progress. Would you like to check on them?")

            if db is not None:
                db.close()

            # Build a flat dict that context_speech expects
            speech_ctx = {
                "activity": activity,
                "weather": world_ctx.get("weather") or "",
                "hour": world_ctx.get("simulated_time"),
                "place_name": world_ctx.get("room") or world_ctx.get("location"),
            }
            speech = context_speech(speech_ctx, known_facts={
                "mission_title": ctx_dict.get("active_missions", [{}])[0].get("title") if ctx_dict.get("active_missions") else None,
                "npc_interactions": npc_interactions,
                "remote_players": remote_players[:3],  # limit to 3 nearby players
            }) if context_speech is not None else ""

            # Server-fetched wardrobe: the LLM never receives client-sent items.
            try:
                wardrobe_items = await call_wya("GET", "/wardrobe", token)
            except HTTPException:
                wardrobe_items = []
            if not isinstance(wardrobe_items, list):
                wardrobe_items = []

            # Build the reply: grounded speech first, then proactive
            # suggestions, then the LLM with server-fetched wardrobe.
            if speech and speech != "I don't know where we are right now — my context feed is empty.":
                reply = speech
            elif suggestion_texts:
                reply = suggestion_texts[0]
            else:
                reply = await get_llm_reply(body.message, wardrobe_items, history=history, context=ctx_dict)

            if db is not None:
                db.close()

    # Surface service availability and workflow status in the reply data
    data = {
        "intent": intent,
        "service_status": ctx_dict.get("service_status", {}),
        "workflow": ctx_dict.get("workflow", {}),
    }
    if ctx_dict.get("service_status"):
        # Add human-readable service status to the reply when relevant
        unavailable = [d for d, s in ctx_dict["service_status"].items() if s == "unavailable"]
        if unavailable:
            data["note"] = f"Some services are currently unavailable: {', '.join(unavailable)}"

    return ChatResponse(reply=reply, intent=intent, data=data)


# ---------- Formatters ----------

def format_outfits(data: dict) -> str:
    outfits = data.get("outfits", [])
    if not outfits:
        return "I couldn't find a great outfit match right now. Try adding more items to your wardrobe!"
    lines = ["Here's what I put together for you:\n"]
    for i, outfit in enumerate(outfits[:3], 1):
        items = ", ".join(outfit.get("items", []))
        lines.append(f"{i}. {items}")
    return "\n".join(lines)

def format_wardrobe(data: dict) -> str:
    items = data.get("items", [])
    if not items:
        return "Nothing found matching that. Try a different search?"
    lines = [f"Found {len(items)} item(s):\n"]
    for item in items[:8]:
        name = item.get("name", "Item")
        color = item.get("dominant_color", "")
        lines.append(f"• {name}" + (f" ({color})" if color else ""))
    return "\n".join(lines)

def format_gaps(data: dict) -> str:
    gaps = data.get("gaps", [])
    if not gaps:
        return "Your wardrobe looks pretty complete! No major gaps found."
    lines = ["Here's what your wardrobe is missing:\n"]
    for gap in gaps:
        lines.append(f"• {gap}")
    return "\n".join(lines)

def format_style(data: dict) -> str:
    aesthetic = data.get("aesthetic_type", "unique")
    traits = data.get("traits", [])
    desc = data.get("description", "")
    lines = [f"Your style is **{aesthetic}**."]
    if traits:
        lines.append("Key traits: " + ", ".join(traits))
    if desc:
        lines.append(f"\n{desc}")
    return "\n".join(lines)

def extract_search_query(message: str) -> str:
    stopwords = ["show", "me", "my", "find", "all", "the", "i", "have", "got"]
    words = message.lower().split()
    filtered = [w for w in words if w not in stopwords]
    return "+".join(filtered) if filtered else message
