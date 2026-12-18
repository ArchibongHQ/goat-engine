# Weekly Challenge backend slice

Pure JavaScript ESM, no dependencies. In-memory store only. Persistence,
auth, HTTP routes and prizes are separate slices; no prize amounts live here.

Run tests: `node --test challenge.test.js` (from this directory).

## Rules implemented

- Categories by total odds: `odds-5` (5+), `odds-100` (100+), `odds-1000`
  (1,000+), `odds-10000` (10,000+), `odds-50000` (50,000+ or 40+ legs).
  A slip lands in the highest band it reaches; below 5 total odds (and
  under 40 legs) it is rejected. Max 50 legs, no repeated event in a slip.
- Submission validation: every leg must kick off at least 30 minutes after
  the server submission time (exactly 30 minutes passes), and each user
  may enter all five categories each Africa/Lagos (WAT) day, one entry
  per category, at most 5 accepted submissions. Voided slips still count.
  Prize multipliers double literally per category: x1, x2, x4, x8, x16
  (`PRIZE_MULTIPLIERS`); prize amounts themselves live in a later slice.
- Pooling: entries compete in the pool for their category and period
  (day, Monday-start week, calendar month, all WAT boundaries, keyed by
  submission time). `pool()` returns counts by status and category;
  `pools()` returns all five category pools for a period.
- Settlement per leg: win, loss, push, void (missing means pending). Any
  loss settles the slip as a loss at once. Push and void legs drop out at
  odds 1.0, so a winning slip pays the product of its winning legs only.
  All-void is void; push with no win and no loss is a push. Points equal
  the effective odds on a win, else 0. A settled slip cannot be re-settled.
- Leaderboards: daily, weekly and monthly, optionally filtered to one
  category. Rows aggregate entries, settled, pending, wins, losses, pushes,
  voids, points, best winning slip, win rate and first win time. The
  reply also carries a settlement summary for the pool.
- Scored-record settlement (B51): `settleFromScoredRecords(records)`
  settles a leg only on exact identity, same event, market, specifier
  and outcome. EventId alone never settles. Ungraded, conflicting or
  unmatched legs stay pending with a named reason stored on the entry.
- Monthly no-loss board: at least 12 settled entries in the month, zero
  losses, at least one win. Push and void count as settled and do not
  break the run; pending entries neither qualify nor disqualify.
- Tie-break, in order: points, wins, win rate, best winning slip, fewest
  losses, earliest first win, then userId. Ranks are always distinct.

## API

`createChallengeStore({ now, idGen })` returns a store with `submit`,
`settle`, `settleFromScoredRecords`, `get`, `list`, `pool`, `pools`,
`leaderboard` and `monthlyNoLoss`.
Submission time always comes from the injected server clock, never the
client. Pure helpers are exported too: `classifyCategory`,
`validateSubmission`, `settleSlip`, `periodKeys`, `buildLeaderboard`,
`compareLeaderboardRows`, plus the rule constants.
