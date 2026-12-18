# Challenge settlement from scored records, 18 Dec 2026 WAT

Item B51. The Challenge leaderboard now scores from the scored
record, and pending stays pending until an exact record lands.

## What changed

- A Challenge leg may carry `market`, `specifier` and `outcome`
  beside `eventId`, `selection`, `odds` and `kickoffAt`. The parts
  are validated and stored with the entry.
- `settleFromScoredRecords` in the Challenge store matches each
  pending leg to a scored record by exact identity: same event,
  same market, same specifier, same outcome. An old leg without
  the parts settles only when its selection text exactly equals
  "market outcome" or "market|specifier|outcome".
- EventId alone never settles a leg. One fixture carries many
  markets, so a scored 1X2 pick must not settle a goals leg on
  the same match.
- Grades map W, L, P and V to win, loss, push and void.
  `no_result`, `not_gradeable` and any unknown grade stay pending
  with reason `scored_record_ungraded`. Two records that disagree
  on one leg stay pending with reason `scored_record_conflict`.
  No exact record stays pending with reason
  `no_exact_scored_record`. The reason is stored on the entry.
- The public app loads scored records from the same daily-runs
  `scores.json` files the public record page reads, headline
  picks only, cached on file size and time so a board read does
  not re-parse a year of files.
- `GET /api/challenge/leaderboard` scores first, then ranks.
  The reply carries a settlement summary: entries, settled,
  pending, counts by status, source, scored days, latest scored
  date and a plain note. Pending entries score 0.
- `GET /api/challenge/status` needs sign-in and returns only the
  caller's entries with status, points, leg results and the
  pending reason per leg.
- The admin Challenge queue detail now carries points, effective
  odds, leg results and the settlement record, so an operator
  can see why an entry is still pending.

## Honest limits

- Only headline picks in `scores.json` can settle a leg today.
  A user pick on a market the board did not score stays pending.
  That is the honest state, not a loss and not a win.
- Scoring runs on leaderboard and status reads. It is idempotent:
  a settled entry is never touched again, and no request body can
  name a result. No user route settles an entry by hand.
- Live proof is still owed. The admin surface needs its hash set
  by the owner, and the public count is 0 today, so no live
  entry has settled through this path yet.

## Tests

- `app/backend/challenge/challenge.test.js`: exact identity
  settles, eventId alone stays pending, ungraded and conflicting
  records stay pending, bad identity fields are refused.
- `app/public-app/test/challenge-settlement-b51.test.mjs`:
  leaderboard scoring end to end, own status behind auth with
  the pending reason named, admin queue detail carries points
  and settlement state.
