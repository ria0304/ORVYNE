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

## 1a. Baseline run before the Galleria change (2026-12-07, later session)

Run on the unmodified snapshot, in a cloud container with dependencies installed (Python 3.13, Node 22). This supersedes the "NOT RUN" rows in section 1 for the checks below; nothing here covers the code changed afterwards.

| Check | Result |
|---|---|
| Backend `PYTHONPATH=backend python3 -m pytest -q` | 323 passed, 8 skipped |
| `npm run typecheck` | passed |
| `npm test` (vitest) | 35 files, 221 passed |
| `npm run build` | passed (chunk-size warning only) |
| Service health | gateway, BATISSE, WYA, TryOn, VELARIS, frontend all reachable after installing downstream deps (`pymupdf`, `bcrypt`) |
| Playwright | NOT COMPLETED. Two attempts: 31 failed / 89 not run / 5 passed. First cause identified: Playwright's bundled Chromium path missing in the container. A rerun with `PLAYWRIGHT_CHANNEL=chrome` was interrupted. No browser result is claimed. |

## 1b. Change made after the baseline: Galleria goods shops (NOT RUN, NOT TYPE-CHECKED)

Edited only. No test, typecheck, build or browser run happened after these edits.

- Defect found by reading `mall.ts`: 21 store entries for 18 slots. `mall-cafe`, `mall-active` and `mall-kids` were built into the same slot as `mall-music`, `mall-atrium` and `mall-jewels`. Those three scenery shops are removed from `MALL_STORES` and the catalogue; a test now asserts one shop per slot.
- The existing `mallCatalog.ts` (stock, cart, checkout) was dead code: nothing in the UI imported it. It is now reachable. Walk to a goods-shop door on the right floor, press E, and `components/MallShop.tsx` opens with stock, cart and checkout in Orvyne credits.
- Credits, stock and purchases persist per signed-in user in this browser's localStorage (`lib/mallWallet.ts`), validated on load. This is not a server record and does not sync across devices. No real payment exists.
- `MallStoreKind` `'scenery'` is renamed `'shop'`; signs read "Browse & buy" instead of "Display only". Shop doors are exposed as `Mall.shopfronts`, separate from `venues`, so navigation and NPC routing are untouched.
- Files: `lib/mall.ts`, `lib/mall.test.ts`, `lib/mallCatalog.ts`, `lib/mallCatalog.test.ts`, `lib/mallWallet.ts` (new), `lib/mallWallet.test.ts` (new), `components/MallShop.tsx` (new), `components/ThreeViewer.tsx`, `pages/BatissePage.tsx`.
- Status effect: 12 goods shops move from DECORATIVE ONLY to UNVERIFIED (implemented, not yet type-checked or browser-tested). Stations remain 6 (WYA, TryOn, VELARIS, Gem & Stone, Atrium Gallery, Rhythm & Reed), so earlier "3 of 18 wired" figures were also wrong about the station count.
- First action next run: `npm run typecheck && npm test && npm run build`, then the mall Playwright spec with a purchase step added.

## 1c. Change: TryOn fits garments on the saved avatar (NOT RUN, NOT TYPE-CHECKED)

Edited only; no typecheck, test, build or browser run after these edits.

- The fitting room previously showed only an image from the TryOn service, never your saved ORVYNE avatar. `TryOnWorkspace.tsx` now renders `AvatarPreview` (the same parametric avatar and outfit pipeline as the world and Avatar Studio) wearing the selected garment, with "Wear on my avatar" and "Take off". The preview outfit is built with `upsertAvatarOutfitItem`, the rule equipping uses, so the preview matches what is saved (`lib/tryOnFitting.ts`, 6 tests in `tryOnFitting.test.ts`).
- Scope stated in the UI: colour and garment type on the avatar, not a cloth simulation, and the garment photo is not used for the 3D fit. The TryOn-service photo preview and compare tray are unchanged.
- Known gap: a dress does not displace a worn top or bottom, because `upsertAvatarOutfitItem` only replaces the same slot. This predates the change and applies to equipping in WYA too.
- Matrix: "One avatar across WYA / TryOn / VELARIS" stays PARTIAL, now UNVERIFIED for TryOn until a browser run confirms it. VELARIS preview on the avatar is not changed.
- Files: `lib/tryOnFitting.ts` (new), `lib/tryOnFitting.test.ts` (new), `components/TryOnWorkspace.tsx`, `pages/BatissePage.tsx`.

## 1d. Change: dress rule and VELARIS preview on the avatar (NOT RUN, NOT TYPE-CHECKED)

Edited only; no typecheck, test, build or browser run after these edits.

- `upsertAvatarOutfitItem` now treats a dress as occupying the top and bottom slots: wearing a dress removes a worn top and bottom, and wearing a top or bottom removes a worn dress. Outer layers, shoes, bags and jewellery are unaffected. This closes the gap noted in 1c and applies to WYA equipping as well. Regression test added in `avatarOutfit.test.ts`. The server stores whatever slots the client sends, so the rule lives in the client.
- `lib/tryOnFitting.ts` gains `buildItemFitting` (any outfit item) and a `displaced` list; `buildFitting` delegates to it. Tests extended (dress displacement, jewellery fit).
- `VelarisWorkspace.tsx` shows the saved avatar wearing a generated design (colour and placement, not the generated mesh) as soon as the design is ready, before wearing it. "Wear jewellery" is still gated on the 3D mesh being built, as before.
- Files: `lib/avatarOutfit.ts`, `lib/avatarOutfit.test.ts`, `lib/tryOnFitting.ts`, `lib/tryOnFitting.test.ts`, `components/TryOnWorkspace.tsx`, `components/VelarisWorkspace.tsx`, `pages/BatissePage.tsx`.
- Risk to check first: any existing test or Playwright spec that equips a dress together with a top or bottom and expects both to remain.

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
