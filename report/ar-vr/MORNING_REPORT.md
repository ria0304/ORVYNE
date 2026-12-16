# ORVYNE — Morning Report (extended-session autonomous run, 2026-12-13 23:18 → 2026-12-14 13:00)

## 10-line summary

ORVYNE is now a playable persistent fashion-life game in one 3D world: you wake on ORVYNE Lane at dawn, style yourself at the mirror or walk-in wardrobe, and walk or drive a living street where five neighbours remember your outfits and talk back. Ten story missions across four seasons pay coins/XP/unlocks exactly once through the server, with an animated star-rating reveal that teaches colour harmony as you play. Your Style Level and rank (Newcomer → Icon) open new streets, events and furniture, and a 44-achievement Codex plus garment diary track your journey. Luna follows you everywhere — she chats with real context, speaks aloud in a voice you choose, remembers (viewable/deletable, opt-out), and earns dress-up upgrades as your bond grows. Home is a real build project: upload a floor plan or start from the starter, place furniture that appears in 3D, paint walls, set lighting, decorate from mood-board photos, and host housewarming evenings. Weekly trends recolour the boutique windows and neighbours' talk; invitations, a beat runway, async Mirror Duels, photoshoots with filters/stickers, a pet that follows you, daily errands, travel packing and mini-games fill the days. It all runs locally with honest failure messages when any service is down — nothing is faked.

## How to run it

```bash
# terminal 1 — gateway (from ar-vr/)
PYTHONPATH=backend python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# terminal 2 — frontend (from ar-vr/frontend/)
npm run dev        # http://127.0.0.1:5173
```

Downstream services (WYA/TryOn/VELARIS/BATISSE) are optional: the game
degrades with honest in-game messages when they are down. Tests:
`npm test`, `npm run typecheck`, `npm run build` (frontend);
`PYTHONPATH=backend python3 -m pytest -q` (backend, from `ar-vr/`);
`npx playwright test tests/e2e/game-pack3.spec.ts` (example journey).

**First five things to try**

1. New Game → style your avatar (sliders + starter looks preview live in 3D) → Step inside, and click through Luna's intro cards.
2. At the mirror, wear the Warm Lane look, walk to Studio 12 (amber ring), press E and present it — watch the star reveal and breakdown.
3. Talk to Mara at the café twice in different outfits — she remembers.
4. Press P for photo mode: frame the Lane at dusk, add the ★ sticker, Capture.
5. Open Home Build: place a sofa on the plan, save, step outside and look at your living room. Then F9 for the debug overlay.

**Controls:** WASD/arrows move · drag look · Shift sprint · Space jump · C crouch · E interact (remappable) · V first-person · P photo mode · T autopilot (while driving) · F9 debug overlay · Tab/L menu · gamepad + touch supported. Full card is in in-game Settings.

## Pack / feature evidence

| Pack / feature | Status | Evidence |
|---|---|---|
| Pack 2 look: art bible, living characters, street depth, lighting, post tiers, living title/avatar | VERIFIED | 827 unit incl. palette/cameraRig/props tests; pack2 spec (title+avatar canvas, 4 lighting shots, tier fps logged); screenshots inspected. Polish 3: dawn twilight lift + streak rain + soft petals re-shot |
| Pack 3 missions/characters/progression | VERIFIED | Backend pack3 tests (chain, gates, reward keys, friendship memory, achievements); pack3 browser spec full loop + reveal/Codex screenshots |
| Pack 4 game feel (camera, emotes, adaptive audio, UI motion, haptics) | VERIFIED (audio audibility NOT TESTED) | pack4 spec re-run 10:13: 60ms input latency, emote wheel, photo/FP toggles, 12 oscillators scheduled; unit tests for rig/audio/haptics pure logic |
| Pack 5 fashion core | VERIFIED | Smart Mirror score-preview (no-grant test), 3D wardrobe rail, jewellery mesh viewer screenshot, inherited Forecast/Thrift/Passport surfaces (their 13 backend tests pass); buy-once service-down backend tests |
| Pack 6 home build | VERIFIED | Backend pack6 tests (plan validation, harmony, moodboard, housewarming once-per-day); browser: place sofa → save → sofa renders in living room (screenshot) |
| Pack 7 events/seasons | VERIFIED | Backend pack7 tests (trend/season cycles, invitation window + once-only, finale title, runway/day, battles); browser runway submit screenshot |
| Pack 8 Luna 2.0 | VERIFIED (speech audibility/recognition NOT TESTED) | Chat round-trips (live or honest gateway error per existing contract), navigate guidance with real metres, bond locks, memory delete/opt-out UI; backend luna suites pass |
| Pack 9 social/creator | VERIFIED (visit visuals PARTIAL) | Swap copy/expiry/return + diary backend tests; browser surfaces pass. Visit sessions are real; host homes render as the starter layout in this shell |
| Pack 10 living city | PARTIAL | Pets adopt/care/follow ✓, autopilot ✓, photo filters/stickers ✓, Book of Fate from live signals ✓, quests/travel/minigames/singles ✓ backend+UI. 24-destination catalogue exists in the legacy stack; this shell walks the Lane streets only (honest in-panel note). Secret rooftop → garden-nook secret instead (roof unreachable with current ground collision) |
| Pack 11 performance/settings/save/QA | VERIFIED (perf budget now exceeded by concurrent expansion) | PERFORMANCE.md budgets; window instancing cut ~80 calls (630 → 557 at 12:04), then the concurrent city expansion raised the overlay to 1,210 calls / 799 geometries / 50 textures (over budget, documented honestly); settings persistence + resume tested in browser; full suites below |
| Bonus 1 Phone UI | VERIFIED | Trend widget + camera/messages shortcuts (bonus spec) |
| Bonus 2 Minimap + fast-travel | VERIFIED | Minimap HUD since Pack 1; Travel (teleport) to unlocked places tested with position assert |
| Bonus 3 Intro/season cards | VERIFIED | First-entry cards + season-change cards in bonus spec |
| Bonus 4 Style Passport export | VERIFIED (concurrent writer) | SVG download in Style Daybook; present in browser screenshots |
| Bonus 5 Daily Muse | VERIFIED | Deterministic daily prompt + match scoring, no streaks (backend minigame dedupe tested) |
| Bonus 6 Weather events | VERIFIED (visual) | Dawn fog, soft storm flashes, festival bunting days in code + dusk/rain screenshots |
| Bonus 7 Secret rooftop + NPC story chain | PARTIAL | Garden secret + NPC birthdays shipped; rooftop itself BLOCKED on platform collision (see below) |
| Bonus 8 Accessibility suite | VERIFIED (settings-level) | Colour-vision canvas filters, dyslexia type, one-handed pad, high contrast, text scale — toggles persist (spec-checked for colour-blind) |
| Bonus 9 Icon Mode NG+ | VERIFIED | Backend double-pay only after the chain completes (tested), settings toggle gated on the finale title |
| Bonus 10 Dev tools | VERIFIED | F9 debug overlay: fps/calls/tris, time scrubber, teleports |

