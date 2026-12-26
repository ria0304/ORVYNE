<div align="center">

<img src="https://img.shields.io/badge/React-TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/Vite-Frontend-purple?style=flat-square&logo=vite" />
<img src="https://img.shields.io/badge/FastAPI-Python-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/AWS-S3%20%2B%20CloudFront%20%2B%20EC2-orange?style=flat-square&logo=amazonaws" />

# Luna — Conversational AI Stylist

**A chat interface that lets you talk to your wardrobe in plain English.**

> **Status: Active development.**

</div>

Luna connects to [WYA](https://github.com/ria0304/WYA-Whats-Your-Aesthetic)'s fashion intelligence API, so before you say a word it already knows what you own, what your aesthetic is, and what you're missing. Wardrobe apps show you what you own and fashion apps show trends — neither lets you just *ask*. Luna is the conversational layer on top: no wardrobe data lives in Luna itself. **WYA is the brain; Luna is the mouth.**

Inside ORVYNE, this standalone project is optional: the product's Luna runs through the gateway and WYA's Luna router as an in-world companion. This repo remains the original standalone deployment of the same idea.

## What you can ask

| Message | What Luna does |
|---|---|
| *"What should I wear to college tomorrow?"* | Generates real outfits from your actual wardrobe |
| *"Show all my black tops"* | Natural-language search across your garments |
| *"What am I missing for winter?"* | Gap analysis powered by WYA's wardrobe intelligence |
| *"Why am I a minimalist?"* | Your Style DNA explained in plain English |
| *"Give me something casual for the weekend"* | Occasion-filtered outfit suggestions |
| *"Which colors go with burgundy?"* | General fashion Q&A, answered with your real wardrobe as context |

## How it works

```mermaid
flowchart LR
    U["Your message"] --> FE["React frontend"]
    FE --> SV["Luna server<br/>intent classification"]
    SV -->|"structured intents"| WYA["WYA endpoints<br/>wardrobe · outfits · style · gaps"]
    SV -->|"general questions"| LLM["OpenRouter LLM<br/>fallback chain, wardrobe context attached"]
    WYA --> R["Formatted chat reply"]
    LLM --> R
```

The server classifier (`server/intent.py`) maps natural language to an intent before any WYA call:

| Intent | Example triggers | Route |
|---|---|---|
| `outfit_suggestion` | "what should I wear", "outfit for", "dress me" | WYA outfit generation |
| `wardrobe_search` | "show me", "find my", "all my [colour/type]" | WYA wardrobe search |
| `gap_analysis` | "what am I missing", "what do I need" | WYA gap analysis |
| `style_explanation` | "why am I", "what's my aesthetic" | WYA style profile |
| `general` | anything else | OpenRouter LLM with your wardrobe items in context |

General questions go to `server/smart_reply.py`, which tries a short ordered model chain (one retry on upstream 429s, immediate skip on discontinued-model 404s) and strips stray markdown. Auth is your WYA token, proxied through the Luna server — Luna has no standalone accounts and stores no wardrobe data.

## Architecture

```mermaid
flowchart LR
    U["Browser"] --> FE["React + Vite frontend"]
    FE -->|"POST /chat"| SV["Luna FastAPI server"]
    SV -->|"JWT + routed request"| WYA["WYA backend"]
    SV --> LLM["OpenRouter"]
    WYA --> DB[("WYA SQLite<br/>garments · style · outfits")]
```

**Frontend:** React + TypeScript + Vite (chat window, wardrobe panel, outfit cards, intent badge). **Server:** FastAPI with regex intent classification, async WYA calls via httpx, and the LLM fallback chain. Standalone deployment targets S3 + CloudFront for the frontend and Docker on EC2 for the server (CloudFront terminates HTTPS and proxies `/chat*`); the hosted backend is currently paused to control cost — run locally to use it.

## Run locally

Luna needs a running WYA backend and a WYA account (see the WYA README).

**Luna server**

```bash
cd server
pip install -r requirements.txt
cp .env.example .env
# WYA_API_URL → your WYA backend (the /api base is appended automatically)
# OPENROUTER_API_KEY → enables general fashion Q&A
uvicorn main:app --reload --port 8001
```

**Frontend**

```bash
npm install
cp .env.example .env
# VITE_LUNA_API_URL → your Luna server URL; VITE_WYA_API_URL → WYA base URL
npm run dev
```

Security behaviour: `/chat` requires a valid WYA token (the LLM is never called without one), wardrobe context is fetched server-side from WYA (client-supplied wardrobe data is ignored), CORS is allowlisted rather than wildcarded, and provider failures surface as generic errors rather than raw exception text.

## Tests

```bash
PYTHONPATH=server python3 -m pytest -q
```

Server tests cover chat authentication, intent routing, wardrobe-context handling and generic provider errors, against a test client with upstream calls stubbed.

## Project structure (top level)

```text
src/            React app (views: Login, Chat; components: ChatWindow, OutfitCard, ...)
server/         FastAPI Luna server (main.py, intent.py, smart_reply.py, tests)
docs/           screenshots
```

## Related

[WYA — What's Your Aesthetic](https://github.com/ria0304/WYA-Whats-Your-Aesthetic) — the wardrobe intelligence platform Luna connects to. Computer vision, style profiling, outfit matching, sustainability scoring: the heavy lifting happens there; Luna makes it conversational.
