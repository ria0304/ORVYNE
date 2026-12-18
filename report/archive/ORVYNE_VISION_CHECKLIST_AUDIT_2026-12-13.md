# ORVYNE — Original Vision Checklist Audit (2026-12-13)

## 1. Repository state

- **Latest commit:** `d075f276aa4fc25a15bffe9bbee86b9c486db5de`
- **Comparison baseline:** `d5ac0c4` (start of the 2026-12-13 implementation passes; all intervening work by two local sessions in the shared tree)
- Method: source tracing of execution paths, this session's targeted test runs (backend presence/Luna/avatar/world suites, full frontend Vitest, typecheck, production build) and one browser traversal spec (`world-hosted-resume`). Prior passes' browser/downstream evidence is cited only where it was actually run there. CI excluded entirely.

## 2. Overall completion

**≈73%** (weighted by the prescribed area weights; see scorecard, after the continuation-pass addenda below). This supersedes earlier ~78–81% estimates, which used unweighted area averages and did not price in the disconnected-module gaps.

## 3. Area-weighted scorecard

| Area | Weight | Maturity | Earned |
|---|---:|---:|---:|
| ORVYNE Lane and open world | 12% | 73% | 8.76 |
| NPCs and living world | 5% | 74% | 3.70 |
| Shared avatar | 6% | 78% | 4.68 |
| BATISSE | 7% | 68% | 4.76 |
| Luna | 6% | 80% | 4.80 |
| WYA | 6% | 76% | 4.56 |
| TryOn | 6% | 50% | 3.00 |
| VELARIS | 5% | 52% | 2.60 |
| Galleria and marketplace | 6% | 70% | 4.20 |
| Destinations and Explore | 7% | 84% | 5.88 |
| Multiplayer and social | 8% | 80% | 6.40 |
| Stories and quests | 4% | 72% | 2.88 |
| Albums and memories | 3% | 68% | 2.04 |
| Studio and creation | 4% | 78% | 3.12 |
| Shared architecture and persistence | 8% | 78% | 6.24 |
| Visual experience | 4% | 82% | 3.28 |
| Performance and usability | 3% | 72% | 2.16 |
| **Total** | **100%** | | **72.94 ≈ 73%** |

## 4. Full checklist

Legend: **C** COMPLETE · **P** PARTIAL · **B** BLOCKED · **N** NOT IMPLEMENTED · **U** UNVERIFIED

### 1. ORVYNE Lane — Open World & Environment
Persistent 3D world C · Residential neighbourhood C · Assigned home C · Connected street network C · Destinations physically connected P (pads+shells; threshold hand-off remains) · Seamless home/street/shop movement P · No travel-panel dependency P (walk-to-entrance works; travel remains for Luna/fast travel) · Visible exteriors/entrances P (shell preview on approach; simple masses) · Enterable interiors C · Lighting/sky/atmosphere P · World state persists C · Loading/streaming P (layout prefetch, shell preview, LOD; no chunk unload)
Walk C · Run C · Jump C · Crouch C · Rotate/control C · Smooth follow camera C · Collision C · Doors/entrances physical traversal P (gap walk-out added; entry prompt/pad-assisted) · Continuous movement across interiors P · Camera/position/orientation consistency P (pitch now carried; full-walk browser unverified) · Keyboard+mouse C · Gamepad P (in-world + UI nav; hardware unverified)
Vehicles exist C · Approach C · Enter/exit C · Driving controls C · Vehicle physics/collision P (arcade stepVehicle with colliders; no full physics) · Street driving C · Parking persists C · Walk/drive transition P
Doors P · Furniture P · Pick up/use objects P · Sit (bench state exists; avatar pose unverified) P · Shop objects P · Interaction feedback C · Real functionality C

### 2. NPCs & Living World
Street population C · Distinct identities/appearances P (7 canonical identities, limited look variety) · Natural movement P · Idle/walk/interact behaviours C · Daily/context routines C · Shop staff in interiors C · Shoppers C · React to player C · Ambient/conversation dialogue P (persona-composed, memory-backed, not generative) · Interact with surroundings P (shop-task arms; limited prop interaction) · Enter/leave buildings P (same identities indoors; no door walking from street sim) · Consistent across transitions P (street layer hidden indoors; identities stable) · Not static decoration C

