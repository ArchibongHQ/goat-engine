# Payments and entitlement

Beta slice 2, built 16 Dec 2026. Localhost first, $0 spend, test mode
or mock only. A live provider key fails closed in this code
(`live_money_gated`). Entitlement comes from a signature verified
provider webhook, or from the reconciliation poller verifying with
the provider, and from nothing else.

Run the tests from `app/`:

```bash
node payments/proof-harness.mjs
node --test tests/payments-proof-harness-b58.test.mjs tests/payments-entitlement.test.mjs tests/payments-reviewer.test.mjs tests/payments-wiring.test.mjs tests/payments-persistence.test.mjs tests/payments-persistence-reviewer.test.mjs tests/payments-adversarial-reviewer.test.mjs
```

## Tiers

| Tier | Prices | Chat delay | Quota per day (queries + conversions) |
|------|--------|-----------|----------------------------------------|
| Free Trial | one coded 3 odds opportunity in total, NGN 0 | no chat | 0 + 0 |
| JJC | NGN 200 / day | 60s | 10 + 1 |
| Obong Owo | NGN 1,899 / 7d, NGN 5,999 / 30d | 10s | 50 + 10 |
| Odogwu | NGN 599 / day, NGN 3,499 / 7d, NGN 9,999 / 30d | instant | 200 + 50 |

Free Trial is one coded 3 odds opportunity in total. Days with
no code before your first coded day do not use it up. Your first
coded day is your only chance to reveal it, and it expires at
the end of that Lagos board date. If you miss that day, there
is no second chance.

Quota resets at 00:00 Africa/Lagos. JJC is local rails only, once per
7 days. No auto-renew, stated on the subscription and how-billing
screens. Same-tier passes stack from the current end. An upgrade
converts the remaining value of the old pass into time on the new
one. A lower tier bought during a higher pass queues after it.

## What is built, item by item

| Item | Built locally | Next live-proof step and owner |
|------|---------------|--------------------------------|
| B payments placeholder, subscription wiring, pending-payment, how-billing-works | `payments.mjs` plus `/api/billing/*` routes in the public app: checkout, subscription, snapshot, pending, audit, how-it-works, webhook | Rendered screens on a phone, owner review |
| Q15 missed-board credit | `creditMissedBoard`, +1 day once per board date, audit entry with user message | Wire to the board pipeline missed-board signal, engine slice |
| Q20 pricing and FX guard, code side | `fxGuard` 10 percent move makes price review due; Bachs checkout refuses stale (15 min) or moved quotes | Day-5 pricing questions and interviews, owner |
| Q22 billing trust audit | `billingAudit` user-visible events, no secrets or card data stored | Profile billing card rendering, dashboard slice |
| Q23 reference, webhook amount check, reconciliation poller | Unique references, exact kobo amount check, mismatch queue, `pollPending` for pending over 10 minutes | Paystack test-mode run with test keys, owner provides keys via Secure Vault |
| Q24 no refunds credit only, chargeback, dunning automation, local | Admin credit adds pass days, dispute webhooks revoke pass and quota, terminal checkouts never resurrect, dunning reminders day 0, 1, 3, 5, 7 with no auto charge, underpaid crypto top-up record | Live money on a real rail; policy is decided, draft legal text, lawyer later |
| Q25 second rail interface | `second-ngn` provider, same initialize and verify shape, fails closed until configured | Flutterwave shape wired as second rail with verif-hash webhook and underpaid top up. Owner test mode confirmation, count 0 |
| Q26 Bachs staged shape | Staged off by default, `BACHS_STAGED_ENABLED=1` plus written terms to enable, sha256 webhook, underpaid handling | Written Bachs webhook, minimums, coins, refund path, exposure caps, owner |
| Q27 no KYC | No KYC gate at any amount on any rail. Sign-in is through Clerk (Google, Apple, Facebook, X, phone, username; password and email codes off), and production refuses password register and login | None local |
| Q33 revenue ops reconciliation | `reconciliationReport`: paid totals, pending, underpaid, refunded, disputed, mismatch count, orphan payments and entitlements | Daily run against provider settlement, accountant at incorporation |
| Q37 pass edge cases and reset clock | Stack, upgrade conversion, queue, half-open expiry, one snapshot endpoint, 00:00 WAT reset, time-travel tests | None local; live proof with real passes |
| Q58 webhook hardening and replay | Raw-body HMAC, constant-time compare, 5 minute timestamp window, event-id replay guard, paid-reference dedupe, redacted audit | Replay simulation with real provider fixtures in test mode |
| B58 offline proof harness | `proof-harness.mjs`: fake signed Paystack and Flutterwave webhooks, replay and underpaid cases, zero network and zero initialize calls counted | Owner test mode confirmation with real test keys via Secure Vault. Live proof count stays 0 until then |
| F Paystack, F Bachs, D23 pricing rails | Adapters test-mode ready behind config, mock provider end to end local, live keys refused | Test-mode end to end after name, owner |

