# ORVYNE Phase 4 Feature Roadmap

**Prepared**: 2026-12-10 · **Repository**: local ORVYNE monorepo (no remote access)
**Basis**: re-inspection of `ar-vr/` code plus the Phase 1–3 reports (`ORVYNE_NEW_FEATURE_*`, `ORVYNE_PHASE2_*`, `ORVYNE_PHASE3_*`, `ORVYNE_IMPLEMENTATION_STATUS.md`).

Phase 4 turns ORVYNE into a society: shared organisations, real career progression and a Luna that coordinates a user's whole life across systems. Features marked **[BUILT]** were implemented and verified in this iteration; the rest are planned.

---

## 1. Where Phases 1–3 left the product (verified against code)

| Capability | Status | Evidence |
|---|---|---|
| Luna identity, customisation, follow/summon, reminders | Complete | `luna_companions`, `lib/lunaFollow.ts`, `luna_reminders` |
| Pets | Complete | `pets`/`pet_events`, 3D behaviour |
| Living NPCs with personas and relationship memory | Complete | `npc_dialogue`, per-user familiarity/topics |
| ORVYNE Memories timeline | Complete | `memory_service` over six source systems |
| Coordinated agents | Complete | `agents.py`, `consult_agent` |
| Persistent communities | **Missing before this phase** | Only friends/visits/blocking existed |
| Careers and skills | **Missing before this phase** | Only five-pillar mastery XP existed |
| Luna cross-system coordinator | **Missing before this phase** | No briefing or personal planner |
| Business ownership, property, events | Pending | See sections below |
| Remote companions in multiplayer | Pending | Only local companions render |
| WebSocket pytest deadlock | Blocked | Starlette `TestClient` limitation |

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

### P0-1 · Persistent communities **[BUILT]**

- **Description**: User-created communities with one owner, a membership table (roles owner/moderator/member; statuses active/pending/invited/banned), public / request / invitation-only visibility, a shared wall, moderation (approve, reject, ban, remove, post deletion), role management and in-app notifications.
- **User benefit**: Gives ORVYNE lasting social structures beyond the friend list and makes the neighbourhood feel like a society.
- **Existing status**: Friends, blocking, reports, home visits and notifications existed; there was no group entity.
- **Dependencies**: Auth identity, notifications, account profiles.
- **Architecture**: Gateway-owned `communities`, `community_members` (unique per community+user) and `community_posts`; a `communities` service enforces every rule; the frontend panel calls the authenticated API directly like the social panel.
- **Database changes**: three new tables; no existing table altered.
- **Backend requirements**: create/list/detail/update/disband, join/leave, invite, member decisions, roles, kick, wall posts with deletion, owner limits, member caps.
- **Frontend requirements**: communities panel with discovery, my-communities, creation, detail, wall, member moderation and friend invitations; loading/empty/error states.
- **3D requirements**: none (HUD panel).
- **AI requirements**: none.
- **Security implications**: visibility checked before any read; role checks for every moderation action; bans prevent rejoining; owner cannot be moderated or leave; foreign communities return 404; posts are member-only; disband is owner-only.
- **Performance implications**: list uses three queries capped at 120 communities; wall capped at 100 posts; no per-frame work.
- **Testing requirements**: creation/validation/limits, visibility, join rules, ban, roles, posts, notifications, isolation, disband.
- **Complexity**: L.
- **Acceptance criteria**: A public community is discoverable and joinable; a request community needs approval; a private one needs an invitation; only moderators can moderate; banned users cannot post or rejoin; another owner cannot modify it.

### P0-2 · Careers, skills and activity-validated projects **[BUILT]**

- **Description**: Six career tracks (stylist, photographer, interior designer, jewellery designer, community host, boutique manager) with skill domains, levels, reputation and projects. A started project snapshots real counters from the systems that own the activity and only completes when the user performs *new* activity after starting it. Claims pay in-world Orvyne credits through the audited mall ledger and award mastery XP through the progression ledger, both idempotently.
- **User benefit**: Long-term progression earned by actually living in ORVYNE - styling, photographing, decorating, designing, socialising and shopping - not by clicking an achievement button.
- **Existing status**: Five-pillar mastery XP and an in-world wallet existed; there were no careers, projects or skills.
- **Dependencies**: Captures, saved looks, furniture, VELARIS design saves, NPC conversations, mall orders, crafting, pet care, reminders, community posts, mall wallet, progression service.
- **Architecture**: `careers.py` catalog + project lifecycle (`career_profiles`, `career_projects`, `career_events`); requirement counters query the owning tables by user; rewards go through `mall.apply_credit_delta` and `progression_service.award_xp` with per-user/per-project idempotency keys.
- **Database changes**: three new tables.
- **Backend requirements**: overview, history, start, claim, abandon; max 3 active projects; duplicate active template rejection; progress computation; reward replay safety.
- **Frontend requirements**: careers panel with skill strip, career cards with start actions, active projects with progress bars, claim/abandon, refresh, error/notice states.
- **3D requirements**: none.
- **AI requirements**: Luna exposes career context through the `get_careers` tool; no inference required.
- **Security implications**: every project is owner-scoped; claim re-validates real activity server-side; rewards are in-world only and idempotent; no client-granted currency or XP.
- **Performance implications**: bounded counters (max three active projects), no background jobs.
- **Testing requirements**: auth, catalog, baseline semantics, claim/payout, replay, skills, limits, abandon, isolation, invalid input, history.
- **Complexity**: L.
- **Acceptance criteria**: Pre-existing activity does not count; new activity completes the project; claiming pays exactly once; a retry replays safely; another user cannot claim or abandon the project.

