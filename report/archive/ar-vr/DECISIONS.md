# Autonomous decisions (extended-session run, started 2026-12-13 23:18 IST)

## D-OV-1: Driving kept, not removed (supersedes prompt default)
- Decision: Keep the parallel session's finished driving implementation
  (car model, stepVehicle, chase camera, carToggle wiring).
- Alternatives: (a) remove wholesale per Pack 10 deferral — rejected: owner
  explicitly chose "let driving finish" earlier tonight after being asked;
  (b) keep as-is. 
- Reason: Owner decision this evening outranks the generic extended-session
  default; work is complete and green. Pack 10 will extend (radio,
  autopilot already partly in lib).

## D-OV-2: Height/build stays preview-only
- Decision: Keep device-local preview sliders from Pack 2; no backend
  fields added extended-session (prompt allows additive optional fields, but
  preview-only already ships and works; avoid churn).
- Alternatives: additive backend height/build fields with round-trip test.
- Reason: Simpler, testable, already verified live in Pack 2.

## D-OV-3: Photo-to-avatar scan deferred to Pack 11 settings/QA if time
- Decision: Local-only colour extraction (no upload) when implemented;
  not in Pack 4-10 critical path.
- Reason: Prompt pre-made decision allows it; low pillar value vs packs.

## D-OV-4: Snapshots replace git commits
- Decision: tar snapshots to ../orvyne_snapshots/ at baseline and after
  every GREEN item; keep newest 12 of mine. The environment watcher may
  still auto-commit locally (observed all evening) — that is pre-existing
  environment behaviour, not initiated by this agent; no git commands run.
- Reason: Hard limit 1 forbids git history changes.

## D-OV-5: WorldCanvas.tsx over 500 lines (646-818 during Pack 4)
- Decision: Pack 4 adds camera/emote/dust wiring there; split deferred to
  Pack 11 performance pass (extract input handling) rather than risky
  mid-night refactor of the most-edited file.
- Alternatives: split now (camera extraction done via cameraRig.ts pure
  math; remaining bulk is driving + input + render loop interwoven).
- Reason: Simpler/safer; debt recorded in HANDOFF each pack.

## D-OV-6: Canonical docs live in report/ar-vr/
- Decision: All non-README markdown canonical location is now
  `report/ar-vr/` (HANDOFF, ASSETS, ART_DIRECTION, DECISIONS,
  SESSION_LOG, IMPLEMENTATION_MATRIX, ORVYNE_GAME_REDESIGN) plus
  SESSION_STATE.json. README.md files stay at repo root and ar-vr/.
  The move was performed by the concurrent writer at ~23:28 into
  report/<original-path> (downstream docs under report/TryOn-main/ etc);
  Pack 4 agent verified presence and adopted it rather than moving back.
- Reason: Owner instruction "all .md except readme.md saved in report/".
  Relative links between the moved docs still resolve.
- Follow-up: update stale `ar-vr/HANDOFF.md`-style path references in code
  comments opportunistically; MORNING_REPORT.md will be written at
  report/ar-vr/MORNING_REPORT.md.

## D-OV-7: Luna chat provider errors propagate (no local fallback)
- Decision: Reverted a temporary labelled local-reply fallback in
  `POST /api/luna/chat`. The existing contract test
  (`test_live_chat_keeps_real_wya_errors_and_never_falls_back_to_mock`)
  deliberately requires honest propagation; the panel already surfaces
  the gateway detail to the player (F8.6 honesty), and navigation
  commands work locally regardless.
- Alternatives: (a) labelled local fallback on 502/503/424 — rejected:
  contradicts the tested contract; (b) propagate (chosen).
- Reason: Existing tested contract wins; Pack 8 spec now asserts either
  a live/local reply or the honest error, both being correct behaviour
  depending on WYA Luna provider health.

## D-OV-8: Twilight daylight curve, rain streaks, soft particle sprite
- Decision: daytime factor is now `clamp((elevation + 0.12) * 1.9, 0, 1)`
  (was a steeper curve that treated dawn/dusk as night); rain uses
  `THREE.LineSegments` streaks (500 drops, 0.7 length) instead of square
  points; dust/seasonal particles use a procedural radial canvas sprite.
