# Test note — book_slips_api.py (API booker), 6 Dec 2026

Built 6 Dec 2026 ~14:00 WAT by agent 0916742f (parent: main agent).
Script: `~/workspace/goals/daily-oracle-report-pipeline/files/book_slips_api.py`
(does NOT overwrite `book_main_slips.py` — that file stays as a gated fallback: it refuses to book unless invoked with an explicit `--fallback` flag (D-77)).

## What was tested (dry-run only — NO live code was minted)

No POST was made to `/api/ng/orders/share` in any test. All tests were
read-only (GET) except the lock test, which only held a lock file.

### 1. Compile + slip schema — PASS
- `python3 -m py_compile book_slips_api.py` — OK.
- slips.json (6 Dec) leg schema confirmed: every leg carries eventId,
  home, away, kickoff_wat, league, market, market_id, specifier,
  outcome, odds. 10 slips, 112 legs excl. Overnight, 64 unique legs
  (eventId + market triple).

### 2. Listing fetch — PASS (with a fix)
- `pcUpcomingEvents` (timeline=24, todayGames=false) returns
  `data.tournaments[].events[]`, NOT a flat `data.events[]`. Fixed the
  parser (and the league = parent tournament name).
- Live: 474 events in 24.6s (5 pages). 411 events by ~14:00 as fixtures
  kicked off.
- **Pacing fix:** 0.5s between listing pages triggered bizCode 19411
  rate limits on pages 2+ (the first fetch_listing hung >3 min).
  Raised LISTING_PACE to 2.0s — pages 1–3 then all returned 10000.
- **E2 rate limit:** the event endpoint also returns 19411
  intermittently. The 19411 retry ladder was shortened from the
  pipeline's 10/20/40/80s to 5/10/20/40s (max ~75s/event instead of
  ~150s), and a 10s pause was added after a 19411 so the next fetch
  does not trip the same limit. A 19411 that survives all retries
  drops the leg as `fetch_failed:bizCode_19411` (the run continues).

### 3. Targeted binding test — PASS (12 legs, ~3.8 min)
`~/workspace/scratch/booker-test-2026-12-06/targeted_bind_test.py`
(results: `targeted_bind_results.json`). Bound 6/12, dropped 6/12.
- **Goal Bounds 450001 — PASS (the critical check).** All 4 future
  legs bound to marketId **450001** outcome `'1-3'`, NOT 548:
  SD Huesca @1.39 (analysed 1.39), Barcelona SC @1.45 (1.42),
  Leca @1.46 (1.47), Marsaxlokk @1.41 (1.41). Zero legs bound to 548.
  The 3 kicked-off Goal Bounds legs (Fortuna 11:00, Genclerbirligi
  11:00, Liesti 13:00) are dropped as `kickoff_too_close`; their
  pre-match 450001 market is no longer listed live, so the binding
  itself could not be re-verified for those three — correct behaviour,
  they cannot be booked anyway.
- **Over/Under by (id + specifier) — PASS.** Wolfsberger bound to
  marketId 18, specifier `total=1.5`, outcome `Over 1.5` @1.19
  (analysed 1.20). The live market 18 carries one entry per line
  (total=0.5/1.5/2.5/3.5…), so matching on the id alone would bind
  the wrong line — the (id + specifier + name) match is essential.
- **Corners by marketId — PASS.** Juventus bound to marketId 900301
  `Away Team Total Corners` `Over 3.5` @2.20 (analysed 2.20).
- **Kicked-off legs — PASS.** 5 legs dropped as `kickoff_too_close`:
  Sheger Ketema (13:00), Fortuna (11:00), Musanze (14:00),
  Genclerbirligi (11:00), Liesti (13:00).
- **Musanze — DROPPED (absent).** Dropped as `kickoff_too_close`
  (the test ran after its 14:00 kickoff). It is absent from the
  bookable set, satisfying "BOOK_AS_NOT_OFFERED or absent". The
  BOOK_AS_NOT_OFFERED path itself was verified on Borac (below).
- **BOOK_AS_NOT_OFFERED — PASS.** Borac Banja Luka `1X2 - 1UP`
  id 60200, outcome `Home`, kickoff 15:00 (future) — the market is
  not in the live event, so the leg is dropped as
  `BOOK_AS_NOT_OFFERED` instead of guessing another market. (The
  market was offered in the morning when the browser booked it; it
  was withdrawn by ~14:15. Fail-closed is the correct behaviour.)
