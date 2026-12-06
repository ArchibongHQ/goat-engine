# NE15 landing merge — MERGE REPORT

**Date:** 2 Dec 2026 (WAT). **Agent:** NE15 (landing-merge).
**Staging dir (this tree):** `~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne15-landing-merge/`
**Scratch (TMPDIR):** `~/workspace/scratch/neural-engine/ne15-landing-merge/`

**Inputs (read-only, untouched):**
- Integrated tree: `~/workspace/daily-runs/2026-12-02/builds/neural-engine/integrated/`
- NE14 staging: `~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne14-slip-structure/`
- NE11 plan: `~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne11-slip-config/REGENERATION_PLAN.md`
- Live pipeline dir: `~/workspace/goals/daily-oracle-report-pipeline/files/` (reference only — **not edited**)

**What this tree is:** the FINAL landing set. Everything is the integrated
tree as-is, except the files below (round 1: three merges + two straight
NE14 copies; round 2: the review follow-up fixes B1–B6, M1–M4, m1/m3/m4/
m5/m7) and the reconciled `tests/` (one retirement + NE14 files + round-2
test files). Verified by `diff -rq -x __pycache__ -x tmp` against the
integrated tree: 11 files differ (`PIPELINE_WIRING.md`, `build_report.py`,
`goal_verifier.py`, `goat_verifier_swap.py`, `plan_patch_to_apply.md`,
`run-folder/book_main_slips.py`, `run-folder/merge_main.py`,
`run-folder/regenerate_board.py`, `run_checklist.py`, `slip_builder.py`,
`slips_config.json`), `tests/test_slip_config.py` is absent, and the
additions are the NE14 test files + `tests/test_goal_verifier_promote.py`
+ `tests/test_regen_e2e.py` (plus this report); `tests/test_goal_verifier_ne5.py`,
`tests/test_ne3_p8_live.py`, `tests/test_p8.py` and `tests/test_run_checklist.py`
differ (round-2 pins/fixes). No booking, no codes, no Telegram, no
cron/plan/live-file edits. The full test suite was **not** run here (the
coordinator re-runs it on the final landing set after this work,
serialized — only the targeted suites below were run).

## 1. Per-file merge summary

### 1a. `build_report.py` — base: INTEGRATED; port: NE14 fail-safe only

- **Kept from integrated:** the whole NE10 Goal Verifier renderer
  (`render_goal_verifier`, `_gv_prob`, `_gv_pts`, `_gv_pick`, `_gv_text`,
  the `.verifier` CSS, and the `body += render_goal_verifier(v)` call).
  Landing NE14's copy as-is would have removed the verifier blocks.
- **Ported from NE14** (exact logic, comments adapted): the Strongest-5
  `_dash_key` fallback — if the pool lists do not resolve, fall back to
  the top-5 SELECTION verdicts by combined score instead of crashing.
- **NE15 addition:** the fallback is now *labelled in the rendered board*.
  NE14's comment said the fallback "is labelled as such by the caller",
  but no label existed in NE14's file. This merge adds an `s5_fallback`
  flag and renders
  "Fallback ranking: pool lists absent — top 5 selections by combined
  score (pre-verifier ranking.)" in the Strongest 5 heading when the
  fallback fires. The smoke test (§4) asserts the label appears.
- **Diff vs integrated (2 hunks):** `@@ -1125,7 +1125,23 @@` (fail-safe
  if/else replacing the single-line pool lookup) and
  `@@ -1242,7 +1258,7 @@` (the fallback label in the Strongest 5 heading).
  Nothing else differs from the integrated file.

### 1b. `run-folder/book_main_slips.py` — base: NE14; port: NE12 specifier block + sys.path fix

