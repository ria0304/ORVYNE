# ORVYNE New Feature Implementation

**Date**: 2026-12-10 · **Repository**: local ORVYNE monorepo · **Scope**: `ar-vr/` (gateway + unified frontend)
**Companion document**: `ORVYNE_NEW_FEATURE_ROADMAP.md` (feature P0-1, P0-2, P0-3 and the honest-command part of P0-5)

This report describes what was actually implemented and verified in this iteration. It does not list unimplemented ideas as done; those stay in the roadmap.

---

## 1. Implemented features

### 1.1 One persistent Luna per user (P0-1 / P0-3)

- New gateway-owned companion identity, separate from transient `LunaState` and from conversational memory.
- A user's Luna is provisioned lazily on first use with defaults, and a **unique database index on `user_id`** guarantees that concurrent first requests cannot create a second robot.
- Name, shell colour, eye colour, accent colour, theme and accessory are persisted and restored across sessions and across 3D scene rebuilds.
- Luna's 3D body reads the saved palette; expression moods change her eyes, not her identity colours. Optional accessories (antenna, visor, halo) are part of the same mesh graph and are toggled by visibility, so recovery or re-customisation never duplicates geometry.
- The companion UI lives in the Home studio and offers theme presets, shell/eye swatches and accessory selection. Saved changes go through the authenticated gateway; the UI applies optimistically and **rolls back with a visible message** when the write fails.

### 1.2 Companion movement with avoidance, recovery and summon (P0-2)

- New pure steering module `lib/lunaFollow.ts`:
  - target = owner position with a small beside/behind bias;
  - comfortable stop distance while following, closer stop distance when summoned;
  - candidate-direction steering (straight first, then progressively wider angles) resolved against real wall/furniture colliders, so Luna slides around obstacles instead of entering them;
  - progress and stuck tracking; recovery to the nearest free spot beside her owner when she is lost (> 14 m) or blocked for a couple of seconds;
  - dt clamping so a tab-switch spike cannot teleport her.
- `ThreeViewer` feeds the steering module the home walls, district/city colliders and furniture colliders. The collider list is cached and rebuilt only when the furniture array changes, so this costs nothing per frame in the steady state.
- Luna faces her direction of travel while moving and turns toward her owner when still. Walk/idle limb animation is driven by actual displacement rather than raw key presses.
- `come closer` / `closer` is now a real action: the Luna controller increments a summon token that the viewer consumes; the robot walks to the owner using the same steering and recovers if blocked. Outside the world view the command fails honestly instead of pretending.
- All movement is independent of the AI provider. No LLM request is made per frame or per movement decision.

### 1.3 In-world speech bubble

- Luna's spoken/feedback text is rendered above her head in 3D (canvas sprite, wrapped to three lines with an ellipsis, full text still available in the HUD).
- The canvas is redrawn only when the speech text or active state changes; the texture is disposed with the robot.

---

## 2. Files changed

### Backend (`ar-vr/backend`)
| File | Change |
|---|---|
| `app/database.py` | Added `LunaCompanion` model and `ux_luna_companion_user` unique index |
| `app/luna_companion.py` | **New**: provisioning, validation/normalisation, serialisation |
| `app/schemas.py` | Added `LunaCompanionUpdate` (strict: extra fields forbidden, hex pattern, bounded name, theme/accessory literals) |
| `app/main.py` | Added `GET /api/luna/companion` and `PUT /api/luna/companion` |

### Backend tests
| File | Change |
|---|---|
| `ar-vr/tests/test_luna_companion.py` | **New**: 15 tests (auth, single provisioning, uniqueness, persistence, normalisation, isolation, invalid input, rollback of rejected updates) |

### Frontend (`ar-vr/frontend/src`)
| File | Change |
|---|---|
| `lib/lunaFollow.ts` | **New**: pure follow/avoidance/recovery/summon steering |
| `lib/lunaFollow.test.ts` | **New**: 11 tests |
| `lib/luna.ts` | Appearance/profile types and presets, accessory meshes, speech bubble, companion follow integration |
| `lib/luna.test.ts` | Extended to 9 tests (appearance, accessories, profile normalisation, speech wrapping, wall-aware follow) |
| `components/ThreeViewer.tsx` | Summon token, appearance sync, collider-aware follow, displacement-driven animation, speech bubble |
| `components/LunaCompanion.tsx` | Theme/colour/accessory customisation controls |
| `hooks/useLunaController.ts` | `onComeCloser` action; honest fallback when no world is mounted |
| `pages/BatissePage.tsx` | Companion profile load/save with rollback, summon token, viewer/HUD wiring |
| `styles/global.css` | Companion swatch styles |
| `tests/e2e/luna-companion.spec.ts` | **New**: 3 browser tests (customise + persist + reload, failed-save rollback, per-account isolation) |

