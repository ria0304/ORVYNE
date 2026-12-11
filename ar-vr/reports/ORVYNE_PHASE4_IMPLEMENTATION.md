# ORVYNE Phase 4 Implementation

**Date**: 2026-12-10 · **Repository**: local ORVYNE monorepo · **Scope**: `ar-vr/` (gateway + unified frontend)
**Roadmap**: `ORVYNE_PHASE4_FEATURE_ROADMAP.md`

Three vertical slices were implemented and verified: **persistent communities**, **careers/skills with activity-validated projects**, and **Luna's cross-system daily briefing**. Every claim below is backed by code and an executed test; unimplemented roadmap items are not listed as done.

---

## 1. Features implemented

### 1.1 Persistent communities (roadmap P0-1)

- Communities with one owner, name/description/category/colour/rules and three visibilities: public, request-to-join, invitation-only.
- Membership roles (`owner`, `moderator`, `member`) and statuses (`active`, `pending`, `invited`, `banned`), persisted per user in a unique membership row.
- Join rules are enforced server-side: public joins immediately, request communities create a pending request, private communities refuse without an invitation, invited users join immediately, banned users are refused.
- Moderation: approve/reject requests, ban, remove members, promote/demote moderators, delete any wall post, delete own post. The owner can disband; the owner cannot be moderated or leave.
- Shared wall (`community_posts`) readable and writable by active members only, soft-deleted by authors or moderators.
- In-app notifications for join requests, approvals, invitations and role changes, written in the same transaction as the state change.
- Friends can be invited directly from the community detail view.
- Frontend Communities panel: Discover/My communities, creation form, detail view with wall, member list, moderation controls and invite buttons; explicit loading, empty and error states.

### 1.2 Careers, skills and activity-validated projects (roadmap P0-2)

- Six career tracks with skill domains: stylist (fashion), photographer (photography), interior designer (architecture), jewellery designer (jewellery), community host (community), boutique manager (business).
- Careers have XP, levels (shared progression curve), reputation, credits earned and completed-project counts. Skills derive their XP from the sum of career XP in the same domain - one source of truth.
- Projects snapshot the real counter at start (`baseline`), so only activity performed *after* starting counts. Requirement counters read the owning systems: saved looks, captures, placed furniture, jewellery designs, neighbour conversations, Galleria orders, crafted items, pet care, completed reminders and community posts.
- Claiming re-validates progress server-side, pays Orvyne credits through `mall.apply_credit_delta` (audited ledger, per-user/per-project idempotency key) and awards mastery XP through `progression_service.award_xp` (dedupe ledger). A retried claim replays safely instead of double-paying.
- Limits: three active projects in total, no duplicate active template. Projects can be abandoned.
- Career history is append-only (`career_events`).
- Frontend Careers panel: skills strip, career cards with start actions, active project progress bars, claim/abandon, refresh and honest errors.
- Luna exposes the same data read-only through the `get_careers` tool.

### 1.3 Luna as life coordinator (roadmap P0-3)

- `GET /api/luna/briefing` aggregates the owner's reminders (overdue first), companions needing care, active career projects (reward-ready first), community duties/invitations and recent memories.
- Each section is honest when empty ("Nothing due today.", "No companion animals yet."), and the headline is "Everything is quiet." only when nothing needs attention.
- Luna command intents `brief me`, `what's on today`, `plan my day`, `daily briefing`, `what should i do today` and `what's happening today` route locally through the controller to the briefing action and speak a short summary (no chat provider call).
- The full briefing remains visible in a home-studio card with a refresh action.
- `get_daily_briefing` is a read-only Luna tool, scoped to the caller.

---

## 2. Partially implemented

| Item | State | What remains |
|---|---|---|
| Community moderation | Kicks, bans, post deletion and notifications implemented | No per-community report queue; global user reporting/moderation queue already exists and is linked only conceptually |
| Community discussions | Single reverse-chronological wall | Threading, reactions, mentions, attachments |
| Careers | Six tracks × two templates | More professions/templates, career switching consequences, reputation effects |
| Luna briefing | Five sections, on demand | Push delivery, calendar/event section (events not built), schedule editing |
| Agent/tool integration | `get_careers`, `get_daily_briefing` registered and tested | Live model orchestration unverified |

## 3. Not implemented (roadmapped)

