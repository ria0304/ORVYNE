# ORVYNE Phase 2 Feature Roadmap

**Prepared**: 2026-12-10 · **Repository**: local ORVYNE monorepo (no remote access)
**Basis**: re-inspection of `ar-vr/` code and the Phase 1 reports (`ORVYNE_NEW_FEATURE_ROADMAP.md`, `ORVYNE_NEW_FEATURE_IMPLEMENTATION.md`, `ORVYNE_IMPLEMENTATION_STATUS.md`, `IMPLEMENTATION_MATRIX.md`).

Phase 2 turns connected features into a lived-in world. This document records the Phase 1 outcome, the new proposals, their dependencies and acceptance criteria, and which ones this iteration actually builds. Only features marked **[BUILT]** are claimed as implemented; everything else is a plan.

---

## 1. Phase 1 outcome (verified against the code)

| Phase 1 item | Status | Evidence in code |
|---|---|---|
| One persistent Luna per user | **Complete** | `luna_companions` table with unique `user_id`, `GET/PUT /api/luna/companion`, profile UI |
| Luna follow with avoidance/recovery | **Complete** | `lib/lunaFollow.ts` + `ThreeViewer` collider-aware steering |
| Summon ("come here") | **Complete** | `useLunaController` `onComeCloser` → summon token |
| Continuity across scenes/sessions | **Complete** | Companion profile + `luna_state` restored on mount |
| In-world speech bubble | **Complete** | Canvas sprite in `lib/luna.ts` |
| Remote Luna in multiplayer (P0-4) | **Pending** | Only the local owner's robot is rendered |
| Pets, smart-home scenes, home activities, photography albums, destinations | **Pending** | Documented in the Phase 1 roadmap, not implemented |

Architectural limitations carried into Phase 2:
- No navmesh; movement is collider-aware steering with recovery.
- Presence is mall-scoped and single-process (`PresenceHub`).
- WebSocket pytest files remain blocked by a Starlette `TestClient` deadlock.
- Performance (FPS/memory/LOD) is still unmeasured.

---

## 2. Priority legend

| Priority | Meaning |
|---|---|
| **P0** | Critical functionality or architectural gap |
| **P1** | High-value immersive experience |
| **P2** | Advanced lifestyle/social system |
| **P3** | Long-term enhancement |

Complexity: **S** (< 1 day), **M** (1–3 days), **L** (1–2 weeks), **XL** (multi-week).

---

## 3. Selected for this iteration

### P0-1 · Virtual pet ecosystem **[BUILT]**

- **Description**: Adopt a companion animal (dog, cat, bird), name and customise it, and keep it alive in the home: needs decay over real time, and feeding, playing, grooming, resting, walking and training restore different needs. Pets physically inhabit the 3D home with their own movement, wander/follow behaviour, furniture interaction (bed/armchair rest, pet bed, bowl) and reaction to Luna. Up to two pets per account.
- **User benefit**: Makes the house feel lived-in and gives a daily, low-pressure return reason that is not a task list.
- **Existing implementation status**: None. Furniture, inventory, activity events and 3D world exist; no animal entity, needs model or persistence.
- **Dependencies**: Auth + coordination DB (done), furniture colliders (done), `lunaFollow` steering (done), scene lifecycle (done).
- **Architecture**: Gateway-owned `pets` rows plus an append-only `pet_events` care log. A `pet_service` module is the single source of truth for need decay (elapsed real time), care actions, cooldowns and ownership. The frontend loads the pet list once, mirrors it into the 3D scene, and sends care actions through the authenticated gateway; the 3D pet behaviour is purely local and AI-independent.
- **Database changes**: `pets` (unique `(user_id, pet_id)`, species, name, coat colour, accessory, needs JSON, timestamps), `pet_events` (care history).
- **Backend requirements**: `GET /api/pets`, `POST /api/pets/adopt`, `PUT /api/pets/{pet_id}`, `POST /api/pets/{pet_id}/care`; species/action allowlists; max-pets limit; ownership checks returning 404 for foreign pets; server-computed needs.
- **Frontend requirements**: Pets panel with adoption flow, need bars, mood, care buttons with cooldown feedback, rename/accessory controls, loading/error/empty states, optimistic rollback on failed writes.
- **3D requirements**: Procedural low-poly dog/cat/bird with idle/walk/eat/sleep animations; wander around the home; follow the owner when far; collide with walls/furniture; rest at a bed/armchair; no duplicate meshes on re-render; disposal on unmount.
- **AI requirements**: Optional only. Luna reacts to a nearby pet with an expression/short line; all mechanics are deterministic and work offline.
- **Security implications**: Every query filters by `user_id`; care actions are server-validated; no trading or cross-user access; pets are only visible to their owner/authorised visitors.
- **Performance implications**: At most two pets, one low-poly group each, simple state machines, collider-driven movement at a capped speed; no AI calls per frame.
- **Testing requirements**: Backend adopt/limit/decay/care/cooldown/isolation/invalid input; frontend need/mood/behaviour units; browser adopt → care → reload persistence.
- **Complexity**: L.
- **Acceptance criteria**: A user adopts a pet that persists across sessions; needs decay over elapsed time; each care action is applied once per cooldown; another user cannot see or care for it; the pet moves around the home without leaving the walls; the pet is still there after reload.