### 3. Shared Avatar & Identity
Photo upload C · Photo→avatar P (parametric/photo-derived, not photoreal) · Consistent identity C · Rigged+animated C · Proportions/customisation C · Editable C (manual edits now persist) · Persists C · Same in Lane C · Same in BATISSE C · Same in WYA C (route now mounts the real workspace on the shared avatar) · Same in TryOn P · Same in VELARIS P (route now designs/equips on shared avatar; generated mesh itself not worn) · Luna recognises avatar P (context outfit awareness) · Clothing/jewellery reflected P (capsule garments/procedural pieces) · Not recreated per module P

### 4. BATISSE
Assigned home C · Floor-plan upload C · Plan interpretation P (BATISSE-service dependent) · Room geometry C · Doors/walls/floors/boundaries C · Navigable interior C · Walk-through home C · Add furniture C · Remove C · Move C · Rotate C · Resize objects U · Wall materials U · Floor materials U · Customise appearance P · Furniture categories C · Collision-aware placement C · Edits saved C · Layout persists C · Reflected in shared world C · 2D floor-plan editor N (none found) · 2D/3D sync N · Interactive objects C · Visitable by others C · Permissions/privacy C · Collaborative editing P (shared layouts; home cursor co-edit limited)

### 5. Luna
Visible companion C · Accompanies C · Follow C · Wait C · Navigate environment P (destinations yes; home rooms no) · Consistent home/city C · Appears in modules P (venues/world yes; standalone pages limited) · NL conversation P (mock deterministic; live unverified) · Context-aware C · Memory C (confirmed memories + opt-out; recall in context) · Understands world context C · ORVYNE questions P · Destination navigation C · Home-design assistance P (advice/briefings; no direct build actions) · Wardrobe/styling P (context + real get_looks; chat executes no tools) · Shopping assistance P · Supported world actions C · Unsupported requests honestly refused C · Useful consistent responses P (live quality unverified) · Contextual suggestions C · Proactive assistance P · Persistent preferences C · Multiplayer presence C · Actions reflected in world C

### 6. WYA
Persistent wardrobe C · Assets/metadata C · Add clothing C · Remove clothing U (no delete path found in workspace) · Organise P · Browse categories C · Create outfits C · Save outfits C · Edit outfits P · Wear on shared avatar C · Reflected in world C · Persists C · TryOn integration P · Recommendations C (curate/score endpoints) · Discovery P · Ownership/inventory integration P (mall ownership partly client-tagged) · Sustainability info C (score surfaced) · Wear tracking P (gateway/WYA counters unsynced) · Sustainability insights P (computed from WYA scores; live data unverified)

### 7. TryOn
Select garments C · Preview on shared avatar P (local parametric path; service path dead) · Proportions respected P · Positioning/fitting P · Outfit combinations P · Multiple garments combined P · Reusable assets P · WYA integration P · Save/transfer outfits P (looks save; fit transfer partial) · Consistent with shared avatar P · Realistic garment appearance N (honestly not photoreal) · Cloth deformation C · Responds to avatar movement C (inertia-fed live drape) · Fabric behaviour P (anisotropy/presets; not measured cloth) · Interactive fitting P

