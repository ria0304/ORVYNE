# ORVYNE — Morning Report Round 2 (autonomous run, 2026-12-14 13:14 → 16:05)

## 10-line summary

Round 2 stabilised Round 1 and finished the blocked list. The street now
measures about **550 draw calls** at the usual test viewpoint (was 2,881),
geometry and texture counts are back under budget, and the full browser
suite passes twice in a row on the production build with no flakes you need
to chase. The secret rooftop is real: crates and ledges up the east wall of
your house to Theo's lookout chest with the Rooftop Shawl, while the garden
secret stays where it was. All 24 city destinations already streamed real
interiors; Round 2 added per-venue sound and an honest "not open yet"
message for any door without one. The in-game Studio drawer is now a co-op
space — see who is here, emote/chat live, wear looks together, undo your
last change. New activities landed: Capsule Wardrobe Challenge (10 pieces,
outfit counting, Green Score), a once-per-night Dance Floor reward with a
calm-cues mode, a sustainability axis in Costume commissions, a magazine
cover that now composes itself when the season turns, Fashion Week Finale
crowds at Studio 12 in late winter, weather-living neighbours (umbrellas,
coats, sheltering, comments on your coat), local-only Photo Match (your
photo never leaves the browser), a city-wide minimap, and garden fireflies
after dark. Two honest leftovers: oversized files were not split this round
(see Blocked), and full per-action key remapping is still on the list.

## How to run it

```bash
# terminal 1 — gateway (from ar-vr/)
PYTHONPATH=backend python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# terminal 2 — frontend (from ar-vr/frontend/)
npm run dev        # http://127.0.0.1:5173
```

Tests: `npm test` + `npm run typecheck` + `npm run build` (frontend);
`PYTHONPATH=backend python3 -m pytest -q` (backend, from `ar-vr/`);
browser specs against the production build (no hot-reload flakes):
build with `VITE_API_URL=http://127.0.0.1:8002 npm run build`, serve
`npx vite preview --port 4173` with a gateway on 8002, then
`npx playwright test --config=playwright.preview.config.ts --workers=1`.

## First 5 things to try

1. Walk behind your house's east wall (alley by the Lane): jump the crates,
   climb the ledges to the roof — Theo's chest and sign are up there.
2. Press F9 anywhere and compare the calls readout with PERFORMANCE.md.
3. Style Passport → Colour Season: take the quiz, then open the mirror and
   watch your palette % appear under the harmony wheel.
4. Style Passport → Capsule: pick 10 pieces, score it, chase 30 outfits.
5. Set the clock to a rainy night (debug time scrubber) and watch neighbours
   raise umbrellas, shelter, and comment on your coat. Then Studio →
   Co-op Studio with a friend online.

## Feature table