### P0-2 · Luna reminders and personal scheduling **[BUILT]**

- **Description**: Luna accepts "remind me to …" requests in natural phrasing (in N minutes/hours, at HH:MM), stores them per user, announces them when due, and lets the owner complete or delete them. Reminders are part of Luna's personal memory, not a global chat log.
- **User benefit**: Turns Luna from a reactive assistant into a companion that helps organise the day.
- **Existing implementation status**: Luna memory/proactive systems exist; there is no reminder entity and no time parsing.
- **Dependencies**: Luna controller and HUD (done), auth/DB (done).
- **Architecture**: `luna_reminders` rows per user; a pure client parser turns natural text into `{text, dueAt}`; the controller sends it through a validated gateway endpoint. A client timer announces due reminders once through Luna's existing speech channel.
- **Database changes**: `luna_reminders` (unique `(user_id, reminder_id)`, text, due_at, completed_at, created_at).
- **Backend requirements**: List/create/complete/delete endpoints; bounded text; due date must be in the future and within one year; ownership checks.
- **Frontend requirements**: Parser, reminder list in the home studio, complete/delete, due announcement with deduplication, honest failure when the gateway is unreachable.
- **3D requirements**: Luna's speech bubble and expression carry the announcement (existing channels).
- **AI requirements**: None for creation or delivery; optional provider phrasing later.
- **Security implications**: Per-user scoping; no free-form cross-user ids; input length limits.
- **Performance implications**: One small list load plus a 15-second client check; no polling of the AI provider.
- **Testing requirements**: Parser units (relative, absolute, invalid/past times), backend CRUD/isolation/validation, browser creation and persistence.
- **Complexity**: M.
- **Acceptance criteria**: "remind me to water the plants in 10 minutes" creates a persisted reminder; it is announced once when due; it can be completed or deleted; another user never sees it; an unparseable or past request fails honestly.

---

## 4. Next priorities (planned, not built)