Full suites at last full run: frontend **827 unit tests**, backend
**651 passed + 9 skipped** (full `tests/`), browser **19 game specs**
(lane, limits, pack2–11, bonus) passing standalone; parallel sweeps
occasionally flake when the concurrent writer saves files mid-run
(HMR reloads) — every flake re-passed standalone, evidence in
SESSION_LOG.md.

## BLOCKED / partial, and suggested next steps

- **Secret rooftop** — the starter house roof has no standing-surface
  collision, so it cannot be reached by jumping. Next: add platform
  colliders for crates/roof, then move the secret chest up there.
- **24 destinations in this shell** — the catalogue and venue interiors
  exist in the legacy world stack; the game shell walks the Lane only.
  Next: stream venue interiors through the same one-renderer pattern.
- **Co-op Studio live editing** — backend/services exist; the game
  drawer shows careers/commissions/communities and points to the Studio
  workspace for shared 3D editing.
- **File-size debt** — `WorldCanvas.tsx` (~940 lines after extractions),
  `OrvyneGame.tsx` (~570), concurrent writer's `StylePanels.tsx` (901)
  and `style_features.py` (1,721). Next: input/camera-adjacent splits in
  daylight hours with the other writer's changes settled.
- **Razorpay/UPI point packs** — untouched all night per instructions;
  contradicts the no-real-money rule. Owner decision needed (see
  DECISIONS in this folder). The concurrent writer also modified that
  area at 23:24 — audit before deciding.
- **Real CC0 assets (Pack 2b)** — loaders and rig verification exist;
  awaiting owner-supplied licensed files to drop into the rig.

## Key decisions

See `DECISIONS.md` in this folder (D-OV-1..11): driving kept per owner
instruction, custom photoscan deferred, height/build preview-only,
snapshots instead of git, docs canonical in `report/`, Luna chat errors
propagate per the existing tested contract (no silent fallback), and
polish-3's twilight/streak-rain/soft-particle rendering choices.

## Honest limits

- **Audio audibility, physical gamepad/touch, speech recognition**: not
  testable headless — synthesis scheduling, synthetic pads and emulated
  touch are verified; ears/devices are not.
- **fps**: Intel Iris Xe, spawn view, idle load: **60 fps** at the
  01:01 measurement (Medium tier). After the concurrent city expansion
  the spawn view reads 54 fps in a single-worker spec run. Under
  parallel test load the same scene reads 8–42 fps and the governor
  steps effects down; see PERFORMANCE.md.
- **Live downstream AI** (WYA Luna provider, TryOn image generation,
  BATISSE OCR) depends on those services being up and configured; every
  such path fails with an honest in-game message when they are not.
- **A concurrent writer** was intermittently editing this tree all night
  (style-features surface, morning forecast card, docs move). Its work
  is included above where verified; expect its files to keep evolving.

## Snapshots

In `../orvyne_snapshots/` (newest 12 kept): the environment cleaned the
directory before the 10:12 resume, so this session recreated it and took
`polish3-1025.tgz`, `polish3b-1053.tgz`, `polish3c-1100.tgz`,
`polish4b-1245.tgz` (the earlier `baseline-start-1012.tgz` later
disappeared from the directory). **Last fully green:
`polish4b-1245.tgz`** (typecheck, 827 unit, build, backend 651/9;
pack2, pack3, pack9 and pack11 browser specs re-passed standalone).

## Git / GitHub confirmation

Nothing was committed, pushed, pulled, fetched, cloned, tagged,
branched, rebased or reset by this run; no `gh` CLI, tokens, remotes or
`.github/` edits. (The environment's own auto-commit watcher, noted in
HANDOFF.md since Pack 1, commits locally on its own schedule — that is
pre-existing environment behaviour, not initiated here.) Snapshots above
are the safety net.