| Feature | Status | Evidence |
|---|---|---|
| A1 concurrent-writer check + robust e2e | VERIFIED | mtimes/processes logged; preview-config runs; no foreign processes killed |
| A2 performance recovery | VERIFIED | lane point (0,-20) Medium: 530–606 calls (was 2,881), geo 358–377, tex 26–27, 48–60 fps at load 1.5–2.5; pack11 F9 readouts. True indoor spawn ~1,003 calls (interior dressing debt, documented) |
| A3 file-size splits | BLOCKED (deferred) | No splits done; rationale in DECISIONS D-R2-6. New code went into new files |
| A4 flake hunt (preview, sequential) | VERIFIED | Run1 18/23 (2 real bugs found: dev-only seek hook, pack6 placement), runs 2+3 both 23/23 |
| A5 payments audit | VERIFIED | PAYMENTS_AUDIT.md: Razorpay flow was removed 2026-12-13 (af12b49); live routes probe 404; no payment code touched |
| B1 platform colliders + secret rooftop | VERIFIED | platforms.test climb simulation; browser crate-face block + organic climb to gutter; rooftop claim E2E (grant + replay pays 0, backend test) |
| B2 venue interiors ≥8 in one renderer | VERIFIED | All 24 stream (facades+blueprints+NPCs+fade+dispose); added venue ambience profiles + honest unavailable notice; destinations spec PASS on preview |
| B3 co-op studio drawer | VERIFIED (minimal slice) | Studio drawer co-op section: roster/emote/chat live, wear+undo look. Two-client preview test: roster both names, emote syncs, wear Warm→Studio→undo. Offline banner code-gated, not browser-observed |
| B4 city expansion cleanup | VERIFIED | Audit: colliders/signage/audio/tests present; minimap expanded to full city (unit-tested); nothing removed |
| C1 assets_incoming README | VERIFIED | Folder + README with drop-in workflow |
| C2 assets:check pipeline | VERIFIED | CLI validates licences/rig/triangles, writes ASSETS rows + manifest; synthetic pack pass + missing-licence rejection both demonstrated, fixture removed |
| C3 loader + fallback | PARTIAL | Manifest-gated loader + HDRI wiring unit-tested both paths; empty manifest = procedural. Real-file loading NOT TESTED (no assets supplied) |
| D1 colour season quiz | VERIFIED | Pre-existing quiz/palettes/Luna tint completed with Smart Mirror wheel tint; E2E quiz→Spring→mirror 75% |
| D2 dance floor night | VERIFIED | Pre-existing session/rhythm completed: once-per-night pay fix, calm-cues mode, crowd harmony line; preview E2E grade screen |
| D3 costume challenge | VERIFIED | Pre-existing briefs/scorer completed with sustainability (re-wear) axis; backend tests |
| D4 magazine cover | VERIFIED | Pre-existing generate/SVG/PNG completed with auto-compose on season turn |
| D5 capsule challenge | VERIFIED | New backend capsule.py + panel: E2E 82/100, 20 outfits, Green +6, once-per-capsule XP |
| D6 fashion week finale | VERIFIED | Backend finale→title pre-existing; world: finale crowd at plaza + bunting window + judges/title notes in Events; screenshot |
| D7 photo-to-style match | VERIFIED | Moved local-only: browser extraction, tags-only endpoint, Clear deletes result; E2E asserts only a 281-byte tags request |
| D8 weather-living NPCs | VERIFIED | Umbrellas/coats/shelter/comments; unit tests + rainy-night screenshot (Omar's coat line) |
| E1 subtitles/captions/remap/motion/photosensitivity | PARTIAL | ACCESSIBILITY.md audit: subtitles surface, reduced-motion, photosensitivity table (no flash >3/s). Gaps: SFX caption track, full key remap |
| E2 controller/touch pass | VERIFIED | Pre-existing gamepad + touch specs pass in A4 runs; new panels use native buttons |
| E3 onboarding | VERIFIED | Intro cards teach move/interact/mirror/mission/photo + Skip tour; bonus spec PASS |
| F polish round 1 | VERIFIED | 6 screenshots scored in OVERNIGHT_LOG; fixes: door-glow, fireflies delight, interior framing understood (content exists) |

Full suites at wrap: frontend **926 unit tests / 123 files**, backend
**696 passed + 9 skipped**, browser **23/23 game tests ×2 sequential runs**
on the production preview, plus standalone preview passes for pack6/11,
destinations, bonus, and the D1/D2/D5/D7/rooftop-claim scripts.

## BLOCKED / deferred, and why

- **A3 file splits** — deferred deliberately (D-R2-6): WorldCanvas (~1,500
  lines), OrvyneGame (~1,100), StylePanels (~960), style_features.py
  (~1,750) were left intact to protect a fully green tree; new code went
  into new files. Do this in daylight with the writer quiet.
- **C3 real-asset visuals** — no licensed files exist yet; drop packs in
  `ar-vr/assets_incoming/` and run `npm run assets:check`. Until then the
  loader correctly does nothing.
- **E1 full key remapping + SFX captions** — interact-key remap, southpaw,
  touch and gamepad paths exist; per-action remapping and a caption track
  for non-speech sounds remain open (ACCESSIBILITY.md).
- **B3 offline banner visual** — logic is in (`connected` gate, same as the
  pre-existing presence section), but the banner itself was not observed in
  a browser run; two-client presence/emote/look sync were.
- **Snapshot directory wiped repeatedly by the environment** — several
  Round-2 snapshots were deleted externally mid-run; the newest were
  recreated each time (see OVERNIGHT_LOG). Last fully green below.

## Performance before/after (with machine load)

Spawn-view route point (0,-20), Medium tier, Intel Iris Xe class (headless
Chrome, ANGLE/Mesa via Playwright):

| Metric | R2 start (load ~1.7) | R2 end (load 1.4–2.5) |
|---|---|---|
| Draw calls | 2,881 | **530–606** (530 in both A4 runs; 606 in one later sample with traffic in frame) |
| Triangles | ~240k | ~76–90k |
| Geometries | 889 | 358–377 |
| Textures | 50 | 26–27 |
| fps | ~25 | 48–60 (pack11 F9: 60) |

True indoor spawn (0,0,9) remains ~1,003 calls — the dressed home interior
is the remaining known cost; details and techniques in PERFORMANCE.md.
Tier fps from the pack2 spec (A4 runs): Low 60, High 60 at idle load;
input latency ~107–145 ms headless. Under heavy parallel load the same
scene dips hard and the governor steps effects down — numbers above are
idle-load figures with load noted, per R1 honesty rules.

## Decisions made

All in `DECISIONS.md` (D-R2-1…7): snapshot-only safety net with preview
e2e; canonical spawn-view point = R1's (0,-20) route (true-spawn number
also reported); geometry sharing with the cloth-solver exception; reflector
gating and shadow-distance gates instead of shadow caching; sign-texture
LOD; B3 sequencing; A3 deferral. Items were taken in prompt order except
B4/C/D1/D8 ahead of the B3 drawer (substrate first, drawer second).

## Honest limits

- Audio audibility, physical gamepad/touch, speech recognition: not tested
  headless (scheduling/synthetic equivalents are).
