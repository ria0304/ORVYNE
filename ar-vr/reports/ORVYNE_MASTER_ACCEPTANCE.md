# ORVYNE Master Acceptance Report

**Snapshot**: `ORVYNE-main_2.zip`, sha256 prefix `63e9836c5eaac50b` (no `.git`, commit unknown)
**Verification date**: 2026-12-07
**Environment**: cloud container, Python 3.x with only pytest/pydantic/starlette installed, Node 22, no network installs. No ORVYNE services were running.
**Verification type**: static code audit plus one executed pure-logic test file. This report does **not** claim the application was started, built or browser-tested.

## 1. What was and was not run

| Check | Result |
|---|---|
| Backend pytest suite | NOT RUN (FastAPI/SQLAlchemy not installed, installs blocked) |
| Frontend vitest | NOT RUN (`node_modules` absent) |
| `tsc` type check / Vite build | NOT RUN (React/Three types absent) |
| Playwright journeys | NOT RUN (no browser-reachable services) |
| Service health (8001, 9001-9004, 5173) | NOT CHECKED |
| `lib/tryOnCompare.test.ts` (6 tests) | PASSED via a minimal vitest-compatible shim (not real vitest) |
| 33-step end-to-end journey | NOT EXECUTED. No step is claimed verified |
| Screenshots | NONE captured |

Test counts in older reports (323 backend, 215 frontend, "113 of 118" or "4 passed, 31 failed" Playwright) are **unverified here** and contradict each other, so none is repeated as current.

## 2. Findings from the static audit

- **Gateway auth**: of 103 routes in `backend/app/main.py`, only `/api/health` has no auth dependency. Path-style `{user_id}` navigation routes ignore the path value and use the token user. Project geometry returns 403 for a project that is not the caller's. Room door/window state is stored per authenticated user. Static reading supports user isolation; it has not been exercised by a two-user test in this run.
- **Colour tokens** match the spec: jade `#7fbfa8` (WYA), amber `#e0a86a` (TryOn), amethyst `#b49ae0` (VELARIS), rose `#e08aa8` (Luna). The earlier matrix quoted boutique body colours as accents; corrected.
- **TryOn** produces image previews from the TryOn service, not a 3D garment on the saved ORVYNE avatar. Previously each new preview erased the last, so looks could not be compared.
- **Mall**: 3 of 18 venues are wired stations (WYA, TryOn, VELARIS). The other 15 are display-only and are DECORATIVE ONLY under the vision's definition of a store.
- **Multiplayer / home visits**: not implemented. Documented as a future milestone.

## 3. Change made in this pass

**TryOn compare tray** (matrix row "Garment comparison": NOT IMPLEMENTED to PARTIAL)
- `frontend/src/lib/tryOnCompare.ts`: pure state helpers (max 3 looks, one per garment, oldest dropped, invalid input ignored).
- `frontend/src/lib/tryOnCompare.test.ts`: 6 regression tests, executed via shim.
- `frontend/src/components/TryOnWorkspace.tsx`: optional `looks` / `onRemoveLook` props render a labelled side-by-side strip (shown when 2 or more looks exist); a broken image removes its look.
- `frontend/src/pages/BatissePage.tsx`: records each successful preview, removes a look when its URL fails.
- Not type-checked, built or viewed in a browser. First action for the next run: `npm run typecheck && npm test && npm run build`.

## 4. Status by capability (evidence-based)

| Capability | Status | Basis |
|---|---|---|
| Registration, login, JWT, per-user scoping | UNVERIFIED | Code reads correct; no run |
| Avatar creation and persistence | UNVERIFIED | Code and tables exist; no run |
| One avatar across WYA / TryOn / VELARIS | PARTIAL | World avatar is outfitted via `avatarOutfit`; TryOn previews come from TryOn's own body |
| Neighbourhood movement, collision | UNVERIFIED | Unit tests exist but were not run |
| Home (BATISSE) and furniture persistence | UNVERIFIED | Backend routes exist; BATISSE downstream not run |
| Luna chat, memory, tools | UNVERIFIED | Tests exist, not run; live mode needs WYA |
| WYA wardrobe | PARTIAL | Needs live WYA |
| TryOn | PARTIAL | Image-based; compare tray added |
| VELARIS | PARTIAL | Mesh generation needs the downstream service |
| Fashion street / mall stores | PARTIAL | 3 functional stations; 15 decorative |
| NPCs, vehicles | UNVERIFIED | Logic with unit tests; not run |
| Multiplayer, home visits | NOT IMPLEMENTED | |
| Persistence across logout/login, second-user isolation | UNVERIFIED | |

No percentage is given: there is no consistently defined acceptance matrix in the repo, and earlier figures (73%, 78%, 82%) disagreed with one another.

## 5. Known defects and report contradictions

1. Earlier reports gave three different completion figures (73%, 78%, 82%).
2. Earlier reports cited both "4 passed, 31 failed" and "113 of 118 passed" for Playwright.
3. Earlier matrix marked many rows COMPLETE while its own Playwright run was largely failing or not run.
4. `TryOnWorkspace.tsx` uses hard-coded rgba colours instead of design tokens (cosmetic).
5. `_mutate_world_map` does a read-modify-write on JSON state without row locking; concurrent door toggles could lose one update (low severity).

## 6. Remaining work

1. Install dependencies and run backend pytest, vitest, tsc and build; record real counts.
2. Start services via `scripts/dev_services.py`, check health, run Playwright; capture screenshots for the 11 required views.
3. Run the 33-step journey including a second user.
4. Make the 15 decorative mall stores functional or remove the claim.
5. Show the saved avatar in the fitting room (3D garments) rather than TryOn's stand-in body.
6. Multiplayer and home visits as a separate milestone.

## 7. Limitations of this report

Everything marked UNVERIFIED rests on reading code only. Nothing here should be read as evidence that the application runs.
