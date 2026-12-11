# ORVYNE New Feature Roadmap

**Repository**: local ORVYNE monorepo (no remote access) · **Gateway**: `ar-vr/backend` · **World**: `ar-vr/frontend` (React 19 + Three.js)
**Prepared**: 2026-12-10 · **Basis**: direct inspection of the codebase and the existing reports (`IMPLEMENTATION_MATRIX.md`, `ORVYNE_MASTER_ACCEPTANCE.md`, `ORVYNE_AUTONOMOUS_PROGRESS.md`)

This roadmap proposes innovations for ORVYNE and records, for each one, its existing status, dependencies, architecture, persistence, backend/frontend/3D/AI work, security and performance implications, testing, complexity and acceptance criteria. It is prioritised so dependencies land before dependants. The features implemented in the current iteration are marked **[BUILT]** and are described in `ORVYNE_NEW_FEATURE_IMPLEMENTATION.md`.

---

## 1. What already exists (do not rebuild)

| Area | Current implementation |
|---|---|
| Identity | ORVYNE account register/login/session restore/logout, JWT with token versioning, per-user isolation, 403 cross-user checks |
| Home | BATISSE floor plan → validated 3D geometry, walkable rooms, doors/windows/portals, furniture place/move/rotate/remove, room assignments, collections |
| World | Starter-home neighbourhood, procedural city, fashion street, 3-storey Galleria mall, 18 stores, server-authoritative mall wallet with append-only ledger |
| Avatar | Photo-derived parametric avatar, appearance customisation, equipped items by slot, outfit pieces |
| Fashion | WYA wardrobe (downstream), TryOn image/3D garment preview, VELARIS jewellery design + GLB mesh |
| Luna | 3D robot companion in the world viewer, follow toggle, expression set, battery, chat (mock/live WYA router), personal memory CRUD + opt-out, proactive suggestion engine with cooldowns/config, controlled tool execution with one-time confirmations |
| Social | Friends/invites, home visit sessions with revocation, mall presence, chat/emotes, shared activities (mall), two-user browser journey |
| Simulation | Day/night, weather, seasons, wind, scheduled NPCs, traffic, vehicles (cruiser/SUV/motorcycle) |
| Progression | Five mastery pillars, crafting/resource loop, commissions, achievements, in-world credits (not real money) |

---

## 2. Priority legend

| Priority | Meaning |
|---|---|
| **P0** | Essential core improvement; required for the product to feel coherent |
| **P1** | High-value experience; strong retention and identity payoff |
| **P2** | Product expansion; valuable once P0/P1 foundations are stable |
| **P3** | Experimental or research-intensive; evaluate after data from P0–P2 |

Complexity: **S** (< 1 day), **M** (1–3 days), **L** (1–2 weeks), **XL** (multi-week).

---

## 3. P0 features

### P0-1 · Luna companion identity and customisation **[BUILT]**

- **Description**: Every account owns exactly one persistent Luna with a name and a saved appearance (shell colour, eye colour, accent colour, theme, accessory). The identity is provisioned lazily on first use and is unique per user.
- **User benefit**: Luna becomes *your* robot, not a generic NPC; she is recognisable across sessions and environments.
- **Existing status**: `LunaState` persists expression/voice/battery/following, and `lib/luna.ts` builds a fixed-colour robot. There is no companion identity, appearance or naming, and nothing survives a scene rebuild except state.
- **Dependencies**: Account auth (exists), `luna_state` (exists).
- **Architecture**: Gateway owns a `luna_companions` row per user (unique index). The frontend loads the profile once per session, renders it in the 3D robot, and writes changes through the authenticated gateway. The 3D robot never depends on the LLM.
- **Database changes**: New `luna_companions` table: `user_id` (unique), `name`, `shell_color`, `eye_color`, `accent_color`, `theme`, `accessory`, timestamps. Created by `Base.metadata.create_all`.
- **Backend requirements**: Validated hex colours, theme/accessory allowlists, GET (auto-provision) and PUT endpoints, per-user scoping, no cross-user reads/writes.
- **Frontend requirements**: Panel with palette swatches, optimistic local update with rollback on failure, explicit error feedback.
- **3D requirements**: Materials for shell, joints and eyes read from the profile; expression changes affect the face, not the identity colour.
- **AI requirements**: None; appearance must work with the AI provider offline.
- **Security implications**: Users only read/write their own row; input validated; no free-form strings beyond a bounded name.
- **Performance implications**: One small row read per session, no per-frame work.
- **Testing requirements**: Auto-provision exactly one row, uniqueness under concurrent access, validation rejection, cross-user isolation, persistence across sessions, 3D appearance application.
- **Complexity**: M.
- **Acceptance criteria**: A new user gets exactly one Luna; the profile survives logout/login and scene changes; two users never share a profile; invalid colours are rejected with 422; the robot renders the saved palette.

