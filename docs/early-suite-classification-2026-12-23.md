# Early suite failure classification, 23 December 2026

## What happened, in plain words

The early pass for 24 December ran the regression suite in the stale
live tree at `~/workspace/goals/daily-oracle-report-pipeline/files`,
because the early-pass cron brief named that path. That tree holds
test files synced from main beside older source modules, and it has
no repo-root files such as `.qa/qa_proof.py`, `docs/` or `app/`.
The suite finished red: 7,899 tests, 27 failures, 73 errors and
35 skipped (`~/workspace/daily-runs/2026-12-24/early_suite.log`,
worker detail in that tree's `files/tests/tmp/suite_workers/`
run folder `run-qge4ztw0`).

No code was booked that night, but only because the operator read
the red result and withheld by judgement, helped by the fact that
neither early leg was verifier-supported. Nothing in code consumed
the suite result. The checklist has no suite item, the early
booker never looked at a suite record, and the acceptance script
runs after booking and delivery with a brief that said its verdict
does not block delivery. A different operator, or a restart that
lost the context, could have booked on a red suite. That is the
stop-rule defect this branch fixes.

## Classification of the 100 red items

Every red test file in the stale tree is byte-identical to main at
`e0017542`, except the three function-style tests in
`test_arbiter_slips_booking_karpathy.py`, which are also identical.
The tests were current; the code and files around them were not.
Each item was then rerun on main `e0017542` in two targeted shards
(never the full suite), with the suite temp folder under
`files/tests/tmp` as the real runner sets it.

| Cause | Count | Evidence |
| --- | ---: | --- |
| Missing module in the stale tree | 15 | Loader errors such as `No module named 'board_proof'`, `delivery_guard`, `data_coverage_counts`, `arbiter_issues`, `rejected_grep`. Every one of these modules exists on main. |
| Missing repo-root or support file in the stale tree | 34 | 25 items died on missing `.qa/qa_proof.py`; the rest on missing `docs/qa-flag-modes.md`, `docs/qa-flake-register.md`, `docs/qa-coverage.md`, `docs/canonical-decisions-2026-12-23.md`, `app/apps/web/README.md`, `files/v2_blend_live.py` or `files/consumption_ledger.json`. All exist on main. |
| Stale source, config or docs in the live tree | 47 | Current tests asserting current behaviour against old code: eight selector re-export errors, old `acquire.py` and `enrich_v2.py` text, old `karpathy_audit.py` and `learning_health_check.py`, old README, PRD and cron titles, golden-master scores from old selector code, and similar. These passed in the targeted rerun on main, apart from the items named below. |
| Real regression on main | 4 | The four `test_booking_driver` items below. They fail identically in the stale tree and on main. |
| Total | 100 | 27 failures plus 73 errors. The 35 skipped were not classified; no skip owner or coverage floor was changed. |

One item sits across the table. `test_qa016_coverage` item
`test_measured_lines_and_missed_lines_are_real` died in the stale
tree on the missing `.qa/qa_proof.py`, so it is counted in the
missing-file row. On main it still fails in suite configuration,
for a different reason named below, so it is also a real main
blocker. The table counts it once, by its stale-tree cause.

## Still red on main, targeted rerun at e0017542

These exact items must be fixed by their owning lanes, or the
serial gate suite will be red and, under the new stop rule, the
board must withhold. They are outside this lane's boundary
(early suite gate and cron source), so they are named, not fixed
here, and no test was weakened.

1. `test_booking_driver.TestBookingDriverRegenWiring.test_book_skips_empty_overnight_and_uses_regen_journal`
2. `test_booking_driver.TestBookingDriverRegenWiring.test_book_without_early_codes_file`
3. `test_booking_driver.TestBookingDriverRegenWiring.test_dry_run_matches_preview_counts`
4. `test_booking_driver.TestBookingDriverRegenWiring.test_load_slips_refuses_wrong_md5`

   Cause: `files/slip_builder.py` `_complete_fixture_coverage`
   adds a timedelta to the raw `regen_time` value, which the
   booking command line supplies as a string
   (`files/book_main_slips.py` passes `args.regen_time` through).
   Every other consumer parses it first with `_parse_time`. The
   error is `TypeError: can only concatenate str (not
   "datetime.timedelta") to str`. This is on the main booking
   path, not only in tests, whenever `--regen-time` is given as
   text and the coverage fallback reaches a dated verdict.

