<div align="center">

<img src="https://img.shields.io/badge/React-TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/FastAPI-Python-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/AWS-CloudFront%20%2B%20S3%20%2B%20EC2-orange?style=flat-square&logo=amazonaws" />
<img src="https://img.shields.io/badge/AI-FashionCLIP%20%2B%20SageMaker-purple?style=flat-square" />
<img src="https://img.shields.io/badge/License-PolyForm%20Strict%201.0.0-lightgrey?style=flat-square" />

# WYA — What's Your Aesthetic

**An AI-powered wardrobe intelligence app** that helps people discover, analyse and refine their personal style through computer vision, style profiling, and outfit intelligence.

</div>

> **Status: Active development.**

Most people own more clothes than they wear, yet feel they have nothing to put on. Wardrobes grow without any structured view of what exists; "aesthetic" is hard to articulate in a way software can act on; and the sustainability cost of a closet is invisible. WYA turns a personal wardrobe into an intelligent, queryable system — and inside ORVYNE it is the wardrobe and Luna backend behind the gateway, so the same intelligence dresses your avatar in-world.

## What WYA does

- **Style DNA** — a short quiz maps your preferences (formality, palette, era, occasion) into a structured style profile that drives every downstream recommendation, instead of a generic label.
- **AI wardrobe digitisation** — upload a garment photo and the pipeline extracts category, dominant/secondary colours, fabric, pattern and texture, then names it descriptively ("Floral Chiffon Midi Dress"). No manual tagging.
- **Outfit intelligence** — outfit combinations generated from what you actually own, using colour-harmony rules and your style profile; plus gap analysis that flags underserved categories/occasions instead of pushing more buying.
- **Green Score** — a sustainability rating from brand scores, fabric composition and wear frequency, showing concretely which items drag the score down.
- **Style surfaces** — evolution tracking, a shareable Aesthetic Aura card, weather-based styling, vacation packing, background removal, and push reminders.

```mermaid
flowchart LR
    A["Garment photo"] --> B["Background removal<br/>& mask extraction"]
    B --> C["Zero-shot classification<br/>FashionCLIP via SageMaker"]
    B --> D["Colour · texture · pattern<br/>local computer vision"]
    C --> E["Rule-based fabric inference"]
    D --> E
    E --> F["Smart name + tags<br/>into your wardrobe"]
```

Classification is two-tier by design: SageMaker-hosted FashionCLIP provides zero-shot categories on AWS deployments, a local rule-based classifier covers fabric from category × colour × texture × pattern, and the pipeline falls back gracefully when SageMaker is unreachable. In ORVYNE the gateway mirrors WYA saves into its unified ownership record and re-syncs the mirror on browse, so the in-world wardrobe and WYA itself never disagree about what you own.

## Architecture

```mermaid
flowchart LR
    U["Browser / mobile"] --> FE["React + Vite frontend"]
    FE -->|"REST /api/*"| BE["FastAPI backend<br/>auth · wardrobe · AI · Luna · style"]
    BE --> DB[("SQLite<br/>users · garments · outfits")]
    BE --> SM["SageMaker FashionCLIP<br/>optional, with local fallback"]
    GW["ORVYNE gateway"] -.->|"wardrobe & Luna provider<br/>when running inside ORVYNE"| BE
```

**Frontend:** React + TypeScript + Vite (standalone app in `views/`). **Backend:** FastAPI with routers for auth, wardrobe, outfits, AI (fabric scan, outfit match, weather, gaps), style, recommendations, health and Luna; OpenCV/Pillow/rembg for vision, scikit-learn for colour clustering, slowapi rate limiting on AI endpoints, SQLite persistence.

## Run locally

Prerequisites: Node.js 18+, Python 3.10+.

**Backend**

```bash
pip install -r requirements.txt
cp env.example .env
# fill in your .env values
uvicorn main:app --reload
```

**Frontend**

```bash
npm install
npm run dev
```

Inside ORVYNE, start WYA on port 9002 instead (`uvicorn main:app --reload --port 9002`) and let the gateway coordinate it — see the root README.

| Variable | Description |
|---|---|
| `SECRET_KEY` | JWT secret |
| `SAGEMAKER_ENDPOINT` | SageMaker endpoint name (default: `wya-fashionclip-serverless`) |
| `AWS_REGION` | AWS region (default: `ap-south-1`) |
| `WYA_VAPID_PRIVATE_KEY` | Push notification private key |
| `WYA_VAPID_PUBLIC_KEY` | Push notification public key |

AI endpoints are rate-limited (slowapi); standard CRUD is not rate-limited by WYA itself (the ORVYNE gateway adds its own auth-route limits). Auth/profile responses use a public-field allowlist, style DNA is owner-scoped, Luna chat input is sanitized, and validation errors never echo submitted secrets.

Health: `/api/health` (liveness) and `/api/health/ready` (readiness incl. DB check).

## Deployment (optional, standalone)

The standalone app deploys as Docker on EC2 behind S3 + CloudFront (HTTPS end-to-end, `/api/*` routed to the backend), with SageMaker for classification and GitHub Actions for build/deploy. The hosted EC2 backend is currently paused to control cost — run locally or via Docker (`docker build -t wya-backend .`, run with `--env-file .env` and a data volume) to use it; `python3 deploy_fashionclip.py` (re)deploys the SageMaker endpoint and `python3 Test_sagemaker.py` diagnoses connectivity.

## Project structure (top level)

```text
views/        React pages (Dashboard, Closet, AIMatcher, StyleQuiz, Weather, ...)
routers/      FastAPI route modules (auth, wardrobe, ai, outfits, style, luna, health, ...)
services/     CV, fabric classification, colour matching, gap analysis, weather, trip curation
tests/        pytest suite (auth, wardrobe, outfits, health, Luna hardening, security config)
data/         JSON reference data (brands, colours, harmony rules, weather codes)
main.py       FastAPI entry point          ai_model.py / ai_matcher.py   AI orchestration
database.py   SQLite schema & helpers      auth_utils.py                 JWT auth
```

## Tests

```bash
pip install pytest httpx
pytest
```

Tests use a temporary SQLite database — your real database is never touched. They cover auth, wardrobe CRUD and cross-user isolation, health, outfit generation and rate limiting, Luna input hardening, style-DNA ownership, and secret-safe configuration.

## License

**Copyright © 2024 Ria S & Mitakshi Sinha**

This software is **source-available, not open source**. It is licensed under the **PolyForm Strict License 1.0.0** — noncommercial use only, with **no redistribution** and **no derivative works** permitted without the licensors' written consent. Commercial use of any kind requires a separate written license agreement with the copyright holders.

**Full license text:** [`LICENSE`](./LICENSE) · [PolyForm Strict 1.0.0](https://polyformproject.org/licenses/strict/1.0.0)