Community events and shared projects, business ownership, property/real estate, advanced events and entertainment, Galleria 2.0, fashion/jewellery ecosystem expansions, transport expansion, world-level dynamic events, world customisation, accessibility pack, professional reputation depth.

---

## 4. Files created and modified

### Backend (`ar-vr/backend`)
| File | Change |
|---|---|
| `app/database.py` | `Communities`, `CommunityMembers`, `CommunityPosts`; `CareerProfiles`, `CareerProjects`, `CareerEvents` |
| `app/communities.py` | **New**: visibility, roles, moderation, wall, notifications |
| `app/careers.py` | **New**: catalog, real-activity counters, project lifecycle, idempotent rewards |
| `app/luna_briefing.py` | **New**: cross-system briefing |
| `app/schemas.py` | Community bodies, `CareerStartBody` |
| `app/main.py` | Community, career and briefing routes; exception handlers; imports |
| `app/luna_tools.py` | Read-only `get_careers` and `get_daily_briefing` tools |

### Backend tests
| File | Change |
|---|---|
| `ar-vr/tests/test_communities.py` | **New**: 18 tests |
| `ar-vr/tests/test_careers.py` | **New**: 10 tests |
| `ar-vr/tests/test_luna_briefing.py` | **New**: 7 tests |

### Frontend (`ar-vr/frontend`)
| File | Change |
|---|---|
| `src/lib/communities.ts` · `communities.test.ts` | **New**: types, normalisation, API client (6 unit tests) |
| `src/lib/careers.ts` · `careers.test.ts` | **New**: types, normalisation, API client (2 unit tests) |
| `src/lib/lunaBriefing.ts` · `lunaBriefing.test.ts` | **New**: briefing normalisation and speech (4 unit tests) |
| `src/components/CommunitiesPanel.tsx` | **New**: full community UI |
| `src/components/CareersPanel.tsx` | **New**: career/skill UI |
| `src/components/LunaBriefingCard.tsx` | **New**: briefing card |
| `src/components/LunaHUD.tsx` | Communities and Careers entry points |
| `src/hooks/useHUD.ts` | `communities` and `careers` world panels |
| `src/hooks/useLunaController.ts` | `briefing` command handled locally with an `onBriefing` action |
| `src/lib/lunaCommands.ts` · `lunaCommands.test.ts` | `briefing` intent + tests |
| `src/pages/BatissePage.tsx` | Panel rendering, briefing fetch/state/card, controller action |
| `tests/e2e/communities.spec.ts` | **New**: create → post → second user joins/posts → ban enforced |
| `tests/e2e/careers.spec.ts` | **New**: start → real activity → claim → wallet payout → isolation |
| `tests/e2e/luna-chat.spec.ts` | Added `briefing` to the local-command matrix |

---

## 5. Architecture decisions

- **Society entities follow the existing ownership pattern.** Communities are gateway-owned rows with unique public ids and per-user membership rows; the frontend is a projection of the API, not a second source of truth.
- **One error shape per domain.** `CommunityError` and `CareerError` are mapped by app-level handlers to HTTP JSON, matching the existing validation handler.
- **Careers are evidence-based.** The gateway snapshots counters at project start and re-reads them at claim; the client cannot assert completion.
- **Rewards reuse the audited ledgers.** No new currency or XP table was introduced; the mall ledger and progression ledger already guarantee idempotency.
- **Luna is the coordinator, not a new subsystem.** The briefing composes existing services and is exposed through the same controller/tool permission model.

## 6. Database changes

Six additive tables created by `Base.metadata.create_all`:

- `communities` (`community_id` unique, owner, metadata, visibility).
- `community_members` (unique `community_id`+`user_id`, role, status).
- `community_posts` (`post_id` unique, soft delete).
- `career_profiles` (unique `user_id`+`career_key`).
- `career_projects` (unique `user_id`+`project_id`, baseline/progress JSON).
- `career_events` (append-only audit).

No existing table or column was altered or removed.

## 7. API changes

