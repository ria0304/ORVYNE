# ORVYNE documents index

All project documentation lives under `report/`. The only Markdown files kept
outside this folder are the `README.md` files, which stay with their projects
(root, `ar-vr/`, `batisse/`, `luna-stylist-main/`, `TryOn-main/`, `Velaris-…/`,
`WYA-…/`) because tooling and readers expect them there.

Moved documents keep their origin folder under `report/` so paths stay
unambiguous (moved with `git mv`, history preserved):

| Former location | Now |
|---|---|
| `ar-vr/ART_DIRECTION.md`, `ASSETS.md`, `DECISIONS.md`, `HANDOFF.md`, `IMPLEMENTATION_MATRIX.md`, `ORVYNE_GAME_REDESIGN.md`, `OVERNIGHT_LOG.md` | `report/ar-vr/` |
| `batisse/DEVLOG.md` | `report/batisse/DEVLOG.md` |
| `TryOn-main/3D Decal QA Report.md`, `CANONICAL_GARMENT_MESH_API.md`, `PHASE_2_CONSTRAINTS_COMPLIANCE.md`, `PHASE_2_SUMMARY.md` | `report/TryOn-main/` |
| `TryOn-main/backend/evaluation/eval_README.md`, `results/ablation_table.md`, `results/summary_table.md` | `report/TryOn-main/backend/evaluation/` (scripts now write results here) |
| `WYA-Whats-Your-Aesthetic-main/LICENSE.md`, `TECH_STACK.md` | `report/WYA-Whats-Your-Aesthetic-main/` |

Status and mission reports already in `report/` are unchanged, e.g.
`ORVYNE_IMPLEMENTATION_STATUS.md` (latest verified regression). That status
file gained a 2026-12-15 afternoon entry (backend model/route split, unified
inventory, venue/home NPC cast, ownership enforcement + canonical
appearance + WYA/thrift/marketplace/gift-trade mirroring + reconciling
backfill, reward/craft/gift-trade adapters, server-resolved presence
avatars, XP dedupe + journey bridge, exact transfers + reconciliation
audit, cross-worker presence + home-visit roles, server game clock +
BATISSE room editing + dynamic creation sites, DB presence store +
shared cruiser presence, shared nav grid + Luna routes, creation
discovery + vehicle sessions, facade sharing + CI Redis service,
isolated-gateway E2E harness, agents/memories drawers, subprotocol
presence auth; latest dated check 789 gateway passed, frontend 1005
passed — targeted Playwright: destinations + venue-presence stall at
UI register→title on the isolated harness (under investigation), see
the status file)
and its index table was corrected to files actually present in this
workspace.

## Style Daybook features

The eight style-life features documented in the root `README.md`
(Current capabilities) are implemented in
`ar-vr/backend/app/style_features.py` with tests in
`ar-vr/tests/test_style_features.py`, and surfaced in-game via the
**Style Passport** drawer (`ar-vr/frontend/src/game/ui/StylePanels.tsx`):
Style Passport card + downloadable SVG, Colour Season Quiz, Outfit Weather
Forecast (morning card from Luna), weekly Thrift Market with Green Score,
end-of-season Fashion Magazine cover, forgiving Dance Floor rhythm nights,
NPC Costume Design Challenges, and local Photo-to-Style Match (image is
processed in memory and never stored). Purchased thrift pieces are projected
into the one wardrobe (`/api/wardrobe`), style activity unlocks a **Style**
family in the Codex, and Luna's daily briefing gains a read-only “Style today”
section. Cards export as SVG or 2× PNG, and costume/photo recreations can be
saved to the lookbook.