### P0-2 · Luna follow navigation with obstacle avoidance and recovery **[BUILT]**

- **Description**: Luna follows her owner through rooms, doorways, furniture and outdoor spaces using collider-aware steering, keeps a comfortable distance, and recovers to a nearby free position when stuck or left behind. A "come here" command summons her.
- **User benefit**: She behaves like a companion rather than a prop that clips through walls or gets lost.
- **Existing status**: `luna.follow()` lerps toward a side offset with no collision checks; `closer` reports that pathfinding is not implemented. There is a `luna dock` charging behaviour.
- **Dependencies**: `resolveCollisions` + wall/furniture colliders (exist), player state (exists).
- **Architecture**: Pure, unit-testable `lib/lunaFollow.ts` steering module (desired velocity, candidate directions, collision resolution, progress and stuck tracking, recovery spot search). `ThreeViewer` feeds it the world colliders and player pose each frame; `luna.ts` owns the mesh and animation. No server round-trip per frame.
- **Database changes**: None (following preference already persisted in `luna_state`).
- **Backend requirements**: None new; existing state endpoint keeps `is_following` across sessions.
- **Frontend requirements**: Summon token from the Luna controller ("come here"), wait/resume already present, honest feedback messages.
- **3D requirements**: Smooth acceleration/deceleration, facing movement or player, hover height over floors, no duplicate robot on recovery, doorway-width clearance.
- **AI requirements**: None; movement must work with the provider offline.
- **Security implications**: None server-side; no new input surface.
- **Performance implications**: O(colliders × candidate directions) per frame for one robot; collider lists are cached per furniture change; no raycasting of the whole scene.
- **Testing requirements**: Unit tests for approach, wall avoidance, stuck detection, recovery placement in free space, no recovery at normal distances; browser check of following through a doorway.
- **Complexity**: M.
- **Acceptance criteria**: She follows through the home, outdoors and into the mall without crossing walls; recovers within a few seconds when blocked; never spawns a second robot; "come here" brings her to the player; following works when the AI is unreachable.

### P0-3 · Luna continuity across scenes and sessions **[BUILT]**

- **Description**: Luna's appearance, following preference, speech settings and battery are restored whenever the world scene is rebuilt or the user logs back in.
- **User benefit**: The companion feels permanent instead of re-created.
- **Existing status**: Following/expression/battery persist in `luna_state`; appearance did not exist before P0-1.
- **Dependencies**: P0-1, existing `luna_state`.
- **Architecture**: Companion profile + state are loaded on mount and passed as props into every `ThreeViewer` rebuild; the 3D robot is recreated with the persisted profile.
- **Database changes**: None beyond P0-1.
- **Backend requirements**: Existing state endpoints; companion GET.
- **Frontend requirements**: Load-on-mount, restore-on-rebuild, rollback on failed writes.
- **3D requirements**: Deterministic robot construction from the profile.
- **AI requirements**: None.
- **Security implications**: Same per-user scoping as P0-1.
- **Performance implications**: Negligible.
- **Testing requirements**: Remount restores the same appearance and following state; two users get different restores.
- **Complexity**: S (given P0-1).
- **Acceptance criteria**: Logging out and in restores the same Luna; entering a building or returning home does not reset her identity.