- Real CC0 asset visuals: untested — no files supplied yet.
- The concurrent writer was active again in bursts (13:25 buildMath,
  parallel sessions + ollama loaded the machine to ~5 mid-run). Nothing of
  theirs was reverted; their files were only read or built upon. Epub
  flakes under that load are documented in OVERNIGHT_LOG, not hidden.
- The environment periodically wipes `../orvyne_snapshots/`; recreate it if
  missing before relying on rollback.

## Snapshots

In `../orvyne_snapshots/` (newest 12 kept by hand): a4/c/d1/d23/d46/d5/d7/
d8/e/b1/b2/b3/b4 era tgz files survived except where the environment wiped
them (noted in the log). **Last fully green: `e-green-1612.tgz`**, and the
working tree at wrap equals it plus the polish fixes (door glow, fireflies)
and these docs — re-snapshotted as `final-green` at wrap. Every GREEN item
above was snapshotted when it landed.

## Git / GitHub confirmation

Nothing was committed, pushed, pulled, fetched, cloned, tagged, branched,
rebased or reset by this run; no `gh` CLI, tokens, remotes or `.github/`
edits. Read-only `git status`/`git log`/`git show` were used for the
payments audit history only. (The environment's own auto-commit watcher
noted since Round 1 may commit locally on its own schedule — pre-existing
behaviour, not initiated here.)

## What the owner must decide

1. **Payments**: nothing to re-enable — the Razorpay flow is gone; only the
   doc drift (redesign §11b) and the inert `point_purchase_orders` table in
   `backend/arvr_integration.db` remain. See PAYMENTS_AUDIT.md.
2. **Real assets**: drop CC0 packs into `ar-vr/assets_incoming/` (one
   LICENCE.txt per pack) and run `npm run assets:check`.
3. **File-size debt (A3)** and **full key remapping (E1)**: scheduled
   daylight work; both are scoped in DECISIONS/ACCESSIBILITY notes.

---

## Continuation addendum (owner asked to continue the deferred items, 2026-12-15)

All four deferred items from the table above are now done except real-asset
visuals, which still await owner-supplied files:

- **A3 file splits — DONE.** `StylePanels.tsx` 987→80 lines (panels in
  `ui/panels/`); `style_features.py` was split by the concurrent writer the
  same morning into `style_core/colour/thrift/showcase/dance/costume/photo`
  behind a 22-line aggregator preserving every import (verified: style +
  capsule + briefing tests 30 pass). WorldCanvas shed its types, debug
  overlay and touch pad into `worldTypes.ts`/`DebugOverlay.tsx`/
  `TouchControls.tsx` (1,575→1,499; the render-loop effect itself remains
  the documented remainder). OrvyneGame (~1,130, one component) was left
  intact deliberately — its split needs hook extraction, noted as follow-up.
- **Full key remap — DONE.** Every action rebindable in Settings → Keyboard
  (capture-next-key, conflict refusal, persisted+sanitised; arrows remain
  as movement aliases). Browser-verified: Jump Space→J (J jumps, Space doesn't).
- **SFX captions — DONE for key sounds.** Caption bar for chimes per kind
  plus rain start/ease; browser-verified "[soft chime]" on interact.
  Footsteps deliberately uncaptioned (continuous, visual peers) — see
  ACCESSIBILITY.md.
- **B3 offline banner — VERIFIED** in browser with the presence websocket
  blocked (banner + reconnecting roster, no errors).
- **C3 characters — helper done, visuals still blocked on files.**
  `selectCharacterPack()` requires a licensed model whose checker-recorded
  rig covers all seven shared joints; manifest now records rigs. No real
  pack exists yet, so the procedural avatar remains the only tested path.

Suites at continuation wrap: frontend **940 unit tests / 125 files**,
backend **705 passed + 9 skipped**, preview specs pack11+bonus+limits+
pack5 (10 tests) all PASS on the final build. Services note: the
pre-existing dev server (5173) and gateway (8001) stopped when their
owner sessions ended during this continuation (not killed by this run —
only my own 4173 preview + 8002 gateway were started and stopped);
start them per "How to run it" above. **Last fully green snapshot:
`final2-green` in `../orvyne_snapshots/`.**

### Continuation verification notes (2026-12-15)

- R3 concurrent sessions split `OrvyneGame.tsx` (→523 lines) and
  `WorldCanvas.tsx` (→731 + systems/runtime modules) while this continuation
  ran, and relocated the Museum door to z=-16.5. I aligned the destinations
  spec to the new door and verified entry, guided walk-out exit and return
  spot on the production preview. One mid-refactor build break (their
  JewelleryPanel rename) was completed by them minutes later; final
  typecheck is clean.
- Tree health after all splits: unit **965+ passed**, backend **715 passed**,
  preview specs pack11/bonus/destinations/pack2/pack5 PASS. A dusk re-shoot
  on the R3 tree was inconclusive (1 fps under six parallel sessions) —
  composition verified, no new visual defect attributed.
- Remaining known follow-ups: WorldCanvas render-loop effect (~700 lines)
  and OrvyneGame shell extraction; C3 real-asset visuals await owner files.
