# ORVYNE Complete Repository Audit

**Date:** 2026-12-11 · **Scope:** local repository only · **No GitHub/remote operations performed.**

This audit is based on reading the implementation, not on READMEs, prior acceptance
percentages or docstrings. Every status below is evidence-backed; where a claim could
not be verified it is marked UNVERIFIED.

Status definitions: **COMPLETE** (implemented and verified), **PARTIAL** (exists but
incomplete), **BROKEN** (does not work correctly), **MISSING**, **BLOCKED** (needs
external credentials/infrastructure/hardware/checkpoints), **UNVERIFIED**.

## 1. Repository structure

```
ORVYNE-main/
├── ar-vr/                    # integration gateway + unified frontend (the product shell)
│   ├── backend/app/          # FastAPI gateway: main.py (169 routes), database.py, auth.py,
│   │                         # services/ (batisse, wya, tryon, velaris adapters), luna_*.py,
│   │                         # mall.py, presence.py, crafting_service.py, progression_service.py
│   ├── frontend/src/         # React 19 + Three.js: pages/, components/, hooks/, lib/
│   ├── tests/                # 37 pytest files
│   ├── scripts/              # dev_services.py, backup_db.py
│   ├── reports/              # historical acceptance/progress reports (stale)
│   └── docker-compose.yml    # postgres + gateway + frontend
├── batisse/                  # floor plan -> 2D editor -> 3D home
│   ├── backend/app/          # FastAPI, OpenCV detection, geometry builder, furniture
│   └── frontend/src/         # React + Three.js editor/viewer
├── WYA-Whats-Your-Aesthetic-main/  # wardrobe intelligence + Luna LLM provider
├── TryOn-main/               # image-based fitting + procedural 3D garment
├── Velaris-From-Inspiration-to-Jewellery-Design-main/  # jewellery AI + CAD/PDF/DXF
├── luna-stylist-main/        # standalone Luna client + small FastAPI BFF
├── .github/workflows/ci.yml  # gateway/backend + frontend + docker smoke + Playwright
├── arvr_integration.db       # stray root DB copy (runtime data, gitignored)
└── README.md                 # contained merge-conflict markers (now resolved)
```

## 2. Architecture and dependencies

- **Gateway (`ar-vr/backend`)** is the only authenticated boundary. It issues ORVYNE JWTs
  (HS256, `token_version` revocation, PBKDF2-SHA256 password hashing), stores coordination
  state in SQLite (Postgres supported by compose), and adapts to four downstream FastAPI
  services over HTTP.
- **Downstream services** are independent FastAPI apps with their own SQLite storage:
  BATISSE `:9001`, WYA `:9002`, TryOn `:9003`, VELARIS `:9004`. The gateway never merges
  their databases.
- **Frontend** is React 19 + Three.js, talking only to the gateway (`lib/api.ts`).
- **Luna** exists three times: gateway orchestration (`luna_*.py`), WYA's LLM router, and the
  standalone `luna-stylist-main` client/BFF. The gateway is authoritative for state,
  context, memory and tools; WYA is the live text-generation provider.

## 3. Feature inventory and status