Admin grant and credit are a route contract only here: signed confirm
cards, hash-bound to the exact payload, single-use, 10 minute expiry.
The admin screens are a separate slice and call `issueConfirmCard`,
`adminGrant` and `adminRefund` (credit only, no cash refund).

## Gated, not built

- Live keys and live money: gated on the chosen name and CAC
  registration. Owner step.
- Refund policy: no refunds, credit only, except where law requires. Draft legal text, lawyer later.
- Receipts and VAT treatment: gated on registration and accountant
  sign-off. The how-billing screen says so plainly.
- Bachs enablement: gated on written provider terms.
- Neon tables: gated with the database slice. The store adapter seam
  below is where they land; no live database is touched here.

## Persistence seam

`createPayments({ store })` takes a sync store adapter from
`store.mjs`: `load()` returns the saved state or null, `save(state)`
replaces it durably and atomically, and optional `lock(fn)` makes a
reload, mutate, save cycle exclusive across processes. No store
keeps the original in-memory behaviour exactly.

Built adapters: `createMemoryStore()` (shared in-process state) and
`createFileStore(path)` (localhost JSON file, temp file plus fsync
plus rename, mkdir spin lock). The public app uses the file store
only when `GOAT_PAYMENTS_STORE_PATH` is set.

With a store, every outermost call reloads first and mutating calls
save before returning. Entitlement, checkout state, webhook replay
guard, mismatch queue, audit, quota use, confirm-card single-use,
missed-board credits and disputes all survive a restart. Corrupt,
tampered or vanished saved state fails closed with
`payments_store_corrupt`; it never falls back to empty state.
Concurrent duplicate webhooks across instances grant exactly once.

The Neon adapter implements the same contract when the database
slice opens: one row per collection entry (checkouts, entitlements,
webhook events, mismatches, audit, usage, confirm cards, board
credits, disputes), load as a snapshot read, save as one transaction,
lock as a Postgres advisory lock. Callers do not change.

## Money rules

- Amounts are integer kobo. Float amounts never grant.
- A client return grants nothing. Only the signed webhook or the
  poller verification grants.
- Replay, a second event for a paid reference, and poller plus
  webhook in either order all grant exactly once. A webhook landing
  while the poller awaits the provider persists before the poller
  commits, so the poller dedupes instead of granting again.
- A webhook on the wrong rail for a checkout is refused and does
  not burn the event id. Parallel JJC checkout starts cannot bypass
  the once-per-7-days rule; the check repeats inside the commit.
- Refunded or disputed checkouts are terminal. Each checkout tracks
  the slice of pass time it bought, so refunding one stacked pass
  claws back only its slice. Ending the main pass promotes the
  queued paid pass with its duration preserved, and queued passes
  chain and shift when the main pass stacks or upgrades.
- Underpaid crypto tops up cumulatively by the balance. The poller
  has no Bachs verify adapter yet and fails closed for Bachs instead
  of reporting a mock success. One failing provider verify does not
  stall the rest of the poller batch.
- Saved state is validated semantically at load: unknown tiers,
  repriced checkouts, string expiries, negative quota use and
  duplicate keys are corrupt state and fail closed.
- No secret value is logged, returned or stored from a webhook body.
