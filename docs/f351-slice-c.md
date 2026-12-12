# F-351 slice C — upstream gate, cron sync, xG recovery, sync debt

## 1. Upstream Phase-3 gate removed (P0)

`analyse_batch1/2/3.py` no longer call `phase3_edge_gate()`: the
eligible pool is never filtered by calibrated edge, the pivot and
fallback landings carry no gate clause, and no `no_positive_edge`
NO_BET can be emitted upstream. Every fixture is analysed and
labelled; negative EV/value/confidence/data/story/evidence/raw/M1
are labels plus ranking penalty only (C-plus). Merge assigns the
story market. Cron bodies no longer export
`GOAT_PHASE3_EDGE_GATE=1` / `GOAT_D42_NON_SENIOR_EXCLUSION=1`.
Regression: `files/tests/test_f351_slice_c.py`.

## 2. Cron sync

See `crons/RECONCILIATION.md`: 13 differing bodies synced live ->
repo, 3 live-only added, 4 repo-only kept and documented, stale
pre-C-plus paragraphs stripped, gate-flag exports removed.

## 3. xG recovery — root cause and fix

Root cause (12 Dec board, 0/95 xG): the 22:00 prep spent 72
discovery credits, then both fetch chunks were refused — estimated
297 and 143 credits against a remaining balance of 22. Chunk sizing
used the per-chunk budget (300), never the remaining balance, and a
refusal was terminal: no shrink, no retry, no rows file. The FotMob
refresh and the morning join then failed in cascade on the refused
prep manifest, and the checklist correctly reported acq-xg-fresh
FAIL. No xG was fabricated; the board shipped goals-only.

Fixes in this slice:

- `xg_prep.py`: a balance refusal is parsed
  (`refusal_balance`/`refusal_estimate`) and the chunk shrinks to
  what the balance affords (`shrunk_chunk_size`), re-queueing the
  remainder. A low balance now degrades coverage instead of zeroing
  it; a one-team chunk that still does not fit refuses truthfully.
- `slip_builder.has_xg` accepts the FotMob field `xg_fotmob` as
  well as `xg` (presence only, numbers never blended) — FotMob-only
  fixtures were invisible to the xG slip.
- xG slip coverage threshold: below 3 eligible xG legs the slip is
  empty with a disclosed `empty_reason` naming counts and the
  threshold (`xg_coverage_gate`), never a token 1–2 leg slip.
- Checklist: `acq-xg-fresh` FAILs when the join reports ok but zero
  verdicts carry xG (FootyStats + FotMob).

Live step (not done here; live files untouched): after merge, sync
`xg_prep.py`, `slip_builder.py`, `run_checklist.py` and the batch
drivers to the live files dir, drop the two gate-flag exports from
the live pipeline/early/midday cron bodies, and let the next 22:00
prep + 02:00 FotMob refresh run. If the credit balance is still
near zero, expect partial coverage (shrunk chunks) and a truthful
partial/refused manifest — topping up credits is an account
decision, never assumed. Never backfill xG values by hand.

## 4. Sync debt

`files/backup_to_dropbox.py`, `files/send_document_telegram.py`
(personal identifiers scrubbed to config/env placeholders) and
`files/xg_team_urls.json` synced live -> repo.
`files/tests/test_f344_fresh_board_audit.py` confirmed present in
repo (repo -> live sync still owed on the live side).

## 5. 6 Dec overwritten verdicts/merge

Live `daily-runs/2026-12-06/verdicts.json` was overwritten 12 Dec
15:27 WAT (227 verdicts, later merge shape) and
`merge_main_report.json` at the same minute. The original 633
verdicts survive byte-identical in `verdicts.json.gz` and
`verdicts.json.promoted-v1.bak.gz`; restored copies with provenance
are in the scratch restore folder named in the slice report. The
original merge report's remaining source is the Dropbox run
archive uploaded before the overwrite. Live folder not modified.

## 6. CI route

`.github/workflows/ci.yml`: push/PR to main, Python 3.12, LFS
golden master, `files/tests/run_tests.py`. Check-run status is not
readable from this environment (403 on check-runs, no logged-in
`gh`); no green/red claim is made. Workaround: authenticated
Actions tab / `gh run list` / PR commit status before claiming CI
evidence. Local targeted results are not CI evidence.
