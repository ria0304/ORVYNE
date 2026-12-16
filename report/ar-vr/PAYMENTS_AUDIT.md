# Payments audit (read-only) — Razorpay/UPI point packs

Round 2 / A5, 2026-12-14. **Scope:** audit only. No payment code was modified,
extended or run (no orders, no webhooks, no charges) in either round.
Method: source reading of the current tree, read-only `git log`/`git show`
history, grep sweeps, and unauthenticated GET/POST probes against the
already-running local gateway (127.0.0.1:8001) that returned 404s.

## Headline finding

**There is no real-money payment code in the current tree.** The Razorpay
point-pack flow that earlier sessions flagged as an open owner decision was
**removed wholesale on 2026-12-13 21:36** (local commit `af12b49`, by the
parallel session / environment auto-commit, not by the extended-session runs — R1
verified it untouched because it was already gone from `mall.py` routes).
Today the only "payments" surface is the virtual-credit mall wallet
(ORV credits, server-authoritative, no currency conversion).

## What the old code did (pre-removal, commit `eb4d9c2`)

- `backend/app/mall.py` (~lines 789–1000): `POINT_PACKS` (Starter ₹99→1,000
  pts, Popular ₹299→3,500 pts, Best value ₹999→15,000 pts), Razorpay order
  creation via `https://api.razorpay.com/v1/orders` (Basic auth, key id/secret
  from `RAZORPAY_KEY_ID`/`RAZORPAY_KEY_SECRET`), HMAC-SHA256 checkout-signature
  verification (`hmac.compare_digest`), webhook verification with
  `RAZORPAY_WEBHOOK_SECRET`, crediting exactly once per order (ledger
  idempotency key `points:<order_id>`, kind `points_purchase`), cross-user
  claim rejection. Without gateway keys the catalog reported
  `checkout_enabled: false` and order creation returned an honest 503.
- `backend/app/main.py`: `GET /api/mall/points/packs`, `POST /api/mall/points/order`,
  `POST /api/mall/points/verify`, `POST /api/mall/points/webhook`
  (schemas `PointsOrderBody`/`PointsVerifyBody` in `schemas.py`).
- `backend/app/database.py`: `PointPurchaseOrder` model, table
  `point_purchase_orders`.
- Frontend: `loadPointPacks`/`createPointsOrder`/`verifyPointsPayment` in
  `game/net/fashionApi.ts` plus a buy-points UI in `FashionPanels.tsx`.
- Tests: `tests/test_points_packs.py` (6 tests: disabled-without-keys 503,
  unknown pack 422, verified checkout credits once + replay, webhook credits
  once + bad signature rejected, other-user claim rejected).

## What changed (removal commit `af12b49`, 2026-12-13 21:36 +0530)

19 files, 373 insertions / 710 deletions. Payment-relevant deletions:

| File | Change |
|---|---|
| `ar-vr/backend/app/mall.py` | −200 lines: entire point-pack section above |
| `ar-vr/backend/app/main.py` | −69 lines: 4 points routes + schema imports |
| `ar-vr/backend/app/database.py` | −23 lines: `PointPurchaseOrder` model |
| `ar-vr/backend/app/schemas.py` | −10 lines: points request schemas |
| `ar-vr/backend/env.example` | −8 lines: Razorpay env vars |
| `ar-vr/tests/test_points_packs.py` | deleted (−182 lines, 6 tests) |
| `ar-vr/frontend/src/game/net/fashionApi.ts` | −70 lines: points API client |
| `ar-vr/frontend/src/game/ui/FashionPanels.tsx` | −98 lines: buy-points UI |
| `ar-vr/frontend/src/styles/fashion.css` | −10 lines: points UI styles |

The same commit also landed unrelated Pack-2 art files (palette, WorldCanvas
and neighbourhood touches). No replacement payment provider was added.

## Current state (verified 2026-12-14)

- Grep for `razorpay|POINT_PACKS|point_purchase|points/order|checkout_enabled`
  across `ar-vr/backend`, `ar-vr/frontend/src`, `ar-vr/shared`, `ar-vr/tests`:
  **zero hits**. No ₹/INR pricing in frontend mall code. No buy-points UI.
- Live probes against the running gateway (unauthenticated):
  `GET /api/mall/points/packs` → 404, `POST /api/mall/points/order` → 404,
  `POST /api/mall/points/verify` → 404, `POST /api/mall/points/webhook` → 404.
  (`GET /api/mall/wallet` → 401, i.e. the virtual wallet route exists.)
- Current mall routes (`main.py`): `GET /api/mall/wallet`,
  `GET /api/mall/transactions`, `GET /api/mall/purchases`,
  `GET /api/mall/catalog`, `GET /api/mall/owned`, `POST /api/mall/purchase`,
  `POST /api/mall/clothing/purchase` — all virtual ORV credits.
- `env.example` and `config.py`: no Razorpay variables remain.

## Adjacent virtual economy (reviewed briefly, not real money)

- Mall purchases (`mall.py` `_purchase_once`/`purchase`): server-authoritative,
  wallet row locked (`_PURCHASE_LOCK` + row lock), unique
  `(user_id, idempotency_key)` constraint on `mall_orders`, immutable order
  lines, credits can never go negative (DB check constraint). Looks sound.
- `POST /api/economy/gift` (credits/item gifts): friends-only, block-aware,
  amount ≥ 1 validated, idempotency key supported. One observation for the
  owner (not changed): item-gift and credit-gift each open a *second* DB
  session for the `GiftTransfer` row after the transfer commits on the first —
  a crash between the two could leave a transfer without its gift record
  (audit-trail gap, no money risk since credits are virtual and the ledger
  entry is the authoritative record).

## Risks & owner decisions

1. **Doc drift (main residual risk).** `ORVYNE_GAME_REDESIGN.md` §11b (line 626)
   still describes the Razorpay flow as live and tells the reader how to enable
   it. Anyone following that doc would look for code/env vars that no longer
   exist. Recommend the owner either delete that section or mark it
   "removed 2026-12-13, see PAYMENTS_AUDIT.md". (Not edited here: read-only audit.)
2. **Orphaned table.** `ar-vr/backend/arvr_integration.db` still contains a
   `point_purchase_orders` table (created by the old model). It is inert — no
   code reads or writes it. Dropping it is a data change; left for the owner.
   (`ar-vr/arvr_integration.db` does not have the table.)
3. **If real-money packs are ever wanted again**, the old implementation is
   recoverable from git history (`eb4d9c2`) including its 6 tests — but that
   would need an explicit owner decision to amend the no-real-money rule, a
   Razorpay merchant account, the three env secrets, and restoring code +
   tests together. Nothing in the current tree can charge a card/UPI today.
4. **No secrets found.** The removed code read keys from environment only;
   `env.example` no longer lists them, and no key material was found in the
   grep sweeps. (This audit does not prove no secret was ever committed in
   history — out of scope and not checked beyond the removal diff.)

## Bottom line for the owner

Decision needed is now only about documentation and the orphaned table:
the code question ("keep Razorpay behind a flag or remove?") was already
answered by removal on 2026-12-13. The game cannot take real money in its
current state.
