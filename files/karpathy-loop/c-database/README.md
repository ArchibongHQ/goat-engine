# Slice C — Historical database build (Karpathy Loop Phase 1, Step 5)
## Owner: Slice C. Staging: `c-database/` (+ `../goat_history.db` at staging root).
## Live files and run folders are READ-ONLY. Never ingest from `builds/` or `scratch/`
## (except the backfill inbox). Never import analyse_batch4.py / analyze_batch6.py.

## Engine
SQLite (stdlib, zero dependencies). DuckDB is NOT installed on this machine
(`import duckdb` -> ModuleNotFoundError), so no new system packages were
installed, per the brief.

## Files
- `schema.sql` — versioned schema (v1, `schema_migrations`), 18 tables +
  price_basis trigger + `v_replayable_matches` / `v_price_replay_blocked` /
  `v_pick_clv_coverage` views.
- `load_goat_history.py` — THE loader. One idempotent script, canonical
  paths only. Re-run any time (re-runs delete + reload each slice; counts
  identical except append-only `ingest_log`).
- `test_loader.py` — own small tests (stdlib unittest). Run: `python3 test_loader.py`.
  NOTE: the idempotency test re-runs the full loader (~minutes). Do NOT run
  the 2,503-test suite — that is Slice D's serialized job.
- `licence_check_2026-12-03.md` — archangel (UNCLEAR, gate closed) + adamgbor
  (MIT via author's GitHub repo, underlying-source caveat) verdicts.
- `oracle_archive_ingest.md` — future ingest design for Peter's 20GB+ ORACLE
  archive arriving via Tailscale (sample first, then full). No data arrived yet.
- `run_report.md` — counts + findings from the seed load (written after the load).

## How to re-run
```
python3 load_goat_history.py          # full reload, idempotent
python3 test_loader.py                # own tests (incl. a full re-run)
```

## Key facts the loader encodes
- Verdict schema drift: 1 Dec raw lacks B1 fields (only `verdicts_v6_corrected.json`
  has them); 2–3 Dec use `run` instead of `schema_version`; 1 Dec raw + 3 Dec
  main lack `market_family` (derived from market name, flagged `derived=1`).
- Board versions: `v1_raw` (delivered+scored), `v6_corrected` (golden-master
  pinned), `main`, `early`. Only the flagged delivered board is scored.
- Empty slip codes are recorded (`code_empty=1`), never dropped.
- Adamgbor double-count trap: lake = 202,888 rows (666 files);
  `adamgbor_features.csv` is a sidecar, NOT lake rows; naive `lake/**/*.csv`
  = 405,776 is wrong. Closing columns stored EMPTY by design.
- Halves re-grade (D10): original grade never overwritten; retrospective
  grade stored beside it, verified per fixture against results.json HT/FT.
- OddsPapi quota (D12): reconciled from FILES ONLY (seed 13 + call logs).
  Never calls /v4/account; no API key handled. Remaining: 235/250.
- Archangel: NOT downloaded (licence UNCLEAR); `external_prices` stays empty.
- Backfill inbox `../backfill/raw/` is read-only here and currently absent
  (Slice A has not landed data); the loader logs 0 rows and moves on.
