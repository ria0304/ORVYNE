# ORVYNE — Mission Implementation Pass (2026-12-13)

Local checkout only. A parallel session was editing/committing the same shared tree during this pass (continuous-world placement, Book of Fate, e2e specs); percentages below are an independent source-traced assessment, not derived from commits, lines, or test counts.

## Files changed (this pass, shared tree)

**Persistent NPC ecosystem**
- `ar-vr/frontend/src/lib/worldInhabitants.ts` (new), `ar-vr/frontend/src/lib/venueNpcs.ts`, `ar-vr/frontend/src/lib/venueNpcs.test.ts`, `ar-vr/frontend/src/components/VenueExplorer.tsx`
- `ar-vr/backend/app/database.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/backend/app/main.py`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/tests/test_world_personalisation.py`

**Luna memory command**
- `ar-vr/frontend/src/lib/lunaCommands.ts`, `ar-vr/frontend/src/lib/lunaCommands.test.ts`, `ar-vr/frontend/src/hooks/useLunaController.ts`
- `ar-vr/backend/app/luna_tools.py`, `ar-vr/backend/app/luna_memory.py`, `ar-vr/tests/test_luna_tools.py`

**Avatar identity persistence**
- `ar-vr/backend/app/avatar_generation.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/backend/app/main.py`
- `ar-vr/frontend/src/lib/avatarModel.ts`, `ar-vr/frontend/src/pages/AvatarStudio.tsx`, `ar-vr/tests/test_avatar_generation.py`

**Social / home visits**
- `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/src/components/SocialPanel.tsx`

## Actual functionality implemented

1. **Venue inhabitants are persistent identities, not canned locals.** A canonical identity catalogue (`lumi/orin/mia/sora/theo/noor/juno`) is shared between the gateway NPC catalogue and venue interiors, with traits, interests, relationships and world-clock schedules. Commercial venues staff Juno (shopkeeper) + Sora (cashier) with Theo browsing; cultural venues station a guide; residential venues use residents. Venue conversation calls `POST /api/npcs/{id}/interact` and shows the server reply/tier/familiarity; the local line is only an honest fallback when the gateway is unreachable. Two patrolling inhabitants stop and exchange a line drawn from their shared relationship graph; the interaction prompt shows what the inhabitant is doing.
2. **NPC street postings are durable.** The per-user destination picker (`npc_id -> venue`) is now stored in `world_states.npc_destinations` (additive JSON column + migration), returned by `GET /api/world/state`, sanitised server-side, saved by the existing debounced world-state writer, and restored on load. Partial world-state updates that omit the field do not erase postings; an explicit empty map clears them. Covered by a round-trip/user-scope/clear test.
3. **Luna "remember …" is a real, confirmed action.** Imperative memory commands are parsed (questions and "remind me" prompts excluded), memory opt-out is checked in the frontend and enforced server-side (staging, confirmation and direct creation all refuse when disabled), and the fact is staged through the existing confirmation-gated `set_memory` tool. Luna only claims success after a confirmed write returns a `memory_id`; "no" drops the staged fact and any other command abandons the stale prompt.
4. **Manual Avatar Studio edits persist.** New `PUT /api/avatar/model` canonicalises proportions/colours/hair server-side (same ranges as the frontend normaliser), recomputes the fingerprint, preserves photo provenance/source and any validated uploaded GLB, and ignores client-supplied fingerprint/GLB. Avatar Studio debounces saves, reconciles to the returned spec, surfaces save failures instead of silently losing edits, pushes the mount-fetched spec into the shared avatar props, and applies the spec returned by photo storage. No schema migration was needed (`AvatarProfiles.model_spec` already existed).
5. **Home visits are actually co-present.** The host now joins their own `home:<user_id>` presence scope while indoors (visitor keeps `home:<host>`), so host and visitor share avatars/chat. The host indoors gets the chat UI. Accepting a home invite enters the home; active sessions for the visitor gain **Re-enter**; the Friends "Visit home" button no longer requires a pre-existing session when backend policy already allows entry (public/friends), while invite-only policy still correctly requires acceptance.

## End-to-end integrations completed

- Street/home ↔ venue NPC identity: same ids/names/roles/palettes and per-user memory across `/api/npcs`, street presences and venue interiors.
- World-state persistence: NPC postings travel with weather/time/doors/cruiser in the existing authenticated `GET/PUT /api/world/state` contract (additive field only).
- Luna controller → confirmation tool registry → durable memory rows, with opt-out enforced at every write layer.
- Avatar Studio → gateway canonical spec → `GET /api/avatar/model` + `GET /api/identity/avatar` → shared `avatarFromProfile` restore used by home/street/venues.
- Social invite/session → `onVisitHostHome` → host geometry loading in visitor mode → shared `home:<host>` presence scope for both parties.

## Features still partial

- **Continuous world:** venue cells are anchored at real entrance pads with one renderer/scene graph and exact session restore, but the cell mounts on entry — no pre-visible exterior during approach and no literal walk-through controller hand-off yet.
- **NPCs:** staff posts are destination points, not anchored to counter/till props; dialogue is persona-composed with server memory, not generative; venue staff schedule is fixed at entry hour.
- **Luna:** the backend tool registry is still unreachable from chat (only the new memory path uses it from the controller); venue command handling is a subset of street handling; a named-object interaction offset bug remains in hosted venues; live-provider quality is unverified.
- **Avatar/fashion:** manual edits persist, but presence still strips `modelSpec`/outfit for remote avatars; standalone `/wardrobe` and `/jewellery` routes remain stubs versus the in-world workspaces; wear counts remain split between gateway and WYA with no forwarding; VELARIS ownership is not enforced through the outfit endpoint and generated GLB meshes are not actually worn; the TryOn service path is effectively dead and the 3D fit ignores garment photos beyond texture/colour.
- **Social/economy:** trade creation, community edit/search, album item removal, marketplace "owned → open" visibility, and most purchased-item "use" actions are still missing; free sandbox inventory still bypasses mall ownership.
- **Performance/controls:** streaming/LOD covers only part of the world (furniture/remote avatars in the main viewer); graphics quality is mount-only in-world; budget evaluation is harness-only; touch gesture classification exists but main-world touch lacks interact/place buttons.

## Blocked by missing external resources

- Photoreal avatar reconstruction: trained checkpoint/dataset + GPU.
- VELARIS trained gemstone/type classifiers: checkpoints/data + GPU stack.
- Live Luna conversation quality: provider key + live mode verification.
- Optional Redis transport, hardware gamepad verification, and second-machine deployment checks.

## Remaining architectural limitations

- Venue exterior is pad/doorframe-only until entry; interiors are world-space cells, not attached street geometry with one continuous controller.
- Two Luna command surfaces (street controller vs venue handler) still drift; backend chat executes no tools.
- Presence protocol carries only avatar type + two colours, so remote users do not see the same body/outfit/jewellery.
- Wear/ownership truth is split across gateway, WYA and client-side mall tagging; sandbox inventory has no ownership model.
- Story progression exists twice (local Book of Fate vs server Stories) and the Studio can still advance objectives without performing the world activity.

## Independent completion estimate (by product area)

| Area | % | Basis |
|---|---:|---|
| Continuous world / streaming cells | 85 | One renderer/graph; cells at real entrances; no pre-stream or walk-through yet |
| NPC ecosystem | 84 | Persistent identities, schedules, memory dialogue, social exchanges, durable postings; posts not prop-anchored |
| Luna companion | 84 | Persistent everywhere; real memory command with confirmation/opt-out; registry parity and live mode incomplete |
| Avatar identity | 79 | Manual + photo/GLB specs now durable and consistent locally; presence identity and photoreal reconstruction missing |
| WYA wardrobe | 84 | Ownership/looks/wear sync in-world; standalone route and WYA wear forwarding incomplete |
| TryOn | 65 | Parametric cloth fitting on shared avatar; service path dead, not production garment realism |
| VELARIS | 60 | Design/mesh/display locally; ownership enforcement, worn mesh and trained classifiers missing |
| Social & creator | 84 | Presence/visits now co-present; communities/albums/marketplace-owned flows incomplete |
| Economy | 78 | Wallet/ledger/marketplace/inventory exist; item use and ownership model partial |
| Performance & controls | 75 | Streaming/LOD/instrumentation and input exist; whole-world budgets and in-app adaptation incomplete |

**Overall original-vision completion: ≈ 78%.** Not derived from test/commit counts.

## Verification actually performed

- Backend targeted suite (`test_world_personalisation`, `test_luna_tools`, `test_avatar_generation`, `test_home_visit_access`, `test_npc_intelligence`): **61 passed**.
- Frontend: `npx tsc --noEmit` clean; full Vitest **678 passed in 87 files**; production build passed.
- Earlier in this session: venue NPC/targeted frontend suites and NPC-destination round-trip test passed.
- Not performed in this pass: two-client browser home-visit spec, hardware gamepad, live downstream generation quality, long-session profiling.

## Three highest-priority next tasks

1. **Pre-stream venue shells and collapse the doorway hand-off** — mount the cell within a streaming radius, show the real exterior from the street, hand control inside the threshold, and fix the hosted named-interaction offset.
2. **Anchor staff to props and unify Luna surfaces** — counter/till posts from blueprint furniture; one command path for street/venue/LunaPage backed by the tool registry (next: read tools + `get_looks`).
3. **Carry identity everywhere** — add `modelSpec` + outfit to presence, unify standalone `/wardrobe` + `/jewellery` with the in-world workspaces, and verify one live TryOn fit and one VELARIS mesh worn on the shared avatar when resources are available.

---

## Addendum — continuation pass (same day)

### Implemented

4. **Avatar identity through presence.** `sanitize_avatar` now shares a server-canonicalised parametric spec (proportions/palette/hair; source/limitations stripped; only short https/local GLB refs) plus bounded equipped-outfit pieces (kind/slot/colour/name/bounded URLs; data-URI assets rejected). The photo is never published. Frontend `PresenceAvatar` carries `modelSpec`/`outfit`, normalisation re-validates both, moved updates no longer drop identity changes, Batisse publishes the shared spec + worn pieces, and `ThreeViewer`/`VenueExplorer` render/update remote avatars with them.
5. **Luna `get_looks` is real.** The stub now returns gateway-saved complete looks (`OutfitSaves` envelope/legacy rows) as bounded identity summaries — no WYA token required, other users' looks never returned — and the wardrobe context slice populates `saved_outfits` from the same store instead of `[]`.
6. **Hosted-venue named interactions fixed.** Luna's hint targeting compared world-space object positions (cell offset included) against venue-local player coordinates; it now uses the same local-space helper as proximity interaction/audio, so named objects resolve in embedded venues.

### Files changed (addendum)

- `ar-vr/backend/app/presence.py`, `ar-vr/backend/app/luna_context.py`, `ar-vr/backend/app/luna_tools.py`
- `ar-vr/frontend/src/lib/presence.ts`, `ar-vr/frontend/src/lib/presence.test.ts`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/src/components/VenueExplorer.tsx`
- `ar-vr/tests/test_presence.py`, `ar-vr/tests/test_luna_tools.py`

### Verification (addendum)

- Backend: new presence-sanitisation + `get_looks` tests passed; `test_luna_tools` + `test_luna_context` + `test_complete_looks_isolated` + `test_agents` **42 passed**; `test_presence` **16 passed**.
- Frontend: `presence`/`avatarModel`/`lunaCommands` suites **39 passed**; `tsc --noEmit` clean.
- Not performed: two-client browser presence visual check, live downstream generation, hardware gamepad.

### Revised estimates

Avatar identity **79% → 82%** (remote players now draw the same parametric body/outfit; uploaded-GLB data bodies and photoreal reconstruction remain out of presence scope). Luna **84% → 85%** (`get_looks` real; chat still executes no tools). Social/creator **84% → 85%** (presence identity carries into venues). Overall **≈79%**. Still next: venue pre-stream/walk-through, prop-anchored staff + full Luna surface parity, standalone wardrobe/jewellery unification, live TryOn/VELARIS verification.