| Area | Where | Status | Evidence summary |
|---|---|---|---|
| ORVYNE auth (register/login/logout/restore) | gateway `auth.py`, `main.py`, `frontend/lib/auth.tsx` | COMPLETE | JWT + revocation; no email verification/reset (MISSING) |
| World/home navigation (walk/orbit/vehicles/NPCs/portals) | `frontend/pages/BatissePage.tsx`, `ThreeViewer.tsx`, `lib/*` | COMPLETE | Walk, collision, doors, cruiser, VR; render loop now respects live pause state |
| BATISSE floor-plan pipeline | `batisse/backend/app/processing/*` | COMPLETE | Upload validation, preprocessing, wall/room detection, OCR, scale, geometry |
| BATISSE 2D editor | `batisse/frontend/.../PlanEditor.tsx` | BROKEN→repaired | Sync effect reverted every edit; undo pushed post-edit state; saved geometry was never restored |
| BATISSE 3D viewer | `batisse/frontend/src/three/*` | PARTIAL→repaired | Wall extrusion was below the floor and shifted; zero-area opening panels; export callback invoked on mount; roof/top controls were dead |
| BATISSE furniture | `batisse/backend/routers/furniture.py`, frontend store | PARTIAL | Persistence is real; placement defaults to origin, validation is client-only |
| BATISSE auth | `batisse/backend/routers/*` | MISSING | No auth dependency on any route; `owner_id` unused |
| Starter home + BATISSE link | gateway `main.py` (`/api/home/starter`), frontend | COMPLETE | Persistent starter assignment; self-host geometry call had a wrong signature (repaired) |
| Furniture/inventory/rooms persistence | gateway `main.py`, `database.py` | COMPLETE | User-scoped, validated; collection restore no longer drops world state/material overrides |
| WYA wardrobe CRUD + AI | `WYA/routers`, `services`, `ai_model.py` | PARTIAL | CRUD real; FashionCLIP fallbacks are silent; shoe subtype was lost (repaired) |
| WYA style DNA / gap / green score / evolution | `WYA/services`, `routers/style_router.py` | PARTIAL | Heuristic scores presented as AI; aura endpoint 500 (repaired); evolution parsing (repaired) |
| WYA outfit round-trip | `WYA/routers/outfit_router.py` | BROKEN→repaired | Server/client contract disagreed (`items` vs `item_ids/is_daily`) |
| TryOn image fitting | `TryOn-main/backend/services/*`, `src/*` | PARTIAL | Real NumPy/OpenCV warp + procedural 3D; not cloth simulation |
| TryOn photorealistic pipeline | `TryOn-main/backend/routers/tryon.py` | PARTIAL→repaired URL contract | Frontend sent absolute URLs the backend rejected; same-origin URLs now resolve |
| TryOn auth | `TryOn-main/backend/auth.py`, frontend login | PARTIAL | Guest id only; PIN never checked; static mounts unauthenticated |
| VELARIS design generation | `Velaris/backend/design.py` | COMPLETE (needs OpenRouter key for live) | Real LLM chain; deterministic CAD fallback |
| VELARIS ML classifiers | `Velaris/backend/ml/*` | BLOCKED | No checkpoints, no torch/ultralytics in environment; latent `_TRANSFORM` NameError repaired |
| VELARIS CAD/PDF/DXF | `Velaris/backend/cad`, `pdf_generator.py` | COMPLETE (concept-grade) | mm-scale DXF, PDF with attached DXF; concept/not-for-manufacture disclaimer added |
| VELARIS saved designs | `Velaris/backend/storage.py` | COMPLETE in VELARIS, gateway mirror was MISSING→repaired | Gateway `DesignSaves` was never written |
| VELARIS auth | `Velaris/main.py` | MISSING | All endpoints public, designs global |
| Luna chat/context/memory/tools/proactive | gateway `luna_*.py`, WYA `luna_router.py` | PARTIAL | Live/mock labelled; memory crash and context session-close repaired |
| Luna world commands | `frontend/lib/lunaCommands.ts`, `useLunaController.ts` | PARTIAL | follow/stay execute; some actions honestly refuse |
| Mall + wallet | gateway `mall.py`, `frontend/MallShop.tsx` | COMPLETE | Server-authoritative ledger; trade atomicity and reward replay repaired |
| Social/friends/home visits | gateway `main.py`, `SocialPanel.tsx` | COMPLETE | Persisted; block/visit policy enforced; CORS header repaired |
| Multiplayer presence | gateway `presence.py`, `usePresence.ts` | PARTIAL | Single-process in-memory hub; no TTL on visit sessions |
| Crafting/progression | gateway `crafting_service.py`, `progression_service.py` | PARTIAL | Persisted and idempotent; node/station coordinates are client-supplied |
| Avatar | gateway `avatar_generation.py`, frontend | COMPLETE | Parametric/photo-derived model; explicitly not photogrammetry |
| Gallery/captures | gateway `main.py`, `GalleryPanel.tsx` | COMPLETE | PNG magic + size validated, per-user dirs |

## 4. Working functionality (verified)

- Gateway auth, session restore, user isolation on furniture/inventory/looks/captures/social.
- 3D world: walking, collision, doors, portals, NPC schedule, cruiser, VR entry, day/night.
- BATISSE upload → detection → geometry → scale → 3D home, now with an editable, restorable 2D/3D editor.
- Wardrobe station, fitting room, jewellery display case routed through authenticated gateway endpoints.
- Server-authoritative wallet with an append-only ledger; atomic trade execution.
- Luna mock/live chat with explicit source labelling and per-user memory.
- Mall shopping, inventory updates, crafting, progression, commissions, friend/visit permissions.

## 5. Partially implemented

