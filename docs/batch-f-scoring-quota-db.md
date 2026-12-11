# Batch F — scoring, calibration, quota, DB (11 Dec 2026)

## F1 Calibration sample and settlement backlog

- 5–6 Dec 2026 tracker rows (615/612 selections, 546/353 graded) are
  marked non-comparable in `files/calibration_sample.py` and excluded
  from every calibration aggregate. History stays visible in the
  day-by-day table, labelled excluded.
- Sample counts on the live tracker at implementation: before 10 days /
  2,356 selections / 1,864 graded; after 8 comparable delivered-board
  days / 1,129 selections / 965 graded.
- A fitted calibration may use only comparable delivered-board rows,
  split chronologically into disjoint fit / held-out sets
  (`split_fit_heldout`); the held-out tail judges, never fits.
- `files/settlement_backlog.py` reports ungraded selections older than
  48h (read-only by default; `--execute` re-runs morning scoring per
  date). Live count at implementation: 491 total, including 6 Dec 259
  and 7 Dec 53. No grade is ever invented.
- Scorecard and tracker print per-band overconfidence gap
  (claimed − actual) and Brier skill vs the de-vigged market.

## F2 OddsPapi quota, FotMob signal, CLV label

- January 2027 quota budget (`files/oddspapi_quota_budget.json`,
  mirrored in `files/sharp_closing.py`): 250 total = 50 discovery +
  200 closing reserve. Discovery stops at its slice and never borrows
  from the reserve; December's exhaustion (250/250, 0 sharp closes)
  must not recur.
- FotMob refresh verifies rows landed on disk
  (`verify_rows_landed`) and alerts/fails on a 401 or on zero landed
  teams. Success means data landed, not that the job ran.
- Until a sharp close returns, CLV is labelled SportyBet-close only
  on the scorecard, the tracker, and tracker day records.

## F3 WAL, register drift, DB/pin

- Loader connections set `journal_size_limit=67108864` (64 MiB) and
  the loader runs `wal_checkpoint(TRUNCATE)` after the load, printing
  the result and WAL size. Live WAL at implementation: 2,234,263,672
  bytes against a 2,295,746,560-byte DB.
- `files/db_health.py` reports WAL size (weekly review), register
  drift between two copies, and DB/pin agreement, read-only by
  default. Live verdict at implementation: DB/pin agrees (manifest
  v6, SHA-256 matches, board hash matches; a stale v5 row remains).
  Register port is not clean: live-only F-291–F-300 and F-302–F-304,
  repo-only F-310, differing F-212/F-289/F-290 — port those exact
  sections in a quiet window, do not overwrite either copy wholesale.

## Research grounding

Spec research (out-of-scope sweep, 11 Dec 2026) plus real-time checks:
held-out calibration and Brier skill against a reference forecast
(reliability buckets, skill = 1 − Brier/Brier_ref); quota as a budget
with reserved capacity for priority work, admission before spend;
SQLite WAL file stays at its high-water mark until
`journal_size_limit` or `wal_checkpoint(TRUNCATE)` shrinks it, and
TRUNCATE waits for readers, so it belongs after the load, not during.
