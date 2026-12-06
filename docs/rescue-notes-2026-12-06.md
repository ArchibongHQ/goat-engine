# Script rescue notes — 6 Dec 2026 (Gap B §3.1)

## What was wrong

There was no single canonical code directory. The 2 Dec 2026 plan found
22 of 29 run-folder scripts existing only in the run folder and 5 diverged
from `files/`. Reconciled against current state (6 Dec 2026, run folders
2026-12-06 and 2026-12-05 vs live `files/`):

- 37 run-only scripts, 15 diverged, 34 identical, 80 files-only
  (root `.py` files; hashes compared, not just names).

## Decisions (per script)

**Winner = the 6 Dec run-folder copy** for every recurring pipeline
script: it is the newest copy and the one today's board was actually
built from. All rescued copies are **byte-identical** to their source
(no edits); sha256 before/after recorded in the staging manifest
(`scratch/storage-github-fix-2026-12-06/github/rescue_manifest.json`).
All 40 rescued files pass `py_compile`.

**Landed in `files/` root (27, from the 6 Dec run folder):**
acquire.py, analyse_batch1.py, analyse_batch2.py, analyse_batch3.py,
book_early_slips.py, early_acquire.py, early_acquire_stats.py,
early_enrich_v2.py, early_football_data.py, early_msport.py,
enrich_v2.py, extract_batch6.py, finalize_snapshot.py, merge_early.py,
merge_main.py, msport.py, patch_driver.py, prep_snapshot_odds.py,
recut_early_board.py, refetch_s4.py, repair_s4.py, stage_early_board.py,
sweep.py, update_model_research.py, write_rationales.py.
Plus 2 overwrites of stale `files/` copies with the 6 Dec version:
analyse_batch4.py (was 2 Dec; 6 Dec copy has the current preview
cross-check + PREV_XG splice) and build_early_analysis.py (was 2 Dec,
6 fixtures; 6 Dec copy is the 24-fixture early pass).

**Landed in `files/` root from the only copy (`files/run-folder/`):**
regenerate_board.py, convert_families.py. The run-folder convert_families
copy (5 Dec) carries the 5 Dec whitelist fix (16 canonical keys;
asian_totals + cards_shots_fouls_offsides cut) and is newer than the
5 Dec run-folder copy.

**Frozen in `files/run-archive/` (11 one-off drivers, NOT on the live
path):** assemble_driver.py, assemble_previews.py, fix_no_bet_codes.py,
group_a/b/c_fragments.py, promote_sync.py, rebuild_events_odds.py,
rebuild_events_odds_stream.py, repair_early_booking_files.py (all 5 Dec
only), build_model_2026-12-06.py (6 Dec only, dated). Preserved for
audit; nothing imports them.

**No action — `files/` already canonical (13 diverged files):**
acceptance.py, book_main_slips.py, goat_merge.py, goat_scoring.py,
goat_verifier.py, scoring.py, story_validator.py, validate_board.py
(`files/` newer than the 5 Dec run-folder copies), and analyze_batch6.py,
build_batch5.py, goal_verifier_evidence.py, slip_builder.py,
story_selector.py (`files/` byte-identical to the 6 Dec run-folder copy).

**Not rescued — `files/run-folder/` left as-is on disk, excluded from
git:** book_main_slips.py (3 Dec, stale — 574-line diff vs live),
merge_main.py (third variant, superseded by the 6 Dec copy),
acquire.diff (2 Dec record). The directory is a stale third copy; the
canonical scripts now live at `files/` root.

## Caveats a future reader must know

1. **Per-run drivers carry day-specific data.** analyse_batch1–4,
   analyze_batch6 and build_batch5 embed that day's PREV/PREV_XG preview
   dicts and a hardcoded `WORK`/`BASE` run-folder date (e.g. the rescued
   acquire.py defaults to the 2026-12-06 folder). That is the established
   practice: the pipeline runs them with `GOAT_RUN_DIR` set and splices
   fresh PREV/PREV_XG blocks into the run-folder copy per run
   (`.pre-prev-splice` backups in the run folder are the evidence).
   Do NOT treat the embedded fixture ids as canonical data.
2. **Canonical markers verified in `files/` after the rescue:**
   story_selector.py `MODULE_VERSION = "2026-12-05.stage1.2"`;
   goat_scoring.py signed-edge fix (5 Dec D-c/C1); book_main_slips.py
   F-206 19411 retry + `PACE = 2.0`; convert_families.py 16 canonical
   keys. Draw-or-BTTS/GG Yes is approved as the queued 18th family
   (not yet live in the whitelist).
3. **imports:** full scan of `files/` (291 files with imports) shows
   stdlib-only EXCEPT `requests` (used unguarded by acquire.py,
   enrich_v2.py, early_acquire_stats.py, early_enrich_v2.py) — see
   `requirements.txt`. The oracle_*.py legacy files lazily import
   lib/tools/databases/scrape_fixtures/hfpts_devig from outside this
   repo; the daily pipeline never needs them.