5. `test_qa016_coverage.CoverageMeasureTests.test_measured_lines_and_missed_lines_are_real`

   Cause: `.qa/qa_proof.py` `_source_files` drops every path
   containing a `tests` folder part. The suite runner points the
   temp folder under `files/tests/tmp`, so the test's sample
   module is excluded and the report has no `sample_mod.py` row.
   The same test passes with a plain system temp folder. The fix
   belongs to the QA lane: exclude test files relative to the
   named source root, not by any ancestor folder name.

One item is unproven rather than red:
`test_regen_e2e.TestRegenEndToEnd.test_dry_run_promotes_verifies_reports_and_records`
errored fast in the stale tree on the missing `v2_blend_live.py`.
On main it proceeded into an `arbiter_producer.py` subprocess that
ran over seven minutes at high CPU with no output before this
lane stopped it to stay inside its targeted budget. The serial
gate must expect this test to be slow, or its owner must bound it.
It is not counted as passing.

Everything else red in the stale tree passed the targeted rerun
on main: shard results were 74 tests with the three errors above
in one shard (the slow regen item excluded and named) and 123
tests with the two booking-driver errors in the other, where
loader items expand to their whole modules. The three
function-style karpathy tests pass when loaded as function tests.

A note on the golden-master fixture: it is stored with Git LFS
and `git-lfs` is not installed on this machine, so a fresh
worktree checkout fails at that file and leaves an LFS pointer.
The targeted rerun used the real 176 MB fixture copied from the
main checkout, and the golden items passed. The serial gate
should run in the main checkout, or install git-lfs, or expect
those two items to fail on the pointer file.

## The stop rule now in code

`files/book_early_slips.py` carries the gate, because that file
already syncs into every run folder, so no new module can be lost
by the sync manifest.

- The early-pass cron now runs the suite in the repo checkout,
  `~/workspace/goat-engine/files/tests/run_tests.py`, never in
  the stale live tree. The midday and both withheld-watcher crons
  had the same stale suite path and were corrected the same way,
  so a watcher can actually clear a withheld board.
- The cron tees output to `early_suite.log` in the run folder,
  then records it with
  `book_early_slips.py --record-suite-log early_suite.log
  --suite-exit-code N --suite-dir ~/workspace/goat-engine/files`.
  That writes `suite_result.json`. Pass needs exit 0 and an OK
  result line; anything else records FAIL.
- `book_early_slips.py --book` evaluates the record before any
  live binding or code minting and refuses with exit 2 when the
  record is red, missing, corrupt, stale (over twelve hours),
  dated in the future, for another run date, recorded from the
  stale live tree, or followed by a newer red suite log.
  `--force` never overrides the suite gate; it only re-books
  journaled slips.
- A fresh green record proceeds through the existing booking
  path unchanged. Dry runs still print categories without
  minting. A suite stop mints nothing, so there are no codes to
  deliver; the WITHHELD page is delivered instead, as before.
- Provenance is required: a record naming no suite directory
  stops, because a green record copied in from elsewhere proves
  nothing about this board. Tonight's real run folder proves the
  point: it held a green acceptance record from 12:22 UTC with no
  suite directory, followed by the red 21:14 UTC suite log, and
  the new gate stops on that folder exactly as it stands.
- Restart proof is in the tests: a red log followed by a fresh
  green record proceeds, and a red log written after a green
  record stops. A leftover record from another date stops.

Proof: `files/tests/test_suite_stop_gate_20261223.py`, 19 tests,
covering green proceeds, red stops, missing stops, corrupt stops,
stale stops, future stops, wrong date stops, stale tree stops,
later red log stops, older red log then green proceeds, recording
from red and green logs, and the real booker command line minting
nothing on red or missing records while proceeding on green.

## Named blockers outside this boundary

- The four booking-driver items and the coverage item above,
  plus the slow regen end-to-end item. Owners: slip builder and
  booking lane, QA lane, regen and arbiter lane.
- The main 01:00 booker, `files/book_main_slips.py`, has no suite
  gate wired yet. This branch gates the early booker, which is
  the path that failed. The serial gate should wire the same
  record check into the main booker and the delivery guard
  before claiming the whole pipeline stops on red. Until then,
  the main pipeline stop still depends on the operator and the
  checklist, which is exactly the weakness named above.
- Live sync and merge are coordinator steps. This branch is not
  merged, not live and not proven on a real board. The 01:00 run
  only benefits once the coordinator merges it, syncs live and
  the run folder, and the suite record step runs before booking.
