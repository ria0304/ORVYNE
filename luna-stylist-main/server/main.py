from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Any, Optional
import httpx
import os
from intent import classify_intent
from smart_reply import get_instant_reply, get_llm_reply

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
            raise HTTPException(status_code=e.response.status_code, detail=detail)
        except httpx.RequestError:
            raise HTTPException(status_code=503, detail="WYA backend unreachable")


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
            raise HTTPException(status_code=e.response.status_code, detail="Login failed")
        except httpx.RequestError:
            raise HTTPException(status_code=503, detail="WYA backend unreachable")


@app.post("/chat", response_model=ChatResponse)
async def chat(request: Request, body: ChatRequest):
    token = _request_token(request, body.token)
    await authenticate(token)

    intent = classify_intent(body.message)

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
            data = await call_wya("GET", "/wardrobe", token)
            items = data if isinstance(data, list) else data.get("items", [])
            reply = await get_llm_reply(body.message, items)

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