### P0-3 · Luna as life coordinator (daily briefing) **[BUILT]**

- **Description**: Luna produces one cross-system briefing from the owner's reminders, companions, career projects, community duties and recent memories, available through `brief me` / `what's on today`, a read-only gateway endpoint, a read-only Luna tool and a drawer card.
- **User benefit**: Luna connects information across ORVYNE systems - the point of a personal companion - instead of answering from a single module.
- **Existing status**: Luna could chat and use individual tools; there was no aggregate summary.
- **Dependencies**: reminders, pets, careers, communities, memories.
- **Architecture**: `luna_briefing.build_briefing` reads each owning system for one user and returns titled sections with counts and short lines; it never mutates. The client command routes through `useLunaController` to a BatissePage action, which speaks a short summary while the full card stays visible.
- **Database changes**: none.
- **Backend requirements**: `GET /api/luna/briefing` (optional local hour), `get_daily_briefing` tool, per-section honesty for empty data.
- **Frontend requirements**: command intent, speech summary, briefing card with refresh.
- **3D requirements**: speech is delivered through Luna's existing voice and in-world bubble.
- **AI requirements**: none; an LLM can later phrase the same grounded facts.
- **Security implications**: strictly user-scoped; read-only; no other user's data can enter a section.
- **Performance implications**: on-demand aggregation only; no polling.
- **Testing requirements**: empty account honesty, aggregation per section, overdue ordering, isolation, greeting hours, tool scoping.
- **Complexity**: M.
- **Acceptance criteria**: A seeded account sees all five sections with real data; an empty account sees quiet, honest messages; another user's briefing is empty; the command speaks without contacting the chat provider.

---

## 4. Next priorities (planned, not built)

Every row carries the same planning fields as the cards above, compressed.

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria | Priority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Community events & shared projects | Members host meetups, exhibitions and group projects with RSVP and shared outcomes | Communities + memories + visits exist | Communities, event permissions, memories | `community_events`, `event_rsvps`, shared project refs | Event CRUD, capacity, RSVP, revocation | Event section in the community panel, event HUD, group photo | Luna can announce and guide | Host/mod permissions; guests only by policy | Attendance, capacity, isolation, revocation | L | A moderator schedules an event; members RSVP; attendees get a memory entry | P1 |
| Business ownership | Own and run boutiques, cafés, galleries or studios with catalogue, pricing, orders, expenses and reputation on the in-world wallet | Mall wallet + careers + communities exist | Wallet ledger, careers, property, moderation | `businesses`, `business_listings`, `business_orders`, `business_staff` | Create, list, price, purchase, restock, stats | Store editor, storefront, management dashboard | Agents advise on stock and layout | Server-authoritative credits only, no real money; owner scoping | Double-spend, stock, permissions, idempotency | XL | A user opens a shop, lists an item, another user buys it once, and both wallets/histories stay consistent | P1 |
| Property & real estate | Apartments, penthouses, villas, townhouses, vacation and commercial properties with purchase/rent, moving, layout save/restore, guest access and showcases | One starter home per user (BATISSE) | Home ownership, furniture, wallet, visits | `properties`, `property_access`, `property_layouts` | Own/rent/switch/upgrade, permission checks | Property browser, move UI, layout restore | Luna home awareness | Ownership and access enforced server-side; no geometry injection | Ownership, access, persistence, isolation | XL | A user owns two properties, switches between them, and guests can only visit authorised ones | P1 |
| Events & entertainment | Fashion shows, concerts, exhibitions, festivals, workshops, launches and competitions with schedules, registration, venues, attendee lists, host permissions and event memories | Community events planned above | Communities, venues, memories, presence | `events`, `event_tickets`, `event_venues` | Event lifecycle, registration, host controls | Event discovery, venue UI, stage lighting, group photos | Luna as event guide | Host/participant permissions; capacity; concurrent events bounded | Scheduling, permissions, capacity, memory links | XL | A host publishes a fashion show; attendees register, attend and receive a memory; a late attendee is refused when full | P1 |
| Galleria 2.0 | Store discovery, product comparison, wishlists, reviews, loyalty, store events and fitting rooms across fashion, jewellery, beauty, décor, books, tech and art | Mall with 18 shops + wallet exists | Mall, WYA/TryOn/VELARIS, reviews moderation | Extend `mall_*` with wishlists, reviews, loyalty; catalogue categories | Wishlist/review/loyalty endpoints, purchase integrity | Store interiors, comparison tray, wishlist UI | Luna personal shopping | Server-authoritative purchases; review abuse controls | Purchase integrity, review moderation, isolation | XL | A user wishlists an item, compares two, buys one and sees a review they wrote | P2 |
| Fashion identity expansion | Personal collections, occasion styling, seasonal wardrobes, look history, sharing and showcases | WYA + TryOn + outfit saves exist | WYA, avatar, communities | `fashion_collections`, look history, share refs | Collection CRUD, share permissions | Lookbook and showcase UI, runway venue | Luna styling from wardrobe context | Assets validated; no public-by-default looks | Collection round-trip, sharing permissions | L | A user creates a seasonal collection, shares it with a community, and it renders on the same avatar everywhere | P2 |
| Jewellery ecosystem expansion | Design libraries, revisions, material/gem exploration, portfolios, collaborative sessions and boutique displays | VELARIS design saves + mesh generation exist | VELARIS, community, fashion | `jewellery_collections`, `design_revisions`, collaboration refs | Revision CRUD, share sessions, portfolio | Design library, portfolio, exhibition display | Luna jewellery agent | Keep visual concept distinct from manufacturing spec | Revision integrity, ownership | L | A designer revises a piece three times, restores an old revision and exhibits it in a boutique | P2 |
| Personal transport expansion | Garages, collections, custom interiors, parking, transit stations, journey planning, bookmarks and travel history | Driving/vehicles + districts exist | Vehicle state, world layout | `vehicles`, `garages`, transit graph, `travel_history` | Vehicle CRUD, transit endpoints | Garage, map, planner | Luna travel assistance | Bounded routes, no free teleports, persistence | Save/restore, map correctness | L | A user parks a car, plans a trip, uses transit and sees it in travel history | P2 |
| World-level dynamic events | Seasonal decorations, rotating shop displays, installations, festivals, exhibitions, environmental changes and special NPC activities with consistent schedules | Weather/seasons/NPCs exist | Environment, events, NPC personas | `world_events` schedule with venue and effect descriptors | Event state endpoint (server clock authoritative) | Decorations, displays, NPC activity hooks | Luna comments on ongoing events | Server time authoritative; consistent across users | Schedule boundaries, visual regression | L | A seasonal festival appears and disappears at the configured times for every user | P2 |
| World customisation | Home exterior, garden design, lighting presets, interior themes, custom collections, personal signage and curated public showcases with moderation | Furniture/planter/harmony systems exist | Home ownership, collections, moderation | World-state fields on furniture/property; `public_showcases` with moderation | Validate allowed states; showcase submission/review | Exterior editor, garden tools, showcase venue | Luna home styling | No edits to another user's property; moderated public spaces | Persistence, permissions, moderation | L | A user restyles their exterior and submits one showcase that only appears publicly after approval | P2 |
| Accessibility & inclusivity | Text scaling, subtitles for Luna, colour/contrast presets, alternative controls, adjustable interaction distance, readable prompts, controller compatibility | Sensitivity, reduced motion and audio settings exist | Settings | Client preferences (+ optional server sync) | Optional preferences endpoint | Settings UI, subtitles, focus management, gamepad map | None | Must not weaken auth | Keyboard-only E2E, contrast | M | A keyboard-only user completes the core loop with subtitles and enlarged text | P1/P2 |
| Professional reputation depth | Careers influence shop prices, commissions and community trust | Careers store reputation | Careers, mall, commissions | Reputation effects in catalogue pricing and commissions | Reputation modifiers | Career profile UI | Agents cite reputation | Anti-gaming: reputation from validated projects only | Modifier bounds, replay | M | High reputation unlocks a discount or exclusive commission, once per level | P3 |

---

## 5. Dependency map

```
Auth + isolation (done)
 ├─ Careers (done) ───── Business ownership ── Galleria 2.0 ── Marketplace
 ├─ Communities (done) ─ Community events ── Events & entertainment ── World events
 ├─ Luna briefing (done) ─ Luna travel/shopping/fashion coordination
 ├─ Homes (done) ──────── Property & real estate ── World customisation
 ├─ Fashion/jewellery (done) ─ Fashion identity ── Jewellery ecosystem ── Exhibitions
 └─ Vehicles (done) ───── Transport expansion
```

## 6. This iteration's selection

P0-1 (communities), P0-2 (careers/skills) and P0-3 (Luna briefing) are built now because they establish the social, professional and coordination layers the rest of Phase 4 depends on, use only existing persistence and permissions, and are verifiable locally without external services.