### P0-4 · Luna per-user isolation in shared spaces

- **Description**: In multiplayer, each user sees their own Luna following them; other players' robots are only rendered when visibility is permitted, and no one can command another user's companion.
- **User benefit**: Prevents the "one shared robot" failure and protects companion privacy.
- **Existing status**: Luna is instantiated once in the local viewer from the local user's state; there is no remote Luna rendering and no remote command path (so no leak, but no visible other-player robots either). Presence is mall-scoped.
- **Dependencies**: Presence transport (exists), P0-1/P0-2.
- **Architecture**: Remote companion snapshots published on the presence channel (owner id, coarse position, appearance), rendered by an owner-scoped map in the viewer. Commands are only ever sent with the caller's own JWT.
- **Database changes**: None.
- **Backend requirements**: Presence payload validation and size limits; never include private memory or speech text.
- **Frontend requirements**: Render/despawn remote robots by owner id; ignore malformed snapshots.
- **3D requirements**: Distinct mesh instances per owner; interpolation; no duplicate or orphaned robots.
- **AI requirements**: None.
- **Security implications**: Owner-scoped commands, no third-party control, no private data in the broadcast.
- **Performance implications**: Cap remote companions; low-poly robot; despawn outside range.
- **Testing requirements**: Two-user presence test with independent positions/appearance; attempted cross-user command returns 403/ignored.
- **Complexity**: L.
- **Acceptance criteria**: Two users in the mall see two correctly-owned robots; user A cannot change B's robot; disconnect removes the remote robot.

### P0-5 · Luna AI degradation and offline resilience

- **Description**: The robot, movement, commands and HUD keep working when WYA/OpenRouter is down; only conversational answers degrade, with an explicit label.
- **User benefit**: A companion that disappears or freezes because a model is unavailable feels broken.
- **Existing status**: Chat has explicit mock/live modes and error labels; movement does not call the LLM. The controller surfaces failures honestly.
- **Dependencies**: Existing Luna chat service.
- **Architecture**: Command router splits deterministic local commands (follow/stay/come/status) from provider-backed chat; provider failures never mutate robot state.
- **Database changes**: None.
- **Backend requirements**: Timeouts, error mapping, no fabricated success.
- **Frontend requirements**: Fallback messages, retry, no optimistic claim of action success.
- **3D requirements**: Robot continues idle/follow animation during provider outages.
- **AI requirements**: Honest source labelling (mock vs live).
- **Security implications**: No secrets to the client.
- **Performance implications**: No inference per frame; requests only on user turns.
- **Testing requirements**: Provider failure keeps follow/summon working; message says the service is unavailable.
- **Complexity**: S.
- **Acceptance criteria**: With WYA stopped, Luna still follows, waits, summons and reports status; chat says unavailable instead of pretending.

---

## 4. P1 features

### P1-1 · Virtual pet ecosystem

