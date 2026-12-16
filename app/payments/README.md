# Payments and entitlement

Beta slice 2, built 16 Dec 2026. Localhost first, $0 spend, test mode
or mock only. A live provider key fails closed in this code
(`live_money_gated`). Entitlement comes from a signature verified
provider webhook, or from the reconciliation poller verifying with
the provider, and from nothing else.

Run the tests from `app/`:

```bash
node --test tests/payments-entitlement.test.mjs tests/payments-reviewer.test.mjs tests/payments-wiring.test.mjs
```

## Tiers

| Tier | Prices | Chat delay | Quota per day (queries + conversions) |
|------|--------|-----------|----------------------------------------|
| Free Trial | 1 day, NGN 0 | no chat | 0 + 0 |
| JJC | NGN 200 / day | 60s | 10 + 1 |
| Obong Owo | NGN 1,899 / 7d, NGN 5,999 / 30d | 10s | 50 + 10 |
| Odogwu | NGN 599 / day, NGN 3,499 / 7d, NGN 9,999 / 30d | instant | 200 + 50 |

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
| Q24 refund, chargeback, dunning automation, local | Refund and dispute webhooks revoke pass and quota, terminal checkouts never resurrect, dunning reminders day 0, 1, 3, 5, 7 with no auto charge, underpaid crypto top-up record | Counsel final refund policy, then provider refund in test mode |
| Q25 second rail interface | `second-ngn` provider, same initialize and verify shape, fails closed until configured | Pre-qualify a rail, check gambling-adjacent stance, owner |
| Q26 Bachs staged shape | Staged off by default, `BACHS_STAGED_ENABLED=1` plus written terms to enable, sha256 webhook, underpaid handling | Written Bachs webhook, minimums, coins, refund path, exposure caps, owner |
| Q27 KYC scope hooks | Crypto at or above NGN 5,000 requires KYC level 1 at checkout | Counsel confirms scope and vendor, owner |
| Q33 revenue ops reconciliation | `reconciliationReport`: paid totals, pending, underpaid, refunded, disputed, mismatch count, orphan payments and entitlements | Daily run against provider settlement, accountant at incorporation |
| Q37 pass edge cases and reset clock | Stack, upgrade conversion, queue, half-open expiry, one snapshot endpoint, 00:00 WAT reset, time-travel tests | None local; live proof with real passes |
| Q58 webhook hardening and replay | Raw-body HMAC, constant-time compare, 5 minute timestamp window, event-id replay guard, paid-reference dedupe, redacted audit | Replay simulation with real provider fixtures in test mode |
| F Paystack, F Bachs, D23 pricing rails | Adapters test-mode ready behind config, mock provider end to end local, live keys refused | Test-mode end to end after name, owner |

Admin grant and refund are a route contract only here: signed confirm
cards, hash-bound to the exact payload, single-use, 10 minute expiry.
The admin screens are a separate slice and call `issueConfirmCard`,
`adminGrant` and `adminRefund`.

## Gated, not built

- Live keys and live money: gated on the chosen name and CAC
  registration. Owner step.
- Final refund policy wording: gated on counsel.
- Receipts and VAT treatment: gated on registration and accountant
  sign-off. The how-billing screen says so plainly.
- Bachs enablement: gated on written provider terms.
- Persistence: state is in memory in this slice. The Neon schema
  slice owns durable tables; the shapes here (checkouts, entitlements,
  webhook events, audit) map onto them.

## Money rules

- Amounts are integer kobo. Float amounts never grant.
- A client return grants nothing. Only the signed webhook or the
  poller verification grants.
- Replay, a second event for a paid reference, and poller plus
  webhook in either order all grant exactly once.
- Refunded or disputed checkouts are terminal.
- No secret value is logged, returned or stored from a webhook body.