- BATISSE openings detection (`needs_review` candidates), dimension extraction (parsed but not applied), multi-page selection (API only, no UI), furniture placement validation.
- WYA AI: FashionCLIP loads if available, otherwise silent histogram/heuristic fallbacks; gap/green/evolution scores are heuristics.
- TryOn: photorealistic CatVTON path blocked; strap "CV" is URL substring matching (now labelled as heuristic); canonical mesh wrap now follows row width.
- Luna: context fetchers, intent engine, tools and proactive engine are real but uneven; no chat→tool dispatch.
- Presence: single-process hub, no message rate limit, mute cache unused.
- Crafting: client-supplied node positions.

## 6. Broken functionality found (and repairs)

| Defect | Cause | Repair |
|---|---|---|
| Trade accept could half-apply / double-apply | Multiple committed transactions + status check outside lock | `mall.execute_trade` performs credits, items and status in one locked transaction; regression tests added |
| Daily/weekly rewards replayable | Client-supplied idempotency key | Server-derived per-day/per-week key |
| Luna chat 500 for any user with a memory | Memories forwarded as chat history with `m["role"]` | Real `LunaMessage` history forwarded |
| Vehicle session shared globally | One row per `vehicle_id` | Additive `user_vehicle_sessions` table scoped per user |
| Private email exposed as display name | `_account_public` fell back to `acc.email` | Derived handle / `Resident <id>`; email-like usernames redacted |
| Home-visit preflight blocked by CORS | `X-Visit-Host-Id` not in `allow_headers` | Header allowed |
| Self-host BATISSE geometry 500 | Endpoint called with one arg instead of `(request, user)` | Correct call |
| Collection restore dropped material overrides / world state | Wrote a non-existent ORM attribute; reset world_state | Added additive column; preserves prior world state |
| PostgreSQL DDL rejected integer boolean default | `BOOLEAN DEFAULT 1` | `BOOLEAN DEFAULT TRUE` |
| Session leaks | `db.close` without call | `db.close()` |
| Gateway→VELARIS similarity 404 | `/api/similar` vs `/api/find-similar` | Correct path |
| Gateway classify returned an unavailable stub as success | Treated 200 `available:false` as a result | Falls through to labelled local classifier |
| VELARIS mesh adapter dropped specs | Read top-level fields, not nested `spec` | Reads `spec` |
| VELARIS trends fallback unlabeled | Same schema for live/static | `source` field added |
| VELARIS classifier NameError when checkpoint exists | `_TRANSFORM` undefined | Uses `_BASE_TRANSFORM` |
| VELARIS PDF claimed DXF even when attachment failed | Attachment attempted after text was written and errors swallowed | DXF prepared before text; claim only when attachable |
| WYA Docker image cannot start | Import from sibling repo at module import; `httpx` missing | Optional import with honest 503; `httpx` added |
| WYA Archive UI dead | Client called `/api/archive`, backend `/api/wardrobe/archive` | Client paths corrected |
| WYA aura endpoint 500 | Float formatted with `:02x`; colour ignored | RGB→hex from the actual dominant colour |
| WYA style evolution corrupted | JSON string indexed as list; first snapshot not stored | Parse helper; snapshot always stored |
| WYA shoe subtype always "Shoes" | Colour pass reset `_last_shoe_subtype` | Reset removed from colour pass |
| WYA wear logging accepted foreign item ids | No rowcount check | 404 on no match |
| TryOn photorealistic URL contract | Frontend sent absolute URLs; backend rejected them | Same-origin absolute URLs accepted; host never fetched |
| TryOn mesh ignored silhouette | `rowWidth` computed but unused | Row span and UVs follow the silhouette |
| Frontend inventory overwrite | Failed GET installed starters and enabled save | Save blocked until a successful server read |
| Avatar/name clobber | Failed GET enabled auto-save; email prefix written as display name | Auto-save gated on successful load; display name preserved |
| Orbit toolbar buttons dead | HUD panels render only in walk mode | Opening a panel from orbit enters walk mode |
| Visiting a home replaced your home assignment | Host assignment written into local state | Host assignment no longer adopted |
| Shop previews persisted as worn | Preview path reused the persistent equip handler | Preview items are displayed but never saved |
| "Buy now" retry could double-buy | Fresh idempotency key per attempt | Key reused while the purchase is unchanged |
| 3D render loop used stale pause/UI props | Loop closed over initial props | Reads the live props ref; UI panels no longer freeze the simulation |
| Luna memory list never loaded | `refreshMemories` only called after mutations | Loaded on mount |
| BATISSE editor reverted edits | Sync effect depended on local geometry | Syncs only on external server geometry |
| BATISSE undo pushed post-edit state | `pushState(newState)` | Pushes the pre-edit state |
| BATISSE projects/geometry not restored | `loadProjects`/`fetchGeometry` never called | Dashboard loads projects; project open loads geometry |
| BATISSE GLB export ran on mount and button did nothing | Function passed to `setState` treated as updater | Wrapped in a function updater |
| BATISSE walls below floor / shifted | Rotation applied after the Y translate | Rotate then lift |
| BATISSE duplicate grids / dead Top/Roof | Unused state | Roof layer implemented; camera preset implemented; duplicate grid removed |
| Second detection run always 409 | Always `replace_existing=false` | Confirms and replaces when geometry exists |
| Duplicate `gap_analyzer_temp.py` | Obsolete scratch copy, syntactically invalid, unimported | Removed; WYA copy de-duplicated (shadowed definitions) |