- **Description**: Adopt, name and customise a companion animal (dog, cat, bird), with feeding, grooming, play, training, walking, beds/accessories and persistent mood/needs. Pets inhabit the home and interact with furniture; Luna can acknowledge and play with them.
- **User benefit**: Makes the home feel lived-in and gives a daily return reason that is not a chore list.
- **Existing status**: None. Furniture is static; NPCs are ambient simulation only.
- **Dependencies**: Home furniture system, inventory, avatar animation, Luna.
- **Architecture**: Gateway `pets` table per user; server-validated care actions with cooldowns; frontend pet entity with a small behaviour state machine (idle/wander/follow/play/eat/sleep) and navmesh-free collider steering reused from `lunaFollow`; 3D procedural low-poly models.
- **Database changes**: `pets` (user_id, pet_id, species, name, colours, needs JSON, adopted_at), `pet_events` (append-only care log).
- **Backend requirements**: Adopt/list/rename/care endpoints, cooldown and ownership checks, idempotent care requests.
- **Frontend requirements**: Adoption UI, pet panel, care buttons with cooldown feedback, home placement.
- **3D requirements**: Animated quadruped/bird models, furniture-aware wandering, bed/sleep interaction, Luna-pet reaction.
- **AI requirements**: Optional flavour text only; all mechanics deterministic.
- **Security implications**: Per-user ownership; no trading of pets until an audited trade system exists.
- **Performance implications**: One or two pets per home; cheap state machine; no per-frame allocations.
- **Testing requirements**: Adoption uniqueness, care cooldowns, persistence, cross-user isolation, behaviour unit tests.
- **Complexity**: L.
- **Acceptance criteria**: A user adopts a pet that persists, has needs that evolve, can be fed/played with, wanders the home without leaving it, and is invisible to other users unless visiting.

### P1-2 · Smart home scenes and automation

- **Description**: Lights, curtains, appliances, music/ambient audio, security and environmental controls with named scenes ("evening", "party", "away") and simple triggers.
- **User benefit**: Home customisation becomes experiential, not just furniture placement.
- **Existing status**: Lamps with tint world state and warm glow exist; no scene or automation model.
- **Dependencies**: Furniture world state, room functions, captures.
- **Architecture**: Scene definitions stored per user and applied to furniture `world_state`; server validation of allowed device types; client applies visual/audio effects and persists.
- **Database changes**: `home_scenes` (user_id, name, settings JSON), optional `home_devices` mapping.
- **Backend requirements**: CRUD scenes, validate device/tint/volume values, ownership.
- **Frontend requirements**: Scene editor, one-tap activation, per-room controls.
- **3D requirements**: Light colour/intensity, curtain open/close, ambient audio, emissive toggles, smooth transitions.
- **AI requirements**: Luna can apply a named scene through an authorised tool; never claims success without the result.
- **Security implications**: Only own home devices; no remote control of visited homes without a permission.
- **Performance implications**: Cap active dynamic lights (existing lamp pool of four); prefer emissive materials over new lights.
- **Testing requirements**: Scene CRUD, apply/persist, invalid values, cross-user isolation, Luna tool confirmation.
- **Complexity**: M.
- **Acceptance criteria**: A user saves "evening" (warm lamps, closed curtains, quiet music), applies it after reload, and can ask Luna to apply it.

### P1-3 · Home activities (cooking, reading, painting, gardening, music)

- **Description**: Small, real interactions on furniture: cook a recipe at the kitchen counter, read a book that tracks progress, paint a canvas that becomes wall art, tend plants that grow, play an instrument.
- **User benefit**: Gives rooms function and creates personal artefacts.
- **Existing status**: Room function assignment and crafting exist; furniture is mostly decorative.
- **Dependencies**: Inventory, crafting, captures (for paintings), progression.
- **Architecture**: Activity definitions in the gateway (inputs, duration, outputs), server-authoritative completion with idempotency; client mini-interactions on interacted furniture.
- **Database changes**: `home_activity_sessions`, `home_artefacts` (or reuse `Captures`/inventory).
- **Backend requirements**: Start/complete/cancel, resource checks, ownership, anti-replay request ids.
- **Frontend requirements**: Context prompts, progress UI, artefact placement.
- **3D requirements**: Cooking pot steam, book poses, easel canvas texture, growing plants, instrument notes.
- **AI requirements**: Luna can suggest activities and read progress; no fabricated completion.
- **Security implications**: Server validates inputs/timers; no client-granted rewards.
- **Performance implications**: Few active activities; no persistent heavy simulation.
- **Testing requirements**: Completion rewards once, invalid inputs, persistence, Luna tool honesty.
- **Complexity**: L.
- **Acceptance criteria**: Cooking a recipe consumes ingredients and yields an item exactly once; a painting appears as framed furniture; a plant visibly grows across sessions.

