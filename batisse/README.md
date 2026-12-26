<div align="center">

[![GitHub](https://img.shields.io/badge/GitHub-Batisse-black?style=flat-square&logo=github)](https://github.com/ria0304/Batisse)
<img src="https://img.shields.io/badge/React-TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/FastAPI-Python-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/Vision-OpenCV%20%2B%20Tesseract-purple?style=flat-square" />
<img src="https://img.shields.io/badge/Storage-SQLite-blue?style=flat-square&logo=sqlite" />
<img src="https://img.shields.io/badge/3D-Three.js-black?style=flat-square&logo=threedotjs" />

# Batisse — From Floor Plan to 3D Dollhouse

**Upload it. Review it. Fix it. Walk through it in 3D.**

</div>

> **Status: Active development.**

Batisse turns a 2D floor plan (JPG, PNG or PDF) into an editable, validated room-and-wall model with a known real-world scale, ready to be extruded into a 3D dollhouse view. Every detected element is a **draft the user reviews** — nothing is silently trusted.

Floor plans are flat, and picturing a space from a drawing is slow and error-prone. Home buyers and renters struggle to tell whether rooms are the size they imagine; designers retrace plans by hand in CAD just to get a first volumetric view. Batisse bridges the drawing and the model with a deterministic, transparent pipeline: it proposes, explains, and waits for you to confirm.

In ORVYNE, Batisse is the geometry service behind your home: the gateway uploads plans to it, consumes its validated geometry, and exposes room editing (add/remove/resize/connect doorways) that round-trips through Batisse's own validation.

## How it works

A user brings a plan in one of three forms:

- **Photo** — a JPG/JPEG picture of a printed plan (perspective and skew are corrected)
- **Scan / screenshot** — a PNG of a plan
- **PDF** — a multi-page PDF, one page = one floor (the text layer is read directly when present)

```mermaid
flowchart LR
    A["Upload plan<br/>JPG / PNG / PDF"] --> B["Validate<br/>content sniffing & limits"]
    B --> C["Preprocess<br/>resize · deskew · ink mask"]
    C --> D["Detect walls & rooms<br/>classical vision, no ML"]
    D --> E["Read labels & dimensions<br/>PDF text or OCR"]
    E --> F["Propose scale<br/>confirmed by user, never guessed"]
    F --> G["Build geometry<br/>walls · openings · footprint · issues"]
    G --> H["Review & fix<br/>editor / rebuild / put"]
    H --> I["Ready-for-3D gate<br/>metric scale, no blocking errors"]
    I --> J["3D dollhouse view"]
```

The system outputs:

- A **detected draft**: room polygons, wall thickness, and door/window candidates, each with a confidence value
- A **structured geometry model**: rooms, derived walls, openings, footprint, areas, and a list of issues
- **Scale proposals** from evidence in the drawing (room dimension labels such as `12'-6" x 14'-0"` or `3.5 x 4.2 m`, or a `1:100` note on a PDF) — proposed, never auto-applied
- A **processing report** that says exactly which steps ran, what was *not* attempted, and what to double-check
- A **3D-readiness gate**: 3D generation is blocked until the geometry is metric and has no blocking errors

### Detection pipeline

The detector is a **classical computer-vision pipeline, not a neural network**, and it is deliberately conservative: it would rather return nothing than invent rooms.

| Stage | What it does |
|---|---|
| **Loader** | Identifies the file from its magic bytes, renders PDF pages, extracts the PDF text layer, and rejects empty, corrupt, oversized or password-protected files |
| **Preprocess** | Resizes, applies optional perspective correction and deskew, and produces an ink mask; every step reports *applied / skipped and why* |
| **Detect** | Finds solid wall strokes, estimates wall thickness, extracts closed rooms as polygons, and flags gaps between collinear wall runs as door/window candidates for review |
| **Text** | Reads room labels and parses dimensions (feet-inches, metric, mm, comma decimals). Bare numbers are never guessed |
| **Scale** | Compares label dimensions with measured pixel sizes and proposes metres-per-pixel only when the evidence is self-consistent |
| **Geometry** | Pure, deterministic reconstruction into validated walls, footprint, areas and issues (shared walls, T-junctions, L-shapes, opening snapping) |

Confidence values are transparent heuristics, not calibrated accuracy. Door/window detections are unverified candidates flagged for review.

### Geometry model

One structured format drives the editor, the API and the 3D view:

- **Units** are either `px` (scale unknown — 3D blocked) or `m` (scale known). Geometry in metres must carry a known scale source; geometry in pixels must not.
- **Scale sources** are explicit (user reference, OCR dimension, vector note, manual) with confidence and notes.
- **Vertical quantities** (wall height, door height, sill height, slab thickness) are always metres — adjustable defaults, **never claimed to be extracted from the plan**.
- **Walls** derive from room polygons; shared edges become one interior wall, misaligned edges merge, partial overlaps split into T-junctions. Openings snap to the nearest wall; an opening away from any wall is flagged, not cut.
- **Issues** (`error` / `warning` / `info`) cover overlapping rooms, self-intersections, oversized openings, unknown scale and more. Errors block saving and 3D.

## Architecture

```mermaid
flowchart LR
    U["Browser"] --> FE["Vite frontend<br/>dashboard · workspace · 3D"]
    FE -->|"REST /api/*"| BE["FastAPI backend"]
    BE --> DB[("SQLite<br/>projects · uploads · runs")]
    BE --> PIPE["Processing pipeline<br/>loader · detect · OCR · scale · geometry"]
    BE --> FURN["Furniture & scenes<br/>assets · instances · configurations"]
```

**Frontend:** React + TypeScript + Vite, Tailwind CSS, Three.js with React Three Fiber for the dollhouse view, zustand stores (including the geometry editor with undo/redo), typed API client mirroring the backend schema.

**Backend:** FastAPI with Pydantic v2, SQLAlchemy over SQLite (geometry stored as versioned JSON), OpenCV + NumPy for preprocessing/detection, PyMuPDF for PDF rendering/text, Shapely for geometry, optional Tesseract OCR via `pytesseract`.

## Run locally

Both frontend and backend run together; Vite proxies `/api/*` to the backend. Inside the ORVYNE monorepo, prefer the root quick start (the gateway starts Batisse on port 9001); standalone development uses ports 8000/5173:

**Step 1 — Install Tesseract (optional, recommended)**

Only needed to read labels/dimensions from **image** plans. Text-layer PDFs and everything else work without it.

```bash
# macOS
brew install tesseract
# Ubuntu / Debian
sudo apt install tesseract-ocr
```

**Step 2 — Backend** (Terminal 1)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

The SQLite database and `data/` folders are created automatically on first run.

**Step 3 — Frontend** (Terminal 2)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 (standalone). If your backend runs elsewhere, change the proxy `target` in `frontend/vite.config.ts`.

Verify: `curl http://localhost:8000/api/health` (reports service status and OCR availability), or open `/docs`.

## Environment variables

All optional with safe local defaults (`backend/app/config.py`), under the `PLAN2REALITY_` prefix:

| Variable | Description |
|---|---|
| `PLAN2REALITY_DATA` | Folder for uploads, processed images and the database (default: `backend/data`) |
| `PLAN2REALITY_DB` | SQLAlchemy database URL (default: SQLite in the data dir) |
| `PLAN2REALITY_MAX_UPLOAD_MB` | Maximum upload size in MB (default: `25`) |
| `PLAN2REALITY_CORS` | Comma-separated CORS allowlist |

## API overview

All routes are under `/api`. Errors always use the shape `{"error": {"code", "message", "details"}}`.

- **Projects & uploads** — create/list/get/rename/delete projects; upload (content-sniffed, size-limited), list, preview and delete plan files
- **Processing** — run detection on a page (stored as a draft geometry), fetch the latest processing report, fetch the processed plan image
- **Geometry & scale** — get/put geometry, stateless `/geometry/rebuild` for live editing, set scale from a two-point reference, accept a proposed metres-per-pixel scale
- **Furniture** — asset CRUD/import with model files, placement instances per project
- **Scene configurations** — saved per-project scene configurations (list/get/patch/duplicate/delete)

Geometry is capped (rooms/vertices) to keep responses bounded.

## Tests

```bash
# backend (from batisse/backend/)
pip install -r requirements-dev.txt
pytest

# frontend (from batisse/frontend/)
npm ci
npm run typecheck
npm test
npm run build
```

The one test that reads labels from real rendered pixels skips automatically when the Tesseract binary is not installed.

## Common issues

| Problem | Fix |
|---|---|
| Frontend cannot reach the backend | Start the backend first and check the proxy port in `frontend/vite.config.ts` |
| OCR reported unavailable | Install `pytesseract` and the Tesseract binary; text-layer PDFs still work without it |
| Upload rejected (`extension_mismatch`, too large, password PDF) | Re-export matching the real content, raise `PLAN2REALITY_MAX_UPLOAD_MB`, or remove the password |
| `geometry_exists` when processing | Send `replace_existing: true` via the API, or use a new project |
| "No reliable scale evidence was found" | Provide a two-point scale reference with a real length |
| 3D blocked | Set a scale (pixels → metres) and fix `error` issues (overlaps, self-intersections) |
| No rooms detected on a thin-outline plan | The classical detector needs solid/thick wall strokes; the report flags thin outlines as unreliable rather than guessing |

## Known limitations

- **Classical detector, not ML.** Works for plans with solid or thick, roughly axis-aligned walls. Thin double-line, curved and diagonal walls are not reliably supported, and the report says so.
- **Openings are candidates.** Door/window detections are unverified gap candidates using default heights; vertical dimensions throughout are adjustable defaults, not measurements.
- **Scale is never guessed.** Without dimensions, a drawing ratio, or a user reference, geometry stays in pixels and 3D stays blocked. PDF vector geometry is rendered and measured from pixels, not read as vectors.
- **Not interpreted:** stairs, furniture detection from the drawing itself, fixtures, annotations. One page is one floor; multi-storey sheets are not split automatically.
- **Browser editor/viewer polish is unfinished:** the embedded 2D editor's loading from processed geometry, parts of 3D selection, and dollhouse view controls are known rough edges — the API endpoints (including stateless rebuild) are the reliable editing path today.
- **OCR needs Tesseract** for image inputs; accuracy on photos and low-resolution scans can be poor.

## Roadmap

- Complete the in-browser review loop: editor loading, 3D selection, working dollhouse controls, validation panel.
- Learned wall segmentation for thin/curved/diagonal walls; direct PDF vector measurement; multi-floor splitting; stairs/furniture detection; glTF/OBJ export.