## 7. Missing functionality

- Real cloth simulation in TryOn (currently procedural/image warp; honestly labelled).
- Photorealistic avatar reconstruction (parametric/photo-derived only).
- Email verification/password reset for ORVYNE accounts.
- Auth in BATISSE, VELARIS and (real) TryOn; gateway-to-service authentication.
- Multi-process presence/WebSocket backend.
- Full production CD.
- Trained VELARIS ML checkpoints and dataset fixtures.

## 8. Duplicate or obsolete implementations

- `gap_analyzer_temp.py` at the repo root (removed) vs WYA `services/gap_analyzer.py` (canonical, de-duplicated).
- `batisse/package.json` and `batisse/package-lock.json` duplicated `batisse/frontend` (removed; frontend authoritative).
- `TryOn-main/backend/models.py` is a byte-identical duplicate of `database/models.py`.
- Four Luna intent engines (standalone client, standalone server, gateway, WYA-side provider) and two conversation stores (gateway `luna_messages`, WYA `conversation_memory`).
- `ar-vr/reports/IMPLEMENTATION_MATRIX.md` is a stale 11-line fragment of the 705-line root matrix.
- `VELARIS/backend/huggingface_client.py` is dead code (never imported).
- WYA `gap_analyzer.py` previously defined four helpers twice (later definitions won); duplicates removed.
- Stray root `arvr_integration.db` (runtime data; retained, not deleted).

## 9. Inconsistent API contracts (found)

- Gateway `/api/similar` vs VELARIS `/api/find-similar` (repaired).
- Gateway mesh adapter vs VELARIS nested `spec` (repaired).
- Gateway classify success check vs VELARIS `available:false` (repaired).
- WYA outfits: `items` vs `item_ids/is_daily/is_manual/worn_at` (repaired), archive path (repaired).
- WYA AI matcher: client sorts `similarity_score`, server sends `match_score`.
- TryOn photorealistic: absolute vs relative garment URL (repaired).
- Standalone Luna client expects `styles[]`/`dominantColors`/`aesthetic_type`; WYA returns `primary_aesthetic`/`dominant_colors`.
- Standalone Luna BFF calls WYA routes that do not exist (`/api/outfits/generate`, `/api/wardrobe/search`, `/api/wardrobe/gaps`, `/api/style/profile`).
- TryOn README documents 122 tests in three places, 129 elsewhere.

## 10. Security and privacy risks

| Risk | Location | Severity |
|---|---|---|
| No auth on BATISSE routes; all projects/assets readable/deletable by anyone who can reach the port | `batisse/backend/app/routers/*` | High (internal service) |
| No auth on VELARIS; saved designs global and overwritable by id | `Velaris/main.py`, `backend/storage.py` | High (internal service) |
| TryOn login PIN is never verified; guest id is the only credential; static mounts public | `TryOn-main/src/.../LoginScreen.tsx`, `backend/auth.py`, `backend/main.py` | High |
| WYA downstream tokens stored in plaintext | gateway `downstream_links.token` | Medium |
| Rate limiting only on 3 routes, in-memory (per worker) | `rate_limiter.py` | Medium |
| Crafting node/station coordinates accepted from the client | `crafting_service.py` | Medium |
| WYA accepts unbounded base64 images (now capped at the wardrobe endpoints) | `WYA/services/computer_vision.py` | Medium |
| WYA Docker baked `.env`/user DB into the image | `WYA/Dockerfile` | High (fixed with `.dockerignore`) |
| Memory opt-out flag was editable/deletable through the generic memory API | `luna_memory.py` | Low (fixed) |

No SQL injection or path traversal was found in the reviewed code. TryOn remote-import SSRF is guarded by an allow-list and global-IP checks (blocking DNS in the event loop is a performance issue).