### P1-4 · Photography, albums and memories

- **Description**: In-world camera with selfie/group poses, filters-free honest captures, albums, home gallery frames, event memories and favourite places; Luna can pose and suggest framing.
- **User benefit**: Turns experiences into a personal archive and gives social events a lasting artefact.
- **Existing status**: `Captures` + gallery panel + framed-memory furniture exist; no poses, albums grouping or Luna participation.
- **Dependencies**: Existing captures, avatar, multiplayer presence.
- **Architecture**: Extend captures with album/event tags; client renders and uploads; server stores ownership and validates size.
- **Database changes**: `capture_albums`, album membership, favourite place markers.
- **Backend requirements**: Album CRUD, capture ownership checks, size limits.
- **Frontend requirements**: Camera mode, pose selector, album browser, frame binding.
- **3D requirements**: Photo pose animation, camera framing aids, group shot with remote avatars.
- **AI requirements**: Luna suggests framing/poses from scene context; optional caption, clearly labelled.
- **Security implications**: Captures are private by default; explicit sharing only.
- **Performance implications**: Client-side downscale and cap per user.
- **Testing requirements**: Ownership isolation, album persistence, size rejection.
- **Complexity**: M.
- **Acceptance criteria**: A user takes a selfie, groups it into an album, hangs it in the home, and another user cannot fetch it.

### P1-5 · Destination and district expansion

- **Description**: Cafés, restaurants, cinemas, hotels, libraries, museums, galleries, gyms, parks, beaches, music venues and community spaces, each with at least one real interaction rather than a façade.
- **User benefit**: Exploration has reasons beyond shopping.
- **Existing status**: City, fashion street, mall with stations and goods shops; several district venues exist; many planned destinations are scenery.
- **Dependencies**: District navigation, interactions, activities, multiplayer.
- **Architecture**: Destination registry with venue kind, interior node, interaction handler; extend `district.ts`/`city.ts` and station workspaces.
- **Database changes**: Visits/activity events; reuse `ActivityEvents`.
- **Backend requirements**: Venue interaction endpoints where state changes; ownership of any rewards.
- **Frontend requirements**: Venue UI, activity prompts, queue/booking where relevant.
- **3D requirements**: Distinct interiors, signage, lighting, NPC staffing.
- **AI requirements**: Luna knows nearby destinations and can navigate/announce honestly.
- **Security implications**: No cross-user state in private interiors; capacity checks server-side.
- **Performance implications**: Load interiors on demand; keep draw calls bounded.
- **Testing requirements**: Each destination has a reachable interaction and a meaningful outcome.
- **Complexity**: XL (incremental per destination).
- **Acceptance criteria**: Ten destinations each offer one working, persistent interaction.

### P1-6 · Avatar and fashion experience expansion

- **Description**: Deeper avatar customisation (face, hair, makeup, layering, accessories, nails, tattoos, poses, emotes), boutique/runway/showcase experiences, seasonal collections and a personal lookbook connected to WYA/TryOn/VELARIS.
- **User benefit**: Identity expression and a fashion loop that spans home, mall and services.
- **Existing status**: Parametric avatar with colours/types and equipped slots; outfit saves; station workspaces; no runway/show/lookbook UX.
- **Dependencies**: Avatar model, WYA/TryOn/VELARIS adapters, mall venues.
- **Architecture**: Avatar spec versioning; lookbook references saved outfits/jewellery; runway is a scripted multiplayer-friendly venue.
- **Database changes**: `lookbooks`, avatar spec extensions (JSON) with additive migration.
- **Backend requirements**: Validated spec updates, lookbook CRUD, service share links.
- **Frontend requirements**: Customisation studio, lookbook browser, runway UI.
- **3D requirements**: Layered garment meshes, pose animations, runway lighting/camera.
- **AI requirements**: Luna styling advice from authorised wardrobe context only.
- **Security implications**: User media validated; no public-by-default looks.
- **Performance implications**: Lazy-load garment assets; cache GLBs.
- **Testing requirements**: Spec round-trip, consistency across WYA/TryOn/VELARIS, lookbook isolation.
- **Complexity**: L.
- **Acceptance criteria**: One avatar identity is rendered consistently in home, mall, fitting room and jewellery studio; a lookbook entry can be created, reopened and deleted.