### P1 · Home activities and smart living

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Cooking and meals | Cook at a kitchen counter from inventory ingredients, produce a meal, eat it, track a recipe book | Crafting + inventory exist; counter is inspect-only | Inventory, crafting resources, furniture | `home_activity_sessions` (server-authoritative start/finish, idempotency), `recipe_book`; outputs enter inventory | Start/complete/cancel, ingredient checks, one reward per request id | Recipe picker, progress, pot/steam animation, eat interaction | Luna can suggest recipes from owned ingredients | Server validates timers and resources; no client-granted rewards | Completion once, missing ingredients, replay, persistence | L | Cooking a recipe consumes exactly the listed ingredients and yields a meal exactly once. |
| Reading library | Read books at a bookshelf/armchair with saved progress and a finished-books shelf | Bookshelf is static furniture | Furniture interaction, captures | `library_books` (title, progress, finished_at) | CRUD progress | Book reader overlay, page-turn animation | Luna can discuss finished books | Private by default | Progress round-trip, isolation | M | Reading progress survives reload and a finished book appears in the library. |
| Painting and photography hobbies | Paint a canvas or take a photo; hang the result at home | Captures + framed memory exist; no easel | Captures, furniture binding | Reuse captures; add easel furniture | Capture save (exists) | Easel canvas painting, camera framing | Optional Luna framing tips | Ownership of captures | Capture binding regression | L | A painting can be created and hung as framed art. |
| Gardening | Water plants, watch growth stages, harvest herbs | Plants are decorative | Furniture world state, time | `garden_plots` world state on plant furniture | Validate plant state updates | Growth visuals by stage, watering interaction | Luna can remind the user to water | Cheap timers, no per-frame simulation | Stage progression, persistence, offline catch-up | M | A plant progresses through visible stages only when watered and persists. |
| TV, games and entertainment | Toggle TV channels, play a simple in-world game with friends | None | Furniture, presence | Client-only media state + optional shared channel | Optional shared state | Screen texture, channel switch, mini-game | Luna comments on channels | No heavy media assets; optional audio | UI state, no leaks | M | The TV shows at least three distinct channels and persists its last channel per user. |
| Activity history and milestones | Personal timeline of activities and home achievements | ActivityEvents + progression exist | All above | Reuse `ActivityEvents`, add home milestones | Read endpoints | Dashboard timeline | Luna summarises recent activity | Per-user reads | Event recording, isolation | M | Every activity above writes exactly one visible timeline entry. |

### P1 · Smart home

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Lighting scenes and automation | Named scenes for lamps/curtains/appliances/music with one-tap apply | Lamp tint exists; no scenes | Furniture world state | `home_scenes` per user (validated device settings) | Scene CRUD + ownership | Scene editor and apply, smooth transitions | Luna can apply a scene through an authorised tool | Only own home devices; cap dynamic lights | CRUD, apply/persist, isolation, tool confirmation | M | "Evening" applies warm lamps and closed curtains after reload. |
| Curtains, appliances and audio | Interactive curtains, TV, kettle, music system | Some furniture types exist | Scenes | Furniture world state | Validate allowed states | Toggle interactions, ambient audio | Luna can operate confirmed devices | Volume limits, no autoplay | Interaction persistence | M | Each smart object has one real effect and remembers its state. |

### P1 · Neighbourhood destinations

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Cafés, restaurants, cinemas, libraries, museums, gyms, hotels, salons, universities, beaches | Each destination has at least one real interaction (order food, watch a film, borrow a book, view an exhibit, work out, check in, style, study, swim) | City, fashion street and mall exist; many destinations are scenery | District navigation, activities | Venue registry with interaction handler; `ActivityEvents` | Venue interaction endpoints where state changes | Venue UI/prompts, distinct interiors, NPC staff | Luna knows nearby destinations and navigates honestly | Capacity and ownership server-side; load interiors on demand | One test per destination interaction | XL | Ten destinations each offer one working, persistent interaction. |

