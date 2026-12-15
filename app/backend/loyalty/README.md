# Loyalty points

Pure JavaScript ESM slice, no dependencies. Run tests with `npm test`
(`node --test test/*.test.js`).

## Rules enforced in code

- **Participation only.** Points are earned only for allowlisted actions
  (`daily_checkin`, `read_board`, `complete_lesson`, `quiz_completed`,
  `feedback_submitted`, `profile_completed`). There is no earn path for
  betting, staking, wagering, deposits, purchases or losses; such sources,
  money-shaped metadata keys, and caller-supplied point amounts are rejected.
- **Append-only hash-chained ledger.** Every movement is a frozen entry with
  a sequence number, per-user `balanceAfter`, `prevHash` and a SHA-256 hash
  over its canonical form. There is no update or delete API.
  `LoyaltyLedger.verifyChain(entries)` recomputes hashes, links, balances
  and policy (a rehashed forged chain still cannot add a betting earn).
  Balances, lots, streaks, tokens and paid intervals are all derived by
  replaying entries, so the ledger is the only source of truth.
  `snapshot()` / `LoyaltyLedger.fromSnapshot()` round-trip a verified chain.
- **Streak ladder (points only).** 3 days x1.01, 7 x1.03, 14 x1.05,
  28 x1.10, 90 x1.20, 180 x1.30. The multiplier applies to earned points
  only, never to money, odds or payouts. Streak days are Africa/Lagos
  calendar days.
- **Streak repair, earned not bought.** A repair token is earned at each
  14-day streak milestone (max 2 held). There is no purchase or grant API.
  One repair fills one missed day, max 2 repairs per streak, each within
  48 hours after that missed day ends (Lagos). Repair before checking in on
  the return day.
- **Redeem catalogue.** Non-cash perks only: profile badge (1,000),
  report export (1,500), priority support week (2,500), one extra Pro day
  (4,000), one extra Pro week (20,000), each with redemption limits.
  No cash, betting credit, free bets or odds boosts; such item ids are
  rejected. Redemption returns a deterministic fulfilment code derived
  from the entry hash. Points cannot be bought, sold or transferred.
- **Expiry.** Points expire after 12 months of unpaid time, consumed FIFO.
  The clock pauses while the user is a paid subscriber
  (`setPaidStatus`), and `expire()` is a no-op while paid. Expired points
  are swept before any redemption, so they cannot be spent.
- **Anti-abuse caps.** Per-action daily limits, once-ever profile points,
  300 credited points per user per Lagos day (credit truncates at the cap),
  10 earn events per rolling hour, required idempotency keys on earn,
  redeem and repair (same key plus same request returns the original entry;
  same key plus different request conflicts), and rejection of future or
  more-than-7-days-backdated earn events. Caps are constructor options;
  earn rules and catalogue prices are fixed policy constants.

## API sketch

```js
import { LoyaltyLedger } from './src/loyalty.js';

const ledger = new LoyaltyLedger(); // inject { now, caps } in tests
ledger.earn({ userId, action: 'daily_checkin', idempotencyKey });
ledger.getStreak(userId);
ledger.repairStreak({ userId, idempotencyKey });
ledger.setPaidStatus({ userId, paid: true });
ledger.redeem({ userId, itemId: 'pro_day', idempotencyKey });
ledger.expire({ userId });
ledger.getAccount(userId); // balance, availableBalance, paid, streak
ledger.verify();
```

Errors are `LoyaltyError` with a stable `code` (for example
`FORBIDDEN_SOURCE`, `DAILY_CAP`, `REPAIR_WINDOW_CLOSED`,
`INSUFFICIENT_POINTS`).

## Integration notes

- Persist entries append-only (one row per entry, unique
  `(user_id, idempotency_key)`), and rebuild with `fromSnapshot` on boot.
  State derivation replays entries, which is fine at slice scale; add a
  checkpoint cache only if entry counts demand it.
- Defaults chosen for this slice and worth a product confirm: base points
  per action, catalogue prices and limits, the 300/day cap, and the
  14-day repair-token milestone.
- Fulfilment of redeemed items (badge, export, Pro time) is the caller's
  job, keyed by the returned fulfilment code; this slice only debits.
