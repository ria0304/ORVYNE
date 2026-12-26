<div align="center">

[![GitHub](https://img.shields.io/badge/GitHub-TryOn-black?style=flat-square&logo=github)](https://github.com/ria0304/TryOn)
<img src="https://img.shields.io/badge/React-TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/FastAPI-Python-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/AI-rembg%20%2B%20MediaPipe%20%2B%20FashionCLIP-purple?style=flat-square" />
<img src="https://img.shields.io/badge/3D-React%20Three%20Fiber-orange?style=flat-square&logo=three.js" />
<img src="https://img.shields.io/badge/Storage-SQLite-blue?style=flat-square&logo=sqlite" />

# TryOn — Build, Compare, and Perfect Outfits

**Upload it. Cut it out. Dress it up. Compare the looks.**

> **Status: Active development.**

</div>

TryOn turns any clothing screenshot — Pinterest, Instagram, an online store — into a clean transparent garment cutout, fits it to a virtual mannequin, and lets you build, save, and compare full outfit combinations. It is built around **fast outfit composition** rather than slow, one-at-a-time photorealistic rendering: planning an outfit from saved screenshots is clumsy without it, and single-image generators are useless for comparing variations quickly.

Inside ORVYNE, TryOn is the fitting room behind the gateway: previews feed saved looks you can wear anywhere in the world, with the same avatar and ownership guarantees as the rest of the product.

## How it works

```mermaid
flowchart LR
    A["Garment screenshot<br/>Pinterest · store · gallery"] --> B["Upload<br/>POST /api/uploads/garment"]
    B --> C["Cut out<br/>rembg + canonical extraction"]
    C --> D["Classify<br/>category · colour · fabric"]
    D --> E["Garment Library<br/>reusable per-user pieces"]
    E --> F["Fit to mannequin<br/>2D paper-doll or 3D shell"]
    F --> G["Build · save · compare outfits"]
    G --> H["Export the look<br/>Runway Photobooth card"]
```

The pipeline in detail:

- **Background removal** (`rembg`) produces the transparent cutout.
- **Canonical garment-only extraction** then strips leftover head/limb/hand pixels (via BlazePose), records contours and bounding box — and deliberately never fills holes, mirrors missing fabric, or drops disconnected parts, so a saved asset only ever contains photographed garment pixels.
- **Automatic tagging:** zero-shot category suggestion (FashionCLIP, with an aspect-ratio heuristic fallback), dominant colour via KMeans clustering mapped to a named colour dictionary, and fabric suggestion from texture/pattern rules ported from the WYA project.
- **Fitting:** MediaPipe BlazePose landmarks drive a thin-plate-spline warp onto the 2D paper-doll mannequin; the 3D mannequin drapes garments as a silhouette-fitted shell wrapping around the body so looks read as worn from front, sides and back. Feminine/masculine/neutral avatars are selectable.
- **Outfit work:** a drag/resize/rotate/flip/lock builder canvas, outfit library with dress-vs-top/bottom exclusivity, Compare Mode (lock pieces, cycle the rest), a stylist progression layer (XP, gated quests, style meter), and magazine-style Runway Photobooth exports.

## Architecture

```mermaid
flowchart LR
    U["Browser"] --> FE["React frontend<br/>builder · wardrobe · compare"]
    FE -->|"REST, X-User-Id"| BE["FastAPI backend"]
    BE --> DB[("SQLite<br/>users · garments · outfits")]
    BE --> CV["Vision services<br/>rembg · BlazePose · FashionCLIP<br/>warp · layering · fitting"]
    BE --> FS[("Local storage<br/>uploads · cutouts")]
    GW["ORVYNE gateway"] -.->|"fitting-room provider<br/>when running inside ORVYNE"| BE
```

**Frontend:** React 19 + TypeScript + Vite, Tailwind CSS, Three.js/React Three Fiber for the 3D mannequin, motion + lucide icons. **Backend:** FastAPI + SQLAlchemy/SQLite, Pydantic schemas matching the frontend types. **Vision:** `rembg`, FashionCLIP (with heuristic fallback), MediaPipe BlazePose, OpenCV/SciPy TPS warping, Pillow.

## Run locally

Both frontend and backend must run simultaneously. Inside ORVYNE, run the backend on port 9003 behind the gateway instead (see the root README); standalone development uses 8000/3002:

**Backend** (Terminal 1)

```bash
cd backend
python -m venv venv && source venv/bin/activate   # optional but recommended
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

The SQLite database (`backend/tryon.db`) is created automatically on first run.

**Frontend** (Terminal 2)

```bash
npm install
npm run dev
```

Register a guest account (`POST /api/users`) and send the returned id as `X-User-Id` on requests — there is no password login; the frontend handles this automatically and self-heals on stale ids. The frontend reads the backend URL from `VITE_API_URL` (default `http://localhost:8000`). Open http://localhost:3002 standalone.

Note: the first classification downloads FashionCLIP weights (~600MB) and caches them — the first run needs outbound network access.

## API overview

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/users` | Register a guest account (seeds the default catalog) |
| `GET` | `/api/meta/categories` | Category list + avatar layering order |
| `GET/POST/PATCH/DELETE` | `/api/garments…` | Per-user garment library CRUD (`?category=`, `?search=`, batch by categories) |
| `GET/POST/DELETE` | `/api/outfits…` | Outfit library (dress exclusivity enforced) |
| `POST` | `/api/uploads/garment` | Upload → cutout URL, warped URL, canonical asset (bbox/contours/confidence/warnings), suggested category/colour/fabric |
| `POST` | `/api/analyze-garment`, `/api/reconstruct-3d` | Strap/back-topology analysis and 3D ribbon control-point specs |
| `GET` | `/api/health` | Health check |

Uploads are content-type-normalized and magic-byte-checked with dimension/pixel limits; static exposure is limited to the uploads/cutouts/warped mounts.

## Evaluation

Separate from the pytest suite, `backend/evaluation/` measures **how good the fitting is**: baseline comparison (resize/affine/TPS variants) and an ablation study, run the app's own warping/landmark functions against procedurally generated garment silhouettes (no photo dataset ships in this repo). Reported honestly: plain multi-point TPS wins raw landmark distance by construction; the proposed method's edge is silhouette fit and a flare-distortion metric. Methodology and harness limitations live in `../report/TryOn-main/backend/evaluation/eval_README.md`.

## Tests

```bash
cd backend
pip install -r requirements.txt   # includes pytest
pytest
```

The suite runs real dependencies wherever feasible (real `rembg`, MediaPipe, KMeans, OpenCV analysis) through a FastAPI test client against isolated SQLite databases — covering segmentation guarantees, classification branches, colour/fabric detection, warp/layering/fitting math, and API auth/isolation. Known gaps: CLIP inference itself is validated via the WYA project it was ported from rather than exercised here; fabric rules are tested on synthetic imagery; outfit-endpoint and strap-analysis coverage is thinner than the rest.

## Known limitations

- Fitting targets a single standing-mannequin pose; other poses need pose-conditioned deformation. Fabric "folds" are procedural distortion, not cloth simulation.
- Cross-avatar (feminine/masculine/neutral) fit quality is the least-verified area in-browser; extreme flared hems can show a faint seam at back-centre.
- Storage is local disk and deployment is local-only today; S3 + hosted CI/CD are planned.

## Acknowledgements

- The WYA project, from which the garment classification and fabric classification logic was ported.