- **Kept from NE14:** the `--journal` / `--out-dir` / `--regen-time` args,
  the regen journal/out-dir wiring, the `categories(vs, full, cfg,
  regen_time=None)` signature with the deduplicated-union `bookable`
  (NE14 replaces the old `slip_builder.bookable()` rule, which no longer
  exists in NE14's builder), and the Overnight-skip when its pool is empty
  (delivered code stands, no new code minted, run does not abort).
- **Ported from integrated, verbatim** (copied by script, not retyped):
  the NE12 specifier block — the `_BIND_SPEC_*` regexes plus
  `_bind_parse_specifier_line`, `_bind_entry_line`,
  `_bind_specifier_matches` (4,903 chars, inserted immediately before
  `def bind_live`), the header-docstring paragraph ("Specifier matching
  is normalised (NE12): exact equality wins; … A line never matches a
  different line."), and the `import re` the block needs (NE14 had
  dropped it). The bind call site changes from exact string equality
  (`str(m.get("specifier") or "") != str(want_spec)`) to
  `if not _bind_specifier_matches(want_spec, m, want_out):`.
- **Ported from integrated:** the sys.path poisoning fix — the tree-root
  insert (`os.path.dirname(os.path.dirname(os.path.abspath(__file__)))`)
  plus the INTEGRATION comment, placed between NE14's live-dir insert and
  its own-dir insert, so the final order is own dir, tree root, live dir.
  **Both lines are kept**, per integration report §6: once landed in the
  run folder, the parent dir holds no pipeline modules, so the live-dir
  fallback is what finds `slip_builder` there.
- **Diff check (both directions):** vs integrated, only NE14's hunks
  remain (docstring, `categories`, args, journal/out-dir, Overnight skip,
  atomic writes); vs NE14, only the NE12 + sys.path + docstring hunks.
  The NE12 block, the call site and the sys.path lines produce **zero**
  diff vs the integrated file.
- **D8 note (Goal Bounds Home/Away):** the D8 fix itself lives in
  `goat_verifier_rederive.py` (`_bind_by_name`: market_id preference +
  exact-name preference), which lands as-is from the integrated tree —
  there is no separate Goal Bounds code to port into the booker.
  `test_ne12_specifier.py`'s D8 tests target `goat_verifier_rederive`,
  not `book_main_slips`. In the booker, exact market-name equality
  already separates "Goal Bounds - Away" from "Goal Bounds - Home", and
  the ported `_bind_entry_line` Home/Away `(kind, line)` parsing is the
  NE12 block above. No D8 behaviour was left behind.

### 1c. `run-folder/regenerate_board.py` — base: NE14; rewire: integrated step-6 order

- **Kept from NE14:** `--regen-dir` / regen journal / manifest-under-regen-dir
  logic, `load_journal_strict(journal_path)`, `write_pool_lists` (called
  after verify, best-effort), the book command carrying `--journal` /
  `--out-dir` / `--regen-time`, the post-merge kickoff gate, and the
  fail-closed `verifier_completed()` check (unchanged).
- **Rewired (NE15):**
  - `STEPS` is now
    `acquire, enrich, analyse, story, consensus, verify, report, book, checklist`.
  - `analyse` stays `merge_main.py`. **Finding (verified, not assumed):**
    `merge_main.py` reads `analysis_results/batch_1..6.json` +
    `early_verdicts.json` and merges them — it does **not** run the batch
    drivers, and no batch-driver step was added. This matches NE11's
    `REGENERATION_PLAN.md` §4 exactly ("analyse (merge of the analysed
    batches via merge_main.py)"; "the analysis batches are produced by the
    batch agents and merged by merge_main.py").
  - `story` branch (new): `story_selector.py events.json --football-data
    football_data.json --last5 last5.json --enrichment enrichment_v2.json
    --out <run-dir> --date <date> --live` (PIPELINE_WIRING.md §1a; the
    task's "run_board --live" is this CLI's live entry point). A story
    failure aborts the regen (hard fail via `run_step`).
  - `consensus` branch (new): `build_consensus.py --run-dir <run-dir>
    --date <date>` (§1b). **Disabled-safe:** a non-zero exit is caught
    (the `RegenError` from `run_step`) and logged as "S6 stays
    disabled-safe; continuing without it" — it never blocks the regen.
  - `verify` branch (rewired): the default command is now
    `goal_verifier.py --date <date> --run-dir <run-dir> --verdicts
    verdicts.json --slips slips.json --events events.json --enrichment
    enrichment_v2.json --story-verdicts story_verdicts.json --consensus
    consensus_<date>.json --out-dir <run-dir>` (§1c). The old default
    (`goat_verifier.py --stage p1p2`, the merged C1 verifier) is gone;
    `--verifier-cmd` override is still honoured with the same
    `{run_dir} {verdicts} {slips} {date}` substitution. The default
    `--verifier-report` is now `verifier_result_<date>.json` (what the
    Goal Verifier writes; `verifier_completed()` passes it via its
    `exit_code == 0` arm); `--verifier-report` still overrides it.
  - `checklist` branch (new, FINAL gate after book): `run_checklist.py
    <run-dir> --verdicts verdicts.json --slips slips.json --booking
    <regen-dir>/booking_<date>.json --codes <regen-dir>/codes.json
    --verifier verifier_result_<date>.json`, plus `--final` **in --book
    mode only**. Reason: in dry-run no booking file exists yet, so the
    book items are PENDING by design, and `--final` would make a blocking
    PENDING abort the preview; without `--final` a blocking FAIL still
    aborts. In --book mode `--final` applies and a checklist failure
    (non-zero exit → `RegenError` → exit 2) aborts the regen as
    undelivered. The booking/codes paths point at the **regen** outputs,
    never the morning run's files; the checklist itself still writes
    `checklist.json`/`checklist.html` into the run folder, consistent
    with the regen overwriting the run folder's board files (NE11 §8).
  - Module docstring updated to the new order; the stale "patched NE11
    one" report-branch comment now says "merged NE15 one".
- **Diff vs NE14 (8 hunks):** `@@ -11,11 +11,22 @@` (docstring,
  new order + analyse finding), `@@ -44,11 +55,16 @@` (verifier +
  checklist doc), `@@ -77,9 +93,12 @@` (STEPS),
  `@@ -252,10 +271,20 @@` (`default_verifier_cmd`),
  `@@ -289,13 +318,19 @@` (`--verifier-report` default),
  `@@ -349,17 +384,48 @@` (verifier_report resolution + story/consensus
  branches + verify branch), `@@ -369,6 +435,30 @@` (checklist branch),
  `@@ -384,10 +474,10 @@` (report-branch comment).
  No `goat_verifier.py` / `p1p2` / `verify_board_report.json` code
  reference remains (one historical mention stays in
  `verifier_completed()`'s docstring, explaining why freshness is
  checked: the 2 Dec board's own `verify_board_report.json` says
  METHOD_DISAGREEMENT).

### 1d. Straight copies (no merge)

- `slip_builder.py` = NE14's version (804 lines, the 10-slip builder).
- `slips_config.json` = NE14's v2.0 (10 approved slips; dashboard key
  `strongest_table_board_key: strongest_5`).