---

## 3. Database and API changes

### Database
- New table `luna_companions` (created by the existing `Base.metadata.create_all` on startup; additive only, no existing table or column altered):
  - `id`, `user_id` (unique via `ux_luna_companion_user`), `name`, `shell_color`, `eye_color`, `accent_color`, `theme`, `accessory`, `created_at`, `updated_at`.

### API
| Method | Path | Behaviour |
|---|---|---|
| `GET` | `/api/luna/companion` | Returns the caller's Luna, provisioning defaults on first use. Requires ORVYNE JWT. |
| `PUT` | `/api/luna/companion` | Updates name/colours/theme/accessory. 422 on invalid colour, theme, accessory, blank name, too-long name or unknown field. |

Both endpoints are scoped to the authenticated user; there is no id parameter that could address another user's companion.

---

## 4. Integration status

| Integration | Status |
|---|---|
| Gateway auth ↔ companion endpoints | Verified live against uvicorn on :8001 (two accounts, unique row, update, restore, 422) |
| Companion profile ↔ 3D robot | Verified by unit tests and by the new Playwright spec (UI writes → gateway stores → reload restores the pressed swatches) |
| Summon ↔ Luna controller ↔ 3D follow | Verified by unit tests and the `luna-chat` Playwright command matrix (the `closer` command executes locally without contacting the chat provider) |
| AI provider independence | Movement/identity code paths make no provider calls; existing mock/live chat labelling unchanged |
| Cross-user isolation | Verified by backend tests and the browser spec (`each account has its own Luna`) |

---

## 5. Testing results

All commands were run locally in this workspace. No remote service or repository was used.

| Check | Result |
|---|---|
| Backend pytest (`PYTHONPATH=backend pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py`) | **392 passed, 8 skipped, 0 failed** (31.9 s) |
| Frontend unit tests (`npm test`) | **313 passed in 44 files** |
| TypeScript (`tsc --noEmit`) | **passed**, 0 errors |
| Production build (`npm run build`) | **passed** (352 ms) |
| Playwright `luna-chat.spec.ts` | **12 passed** (52.7 s) — includes all 10 command intents |
| Playwright `world-controls.spec.ts` + `orvyne-journeys.spec.ts` | **22 passed** (50.6 s) |
| Playwright `interaction-systems.spec.ts` tests 7–8 | **2 passed** (11.8 s) |
| Playwright `luna-companion.spec.ts` (new) | **3 passed** (15.6 s) |

The two ignored backend files (`test_presence.py`, `test_home_visit_access.py`) are the previously documented Starlette `TestClient` nested-WebSocket deadlock, not product failures.

---

## 6. Performance results

- **Bundle**: `BatissePage` 426.62 kB (gzip 128.87 kB); `three-addons` 715.72 kB (gzip 180.58 kB); CSS 43.47 kB (gzip 8.41 kB). The companion additions are a few kB in the page chunk; no new dependency was added.
- **Runtime**: one robot steered per frame with at most 8 candidate directions; collider lists are cached by furniture identity; the speech canvas redraws only on speech changes; no AI inference occurs in the animation loop. No FPS measurement was taken, same as the rest of the project (roadmap P2 performance work remains).

---

## 7. Remaining work

1. **Multiplayer Luna (P0-4)** — render other users' companions from the presence channel with owner-scoped identity and no private data. Requires a presence payload extension and a two-user browser run.
2. **P1 lifestyle features** from the roadmap: virtual pets, smart-home scenes, home activities, photography albums, destinations.
3. Full Playwright suite and performance profiling (existing project-wide gaps).
4. WebSocket pytest deadlock (Starlette limitation) remains.

## 8. External dependencies

None added. The feature uses only the existing FastAPI/SQLAlchemy gateway stack and React/Three.js frontend stack. No new package, cloud service or credential was introduced.

## 9. Known limitations

- The follow system is collider-aware steering with recovery, not a full navmesh/A* planner; complex concave obstacles rely on the recovery fallback.
- Themes are palette presets; they do not yet change animation style.
- The 3D speech bubble truncates to three lines (full text remains in the HUD).
- Companion rendering in multiplayer is not implemented (only the local owner's robot is drawn).
- The new browser spec runs against a live local gateway, like the rest of the e2e suite; it is not a mocked unit test.