### P2 · Social, fashion, vehicles and world

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Social events and group activities | Host parties/housewarmings/shows with invites, RSVP and shared photos | Friends, visits, presence exist | Visits, presence, captures | `events`, invites, albums | Event CRUD, RSVP, capacity, revocation | Invite UI, event HUD, group photo | Luna as optional host assistant | Guests only per policy; revoke closes access | Attendance, revocation, isolation | L | A host invites two friends, both attend, and revocation removes access immediately. |
| Remote Luna rendering | See other users' companions where permitted | Not implemented | Presence payload | Companion snapshot in presence (validated, no private data) | Validate/size-limit payload | Owner-scoped remote robot map | None | No commands across owners, no memory in payload | Two-user presence, malformed payloads | L | Two users in the mall see two correctly-owned robots. |
| Avatar depth | Face/hair/makeup/layers/poses/emotes; consistent everywhere | Parametric avatar with slots | Avatar model, WYA/TryOn/VELARIS | Versioned avatar spec JSON | Validate spec | Studio, layered garments, poses | Luna styling from wardrobe context | Media validation; no public-by-default looks | Spec round-trip, cross-service consistency | L | One avatar identity renders in home, mall, fitting room and jewellery studio. |
| Fashion shows, boutiques and luxury | Runway events, seasonal collections, wishlists, carts, receipts | Stations + mall wallet exist | Mall, wardrobe, events | Extend mall listings with wishlist/cart/order history | Wishlist/cart/checkout with idempotency | Boutique and runway UI | Luna styling | Server-authoritative wallet, no real money | Double-spend, stock, isolation | XL | A user wishlists, buys and later sees the item in inventory and transaction history. |
| Vehicle expansion | Ownable/customisable vehicles, garages, transit, taxis, travel | Driving exists | Vehicle state, city | `vehicles` per user, transit schedules | Vehicle CRUD, transit endpoints | Garage, map, taxi hail | Luna navigation hints | Bounded routes, no free teleport | Drive/save/restore | L | A user saves a car in a garage, recalls it and rides transit between districts. |
| Dynamic environment depth | Thunderstorms, snow, puddles, ambient audio, festivals, NPC routines | Day/night, rain, seasons, wind, NPCs exist | Environment system | Client effects + persisted season/time | None | New shaders/audio/events | Luna comments on the weather | Toggleable effects for low-end devices | Visual/perf regression | L | Weather changes surfaces, audio and NPC behaviour on the default preset without frame-time regression. |

### P2 · Signature experiences

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ORVYNE Memories | Screenshot timeline, favourite places, revisit affordances | Captures + gallery exist | Captures, navigation | Albums/tags, favourite markers | Album CRUD, ownership | Timeline, map of memories | Luna can caption (labelled) | Private by default | Ownership, persistence | M | A selfie can be tagged to a place and reopened later. |
| ORVYNE Creator Studio | Design furniture/decor/poses, exhibit with permissions | Crafting, design saves exist | Inventory, moderation | `creations` with visibility/moderation | CRUD, moderation states | Studio + exhibition venue | Luna curation | Private by default, validated assets | Moderation, ownership | L | A creation is published to the user's gallery and viewable only with permission. |
| ORVYNE Events | Seasonal festivals, fashion shows, mall events, concerts | Static world | Events, destinations, multiplayer | Event schedule + venue state | Event state | Decorations, crowds, stages | Luna guide | Server time authoritative | Schedule boundaries | L | A festival appears and disappears at the right times for all users. |
| ORVYNE Personal Dashboard | Daily activities, goals, wardrobe/home overview, shopping history, social, reminders, achievements | Scattered across pages | Pets, reminders, wallet, wardrobe, progression | Aggregation endpoints or existing APIs | Thin aggregation | One dashboard panel | Luna summary | Only own data | Each widget matches its source | M | Every dashboard widget shows real data from its owning system. |
| ORVYNE Discovery | Find places, shops, events, personalised suggestions, ask Luna | Venues + Luna exist | Destinations, events | Venue/event registry search | Search endpoint | Discovery map/list | Luna search and navigation | No location leak across users | Query validation, relevance | M | Searching a category lists real destinations and Luna can navigate to the chosen one. |

---

## 5. Implementation order

1. **Pets** (P0-1) – introduces a persistent companion entity and 3D behaviour reused later by visitors and events.
2. **Luna reminders** (P0-2) – completes the personal-scheduling loop and reuses Luna's speech channel.
3. Smart-home scenes → home activities → destinations (each reuses furniture interactions).
4. Social events and remote Luna (depends on presence work).
5. Avatar depth and fashion/economy expansions.
6. Memories, Creator Studio, Dashboard, Discovery as aggregators once the systems above exist.

## 6. This iteration's selection

Pets and Luna reminders are selected because they are complete, testable vertical slices that make the home feel alive and Luna more companion-like, and because they build the persistence and 3D behaviour foundations that the remaining lifestyle features reuse.