## 11. Database and persistence issues

- Gateway: SQLite with additive migrations; Postgres boolean default fixed. `VehicleSessions` legacy table retained for compatibility.
- WYA: SQLite WAL, foreign keys declared but not enforced; manual migrations.
- BATISSE: SQLite; foreign keys were not enforced (`PRAGMA foreign_keys` now enabled per connection).
- TryOn: try-on result files are never recorded or cleaned; deleting a garment leaves files.
- VELARIS: random 6-digit design ids can collide and upsert overwrites; saved-design listing returns full base64 images.
- Runtime databases exist in several directories (all gitignored); the root `arvr_integration.db` is a stray copy and the authoritative dev DB is `ar-vr/backend/arvr_integration.db`.

## 12. Performance bottlenecks

- WebGL contexts: `renderer.dispose()` without `forceContextLoss()` on workspace switches (`AvatarPreview`, `ThreeViewer`).
- Shadow maps and geometry disposal are mostly handled in the world; duplicate timers and a Q-key listener re-subscribed every render remain in `BatissePage`.
- Initial bundle: `three` is lazily loaded, but large chunks (715 kB three-addons, 417 kB BATISSE page) remain.
- Presence chat does one DB session per recipient per message.
- TryOn does blocking DNS inside the event loop for remote URLs.
- No LOD strategy; FPS/memory are not measured in this environment.

## 13. UI/UX issues

- Orbit toolbar buttons were dead (fixed).
- Home studio drawer toggle can be covered by the world toolbar (hit-testing conflict).
- `SocialPanel` dialog lacks `aria-modal`, focus trap and Escape handling.
- Onboarding is `role="dialog" aria-modal="false"` with `pointer-events:none` and no focus management.
- `LunaHUD` behind the Luna prompt is not `aria-hidden`/`inert`.
- Several views dump raw JSON (VELARIS page) or hard-code display names.
- The BATISSE `Layout` (sidebar navigation) existed but was not mounted (fixed).
- Shop previews looked worn (fixed).

## 14. Test coverage gaps

- No component tests for the ar-vr frontend: Vitest only includes `src/**/*.test.ts` (no `.tsx`), so `App`, `BatissePage`, `ThreeViewer`, workspaces are untested by unit tests.
- Gateway-stubbed station tests prove routing/state/error handling, not live WYA/TryOn/VELARIS generation.
- VELARIS ML tests need checkpoints and fixtures that are absent (BLOCKED).
- Playwright `interaction-systems.spec.ts` is a long serial spec; a single flaky step blocks 20 later tests.
- No tests for several repaired defects (inventory fallback, avatar clobber, orbit toolbar, BATISSE editor persistence beyond backend CRUD).
- TryOn has no frontend test runner and no outfit-endpoint tests.
- Live smoke tests require credentials and are skipped in this environment.

## 15. Integration and configuration problems

- CI `playwright-e2e` ran `npm ci` from `ar-vr` where no lockfile exists (repaired); the DockerHub login was unnecessary for `push:false` builds (removed).
- README contained merge-conflict markers and contradictory test counts (225/323/350/372/388) (resolved).
- Downstream service URLs default to localhost; compose uses `host.docker.internal` without `extra_hosts`, so it fails on Linux Docker.
- `LUNA_CHAT_MODE=live` is the compose default while no provider key is provisioned.
- `env.example` files omit some variables the clients use (e.g. `VITE_WYA_API_URL`).

## 16. Prioritised implementation roadmap

1. **Security foundation (P1):** service authentication between gateway and BATISSE/VELARIS/TryOn; real TryOn identity; encrypt downstream tokens; broaden rate limiting.
2. **Persistence and integrity (P1):** remaining WYA FAISS index write races; TryOn result-file lifecycle; VELARIS design ownership.
3. **Single-user experience (P2):** BATISSE multi-page UI, opening editing, furniture placement validation; WYA AI honesty labels; Luna chat→tool dispatch.
4. **Cross-workspace identity (P2):** unify outfit representations across WYA/TryOn/VELARIS/avatar; single Luna history source.
5. **Social world (P3):** visit-session TTL, presence recovery, two-user verification with real accounts.
6. **Quality/performance (P4):** WebGL context disposal, LOD, measured FPS/memory budgets, UI design-system consolidation.
7. **Blocked/external (P5):** VELARIS checkpoints + datasets; CatVTON weights and stand-in photos; photorealistic avatar; production CD.