| Method | Path | Notes |
|---|---|---|
| `GET/POST` | `/api/communities` | List/discover + create |
| `GET/PUT/DELETE` | `/api/communities/{community_id}` | Detail (visibility-checked), update (moderator+), disband (owner) |
| `POST` | `/api/communities/{community_id}/join` · `/leave` | Membership rules |
| `GET` | `/api/communities/{community_id}/members` | Members only; includes permission flags |
| `POST` | `/api/communities/{community_id}/invite` | Moderator+ |
| `POST` | `/api/communities/{community_id}/members/{target_user_id}/decide` | Approve/reject/ban |
| `DELETE` | `/api/communities/{community_id}/members/{target_user_id}` | Remove |
| `PUT` | `/api/communities/{community_id}/members/{target_user_id}/role` | Owner only |
| `GET/POST` | `/api/communities/{community_id}/posts` | Members only |
| `DELETE` | `/api/communities/{community_id}/posts/{post_id}` | Author or moderator |
| `GET` | `/api/careers` · `/api/careers/history` | Overview and audit trail |
| `POST` | `/api/careers/{career_key}/projects` | Start |
| `POST` | `/api/careers/projects/{project_id}/claim` | Validate + pay once |
| `DELETE` | `/api/careers/projects/{project_id}` | Abandon |
| `GET` | `/api/luna/briefing` | Cross-system summary |
| Luna tools | `get_careers`, `get_daily_briefing` | Read-only |

All routes require the ORVYNE JWT and are scoped to its user.

## 8. Security considerations

- Community visibility is checked before returning any data; invisible communities return 404, not 403, so existence is not confirmed. Role violations return 403.
- The owner cannot be banned, removed or demoted; moderators cannot act on other moderators; only the owner changes roles or disbands.
- Banned users cannot rejoin, post, or be re-invited.
- Wall posts require active membership; deletion is limited to the author or moderators.
- Career projects are owner-scoped; claims re-check real counters; wallet and XP payouts are idempotent; rewards are in-world credits only.
- The briefing is read-only and strictly user-scoped; no other user's data can enter a section.
- Notifications are created inside the same transaction as their triggering change.
- No new secret, credential or external service was introduced.

## 9. Test results

| Check | Result |
|---|---|
| Backend pytest (excluding the two WebSocket deadlock files) | **486 passed, 8 skipped, 0 failed** (41.1 s) |
| Frontend Vitest | **372 passed in 53 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (354 ms) |
| Playwright `luna-chat` (incl. new `briefing` command) | **13 passed** |
| Playwright: communities, careers, agents, memories, pets, luna-reminders, luna-companion | **10 passed** (59.4 s) |

The career browser spec initially failed only because a success notice was overwritten by the generic runner; the panel was corrected and the spec then passed. Permission edge cases (for example, a moderator attempting to act on another moderator, or a non-owner changing visibility) are covered by the backend suite.

## 10. Performance findings

- Community list: three bounded queries (communities ≤ 120, memberships for the user, grouped member counts). Detail adds member and post queries capped by limits.
- Careers: at most three active projects; each requirement is one indexed count; no background jobs or per-frame work.
- Briefing: on-demand aggregation over bounded queries; no polling; the spoken summary is capped at 420 characters.
- Frontend panels fetch only when opened; no new npm dependency was added. The production build remains dominated by Three.js.

## 11. External dependencies

None added. WYA/VELARIS-dependent figures degrade honestly when those services are unavailable.

## 12. Known limitations

- Communities have a single wall (no threads), and no community-level report queue; the global user-report/moderation queue remains the reporting path.
- Invitations from the UI are limited to existing friends; the API accepts any active user id.
- Careers have two project templates per track and small rewards; reputation is stored and shown but has no economic effect yet.
- The briefing has no calendar/event section because events do not exist yet, and delivery is on demand rather than push.
- Agents and Luna tools produce deterministic results; live model orchestration is not verified in this environment.
- Remote companions, property, businesses, events, Galleria 2.0, transport and world events remain future work.
- The two WebSocket pytest files remain blocked by the Starlette `TestClient` deadlock; the full Playwright suite was not re-run.
- FPS/memory are still unmeasured and there is no geometry LOD.

## 13. Phase 5 recommendations

1. **Community events and shared projects**, then world-level **events and entertainment** with RSVP, host permissions and event memories.
2. **Business ownership** layered on the existing wallet ledger, careers and communities.
3. **Property & real estate** on BATISSE with server-enforced access and layout restore.
4. **Galleria 2.0** (wishlists, reviews, loyalty) and **fashion/jewellery expansion** sharing one avatar identity.
5. **Accessibility pack** (subtitles for Luna, text scaling, controller support) before adding heavier 3D.
6. **Performance profiling and LOD**, and **remote companions** in multiplayer.
7. Keep exploring P3 items (world director, adaptive Luna personality) only after the above is stable.
