# ORVYNE — Continuous World Pass (2026-12-13, second session)

Local only; nothing pushed. Builds on `ORVYNE_VISION_COMPLETION_2026-12-13.md`
(shop-NPC wiring, Luna continuity, venue position persistence, venue NPC roles, server wear log).

## Mission One — continuous city/venue world (Phase A)

**Before:** hosted venue cell sat at `(0,0,-3000)` regardless of which street entrance
triggered it; directional-light shadows were skewed because the light target was an
unparented object at the world origin.

**Now:**
- `venueCellPlacement()` in `venues3d.ts`: the venue shell's front wall lands 1.4 m behind
  its real street-entrance doorframe; spawn is just inside the threshold. Cell lifted 0.3 m
  so the venue floor clears street slabs it stands on.
- `VenueExplorer` accepts `cellOrigin` (the entrance pad position). `BatissePage` supplies it
  from the same deterministic `buildCityNetwork()` plan `ThreeViewer` renders, so all 24
  entrances anchor their interiors where the pads are. `WorldDestinationLayer` threads it.
- While a physically placed cell is active, the host's bulk groups (`orvyne-city`,
  `orvyne-district`, `orvyne-galleria`) are hidden and restored on exit, so city geometry
  cannot intersect the room; roads/sidewalks remain (below the lifted floor).
- Sun `target` is parented to the cell root — correct shadow direction at any offset.
- Fallback preserved: hosts without an entrance (standalone Studio) keep the far cell.
- Player/vehicle/avatar/companion restoration unchanged (world session); in-venue position
  reporting now composes with the placement automatically (simulation stays venue-local).

**Honest limitations:** the cell mounts on entry, so the exterior is not visible during
approach (pad + doorframe only); control hand-off still happens at the threshold with the
existing fade/dolly — there is no literal walk-through of one controller. Glimpses through
the entrance gap show ground/roads, not the hidden city blocks.

## Mission Two — living NPCs (Phase B, incremental)

- Street shoppers now *browse* visibly: when their shop task is `browsing` they raise one arm
  toward the shelf and scan the display (`npcs.ts` behaviour execution), complementing the
  staff serve/restock/break arms wired last session and the world-clock schedules.
- Still partial: staff posts are destination points, not anchored to counter/till props;
  dialogue remains persona-composed (per-user memory persists server-side), not generative.

## Mission Three — Luna world actions (Phase C, incremental)

- In-venue Luna now handles `navigate` ("take me to the museum") through the real in-venue
  travel path — including honest replies for already-here, unknown place, and travel
  unavailable — and `studio` through the venue's editor action. Previously both fell through
  to chat, which could *describe* travel without doing it.
- Unchanged contracts: follow/stay/closer/interact persist via the shared controller;
  unsupported named targets are refused honestly; mock/live chat separation untouched.

## Missions Four–Eight (no code changes this pass; assessed)

Avatar remains parametric/photo-derived (no photoreal claim; trained reconstruction still
externally blocked). TryOn cloth solver already has bending/anisotropy/self-collision and is
honestly a foundation, not production garment simulation. VELARIS classifiers remain blocked
on checkpoints. Economy/social/creator systems were implemented in prior passes and were not
re-audited line-by-line this session; percentages below are carried assessments, not re-measured.

## Verification (actually performed)

- `npx tsc --noEmit` clean; `npm test` → **673 passed in 87 files** (incl. new cell-placement
  test over all 24 blueprints); `npm run build` passed.
- Browser (real gateway started locally, Chrome): `venue-studio` 2 passed, `venue-presence`
  1 passed, `venue-resource-lifecycle` + `world-controls` 15 passed, and a new regression spec
  `world-hosted-resume.spec.ts` 1 passed — it seeds a persisted destination session, asserts the
  hosted interior mounts embedded over the city, and that leaving clears the session to `city`.
- Backend suite not re-run (no backend changes this pass; last full run 594 passed).
- Not performed: walking a player avatar to a pad with keyboard input, hardware gamepad,
  live downstream generation quality, long-session profiling.

## Independent completion estimate (by product area)

| Area | % | Basis |
|---|---:|---|
| Continuous world / streaming cells | 85 | One renderer/graph; cells now at real entrances; no pre-visible exterior or walk-through control hand-off yet |
| NPC ecosystem | 80 | Schedules, staff/shopper duties, social greetings, memory; posts not prop-anchored, dialogue scripted |
| Luna companion | 82 | Persistent everywhere, real navigate/studio in venues; live chat unverified |
| Avatar identity | 75 | Consistent parametric/photo-derived avatar + outfit; photoreal reconstruction blocked externally |
| WYA wardrobe | 85 | Ownership/looks/wear (now durable) sync to the shared avatar |
| TryOn | 65 | Parametric cloth fitting on shared avatar; not production garment realism |
| VELARIS | 60 | Design/GLB/display owned+equippable; trained classifiers blocked |
| Social & creator | 82 | Presence, visits, co-editing, communities, stories, albums (prior passes) |
| Economy | 78 | Wallet/ledger/marketplace/inventory exist; in-world item use partial |
| Performance & controls | 75 | Streaming/LOD/instrumentation, touch+gamepad; no whole-world budget re-measured this pass |

**Overall original-vision completion: ≈ 80%.** (Not derived from test/commit counts.)

## Three highest-priority next tasks

1. **Pre-stream the venue exterior and collapse the doorway hand-off** — mount the cell when
   the player is near its pad (streaming radius), show the real shell from the street, and
   hand control over inside the entrance gap instead of fading at a pad. This is the remaining
   spatial step to a literally walkable threshold.
2. **Anchor staff to props and route venue dialogue through memory** — shopkeeper/cashier at
   counter/till positions from each blueprint's furniture, and named-NPC conversations in
   venues using the same per-user relationship store as street NPCs.
3. **Verify live generation end-to-end** — one real TryOn garment fit onto the shared avatar
   and one real VELARIS classification/mesh through the gateway with the downstream services
   and any required weights/keys; until then those two areas stay honestly partial.