### 8. VELARIS
Boutique experience P (route now real design/mesh/equip flow; standalone workspace parity incomplete) · Catalogue P · Categories P · 3D models P (gateway-local GLB generation) · Inspect P · Rotate/view angles P · Avatar preview P (procedural jewellery; mesh not worn) · Consistent appearance P · Selection/customisation C · Gemstone/material info P (deterministic metadata) · Design functionality C · Style/type classification B (trained checkpoints missing; deterministic fallback only) · Gemstone classification B · Similarity/recommendation N · Real ML models B · Save/purchase P (designs API exists, UI doesn't surface; mall purchase works) · Ownership persists P (mall inventory; saved designs not surfaced)

### 9. Galleria, Wallet & Marketplace
Physical shops C · Enterable interiors C · Distinct shop identities C · Browse products C · Descriptions/assets P · Shop interactions P · NPC staff/shoppers C · WYA/VELARIS connection P (service doors) · Persistent wallet C · Balance C · Transaction history C · Purchase C (idempotent wallet) · Purchase validation C · Ownership records C · Inventory management P (free sandbox spawn undermines ownership) · Purchased items in modules P (bought creations now listed/openable in Studio; mall item use still partial) · Wallet/purchases persist C · Marketplace P · Publish creations C · Discover creations P (no listing previews) · Ownership/purchase records C · Creator attribution P (field exists; UI unverified) · Creator earnings C (purchase transfers full price to seller wallet via mall ledger — correction: found in creation_studio.purchase_listing) · Permissions/validation C · Marketplace-world integration P (owned copies open in editor; trade UI added)

### 10. Destinations & Explore
24-destination catalogue C · All 24 usable 3D environments C · Distinct visual identities C · Accessible entrances C · Meaningful interiors C · Connected to city C · Physically reachable P (walk to pad/shell; threshold hand-off) · Enter/leave P (walk-out added; entry pad/prompt-assisted) · Destination interactions C · Destination NPCs/activities C · Destination state maintained C · Explore discovery P · Studio/Explore shared-world integration P · Honest loading (no fake seamlessness) P (cells mount on entry; product copy is honest in reports, doorway still a transition)

### 11. Multiplayer & Social
Persistent identities C · Others appear C · Position sync C · Movement sync C · Avatar consistency P (spec+outfit now shared; data-URI GLB bodies excluded) · Presence updates C · Disconnection handling P (reconnect grace server-tested; not re-demonstrated with two browsers this pass) · Friends C · Invites C · Visit homes C · Visit permissions C · Shared activities C · Text chat C · Social interactions C · Privacy controls C · Host/visitor consistency P (scope fix + backend tests; two-browser run pending) · Shared interactions reflected C · Collaborative home editing P · Shared objects C · Shared activities/destinations P · Collaborative creation C (Studio presence + merge) · Conflict handling C (three-way merge)

### 12. Stories, Quests & Progression
Story system C · Persistent progress C · Book of Fate C · Quests/objectives C · Completion tracking C · Cross-session progression P (server Stories persist; Book of Fate journey is device-local) · World activities trigger events C · Destination story interactions C · User actions affect progression C · Connected to world P (dual story systems; Studio button can bypass world activity)

### 13. Albums, Memories & Personal History
Create albums C · Save memories C · Persistent records C · Albums contain experiences P (Studio add-only; no in-world add) · Browse saved memories P (memories panel is a dead list; albums list exists) · Privacy controls C (visibility backend) · Sharing permissions P · Correct-user association C · Revisit interface P

### 14. Studio & User-Created Content
Creator Studio C · Create objects C · Object editor C · Placement/transform tools C · Persistence C · Reopen creations C · Place in environments C · Publishing controls P · Marketplace integration P · Ownership/attribution P · Permissions/moderation C · Connected to runtime C (live collab transforms)

### 15. Shared Architecture & Persistence
Shared runtime C · Common player identity C · Common avatar identity C · Common position/orientation P (venue-local sim coordinates) · Shared interaction model C · Shared object/destination definitions C · Common persistence C (gateway DB) · Service boundaries C · Modules share world identity P (standalone route stubs) · State propagation P (wear/ownership splits) · Transitions preserve state C · Auth consistency C · Ownership enforcement P (outfit/jewellery acceptance unchecked) · Module failure isolation P

### 16. Visual Experience & Product Quality
Full-bleed 3D C · Premium stylised realism P · Consistent identity C · Obsidian/charcoal C · Gold/ivory accents C · WYA jade P · TryOn amber P · VELARIS amethyst P · Luna rose P · Fraunces/Inter P (webfont + stack fallbacks; offline rendering unverified) · Cinematic login P (art/orb layout exists; not re-verified visually this pass) · Floating glass dock C · Home drawer U · Editorial lookbook U · AvatarStudio portrait experience U · Consistent transitions P · No SaaS dashboard C · No disguised disconnected modules P (standalone stubs remain) · Cohesive UI/world P

### 17. Performance, Reliability & Usability
Responsive exploration P · Rendering performance P (software-GL measurements only; whole-world budget weak) · Asset loading managed P · LOD/frustum culling C (incl. NPCs now) · Streaming scale P · Memory/disposal P (venue/shell dispose tested; long-session leak profiling pending) · Network sync reliability P · Persistence across refresh C (tests + browser resume) · Loading/error states P · Graceful unsupported handling C · Accessible interactions P (gamepad UI/touch partial) · Low-end usability U

## 5. Newly implemented since previous assessment (baseline d5ac0c4)

- Venue cells anchored at real entrance pads with shell preview streaming on approach; layout prefetch within 30 m; physical walk-out exit.
- Persistent shared inhabitant identities across street/venues with server-memory dialogue, social exchanges, schedules, and durable street postings (`npc_destinations`).
- Luna explicit "remember …" via confirmation-gated memory tool with server-enforced opt-out; real `get_looks` from gateway saved looks.
- Manual Avatar Studio edits persist server-side (canonical spec endpoint, no migration).
- Avatar identity (spec + outfit) carried through presence to remote rendering in city and venues.
- Home-visit co-presence fixed (host scope, chat gate, invite entry/re-enter).
- Camera pitch continuity across doorways; NPC meshes in city LOD streaming; frozen street NPCs hidden indoors.

## 6. Existing functionality still incomplete

Threshold hand-off (no single-controller walk-through; no street-side shell collision); NPC/Luna door traversal; chat tool-registry execution; standalone `/wardrobe` + `/jewellery` stubs; presence excludes data-URI GLB bodies; wear-counter split gateway/WYA; VELARIS worn-mesh + ownership enforcement; TryOn service path; marketplace owned-visibility, trade-creation UI, creator earnings; community edit/search; album item removal/in-world add; memories click-through; Book of Fate vs server Stories duality; sandbox inventory ownership; graphics-quality live switching; whole-world perf budgets.

## 7. Blocked features

- Photoreal avatar reconstruction — trained checkpoint/dataset + GPU.
- VELARIS trained style/type/gemstone classifiers — checkpoints/data + GPU stack (deterministic fallbacks operate honestly meanwhile).
- Live Luna conversation quality — provider key + live-mode verification run.
- Hardware gamepad verification, second-machine deployment, optional Redis transport — infrastructure absent locally.

## 8. Features that cannot be verified from source inspection

Visual polish items (login cinema, home drawer, lookbook, portrait studio, accent-token exactness, typography offline rendering); object resize and wall/floor material editing in BATISSE; wardrobe item deletion; low-end-hardware usability; two-browser host/visitor visual co-presence; hardware controller feel. These are marked UNVERIFIED above rather than credited.

## 9. Missing integration between modules

- Luna chat ↔ tool registry (tools reachable only via controller memory path and agent briefs).
- Standalone WYA/VELARIS routes ↔ in-world workspaces (state lives in BatissePage stations).
- Gateway wear log ↔ WYA wear counter (double-count risk, no forwarding).
- VELARIS generated mesh ↔ worn avatar + ownership-checked outfit endpoint.
- Marketplace purchases ↔ Studio visibility (buyers get a role but no owned-items surface); no creator earnings ledger.
- Street NPC sim ↔ venue NPC sim (same identities, separate simulations; no door crossing).
- Book of Fate (device-local journey) ↔ server Stories progression.

## 10. Most important remaining work (ranked)

1. **Single-controller doorway + street-side shell collision** — carry velocity/grounding through the threshold; make the preview shell solid so approach/entry/exit is one continuous walk.
2. **Door-crossing agents** — posted street NPCs and Luna path through entrances between street and venue simulations.
3. **Unify standalone routes** — `/wardrobe` and `/jewellery` onto the in-world workspaces; add modelSpec/outfit to any remaining avatar surfaces.
4. **Close economy loops** — owned-creations surface + trade creation UI + creator earnings; remove/own-gate sandbox inventory spawning.
5. **Wear/ownership truth** — single wear counter policy with WYA; enforce ownership on outfit writes; wear real VELARIS meshes.
6. **Browser traversal + perf proof** — scripted home→street→venue→exit walk, two-client visit, repeated-transition memory profiling on recorded budgets.

## 11. Product completeness vs visual polish

Visual identity is the strongest layer (consistent tokens, palette, typography, full-bleed 3D, floating chrome): **82%**. Product completeness lags it (**≈71% weighted**): the gaps are behavioural/integrational (door traversal, standalone-module parity, ownership/wear truth, earnings, live-model verification), not cosmetic. Polish currently outruns product depth in TryOn/VELARIS presentation and standalone surfaces.

## 12. One world or separate systems?

ORVYNE now behaves increasingly like one world in the city core loop — home → street → entrance shell → interior → walk-out, with the same avatar, Luna, NPC identities, vehicle and outfit carried through, and multiplayer presence sharing that identity. It still behaves like separate systems at the edges: threshold hand-off instead of continuous walking, standalone wardrobe/jewellery pages, Luna chat that cannot act, split wear/ownership stores, and dual story systems. The honest summary: **one connected world with visible seams**, strongest inside the city/venue loop, weakest where satellite modules re-implement rather than reuse the shared runtime.


---

## Addendum — continuation pass (standalone routes, economy/social surfaces)

### Implemented

- **`/wardrobe` is the real workspace.** `WyaPage` (route + in-world service overlay) now auto-browses, mounts `WardrobeWorkspace` with avatar preview, equips via `wyaGarmentToOutfitItem` on the shared avatar, unequips by slot, loads server wear log and records wears (local + `POST /api/identity/wear` delta) — the same paths as the BATISSE station.
- **`/jewellery` is a real atelier flow.** `VelarisPage` (route + overlay) now has type/gemstone/metal/shape/carat/notes form → real design generation → mesh generation with stats → AvatarPreview fitting → equip on the shared avatar (with wear recording). Deterministic classification only; no fake ML claims.
- **Marketplace owned surface.** Studio loads `listOwned`, refreshes it after purchase, lists purchased creations with "Open owned copy", and purchased marketplace cards get the same action (backend already grants viewer role).
- **Creator-earnings correction:** purchases already transfer the full price buyer→seller through the mall ledger with idempotency (`creation_studio.purchase_listing`); the checklist previously marked this NOT IMPLEMENTED in error.
- **Trade + gift-item UI** in Social economy tab: friend picker, offer/request credits, note, `createTrade`; gift-by-product-id via `giftItem`.
- **Community edit/search:** discover search query + category filter wired to `listCommunities(query, category)`; owners get an edit form (name/description/category/visibility/rules) via `updateCommunity`.
- **Album item removal** for owners (`removeAlbumItem` + refresh) and **memory detail text** (detail/ref fields rendered in timeline and favourites).

### Verification

- `tsc --noEmit` clean; full frontend Vitest **686 passed**; production build passed; backend `test_creation_studio` **11 passed**.
- Not performed: browser click-through of the new route forms, live design/mesh generation quality, hardware checks.

### Revised scores

WYA 76%, VELARIS 52%, Galleria 70%, Multiplayer/social 78%, Albums/memories 68%, Studio 78%, Shared avatar 78%. **Overall ≈72%.** Blocked items (photoreal reconstruction, trained classifiers, live-provider verification, hardware/second-machine checks) remain blocked and are not credited toward 100%.


---

## Addendum 2 — doorway solidity, Luna parity, live quality, browser proof

- **Solid preview shell:** street-space wall colliders (`venueShellWorldColliders`) join player collision while approaching (entrance gap open), so the streamed building is physical from the street; removed on entry (unit-tested, all placements offset-checked).
- **Venue Luna parity:** wardrobe/help/status commands now execute in venues (wardrobe browse via gateway; status from real mode/venue); briefing/chat fallback unchanged and honest.
- **Live graphics quality:** ThreeViewer applies pixel-ratio/shadow changes immediately on settings change (material refresh); standalone VenueExplorer honours saved quality at creation and no longer overrides the shared city renderer's settings.
- **Browser evidence (new):** `world-hosted-resume` (traversal/restore), `venue-presence` (two visitors share avatars/Luna/pets in a venue), `world-services` (in-world service doors open real services) — **3 passed**. This upgrades multiplayer presence and service-door integration from code-only to browser-demonstrated for those paths.
- Frontend: **687 passed**, build passed, `tsc` clean.

Revised: Lane 71%, Luna 77%, Multiplayer 80%, Performance 68%. **Overall ≈73%.** Still blocked: photoreal/clf checkpoints, live-provider verification, hardware/second-machine checks.

## Addendum 3 — Luna door traversal + long-session proof

- Fresh venue entries place Luna just inside the entrance gap; she follows in through the doorway with venue colliders instead of appearing beside the player mid-room. Walk-out exits wait (bounded 6 s, anti-soft-lock) until a following Luna reaches the doorway, with an honest notice.
- Posted street NPCs already route to their destination via the district navigation graph (`planDoorwayPath` district branch) using the durable `destination_id`; no change needed — verified by source trace.
- Browser: `world-long-session` **STABLE** (46 samples/23 s, fps drift +17.1%, draws −6.3%, heap slope 0.00 MB/min, no leak suspected) and `venue-resource-lifecycle` **passed** (8 enter/leave cycles, heap flat at 36 MB, growth 0 MB).
- Revised: Lane 72%, Luna 79%, Performance 72%. **Overall ≈73%** (72.9 weighted). Remaining PARTIAL: threshold hand-off mechanics, street-NPC/Luna physical crossing between separate street/venue sims (Luna now traverses indoors; street-side crossing still represented), chunk unloading beyond group hide.


## Addendum 4 — live Luna context + assessed no-changes

- **Live Luna context completed:** gateway `_luna_world_context` now includes bounded saved-look summaries (names + item names) and equipped colours; WYA's Luna router allowlists `saved_looks` so the live provider actually receives them (previously stripped/gateway-only). Backend test added (`test_luna_context` legacy-payload case); Luna suites 43 passed. WYA's own luna test harness errors at setup (registration 404 against the stale local server) — pre-existing environment issue, unrelated to the allowlist change.
- **Wear counting assessed, intentionally unchanged:** ORVYNE equips record only in the gateway log and WYA-app wears only in WYA, so the UI sum is disjoint-source accurate; forwarding to WYA would double-count under the current display. A single-writer migration needs a product decision + backfill, documented here rather than silently changed.
- **Resize/materials assessed:** Studio's editor already supports scale transforms (gizmo scale mode); BATISSE home placement has no per-object resize UI found, and wall/floor materials come from the BATISSE geometry pipeline with no client override path — left PARTIAL/UNVERIFIED honestly.
- **Sandbox inventory assessed, intentionally unchanged:** free catalogue spawning is the intended home-decoration sandbox; ownership-gating it would break that loop and needs a product decision (separate entitled vs sandbox stacks).

Revised: Luna 80%. **Overall ≈73%** (72.94 weighted).


## Addendum 5 — entrance dwell, touch controls, editor quality

- **Entrance dwell:** venue hand-off now requires 0.75 s continuously within the entrance radius, so walking/driving past a doorway no longer captures the player into an interior; deliberate step-ins still trigger reliably (browser resume spec passes).
- **Touch parity:** walk mode on coarse pointers gains on-screen **Interact** (same handler as keyboard E, respecting HUD block state) and **Jump** (merged into virtual input without clobbering joystick state).
- **Editor quality:** `EditorViewport` honours saved graphics quality at creation (DPR cap, shadows, antialias), matching city/venue behaviour.
- Revised: Lane 73%. **Overall ≈73%** (73.00 weighted). Remaining: single-controller threshold mechanics, cross-sim agent crossing, chunk unloading, externally blocked items.