- Alternatives: (a) keep square points and only raise opacity — rejected:
  drops still read as dots in screenshots; (b) load a texture file for
  particles — rejected: local-only rule, procedural canvas is free.
- Reason: Screenshot review showed dawn at 06:30 as midnight-dark and
  rain nearly invisible. After the change: dawn luminance test added
  (dawn > midnight + 0.15), rain test asserts both streak ends drift
  together. Scores Dawn 7 / Rain 8 (was ~4 / ~5).

## D-OV-9: Snapshot directory recreated after environment wipe
- Decision: `/home/user/Downloads/orvyne_snapshots` was empty at 10:12;
  recreated it and took `baseline-start-1012.tgz` before any edits.
- Reason: Snapshots replace git commits (D-OV-4); without a baseline the
  night's work could not be rolled back.

## D-OV-10: Morning forecast card gated behind intro + briefing
- Decision: In `OrvyneGame.tsx` the morning outfit-forecast card now
  renders only when `introStep === 0 && !briefing` (was
  `!(briefing && introStep === 0)`).
- Alternatives: (a) keep product code, make the e2e click race-safe with
  retries — rejected: the stacking is a real UX bug (two cards overlap and
  the lower one unmounts mid-click); (b) await a stable locator in the spec
  only — same rejection; (c) gate the card (chosen).
- Reason: Pack 11 spec failed with Playwright "element was detached from
  the DOM". Also updated the spec's stale `"version":1` save assertion to
  the documented v2 format and added a position check.

## D-OV-11: Canonical docs restored from snapshot after disappearance
- Decision: HANDOFF/DECISIONS/SESSION_LOG/IMPLEMENTATION_MATRIX/
  SESSION_STATE vanished from report/ar-vr/ at ~10:29 while a
  concurrent writer edited frontend settings files. Restored at 10:54
  from `polish3-1025.tgz` and continued appending.
- Reason: They are the run's memory; the environment cleaned them, not us.

## D-OV-12: Lane window grids instanced
- Decision: window trim + panes in `neighbourhood.ts` are collected and
  emitted as six `InstancedMesh`es (grid trim/lit/dark, bay trim/lit/dark)
  instead of two meshes per window.
- Alternatives: (a) leave as-is (PERFORMANCE.md listed instancing as the
  next win); (b) instance whole buildings — rejected: each lot has unique
  dimensions/materials.
- Reason: pack11 debug overlay at the spawn view went from 630 calls /
  660 geometries (documented baseline) to **557 calls / 594 geometries**,
  triangles 42,440 → 43,384 (all window instances draw in the shadow
  pass). Visual output is unchanged; `neighbourhood.test.ts` still
  passes its geometry/determinism checks.

## D-R2-1: R2 sequencing & writer handling
- Decision: Re-snapshot baseline, treat 13:01-13:12 concurrent edits as inherited state (audit in B4/A2, remove nothing), run e2e against production preview, never kill pre-existing servers.
- Alternatives: revert expansion / kill servers — rejected: hard limits (remove nothing owner may want; never kill processes not started).
- Reason: A1/A2/B4 ordering in prompt.
## D-R2-2: STOP_AT interpretation
- Decision: 07:00 local = 2026-12-15 07:00 IST (next occurrence); wrap-up from 06:15.
- Reason: 13:14 is past today's 07:00.

## D-R2-3: A2 performance recovery choices
- Decision: canonical spawn-view measurement point = R1 pack11 route point (0,-20) (the 1,210-call reading in the prompt came from there); true indoor spawn (0,0,9) also reported honestly (~1,003 calls). Facade LOD radius reduced to tier `reduced`; mirror Reflector gated to 3.2 m; shadow casting gated by distance for NPCs/traffic/pet/interiors; garment geometries NOT shared (cloth solver mutates positions per avatar).
- Alternatives: (a) merge home-interior furniture by material to also hit ≤600 at true spawn — rejected for now: scene.ts box() mints a material per call, so grouping needs a material-cache refactor plus region-split merges; interior dressing is the remaining debt, recorded in PERFORMANCE.md. (b) throttled shadow-map updates — rejected: moving shadows would step visibly and the overlay number would depend on sampling phase.
- Reason: A2 targets met at the canonical point with honest reporting of the indoor number.
## D-R2-4: Texture LOD for facade signs
- Decision: signs start with a plain gold material and swap to their canvas texture only within the tier `full` range (Medium 20 m); implemented via userData materials set in district.ts and swapped in the WorldCanvas LOD tick.
- Reason: first-frame uploads before the first LOD tick cost ~17 GPU textures (43→26 measured).

