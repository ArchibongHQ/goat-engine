# Acceleration rollout, 19 Dec 2026

Peter approved shadow, PR, one shadow day, flip smallest first.

Speed comes from batch listing and dedup by identity, never a
faster rate. Proven rates stay: SportyBet listing 1 call per
2.0s, gismo 2 req/s aggregate. Exact identity stays market name
plus specifier plus outcome, never market id alone.

## Landed in this change

- files/accel_budget.py: shared budget, priority lanes P0
  closing and booking, P1 acquire and refresh, P2 livescore,
  P3 backfill, global 19411 breaker, 429 hard stop, dedup.
- files/shared_budget.py, files/closing_batch.py,
  files/refresh_dedup.py: staging-proven modules, 27 tests.
- files/accel_shadow.py: shadow compare, no network. On the
  18 Dec board, 158 unique events and 20 market ids give
  158 baseline calls against 8 batch calls, 19.75 times fewer,
  modelled 18.0s at proven pace.

## Closing capacity flip, 19 Dec 2026

Ticks with 42 to 53 due fixtures hit the 180s deadline after
12 to 29 sequential attempts. Closing now flips first, by
bounded parallel fetches rather than batch listing: at 20 or
more due events, the T-20 sweep and the T-30 and T-10 snapshot
driver fetch 4 wide behind one start gate. Every request start,
retries included, stays at the proven booking interval of 1.0s,
doubling to 2.0s on bizCode 19411. The shared breaker, the tick
deadline and the booking yield stop new starts at the gate.
Payload and row building are unchanged, so exact identity
(market name plus specifier plus outcome) and full-book capture
are unchanged. Batch listing stays staging until its shadow
day proves a narrow market set does not thin the book.

## Shadow day, then flip

1. One shadow day: batch paths beside live paths, shadow files
   only, compare markets, odds and identity, zero 19411 rise.
2. Flip smallest first: closing, then refresh, then booking
   prefetch, then acquire. Old path stays fallback one cycle.
3. Backfill and livescore staged last, only when Peter resumes
   backfills. Entity dedup queue, season and pair dedup,
   fail closed on name clashes, provenance on inferred rows.

## Proof bar

Calls per job, 19411 count, tick duration, capture rate, board
checklist. Merged, live and proven reported separately.