---

## 5. P2 / P3 candidates (compact planning table)

Every row carries the same planning fields as the cards above, in compressed form.

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria | Priority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Creator studio | Organise and exhibit user-made furniture, wall art, clothing and jewellery designs; personal galleries | Crafting, captures, design saves exist | Inventory, moderation, captures | `creations` catalogue rows with ownership and visibility; reuse design saves | CRUD with moderation state, ownership, size limits | Studio UI, exhibition venue, 3D preview | Optional Luna curation | Private by default; validated assets; lazy asset loading | Ownership, moderation, persistence | L | A user publishes one creation to their gallery and another user can view only with permission | P2 |
| Digital marketplace | User-created digital goods with wishlists, gifting and seasonal collections on the existing server wallet | Mall wallet + goods shops exist | Wallet/ledger, creator studio | Extend wallet ledger with listing/order tables; immutable snapshots | Listing CRUD, idempotent purchase, stock, refunds policy | Storefront UI, wishlist, gift inbox | None | Server-authoritative credits; no real money; anti-duplication | Concurrency, double-spend, idempotency, isolation | XL | Two users buy the same listing without overselling or double charging | P2 |
| Transport expansion | Ownable vehicles, garages, public transit, taxis, maps, fast travel | Cruiser/SUV/motorcycle driving exists | Vehicle state, city layout | `vehicles` per user; transit schedules; map graph | Vehicle CRUD, transit endpoints | Map UI, garage, taxi hails | Luna navigation hints | No teleport without cost rules; bounded routes | Drive/save/restore, map correctness | L | A user parks, saves, recalls a car and rides a taxi between districts | P2 |
| Weather and seasonal world | Rain puddles, wind on vegetation, snow, environmental audio, traffic density | Day/night, rain, seasons, wind exist | Environment system | Client-only effects + persisted season/time | None | Richer shaders/audio | None | Keep effects toggleable for low-end devices | Visual/perf regression | M | Weather visibly changes surfaces and audio with no frame-time regression on the balanced preset | P2 |
| Accessibility pack | Remap controls, camera sensitivity, UI scale, subtitles, reduced motion, colour-safe palettes, keyboard-only flows | Some settings (reduced motion, quality) exist | HUD settings | Client preferences persisted per user or local storage | Optional preferences endpoint | Settings UI, focus management, ARIA | None | Must not weaken auth; no hidden shortcuts | Keyboard E2E, contrast, axe checks | M | A keyboard-only user can play the core loop; settings persist | P1 (partly) / P2 |
| Social events | Private parties, housewarmings, birthdays, shared photography, group shopping, clubs | Friends, visits, presence, mall activities exist | Visits, presence, captures | `events` (host, time, venue, guest policy), invites, shared album | Event CRUD, RSVP, capacity, permissions | Invitation UI, event HUD, group photo | Luna as host assistant (opt-in) | Guests only per policy; revoke closes access; rate-limited invites | Attendance, revocation, isolation, reconnect | L | A host invites two friends, both attend, are revoked, and lose access immediately | P1/P2 |
| Avatar social layer | Poses, emotes, animation styles shared in multiplayer | Basic emotes exist | Presence | Extend presence payload with validated emote ids | Validate enums and rate-limit | Emote wheel, animations | None | Small payloads; no free text fields | Two-user emote visibility | M | Emotes appear to nearby users and despawn correctly | P2 |
| Home expansion | Multiple properties, renovations, extra rooms, garages, pools, balconies | One starter home and BATISSE geometry exist | Home ownership, BATISSE projects, furniture | `properties` per user; room plans reference BATISSE projects | Property CRUD, limits, ownership | Property switcher, renovation UI | Luna home awareness | Per-user isolation; no arbitrary geometry injection | Ownership, limits, persistence | XL | A user owns two homes, renovates one, and both persist independently | P2 |
| Luna autonomous exploration | Luna wanders, notices objects and comments contextually when idle | Follow/wait + proactive suggestions exist | P0-2, context engine | Client behaviour state + existing proactive API | Existing proactive engine | Idle curiosity animation and gaze | Context-grounded comments with cooldowns | No unsolicited LLM spam; clear source labels | Behaviour unit tests, provider-offline | M | Luna occasionally inspects nearby objects while waiting, never blocks the player, and stops when told to wait | P2 |
| Luna voice conversation | Speech input/output with barge-in and mute | Browser speech synthesis/recognition hooks exist in HUD | Chat service | Client STT/TTS with server chat | Existing | Voice HUD states | Intent from the LLM, actions validated | Microphone only on explicit action; no recording stored | Permission denial, provider failure | M | A user can speak a command, hear the reply, and mute it persistently | P2 |
| Smart-home automation triggers | "When I come home, evening scene" | None | P1-2 | Rule rows evaluated server-side or on enter | Rule CRUD + evaluation | Rule editor | Luna can explain rules | Rules only act on own home | Trigger fidelity, loops | L | Entering home applies the configured scene once | P3 |
| Adaptive Luna personality | Luna learns preferred tone/style from explicit feedback, not hidden inference | Memory + preferences exist | P0-1, memory | Explicit preference settings stored per user | Preference CRUD | Tone selector | Prompt shaping only | No inferred sensitive traits; user-visible and deletable | Preference persistence, provider failure | M | A user picks "playful", sees it persist, and can reset it | P3 |
| World events / live moments | Seasonal festivals, concerts, limited-time exhibits | Static world | Multiplayer, destinations | Scheduled event config + venue state | Event state | Decorations, NPC crowds | Luna event guide | Server time authoritative; no user-controlled global state | Schedule boundaries | L | A scheduled festival appears and disappears at the right times for all users | P3 |