## D-R2-5: B3 sequencing
- Decision: after B1/B2, do B4 audit fixes, then Part C pipeline and D1/D8 (bounded, unit-testable), then a minimal in-game Co-op Studio drawer on the existing presence/venue-object services with a two-client spec; deeper co-editing only if GREEN.
- Alternatives: build full B3 co-edit surface first.
- Reason: B3 substrate (presence avatars/emotes, shared venue objects with server ordering, two-editor studio convergence) already exists and is tested; the missing in-game drawer is the smallest honest slice, while B4/C/D1 are quick verified wins. Prompt order is guidance; HARD LIMITS + testability govern.

## D-R2-6: A3 file-size splits deferred (not done in R2)
- Decision: do not split WorldCanvas.tsx (~1,500 lines), OrvyneGame.tsx (~1,100), StylePanels.tsx (~960) or style_features.py (~1,750) in this round; record as owner-daylight debt with the snapshot safety net in place.
- Alternatives: extract input/camera/debug pieces from WorldCanvas now.
- Reason: every split touches the render loop / drawer wiring that all 23 e2e specs exercise; the round's remaining budget is better spent on verified features (B1/B2/B3/D1-D8) and a green wrap. New code this round went into new files (platforms, capsule, minimap, photoMatchMath, CoopStudioPanel) and style_features.py grew only by the D7 tags endpoint sharing the existing core.
## D-R2-7: Capsule/Dance/Costume placement
- Decision: Capsule challenge lives in new backend module capsule.py + new frontend CapsulePanel.tsx (registered as a Style Daybook tab); Dance/Costume/Magazine/Photo existed from the concurrent writer and were completed in place (once-per-night dance pay, sustainability axis, local-only photo tags, magazine auto-compose on season turn).
- Reason: hard limit on adding to over-budget files; existing surfaces already wired to real endpoints/tests.

## D-R3-PAY: Real-money point packs REMOVED (owner decision, implemented 2026-12-15)
- Decision: The Razorpay/UPI point-pack flow stays removed. It was deleted wholesale on 2026-12-13 (local commit af12b49, before Round 2's audit); Round 3 confirms zero remnants in tree (grep sweeps empty) and live-probes all four routes -> 404 while the virtual ORV wallet route exists (401 unauthenticated). ORVYNE_GAME_REDESIGN.md §11b now carries a correction banner; text kept as history.
- Alternatives: (a) restore from git history — rejected: would reintroduce real-money charging against the no-real-money rule without merchant account/secrets; (b) disable-behind-flag — moot, code no longer exists.
- Reason: owner instruction 2026-12-15 ("implement the payments decision"); removal is the reversible-safe end state (old code + 6 tests recoverable from git history eb4d9c2 if stance ever changes). Orphaned point_purchase_orders table in dev DB left untouched (inert; dropping user data out of scope).

## D-R3-LEGACY: Legacy /studio e2e specs retired (not deleted)
- Decision: Nine specs driving the removed /studio route moved intact to tests/e2e/legacy-studio/ with a README mapping replacements; both Playwright configs add '**/legacy-studio/**' to testIgnore.
- Alternatives: (a) delete — rejected by owner ("retiring, not deletion") and hard-limit spirit; (b) leave failing in suite — rejected, hides real regressions in noise.
- Reason: frontend entry is game-shell only (src/main.tsx); in-shell replacements exist (game-venue-presence, game-destinations, pack journeys; collab protocol still covered by backend/unit tests). ~30 specs using other legacy routes (/batisse, /tryon, /avatar) deliberately left in place pending owner scoping — flagged in the folder README.