- Everything else in this tree = the integrated tree as-is (per
  integration report §9 Steps 0–1, 3–6), excluding `__pycache__`,
  `tests/tmp/`, `golden_master/` (unchanged, already live) and
  `INTEGRATION.md` (NE8's 1 Dec staging note, already live).

## 2. Tests reconciled

- **Retired:** integrated `tests/test_slip_config.py` (NE11 22-category
  parity test — 24 tests; the 22 categories no longer exist). It is
  absent from this tree.
- **Landed:** NE14's three test files —
  `tests/test_slip_structure.py` (unchanged; needs only
  `slip_builder.py` + `slips_config.json` at the staging root),
  `tests/test_booking_driver.py` and `tests/test_regen_driver.py`
  (both gained one line: the run-folder dir added to `sys.path`, because
  in the landing layout `book_main_slips.py` / `regenerate_board.py`
  live under `run-folder/`, not the staging root).
- **`tests/test_regen_driver.py` updated for the new step list:**
  two new tests (`test_steps_are_the_integrated_step6_order`,
  `test_default_verifier_cmd_is_goal_verifier`) and the dry-run test now
  simulates the Goal Verifier writing `verifier_result_2026-12-02.json`
  (not `verify_board_report.json`) and asserts the full call order
  (`acquire, enrich, analyse, story (story engine --live), consensus,
  verify (Goal Verifier), report, book, checklist (final gate)`), that
  the story command carries `--live`, the verify command is
  `goal_verifier.py`, and the checklist command carries
  `--verifier verifier_result_2026-12-02.json` with **no** `--final` in
  dry-run.
- **Kept:** integrated `tests/test_ne12_specifier.py` — it loads
  `run-folder/book_main_slips.py` via `importlib` and is the regression
  guard for fix 1b. It passes (see §3).
- **Grep for other old-builder-API dependencies:** `grep -rn
  "slip_builder|categories(|bookable("` over the integrated `tests/`
  matched **only** `test_slip_config.py` (retired above). No other
  integrated test depends on `categories()` / `bookable()` / the old
  builder API. Note for the record: the integrated `build_report.py` and
  `book_main_slips.py` *did* call `slip_builder.bookable()` /
  `build_slips(verdicts, data, cfg)` — both call sites are the NE14
  versions in this tree (NE14's builder has no `bookable()`; its
  `build_slips()` accepts the board-lists argument and ignores it, and
  its booker builds `bookable` as the deduplicated union of slip legs),
  so no caller is left pointing at the retired API.

## 3. Targeted tests run (only these — full suite NOT run here)

Run from this staging dir with
`TMPDIR=~/workspace/scratch/neural-engine/ne15-landing-merge`:

| Suite | Tests | Result |
|---|---|---|
| `tests.test_slip_structure` (NE14) | 32 | OK |
| `tests.test_booking_driver` (NE14) | 3 | OK |
| `tests.test_regen_driver` (NE14, NE15-updated) | 8 | OK |
| `tests.test_ne12_specifier` (integrated) | 30 | OK |
| `tests.test_ne10_board_presentation` (integrated) | 13 | OK |
| `tests.test_goal_verifier_ne5` (integrated) | 73 | OK |
| `tests.test_goal_verifier_promote` (NE15, round 2) | 9 | OK |
| `tests.test_run_checklist` (integrated + round 2) | 57 | OK |
| `tests.test_ne3_p8_live` (integrated + round 2) | 14 | OK |
| `tests.test_p8` (integrated) | 61 | OK |
| `tests.test_regen_e2e` (NE15, round 2) | 2 | OK |
| `tests.test_build_report` (integrated) | 11 | OK |
| `tests.test_goat_verifier` (integrated) | 48 | OK |
| `tests.test_goat_verify` (integrated) | 10 | OK |
| `tests.test_item6_verifier` (integrated) | 16 | OK |
| `tests.test_goal_verifier_evidence` (integrated) | 22 | OK |
| **Total (targeted suites run here)** | **409** | **all OK, 0 failures (1 skipped, pre-existing)** |

Round-1 counts were 31 / 2 / 7 / 30 / 13 / 72 = 155. Round 2 adds:
+1 slip-structure (m7), +1 booking-driver (m4), +1 regen-driver (B5),
+1 ne5 (M1), +9 promote (B1, new file), +3 checklist (M2), +1 ne3-p8-live
(M3), +2 regen-e2e (GO, new file). The neighbour suites
(`test_build_report`, `test_goat_verifier`, `test_goat_verify`,
`test_item6_verifier`, `test_goal_verifier_evidence`, `test_p8`) were run
because the round-2 edits touch the modules they cover; all pass
unchanged. No test was weakened to make the merge pass — except the two
`TestFinalModeCleanBoard` tests, which the review-ordered M2 behaviour
change forces: a clean board now wires the verifier (see §7 M2). The
full-board ne5 test re-pins 11→10 swaps / 19→20 labels (M1, §7).

## 4. Smoke test (merged `build_report.py` over the board-proof verdicts)

Scratch: `~/workspace/scratch/neural-engine/ne15-landing-merge/smoke/`
(merged `build_report.py` + NE14 `slip_builder.py`/`slips_config.json` +
board-proof `verdicts.json`, `events.json`, `msport_comparison.json`,
`story_verdicts.json`) and `smoke-nopools/` (same, with only the 8
pool-list keys — `strongest_5`, `top_3_treble`, `three_odds_slip`,
`best_value_5`, `value_acca_10`, `defensible_10`, `top_best_20`,
`forty_best` — deleted from the verdicts copy; `date`/`run`/
`generated_at_utc` kept).

- **With pool lists:** exit 0, "Fixtures rendered: 184", "Slips: 10".
  `report.html` has **184** `class='verifier'` Goal Verifier blocks,
  184 "Second-engine agreement:" lines, 184 "Evidence audit:" lines,
  0 "Goal Verifier: not run" lines, 0 fallback labels, Strongest 5
  table = 5 rows. (The 2 uppercase "AGREE" hits are the flag string
  `HALF_WIN_FIELDS_DISAGREE` inside verifier evidence, not
  AGREE/MODIFY/REJECT labels; MODIFY/REJECT occur 0 times.)
- **Without pool lists:** exit 0 — **no crash**. The Strongest 5 table
  still renders 5 rows (fallback ranking), the Goal Verifier blocks
  still render 184, and the label **"Fallback ranking: pool lists
  absent" appears exactly once** in the Strongest 5 heading.

## 5. UPDATED LANDING CHECKLIST (integration report §9 Steps 0–7, corrected for NE15)

Execute in order. Source tree for every step below:

```bash
LAND=~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne15-landing-merge
LIVE=~/workspace/goals/daily-oracle-report-pipeline/files
RUN=~/workspace/daily-runs/2026-12-02
```

**Do NOT regenerate the board here** — that is the coordinator's step
after landing (into its own v2 folder with its own booking journal; the
delivered Overnight slip KWTDBC stands, not re-booked).

### Step 0 — Back up the live tree

```bash
cp -a "$LIVE" ~/workspace/daily-runs/2026-12-02/builds/neural-engine/live-backup-2026-12-02
cp -a "$RUN" ~/workspace/daily-runs/2026-12-02/builds/neural-engine/run-backup-2026-12-02
```

### Step 1 — Land the pipeline files dir (changed + new files) — from `$LAND`, not the integrated tree

```bash
cd "$LAND"
# Changed files (overwrite live copies):
for f in goat_verifier.py goat_verifier_p8.py goat_verifier_rederive.py \
    goat_verifier_swap.py run_checklist.py run_verifier_agent.sh scoring.py \
    story_selector.py validate_board.py verifier_agent.py \
    verifier_agent_audit.py verifier_params.json verify_board.py \
    fix_config.json; do
  cp -a "$f" "$LIVE/$f"
done
# New files (build_report.py and slip_builder.py here are the NE15-merged /
# NE14 versions — do NOT take them from the integrated tree):
for f in analyse_batch4.py analyze_batch6.py build_batch5.py \
    build_consensus.py build_early_analysis.py build_report.py \
    family_scores_method.md goal_verifier.py goal_verifier_evidence.py \
    goal_verifier_story.py goat_merge.py goat_pricing.py goat_scoring.py \
    goat_verify goat_verify_reader.py ne2_packet_adapter.py \
    neural_run_log.py scoring_ne9.patch slip_builder.py story_params.json \
    verifier_comparison.py PIPELINE_WIRING.md; do
  cp -a "$f" "$LIVE/$f"
done
chmod +x "$LIVE/goat_verify" "$LIVE/run_verifier_agent.sh"
# Tests (whole tests dir content, excluding __pycache__ and tmp/):
# This lands the reconciled set: test_slip_config.py is GONE (retired) and
# NE14's test_slip_structure.py / test_booking_driver.py /
# test_regen_driver.py are IN.
rsync -a --exclude __pycache__ --exclude tmp/ tests/ "$LIVE/tests/"
# Docs for the record (coordinator-only, not pipeline code):
cp -a INTEGRATION_REPORT.md plan_patch_to_apply.md MERGE_REPORT.md "$LIVE/"
```

Notes: `build_report.py` does not exist in the live files dir today — it
lands there now (NE10's renderer + NE14's fail-safe, NE15-merged).
`slips_config.json` is **deliberately NOT in the lists above** — see
Step 2. `goat_verify` and `run_verifier_agent.sh` must be executable.
Do not copy `golden_master/` (unchanged) as part of Step 1.

### Step 2 — Replace `slips_config.json` with NE14's v2.0 (from `$LAND`)

```bash
cp -a "$LAND/slips_config.json" "$LIVE/slips_config.json"
# NOTE (NE15 correction to §9 Step 2): the slip builder needs NO separate
# copy — $LAND/slip_builder.py IS NE14's builder and Step 1 already landed
# it. Slip construction reads ONLY from slips_config.json; no 22-category
# list is hardcoded anywhere else.
```

### Step 3 — Land the run-folder scripts (into the 2 Dec run folder) — from `$LAND/run-folder/`

```bash
cp -a "$LAND/run-folder/book_main_slips.py" "$LAND/run-folder/merge_main.py" \
      "$LAND/run-folder/convert_families.py" "$LAND/run-folder/regenerate_board.py" \
      "$RUN/"
cp -a "$LAND/run-folder/acquire.diff" "$RUN/"
# B6 (review, 2 Dec 2026): the regen report step runs
# `python3 build_report.py` with cwd=$RUN, so the merged report AND the
# config it resolves AND the builder it imports must be in the run folder.
cp -a "$LAND/build_report.py" "$LAND/slips_config.json" \
      "$LAND/slip_builder.py" "$RUN/"
```

Landing notes: `book_main_slips.py` is the NE15 merge (NE14 regen wiring
+ NE12 specifier block + sys.path fix) — it keeps **both** sys.path
lines, tree-root first, live-dir as fallback (the fallback is what finds
`slip_builder` from the run folder). `regenerate_board.py` is the NE15
merge (NE14 regen wiring + integrated step-6 order: story → consensus →
slip-build → Goal Verifier (`--promote`) → report → book → checklist).
`merge_main.py`'s tree-root candidate is computed relatively (parent of
`run-folder/`); from the run folder it resolves to the run folder, which
holds no `goat_merge.py`, so it falls through to the live dir.
B6 note: the review specified copying `build_report.py` + `slips_config.json`
only — the NE15 end-to-end smoke test proved that is NOT enough:
`build_report.py` imports `slip_builder`, and with only the two files the
report step fails with `ModuleNotFoundError: No module named
'slip_builder'`. Step 3 therefore also copies `slip_builder.py` (verified
by the e2e test, §7).

