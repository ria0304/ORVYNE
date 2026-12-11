# ORVYNE Phase 6 Feature Roadmap

**Scope**: expansive virtual world, user-generated content, immersive experiences.
**Baseline inspected**: `ORVYNE_IMPLEMENTATION_STATUS.md` (last verified Phase 4, 2026-12-10), the Phase 2–4 roadmaps and implementation reports, the gateway (`ar-vr/backend`), the unified frontend (`ar-vr/frontend`), the presence implementation (`presence.py`, `presence_store.py`), and the downstream dependency notes for WYA/TryOn/VELARIS.
**Note on inputs**: this workspace contains no Phase 5 report; the status index stops at Phase 4. Phase 6 therefore builds on the Phase 4 verified baseline plus the code as it exists in the repository.
**Constraint**: local-only work. No GitHub access, no git operations, no deployment, no cloud changes.

---

## 1. What already existed and was reused

| Existing system | Reused for |
|---|---|
| ORVYNE JWT auth (`auth.get_current_user`) and per-user scoping | Every new endpoint; no new identity system |
| Coordination DB (`database.py`, SQLite/Postgres) | 13 new tables in the same DB; no duplicate database |
| Mall wallet + append-only ledger (`mall.transfer_credits`) | Marketplace purchases and creator payouts in **virtual Orvyne credits only** |
| Moderation queue (`UserReport`, `/api/moderation/reports`) | Marketplace/content reports; no second queue |
| Mall/admin configuration (`ORVYNE_ADMIN_USER_IDS`) | Listing review approvals |
| Private captures (`Captures`) and `/api/captures` | Album contents; albums add curation and sharing, not a second photo store |
| Memories timeline and favourites | Existing personal timeline; albums complement it |
| Friendships, blocks, mutes | Album `friends` visibility and marketplace hiding/blocking |
| Pets, Luna companion, presence, communities, careers | Left intact; Phase 6 adds no duplicate companion system |
| Frontend HUD panels (`useHUD.WorldPanel`) | New in-world “World objects” panel |
| Three.js world (`BatissePage`, `city.ts`, `district.ts`, `residential.ts`) | Left intact; destination catalogue is data-driven and ready for scene binding |

---

## 2. Dependency-aware slices

Status legend: **Done** = implemented + automated tests passing; **Partial** = real implementation with a documented missing layer; **Blocked** = cannot be completed without an external dependency; **Deferred** = not attempted in this phase.

| # | Slice | Depends on | Status | Delivered |
|---|---|---|---|---|
| 1 | Interactive world objects (doors, elevators, escalators, furniture, displays, vending machines, ATMs, benches, signs, streetlights, decorations, transit, environment controls) | DB, auth | **Done** (backend + client library + in-world HUD panel) | Declarative kind registry, per-user state machine, persistence, optimistic client mirror, `WorldObjectsPanel` |
| 2 | Destination discovery and visit records | DB, auth | **Done** (catalogue + persistence) / **Partial** (new 3D scenes) | 23 destinations across residential/commercial/recreational/cultural, discovery progress, recommendations, persisted visits |
| 3 | Environment / building / object creator with versions | DB, auth, validated scene schema | **Done** (document editor, not arbitrary 3D uploads) | Scene validation, immutable versions, restore, attribution, licence metadata |
| 4 | Collaborator permissions | DB, auth | **Done** | viewer/editor roles, owner-only delete and collaboration management |
| 5 | Advanced world editor core | Slice 3 | **Done** (editor logic + Studio UI) / **Partial** (no 3D viewport) | Selection, multi-select, translate/rotate/scale, snapping, undo/redo, copy/paste, duplicate, grouping, hierarchy, asset library, preview toggle, save/restore |
| 6 | Experience marketplace | Slices 3–5, mall wallet, moderation | **Done** (credits only) / **Partial** (preview is metadata) | Listings, categories, search, filters, sort, wishlist, ratings, reviews, purchase ownership, seller payout, approval queue, delisting, reports |
| 7 | Stories and exploration quests | DB, auth | **Done** (server progression + Studio UI) / **Partial** (no 3D triggers) | 4 optional data-driven stories, objective sequencing, saved progress, achievements, replay/reset |
8 | Photography albums and shared memories | Captures, friendships | **Done** | Albums, captions, location tags, private/friends/public policy, cover, export manifest, shared read-only view |
| 9 | AI-assisted experiences | WYA Luna provider | **Partial / blocked when provider unavailable** | Prompt construction, sanitised context, output validation/moderation, honest 503 blocker; live model path untested here |
| 10 | Performance and world streaming | Frontend renderer | **Partial** | Pure LOD/frustum/chunk-priority/LRU cache module with tests; not yet bound into the Three.js render loop |
| 11 | Cross-platform experience | Frontend | **Partial** | Existing responsive layout preserved; Studio responsive at ≤900 px; world-controls small-viewport E2E passes. No touch/controller work |
| 12 | New 3D destination geometry | Three.js world | **Partial** | Three rich procedural venues (museum, wellness centre, furniture atelier) are explorable; 20 destinations remain catalogue-only |
| 13 | Shared multiplayer building, group games/entertainment | Presence protocol | **Deferred** | Not attempted; presence remains partial |
| 14 | Fashion collections, pet expansion, Luna exploration tools | Existing systems | **Deferred** | Existing wardrobe/pets/Luna retained; no duplicates |

---

## 3. Acceptance criteria

1. Every new persisted record is scoped to the authenticated user, or access is explicitly granted (collaborator, purchase, public+friends policy).
2. No embedded data URLs or arbitrary 3D uploads enter creation documents.
3. Marketplace money is the existing virtual credit wallet; no real-money or crypto path exists.
4. Public content passes moderation before listing; users can report listings into the existing queue.
5. Blocked users cannot see or buy each other’s listings.
6. Story progression only advances the player’s current objective; stories are optional and replayable.
7. Albums never expose a capture to a viewer who is not allowed to see the album.
8. AI generation never returns a hardcoded substitute for a model answer; unavailable providers produce an explicit blocker.
9. Existing gateway, frontend and world browser tests keep passing.
10. Known outstanding issues stay visible in the status report.

All ten were exercised by automated tests except where noted in the implementation report.

---

## 4. Recommended Phase 7 work

1. Bind the destination catalogue to actual 3D venues (one rich interior per destination first, not 23 empty shells).
2. Add a Three.js editor viewport with gizmos, marquee selection and live collaboration.
3. Integrate streaming/LOD policy into the renderer and measure FPS/heap budgets.
4. Add 3D story triggers and photography-challenge hooks to captures.
5. Extend presence protocol to remote Luna/pets and shared editing.
6. Add touch and controller input, and a mobile layout pass for the world canvas.
7. Live-verify AI generation with a configured WYA provider and add moderation review of generated assets.
8. Add creator analytics and collection-level marketplace bundles.