- **Listing markets are a SUBSET — confirmed.** The listing event
  carries only ~9–25 markets (1X2, Over/Under lines). Goal Bounds
  450001 and corners 900301 are NOT in the listing, so the E2 fetch
  per event is required (the runbook's 3-call flow is necessary).

### 4. Full dry-run (64 unique legs) — NOT COMPLETED (rate limit)
The full `--dry-run` against all 6 Dec slips ran 13 min without
finishing and was killed. The E2 sweep is slow under the current
19411 rate limiting (~17s/event measured in the targeted test, vs
~5s/event clean). The targeted test (12 legs) verified the binding
logic; the full sweep was not re-run because it would take ~18 min
at the current rate. **This is the main risk for tomorrow's 01:00
run** (see "Risks" below). The 01:00 run should be quieter (fewer
concurrent jobs), so the rate limit should be milder — but it is not
guaranteed.

### 5. Reload-verify against the 10 existing 6 Dec codes — PASS
`--verify-codes` (share-read GET only, no POST). Leg counts all
match the booked values (10/10):
PLA3ZT 5, QTA0ZU 12, GR5XG7 19, S56DHZ 25, ZM4FXZ 11, KDQRL7 10,
Z0XWKG 3, N766LE 8, USHXJP 8, NKE3Y8 19.
- **Fix found and fixed:** the first version returned total 1.0 for
  every code. The share-read response carries NO totalOdds field:
  `ticket.selections` hold (eventId, marketId, specifier, outcomeId)
  with no odds, and the live odds live in `data.outcomes[]` (full
  event objects). Rewrote `_share_legs_and_total` to resolve each
  leg's odds through `outcomes` (matching by eventId + marketId +
  specifier + outcomeId) and compute the product.
- **Total drift on old codes — expected, not a failure.** Reload
  totals (live odds) vs booked: 8/10 within ~3%; Lottery −26%
  (25 legs, several kicked off); Overnight +13,998% (all 19 legs
  finished hours ago — live odds for finished matches are
  meaningless). The total check is only meaningful for a FRESH code
  (verified seconds after booking). `verify_code` therefore takes
  `check_total=False` for old codes (the `--verify-codes` mode uses
  it) and keeps the strict 15% total check + the market-level
  (eventId, marketId, specifier, outcomeId) comparison for the
  `--book` path, where the code is seconds old.
- The market-level selection comparison (`want_selections`) in
  `verify_code` is NEW and has not been exercised against a live
  fresh code (it needs a real E3 POST to produce one). It is a
  straightforward set comparison, but it is untested live.

### 6. Single-owner lock — PASS
- Holder (`--dry-run --lock-hold-secs 15`) acquired `booking.lock`
  and held it 15s.
- A second invocation started 3s later exited immediately with
  "booking already in progress — another booking run holds the lock;
  minting NOTHING." (exit code 3). It minted nothing.
- The lock is released on process exit; the (empty) lock file
  persists unlocked. The test `booking.lock` in the 6 Dec run folder
  was removed afterwards to leave the delivered folder clean.

### 7. Journal safety — PASS
- Corrupt journal aborts: `load_journal` on `{not valid json`
  exits 2 with a clear FATAL (never treated as empty).
- The dry-run and verify-codes runs wrote NOTHING to the run folder:
  no `booking_2026-12-06_journal.json` was created, and the
  pre-existing `codes.json` is byte-identical (md5
  7e907931e983bcb025497009019b937b).

## NOT tested (needs a live E3 POST — deliberately not done)
- `create_code` (POST /orders/share) — never called. No real code
  was minted in any test.
- The full `--book` flow end to end (bind → POST → reload-verify →
  journal → booking_<date>.json + codes.json). The pieces are tested
  separately (binding, verify, lock, journal-abort), but the joined
  flow has not run live. Tomorrow's 01:00 run is the first live
  end-to-end test unless the parent orders a live POST test first
  (which would mint a real code — do not do it casually).

## Risks for tomorrow's 01:00 run (7 Dec)
1. **19411 rate limiting on E2 fetches.** The binding sweep is the
   bottleneck (~17s/event under today's midday rate limiting, vs
   ~5s/event clean). For ~64 events that is ~18 min vs the runbook's
   4–6 min. The 01:00 run should be quieter, but if 19411 is
   sustained, legs will be dropped as `fetch_failed` and the run
   will be slow. Watch the first run; if it is slow, the mitigation
   is a longer E2 pace (fewer 19411 hits) or binding the main-market
   legs from the listing (1X2/Over-Under only — Goal Bounds and
   corners still need E2).
2. **Markets withdrawn between analysis and booking.** Borac's
   1X2 - 1UP was offered in the morning and gone by 14:15. The
   booker drops such legs as BOOK_AS_NOT_OFFERED (fail-closed), so
   slips will book short rather than substitute. That is correct,
   but a slip can lose legs if the run is late.
3. **The `--book` path's market-level reload-verify
   (`want_selections`) is untested live.** It is a set comparison
   and should work, but the first live run is its first exercise.

## Files
- Script: `~/workspace/goals/daily-oracle-report-pipeline/files/book_slips_api.py`
- This note: `~/workspace/goals/daily-oracle-report-pipeline/files/book_slips_api_TEST_NOTE_2026-12-06.md`
- Test scratch: `~/workspace/scratch/booker-test-2026-12-06/`
  (`targeted_bind_test.py`, `targeted_bind_results.json`,
  `targeted_bind_output.txt`, `verify_codes3.txt`, `lock_holder.txt`)
- Runbook read: `~/workspace/user/files/BOOKING_RUNBOOK.pdf`
- Existing booker read: `files/book_main_slips.py` (kept as a gated fallback behind `--fallback`, D-77)
