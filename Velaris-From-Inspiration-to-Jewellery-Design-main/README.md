<div align="center">

[![GitHub](https://img.shields.io/badge/GitHub-Velaris-black?style=flat-square&logo=github)](https://github.com/ria0304/Velaris-From-Inspiration-to-Jewellery-Design)
<img src="https://img.shields.io/badge/React-TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/FastAPI-Python-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/AI-OpenRouter%20Fallback%20Chain-purple?style=flat-square" />
<img src="https://img.shields.io/badge/Storage-SQLite-blue?style=flat-square&logo=sqlite" />

# Velaris — From Inspiration to Jewellery Design

**Type it. Sketch it. Upload it. Get a jewellery design you can actually build.**

> **Status: Active development.**

</div>

VELARIS transforms natural language descriptions, sketches, or inspiration photos into design concepts, jeweller-ready spec sheets, parametric CAD views, and exportable PDFs. Custom jewellery design is slow and built on miscommunication — customers struggle to describe what they want, jewellers spend hours interpreting vague briefs. Velaris bridges the idea and the workshop: the deterministic CAD engine keeps every view geometrically consistent with the spec, while a multi-model AI fallback chain handles interpretation.

Inside ORVYNE, Velaris powers the jewellery workshop behind the gateway: catalogue pieces with real pricing and ownership, plus generated designs you can save, regenerate and wear on your avatar.

## How it works

```mermaid
flowchart LR
    A["Idea<br/>text · sketch · photo"] --> B["Preprocess (fail-soft)<br/>type & gemstone hints"]
    B --> C["LLM design generation<br/>configurable fallback chain"]
    C --> D["Structured spec<br/>metal · stone · cut · setting · cost"]
    D --> E["Manufacturing notes<br/>metal + setting + complexity"]
    D --> F["Parametric CAD engine<br/>SVG views · DXF · dims"]
    F --> G["Presentation board & PDF<br/>CAD vectors + realistic renders"]
```

The system outputs:

- A **type-accurate visual concept** — ring, necklace, pendant, earrings, bracelet, brooch, tiara, each rendered with its own silhouette across multiple views
- A **structured specification sheet** (type, metal, stone, cut, style, setting, occasion, sizing, cost breakdown)
- **Dynamic manufacturing notes** specific to the chosen metal, setting type, and complexity
- A **presentation board** combining CAD vector views with realistic renders
- An **exportable PDF** (with a geometry-faithful DXF attached) a jeweller can quote from — concept drawings, labelled as not manufacturing-validated

### The CAD engine

One canonical millimetre-space model is the single source of truth for the SVG views, the DXF export and the dimensions table — there is no LLM call in the primary rendering path, so front/side/perspective/back always agree with each other and with the spec. Settings (prong/bezel/halo/cathedral), per-cut stone proportions and clearance rules live in the model; the DXF writes every primitive of the requested view on proper layers at true mm scale, carries a `CONCEPT - NOT FOR MANUFACTURE` label, and round-trips through tests. If the CAD engine itself ever raises, the concept renderer falls back through a separate free-model chain to a static template — deliberately independent of the design-generation chain.

Previews layer on top: an optional diffusion "beauty" render (Hugging Face) with a procedural Pillow renderer as the always-available fallback, disk-cached by spec hash so identical designs are never generated twice.

### Deep learning modules

Four optional, independently trainable modules sit alongside the LLM flow. Each fails soft — the app runs exactly as before if a module isn't trained — and activates automatically once its checkpoint/weights/index appears under `backend/ml/checkpoints/`:

| Module | Feeds design generation? | Standalone endpoint |
|---|---|---|
| Type classifier (EfficientNet-B0 CNN) | Yes — resolves the piece type from sketch/photo | `/api/classify-type` |
| Style classifier (binary CNN) | No (API-only) | `/api/classify-style` |
| Gemstone detector (YOLOv8, OWL-ViT zero-shot fallback) | Yes — stone hint passed to the LLM | `/api/detect-gemstones` |
| Similarity search (CLIP embeddings) | No (API-only) | `/api/find-similar` |

Training pipelines live offline in `ml_training/` (not deployed, not run by the server); inference dependencies are in `requirements.txt`, training-only extras in `requirements-ml.txt`. `/api/health` reports each module's readiness without forcing model loads. Modules 2 and 4 are currently API-only — nothing in the design flow or UI calls them yet.

## Architecture

```mermaid
flowchart LR
    U["Browser"] --> FE["React frontend<br/>input · board · advisor · trends"]
    FE -->|"REST /api/*"| BE["FastAPI backend"]
    BE --> DB[("SQLite<br/>saved designs")]
    BE --> LLM["OpenRouter<br/>fallback chain"]
    BE --> CAD["CAD engine<br/>SVG · DXF · dims"]
    BE --> ML["ML modules 1–4<br/>fail-soft, optional"]
    BE --> REN["Renderers<br/>PIL procedural · diffusion"]
    GW["ORVYNE gateway"] -.->|"jewellery provider<br/>service-token protected"| BE
```

**Frontend:** React + TypeScript + Vite, Tailwind CSS, sanitized SVG rendering (DOMPurify). **Backend:** FastAPI with slowapi rate limiting, SQLite (WAL) storage, OpenRouter multi-model fallback client, ReportLab PDF/DXF export, and the CAD/ML/render packages above. API routers are service-token protected when `SERVICE_AUTH_TOKEN` is configured (required in production/staging).

## Run locally

Both frontend and backend run together; Vite proxies `/api/*` to the backend. Inside ORVYNE, run Velaris on port 9004 behind the gateway instead (see the root README); standalone development uses 3000/5173:

```bash
cp .env.example .env   # set OPENROUTER_API_KEY (https://openrouter.ai/keys)

# backend (Terminal 1)
pip install -r requirements.txt
uvicorn main:app --reload --port 3000

# frontend (Terminal 2)
npm install
npm run dev
```

Open http://localhost:5173 standalone. `velaris.db` is created automatically on first run; without trained checkpoints the ML modules simply stay inactive (expected — check `/api/health`). Optional Tesseract-free design generation needs only the OpenRouter key; diffusion renders additionally need `HUGGINGFACE_API_KEY`.

| Variable | Description |
|---|---|
| `OPENROUTER_API_KEY` | Required — design generation |
| `MODEL_FALLBACK_CHAIN` | Comma-separated OpenRouter slugs (optional) |
| `SERVICE_AUTH_TOKEN` | When set, every API request must present it (required in production/staging) |
| `HUGGINGFACE_API_KEY` / `BEAUTY_HF_MODEL` | Enables diffusion beauty renders (optional; PIL fallback otherwise) |
| `VELARIS_DB_PATH`, `ALLOWED_ORIGINS`, checkpoint/info paths | Defaults suit local development — see `.env.example` |

## API overview

- **Design & storage** — generate a full design package from text/sketch/photo; save/list/delete designs; export PDF; gifting advisor; trend intelligence; health
- **Visuals & CAD** — concept SVG, deterministic CAD SVG, DXF export, realistic/beauty renders, presentation board, sketch processing utility
- **ML modules** — `/api/classify-type`, `/api/classify-style`, `/api/detect-gemstones`, `/api/find-similar`

## Tests

No API keys or trained models needed for the hermetic suites:

```bash
pip install pytest
pytest tests/test_smoke.py                                                        # health, save/list/delete, rejections
pytest tests/test_pipeline.py -k "not live and not ml_health and not gemstone_hint"  # CAD/DXF/render/PDF
```

The remaining pipeline tests initialize real ML modules through their endpoints and need trained checkpoints plus downloaded datasets under `ml_training/data/`.

## Known limitations

- **CAD output is schematic, not production CAD.** Ring geometry is the most complete; other types use simplified silhouettes, and the DXF is a 2D concept export (no solids), labelled not for manufacture. Dimensions/weights are estimates from heuristics.
- **Coverage uneven by type:** only one brooch motif is illustrated; the type classifier has no labelled data for brooch/pendant/tiara (keyword fallback) and its smallest class is underrepresented; the style classifier uses weak caption-derived labels.
- **Modules 2 and 4 are API-only**, and sketch preprocessing is a standalone utility rather than part of the design flow.
- **Two LLM chains exist** (design generation vs SVG fallback) with different failure modes; smaller fallback models may struggle with strict JSON schema — reorder `MODEL_FALLBACK_CHAIN` toward stronger models if validation fails.
- Local-only deployment today (no Dockerfile/hosted instance in this repo).

## Roadmap

- Wire style/similarity modules into the UI; fuller per-type CAD with 3D/STEP export; virtual try-on overlay; Docker + Postgres deployment.