### Step 4 — Apply the plan patch (m1: §14 replaced wholesale)

Apply `plan_patch_to_apply.md` (NE1's v4 changes) to
`~/workspace/your_files/daily-oracle-plan/daily-oracle-plan-final-2026-12-01.md`:
§6 rule 22 (line 95, THE change — Edge component uses the CALIBRATED
edge), §6 rule 25 (line 98, one sentence to add), §15 step (4)
(line 189, one clause to fix). **§14 is NOT confirm-only** (round-2 m1
fix — the round-1 text was wrong): plan line 177 names Best value 5 /
Value acca as live slips and both are retired under the 10-slip
structure, so `plan_patch_to_apply.md` §7 now replaces §14 wholesale
with the approved 10-slip structure (Tier 1: 3 odds; Tier 2: 100 odds;
Tier 3: 1000 odds composite; Tier 4: 40-leg lottery ticket; Tier 5: six
slips incl. 20,000 odds) and annotates the old §7 as superseded. Rules 1,
21, 18, 19, 3 are confirm-only (no wording change). Do not edit the plan
from the integrated tree — the patch file is the instruction, the plan
file is the target.

### Step 5 — Cron step-6 change (04:15 pipeline) (round-2 order)

Edit the 04:15 cron (and the early-pass + close-out crons the same way)
so step 6 runs, in order — full commands in `PIPELINE_WIRING.md` §1:

1. Story `run_board` → `story_picks_<date>.json` (`--live`).
2. `build_consensus.py` → `consensus_<date>.json` (S6 disabled-safe if
   it cannot build).
3. Slip-build: `python3 <pipeline-dir>/build_report.py --slips-only`
   (rebuild `slips.json` from the new builder on the analysed verdicts;
   M4 — the verifier must not consume the morning's 22-category file).
4. Goal Verifier (`goal_verifier.py`, `--consensus` included,
   `--promote`) → `verifier_result_<date>.json` + promoted board (B1:
   promotion is the `--promote` flag on the verifier command, not a
   separate cron line).
5. `build_report.py` → `report.html` (rebuilds `slips.json` from the
   promoted board).
6. `book_main_slips.py --book` → codes.
7. `run_checklist.py <run-dir> ... --verifier verifier_result_<date>.json --final`.

Also update plan §16 to the same seven commands (§1a–§1g), and note that
`verifier_exit` / `verifier_result` must be non-null on every run (M2: a
null is a wiring failure, never a pass).

### Step 6 — Verify after landing (before the next scheduled run)

```bash
cd "$LIVE"
TMPDIR=~/workspace/scratch/neural-engine/integration python3 tests/run_tests.py
# Expect: 1,968 tests OK. Any failure stops the rollout.
# (NE15 figure, round 2: round-1 figure 1,949 + 19 round-2 tests
# (+1 slip_structure m7, +1 booking_driver m4, +1 regen_driver B5,
# +1 ne5 M1, +9 promote B1, +3 checklist M2, +1 ne3_p8_live M3,
# +2 regen_e2e GO) = 1,968. Verified by test-loader count (collection
# only, no execution) over this tree — not a measured run. NE15 did NOT
# re-run the full suite — the coordinator re-runs it on the final
# landing set — so treat any other count as stop-and-investigate, not
# as a rounding difference.)
# Dry-run the CLI over the 2 Dec board (no writes to the live folder):
python3 goat_verify --date 2026-12-02 --run-dir "$RUN" --stage p1p2 \
  --scope all --verifier-dir "$LIVE" --agent-dir "$LIVE" \
  --verifier-params "$LIVE/verifier_params.json" --dry-run \
  --gate-timeout 900 --agent-timeout 1200 --max-fix-attempts 2 \
  --deadline 23:59 --fixed-timestamp 2026-12-02T04:30:00+01:00
```

### Step 7 — Regenerate the 2 Dec board (coordinator's step, not this landing)

Regenerate into its own v2 folder with its own booking journal,
fixtures still to play only; the delivered Overnight slip KWTDBC stands,
not re-booked. Use the landed `run-folder/regenerate_board.py` from
`$RUN` (the NE15 merge): it runs acquire → enrich → analyse (merge,
post-merge gate) → slip-build (`build_report.py --slips-only`, M4) →
story (`--live`) → consensus (disabled-safe) → Goal Verifier
(`goal_verifier.py --promote`, result `verifier_result_<date>.json`,
board promoted into `verdicts.json`/`slips.json`, B1) → report → book →
checklist (final gate; `--final` only in `--book` mode — dry-run runs
the checklist without `--final` so the PENDING book items do not abort
the preview). Then deliver. (Peter's separate order, 2 Dec ~09:20
WAT: once the new board is delivered, draft a plan — subject to his
approval — for hosting G.O.A.T. on his private GitHub; the live
deployment stays exactly as it is here.)

## 6. Caveats / open items for the coordinator

- The full suite was not run by NE15 (per task: the coordinator re-runs
  it on the final landing set). The Step 6 figure 1,968 is a loader
  count (§5 Step 6), not a measured run.
- The `__pycache__` dirs created in this tree by the targeted test runs
  were removed before handoff; `tests/run_tests.py` will recreate them
  under the live dir (rsync excludes them at Step 1).
- Promotion (B1) replaces the old handoff: the Goal Verifier's swapped
  board now reaches `verdicts.json` / `slips.json` via `--promote`
  (PASS-only, envelope-preserving — see §7), and the regen driver's
  `write_pool_lists` step reads the PROMOTED `verdicts.json` after
  verify. The pre-verifier originals are kept as
  `verdicts.json.pre-verifier-<date>.bak` /
  `slips.json.pre-verifier-<date>.bak`.
- In dry-run the regen checklist runs without `--final` by design (§1c);
  if the coordinator wants the dry-run checklist to be strict, that is a
  behaviour decision to take to Peter, not a merge fix.
- m2 (exposure 6, not 5) and m6 (long-odds clause-C observation) need NO
  code change (per the review) — left as-is; the coordinator decides m2
  with Peter.
- The `tests/test_ne3_p8_live.py` module docstring still says the floor
  fixture's DC 1X "@1.23 clears the score margin (+5.4 pts)" — that is
  the same stale pre-v4 number corrected at `tests/test_p8.py:910` (M3);
  the review scoped the correction to test_p8.py:910 only, so the ne3
  docstring line was left untouched. A one-line doc fix at the
  coordinator's discretion.

## 7. Round 2 — review follow-up (B1–B6, M1–M4, m1/m3/m4/m5/m7)

Source: `~/workspace/daily-runs/2026-12-02/builds/neural-engine/review/REVIEW.md`
(NO-GO as-is; it confirmed R1/R2/R3 and found the items below). All folded
into this same staging tree. GO condition met: B1–B6 + M1–M4 fixed, plus the
end-to-end smoke test below. New 2 Dec board numbers: **10 swaps / 20
KEEP_LABELLED** (was 11 / 19); the full-board re-run is re-done by the
coordinator after landing.

### 7a. Per-file changes (round 2)

- **`goal_verifier.py`** — M1: the target re-audit now GATES the swap.
  In the SWAP branch the target is audited FIRST; on NOT_SUPPORTED the leg
  reverts to KEEP_LABELLED on the same label path as a failed clause (B)/(C)
  (reason `GOAL_TARGET_AUDIT: ... — swap reverted, leg kept with flag`; the
  NOT_SUPPORTED audit stays on the block as evidence). UNVERIFIABLE targets
  still ship. m7: the block now stores `trigger` explicitly. B1:
  `promote_swapped_board(run_dir, date)` + `--promote` CLI flag (PASS-family
  + exit 0 only; WITHHELD refuses with no copy; backups
  `*.pre-verifier-<date>.bak`, existing backup kept; both files staged, then
  replaced; promotion failure exits 2). `__all__`, usage string and module
  docstring updated (read-only claim now excepts `--promote`).
- **`run_checklist.py`** — M2: in `--final` mode a missing `--verifier`
  FAILs `an-verifier` (blocking, preserved against the OD9/OD10 override);
  without `--final` it stays N/A. Docstring updated.
- **`goat_verifier_swap.py`** — M3: the floor check moved BEFORE the margin
  filter and applies unconditionally (`if odds < floor: record + continue`),
  regardless of `require_improvement`; `route` is `"none"` when the
  candidate clears neither margin. Floor-report docstring + margin comment
  corrected.
- **`run-folder/regenerate_board.py`** — B5: `sys.path` now own dir, tree-root
  candidate, live files dir (mirrors `book_main_slips.py`; all three lines
  kept). M4: new `build_slips_file()` (runs `build_report.py --slips-only`
  with cwd=run-dir) called after the post-merge gate, before verify — one
  `slips.json`, built once. Verify default now includes `--promote`.
  Module docstring pipeline order updated (slip-build + promotion); the
  checklist comment now cites §1g.
- **`run-folder/merge_main.py`** — m3: the NE6 staging-dir fallback removed
  (+ stale "until the landing" comment).
- **`run-folder/book_main_slips.py`** — m4: new `_load_early_codes()`
  helper (missing file = no early codes) at both load sites; the FATAL for
  a never_rebook slip WITH legs needing its standing code is unchanged.
- **`slip_builder.py`** — m7: `_trigger_of` prefers the explicit `trigger`
  field, falling back to the reason-prefix parse for legacy blocks.
- **`build_report.py`** — M4: new `--slips-only` flag on `main()` (rebuild
  `slips.json`, skip the report render) for the daily-cron slip-build step.
  m5: NO change — the round-1 fail-safe already guards `_dash_key is None`
  / key-absent (`if _dash_key and _dash_key in verdicts_data:`); covered by
  the e2e m5 case (§7c).
- **`plan_patch_to_apply.md`** — m1: §7 rewritten as a wholesale §14
  replacement per the approved 10-slip structure, annotated SUPERSEDED;
  the "Lines NOT changed" entry for §14 corrected. The plan itself NOT
  edited.
- **`PIPELINE_WIRING.md`** — §1 rewritten: §1a story → §1b consensus →
  slip-build (new, between §1b and §1c) → §1c Goal Verifier (`--promote`)
  → §1d promotion (new) → §1e report (new) → §1f book (new) → §1g
  checklist (was §1d). §3 cron table, §5 proof numbers and §6 board
  numbers updated to 10 swaps / 20 labels (with the gate-revert note).
- **Tests** — M1: new `TestSwapTargetAuditGate` (real 72221448 records,
  1-fixture run dir; pins the revert) + full-board re-pin 11→10 / 19→20
  (+ the 72221448 leg assertion and the "no shipped swap audits
  NOT_SUPPORTED" invariant). M2: new `TestMissingVerifierFinal` (3 tests);
  `TestFinalModeCleanBoard` now wires a PASS-family verifier file (the
  review-ordered behaviour change — see §7d). M3: new
  `test_score_route_floor_with_require_improvement_false` in
  `TestFloorBothRoutes` (score-route 1.20/1.23 blocked, 1.25 admitted;
  neither-margin 1.20 blocked with route `"none"`) + the stale comment at
  `tests/test_p8.py:910` corrected (it claimed the score margin was cleared
  at +5.4 pts; the assertion pins −2.7 / p_mm route). B5: new
  `test_driver_imports_from_run_folder_layout` (black-box subprocess import
  with a faked HOME live dir) + `--promote` asserted in
  `test_default_verifier_cmd_is_goal_verifier` + the dry-run step list now
  includes the M4 slips step. B1: new `tests/test_goal_verifier_promote.py`
  (9 tests: pass promotes + backs up, PASS-family variants, second promote
  keeps the original backup, WITHHELD/missing-files/missing-result refuse
  with no copy, CLI promote/refuse/no-promote). m4: new
  `test_book_without_early_codes_file`. m7: new
  `test_trigger_field_preferred_over_reason_text`.

### 7b. Findings from the round-2 work (both caught by the e2e smoke test)

1. **Promotion shape bug (fixed):** the review specified copying the swapped
   files over `verdicts.json` / `slips.json` verbatim — but
   `swapped_verdicts_<date>.json` is a BARE LIST while `verdicts.json` is an
   envelope dict, so the verbatim copy crashed `write_pool_lists`
   (`'list' object has no attribute 'get'`) and would have broken
   `build_report` and the booker the same way. `promote_swapped_board` now
   writes the swapped list INTO the envelope (scalar meta keys kept, stale
   board-list keys dropped, `swapped_slips` envelope copied verbatim).
   Pinned by `test_pass_promotes_and_backs_up` (envelope shape asserted).
   Documented in `PIPELINE_WIRING.md` §1d.
2. **B6 as specified is insufficient (fixed in the checklist):** copying only
   `build_report.py` + `slips_config.json` into the run folder leaves the
   report step failing with `ModuleNotFoundError: No module named
   'slip_builder'` (`build_report.py` imports it from its own dir). Step 3
   therefore also copies `slip_builder.py` (§5 Step 3).

### 7c. End-to-end smoke test (GO condition)

File: `tests/test_regen_e2e.py` (2 tests, 49s). Scratch run dir seeded from
`~/workspace/scratch/neural-engine/integration/proof-run/` (morning board,
184 verdicts, 0 GV blocks) + merged `build_report.py` / `slips_config.json` /
`slip_builder.py` (B6 layout); the merged driver dry-run with
acquire/enrich/analyse/story/consensus faked and slips/verify/report/book/
checklist executed for real; `LIVE_FILES` patched to this staging root;
`--regen-time 2026-12-02 08:47:00+01:00`, `--skip-suite-check`.

- **Result: PASS.** Driver imports from the run-folder layout; step order
  acquire → enrich → analyse → slips → story → consensus → verify → report
  → book → checklist; verify ran `goal_verifier.py --promote` (PASS_LABELLED,
  178 legs: 9 agree / 159 mismatch / 10 unverifiable, **10 swaps / 20 labels
  / 148 keep**); promoted `verdicts.json` carries **178 GV blocks**
  (72221448 KEEP_LABELLED); backups written; pool lists present;
  `report.html` renders **178 GV blocks**, 0 fallback labels; `slips.json`
  rebuilt from the promoted board (9 slips — Overnight has no legs, as in
  the booker dry-run); `checklist.json` records **`verifier_exit: 0`,
  `verifier_result: PASS_LABELLED`**.
- **Expected abort:** the driver exits **SystemExit(2) at the checklist
  step** — the 2 Dec board carries pre-existing blocking FAILs (R11 phantoms
  in slip-validate, st-story-rules V-L1 line steps; `PIPELINE_WIRING.md` §5),
  so the checklist exits 1 and the regen aborts as undelivered. That is the
  pre-existing board state, not verifier wiring: the verifier fields ARE
  recorded (see above).
- **m5 case:** config stripped of the dashboard key + verdicts stripped of
  all pool keys → `build_report.py` exit 0, **fallback label appears exactly
  once**. (Round-1 smoke result stands: with pool lists, 184 GV blocks, 0
  fallback labels.)

### 7d. Test updates forced by review-ordered behaviour changes

- `TestFinalModeCleanBoard` (2 tests): M2 makes `--final` + no `--verifier`
  exit 1, so a "clean board" fixture must now wire the verifier. The class
  writes a PASS-family `verifier_result_2026-12-02.json` and appends
  `--verifier` to every check; the missing-verifier behaviour is pinned by
  the new `TestMissingVerifierFinal` (fail in `--final`, N/A without it,
  pass when wired). This preserves the tests' intent (a clean board passes
  `--final`) under the new rule — it is not a weakening.
- `TestFullBoardDec2` (1 test): re-pinned 11→10 swaps / 19→20 labels,
  GOAL_STORY 4→3, 1 gate revert (M1). No other assertion changed.
