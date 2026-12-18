# Board coverage audit (CP-19), 18 December 2026

Built locally in `app/public-app/board-feed.mjs` as `boardCoverage`,
wired into `loadBoard`, the free trial summary and the daily report.
This is built evidence only. No live board is proven complete, and
no count moves on the strict ledger.

## What landed

- Every fixture in the supplied universe must be accounted for
  exactly once, as a selection or a No bet.
- A selection is whole only with a pick, odds above 1, confidence
  in range, a value figure and a story. A No bet needs its reason.
  Hollow rows are named as problems, never counted as covered.
- Missing fixtures, fixtures outside the universe and duplicate
  event ids are listed by id. Lists cap at 100 with a truncated
  flag; the problem count stays exact.
- `loadBoard` reads the universe from
  `fixture_universe_event_ids` in verdicts.json, then codes.json.
  With no universe supplied the status is universe-not-supplied
  and complete stays false. The board never claims every fixture
  was covered when it cannot prove it.

## Still owed

- The daily run writing the fixture universe into verdicts.json,
  so live boards carry the proof instead of the honest gap.
- Live proof on a real board day. This audit proves the check,
  not the day.

## Tests

`app/public-app/test/board-coverage-cp19.test.mjs` covers a complete
board, missing, extra and duplicate fixtures, hollow picks and
reasonless No bets, the no-universe state, and the loadBoard wiring
through the free trial and paid daily report shapes.