---

## 6. Dependency order

1. **P0 foundation (this iteration)**: Luna identity → follow navigation → continuity → isolation → offline resilience.
2. **P1 companions and home**: pets, smart-home scenes, home activities, photography. These reuse furniture state, inventory and the capture pipeline.
3. **P1 world**: destinations and fashion experiences need stable interactions and interiors before social events can be hosted there.
4. **P2 economy and creators**: marketplace depends on creator studio and the existing wallet; never introduce real money.
5. **P2/P3 experimental**: automation triggers, adaptive personality and live events after P1 data.

---

## 7. Cross-cutting requirements for every feature

- User-specific persistence and server-authoritative ownership checks.
- Honest failure states: no fabricated success, no mock presented as live.
- The 3D world and Luna's physical presence must degrade gracefully when AI/downstream services are unavailable.
- Additive database migrations only; never destroy existing data.
- Resource disposal for every Three.js object created at runtime.
- Acceptance criteria and tests for normal, invalid, unauthorised, offline and multi-user paths.
- Performance budget checks before enabling effects on the default preset.

---

## 8. This iteration's selection

Selected for implementation now because they are the highest-value core improvements and unblock the rest of the Luna programme:

| Item | Why now |
|---|---|
| P0-1 Luna identity and customisation | Nothing else about "your own Luna" is meaningful without a persistent per-user identity |
| P0-2 Follow navigation, avoidance, recovery, summon | The defining companion behaviour; currently the weakest part of Luna |
| P0-3 Continuity | Cheap once identity exists and directly improves the feeling of permanence |
| P0-5 Offline resilience (verification + honest commands) | Movement must not depend on the LLM; the summon command replaces a "not implemented" message |

P0-4 (remote Luna rendering) needs a presence-protocol change and a two-user browser run; it is documented here and deferred, with the isolation guarantees that already exist unchanged.
