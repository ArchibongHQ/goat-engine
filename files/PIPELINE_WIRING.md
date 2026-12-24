# Pipeline wiring — GOAT Neural Engine, step 6 (INTEGRATION, 2 Dec 2026)

Extends NE5's `pipeline_wiring_fix.md` (which diagnosed the null
`verifier_exit` / `verifier_result` on the 2 Dec run and fixed the
checklist invocation). This version is the complete step-6 order for the
integrated engine: story engine → consensus → slip-build → Goal Verifier
→ promotion → report → book → checklist, plus the st-shadow `"live"`
acceptance. **Staging only — no cron, plan or live pipeline file has
been edited.** The coordinator applies §3 by editing the live crons and
plan §16.

## 1. Step-6 order (04:15 pipeline, run from the run folder)

`<date>` is the run date (`2026-12-02`); `<run-dir>` is the dated run
folder; `<pipeline-dir>` is the pipeline files dir. Full order:
acquire → enrich → AI Mode backfill → analyse (merge) → **§1a story → §1b consensus →
slip-build → §1c Goal Verifier → §1d promotion → §1e report → §1f book
→ §1g checklist**. The slip-build and promotion steps were added by the
2 Dec 2026 review (M4, B1); the report and book steps were missing from
this section and are now stated (B1).

### 1a. Story engine — `run_board` (new step, first)

AI Mode backfill stage (Peter policy 24 Dec 2026, before analysis):
after acquisition and enrichment, fill only gaps Sportradar, gismo or
SportyBet does not supply. Expected goals is queued for both teams on
every daily fixture where structured expected goals are absent.
Missing or thin recent-results stats, referee and injuries are queued
the same way. No query cap and no fixed budget cap. The queue is sized
from actual gaps, prioritised by future kickoff, market count and
severity, and resumable from cache. One browser page answers many
queries in sequence. Cloud workers run parallel same-page batches. A
captcha blocks that route only and the queue switches route where a
lawful route exists. Provenance stays in cache and audit metadata.
Downstream fields are source-neutral and used with no confidence
penalty. The stage writes events_backfilled.json plus a census naming
gap, queried, answered, parsed, accepted, joined and consumed by
field. One apply path only: google_ai_mode.apply_backfill_to_events
is the sole event writer; Lane B queue/parser and Lane C gap and
truth modules are libraries it calls. One scheduler only:
aimode_backfill_schedule.run_backfill executes every ask queue.
Cached cloud evidence (--evidence-dir, cloud-*.json) enters through
the same Lane H validator and Lane C truth gate as live answers;
generic source pages, identity flags, duplicate conflicts and
profile summaries without rows quarantine by name and never
consume. Landed fields merge gap-only into the full events.json so
batch drivers and the Arbiter bucket read the same backfill story
reads from the slim file. Remaining queue is named resumable
state, not a reason to discard filled data.

```bash
python3 <pipeline-dir>/slim_events.py --backfill events.json events_backfill_input.json
python3 <pipeline-dir>/google_ai_mode.py --run-dir <run-dir> --date <date> --mode backfill --events events_backfill_input.json --events-out events_backfilled.json --evidence-dir <evidence-dir>
python3 <pipeline-dir>/slim_events.py events_backfilled.json events_story.json
python3 <pipeline-dir>/pipeline_health.py preflight-story --run-dir <run-dir> --events-story events_story.json
python3 <pipeline-dir>/one_engine.py events_story.json \
    --football-data football_data.json \
    --last5 last5.json \
    --enrichment enrichment_v2.json \
    --out <run-dir> --date <date> --live
```

P0, 20 Dec 2026: the story stage was killed by the kernel (rc 137)
loading the full events.json. It now loads events_story.json, the
projection of the keys the story code reads. The preflight fails by
name (events_story_missing or events_story_too_large) if the slim file
is absent or passes 400 MB. No fallback to events.json. No sharding
until that gate trips. The slim print line records both sizes, so each
run proves the saving.

Writes `story_picks_<date>.json` into the run folder. The story run
produces `story_verdicts.json` in **live** mode (`"mode": "live"`); the
2 Dec run folder currently holds a **shadow**-mode copy, which the
integrated st-shadow item now accepts (see §2) but which is not the live
second engine. The Goal Verifier reads the story verdicts file; a
missing file disables the story clause (C1 falls back to unverifiable,
never a block).

### 1b. Consensus — `build_consensus.py` (new step)

```bash
python3 <pipeline-dir>/build_consensus.py --run-dir <run-dir> --date <date>
```

Generalised from NE3's `build_consensus_2dec.py`. Builds
`consensus_<date>.json` from the run's own Bookie NG 1X2
(`events.json`, market id `"1"`) + MSport 1X2
(`msport_comparison.json`, `msport_1x2`): proportional de-vig per book,
median fair probs (mean of 2), `min_books` 2. On 2 Dec: 168 fixtures
built, 16 skipped (< 2 books — including 4 of the 5 `11111111`
phantoms). **If consensus cannot be built, S6 stays disabled-safe
(never a block) and the fact is logged**; the Goal Verifier still runs
clauses (A)/(B) without it. `msport_comparison.json` is produced by
`msport.py` (match/detail GET first, POST fallback — run as
`python3 <run-dir>/msport.py > <run-dir>/msport_main.log 2>&1` before
this step, and verify the log ends `DONE msport: N/M priced`). If the
file is `{}` the capture never ran — re-run it; never hand-create `{}`
as a placeholder (6–8 Dec 2026: placeholder files sailed silently
through consensus with 0 fixtures and froze the F8 trial corpus). A
POST 403 (bizCode 19003, since 1 Dec 2026) alone is not a capture
failure — GET is the live route. Honest limits (NE3): 2 books only;
Bookie's own price is in the consensus, which halves detectable
edges; sister countries excluded.

### Slip-build — `build_report.py --slips-only` (new step, between §1b and §1c)

```bash
python3 <pipeline-dir>/build_report.py --slips-only
```

Run from the run folder (cwd = `<run-dir>`), after analyse (the merge)
and before the Goal Verifier. Rebuilds `slips.json` from the new builder
on the analysed verdicts and exits without rendering the report. The
verifier reads `slips.json`, and without this step it would consume the
morning's 22-category file — the retired structure, with fixtures that
have since kicked off (M4). One `slips.json`, built once, used by
verify, report, book, and checklist alike. NOTE the ordering
consequence: at this point the verdicts carry no `goal_verifier` blocks
yet, so the builder's eligibility fails closed (`no_goal_verifier` →
ineligible) and this `slips.json` is structurally correct but EMPTY.
That is still the fix — the verifier tolerates empty slips (only empty
verdicts WITHHOLD) and no longer consumes stale morning slips. The
report step (§1e) then rebuilds `slips.json` from the PROMOTED board
(with blocks), and that is the file book and checklist consume.
`book_slips_api.py` reads `slips.json` directly — it never rebuilds slips
from verdicts — so the booker books exactly the verified board the
report step built (D-77: the old `book_main_slips.py` rebuilt slips
from verdicts and is no longer the booker). (The regen driver does the same
step in-process via `build_slips_file`, which runs
`build_report.py --slips-only` with cwd = run-dir after its post-merge
gate.) `_apply_repairs` rewrites `combined_score` on swapped legs, so
the §1e report rebuild is what fixes the final leg details — the
pre-verify build and the post-promotion build can differ in ranking.

### 1c. Engine self-check (Phase 5 — the Goal Verifier folded into the engine; before the checklist)

```bash
python3 <pipeline-dir>/engine_selfcheck.py --date <date> --run-dir <run-dir> \
    --verdicts verdicts.json --slips slips.json \
    --events events.json --enrichment enrichment_v2.json \
    --story-verdicts story_verdicts.json \
    --consensus consensus_<date>.json \
    --out-dir <run-dir> --promote
```

Writes into the run folder: `engine_selfcheck_result_<date>.json` (the verdict
file the checklist reads: `verdict`, `exit_code`, `scope: "all"`,
`coverage`, `summary`, `legs`, `swap_log`, `swapped_verdicts`,
`swapped_slips`; `verifier_result_<date>.json` is still written as an
identical compat copy), `verifier_swaps_<date>.json` (swap + label records),
`swapped_verdicts_<date>.json` / `swapped_slips_<date>.json` (the board
with swaps applied — the board to book from). Exit codes: 0 = PASS /
PASS_WITH_SWAPS / PASS_LABELLED (board may book); 1 = WITHHELD on an
unwritable/unreadable verdict (do not book); 2 = WITHHELD on
ENGINE_MISMATCH — disagreement share above the 25% block bar — or
usage / unreadable inputs (also WITHHELD). Phase 5: blocking is
always on (the old `--blocking` opt-in is gone); a board that
disagrees on more than a quarter of its legs is withheld, not
shipped labelled. The early pass writes the same files with the
`early_` prefix (`early_engine_selfcheck_result_<date>.json`).

**The swapped board reaches the delivered board only through §1d
promotion.** Without `--promote` the verifier writes side files only
and no downstream consumer ever sees the swaps or the
`goal_verifier` blocks — the report and both bookers read
`verdicts.json` / `slips.json` (B1, review 2 Dec 2026). The `--promote`
flag on the command above is what promotes them.

The engine self-check runs P1 (`validate_board.py`) first and re-runs it
over the swapped board; both runs are logged in its stdout. On 2 Dec
both P1 runs exit 1 with the same 5 findings — the 5 `11111111`
phantom fixtures (R11), pre-existing board defects, not verifier
findings. The P1 re-run found nothing new (0 reverted swaps).

The engine self-check CLI (`goat_verify`) is the operator path for the same run:
`goat_verify --date <date> --run-dir <run-dir> --stage p1p2 --scope all
--verifier-dir <pipeline-dir> --agent-dir <pipeline-dir>
--verifier-params <pipeline-dir>/verifier_params.json --dry-run` for a
dry run; without `--dry-run` it runs the gate, adjudicates, signs off
and writes `goat_verify_run_<date>.json` + the verifier result file.
**The CLI never writes `checklist.json`** (single-writer rule, §4).

### 1d. Promotion — `--promote` on the §1c command (new step, between §1c and the report/book steps)

The `--promote` flag is on the §1c command above (and on the regen
driver's verify step): after a PASSING run only (exit 0 / PASS-family
verdict — never WITHHELD), the engine self-check backs up `verdicts.json` /
`slips.json` to `verdicts.json.pre-verifier-<date>.bak` /
`slips.json.pre-verifier-<date>.bak`, then copies
`swapped_verdicts_<date>.json` over `verdicts.json` and
`swapped_slips_<date>.json` over `slips.json` (both files staged first,
then replaced, so a failure can never half-promote the board; an
existing backup is kept — it is the true pre-verifier original). On any
other outcome promotion refuses, exits non-zero, and copies nothing.
SHAPE RULE: `swapped_verdicts_<date>.json` is a bare list while
`verdicts.json` is an envelope dict, so promotion does NOT copy it
verbatim — it writes the swapped list into the envelope (scalar meta
keys kept, stale board-list keys dropped), or every consumer that
reads `verdicts.json` as an envelope (`write_pool_lists`,
`build_report`, the booker) breaks. Found by the NE15 end-to-end
smoke test, 2 Dec 2026.
`promote_swapped_board(run_dir, date)` is the function (importable for
tests and for the CLI); `--promote` is the CLI flag. This also unblocks
NE14's `write_pool_lists` gate: `verdicts.json` carries
`goal_verifier` blocks after promotion, so the pool lists resolve and
the report dashboard's Strongest 5 table builds from them.

### 1e. Report — `build_report.py` (existing step, now stated)

```bash
python3 <pipeline-dir>/build_report.py
```

Run from the run folder (cwd = `<run-dir>`). Renders `report.html`
from the PROMOTED `verdicts.json` (with the swaps and the
`goal_verifier` blocks) and rebuilds `slips.json` from the promoted
board — that is the `slips.json` book and checklist consume (the
pre-verify build in the slip-build step was empty by design; see the
slip-build section). The landing checklist Step 3 must copy the merged
`build_report.py` AND `slips_config.json` into the run folder — the
report step runs `python3 build_report.py` with cwd = run-dir (B6).

### 1f. Book — `book_slips_api.py` (the pipeline booker; D-77)

```bash
python3 <pipeline-dir>/book_slips_api.py --run-dir <run-dir> --book
```

Books the approved slip structure from the promoted verdicts.
`book_slips_api.py` reads `slips.json` directly — it never rebuilds
slips from verdicts — so it books exactly the verified board the
report step built. It binds each leg by the marketId from the slip
(plus specifier + outcomeId as cross-checks), journals each code
immediately, reload-verifies every code by share-read, and never
re-books a journaled slip. (F-251, 10 Dec 2026: the pipeline booker is
`book_slips_api.py`, not `book_main_slips.py` — the legacy booker
recorded booked legs without bound ids and keyed its journal by
internal names, so book-verify failed on its entries; the legacy
booker now records bound ids and journals by display name.) The old
booker `book_main_slips.py` is a gated fallback only: it refuses to
book unless invoked with an explicit `--fallback` flag (D-77), so it
can never be used as the booker by mistake again. (The regen driver runs the same script with
`--journal <regen-dir>/booking_<date>_regen_journal.json --out-dir
<regen-dir>` and `--dry-run` unless `--book` is passed.)

### 1g. Checklist (existing step, one flag added)

```bash
python3 <pipeline-dir>/run_checklist.py <run-dir> \
    --verdicts verdicts.json --slips slips.json \
    --booking booking_<date>.json --codes codes.json \
    --verifier verifier_result_<date>.json --final
```

Only `--verifier verifier_result_<date>.json` is new. `run_checklist.py`
(invoked with `--verifier`) is the **only** writer of `verifier_exit` /
`verifier_result` / `an-verifier` in `checklist.json`. In `--final` mode
a missing `--verifier` FAILs `an-verifier` (M2, review 2 Dec 2026):
null verifier fields are a wiring failure, never a pass.

## 2. st-shadow accepts `"live"` (NE2 landing note, integrated)

The st-shadow checklist item used to FAIL unless
`story_verdicts.json` had `"mode": "shadow"`. It now accepts `"shadow"`
**or** `"live"` (Peter approved the story engine live 2 Dec 2026
~07:39 WAT); any other mode still FAILs. Proof (2 Dec, scratch copy):
`st-shadow PASS — 184 story verdicts, mode=live, benchmark code-free`.

## 3. Where to apply it

| Place | Change |
|---|---|
| 04:15 cron (main run, step 6) | Insert §1a → §1b → slip-build → §1c (+ `--promote`) → §1e → §1f in order before the checklist call (§1g); add `--verifier verifier_result_<date>.json` to the checklist call. Promotion (§1d) is the `--promote` flag on the §1c command, not a separate cron line. |
| Early-pass cron (00:00–06:00 fixtures) | Same steps, with the early-pass run folder and its own `verifier_result_<date>.json`. |
| Close-out re-run | Same steps. |
| Plan §16 | Replace the step-6 commands with §1a–§1g, and note that `verifier_exit` / `verifier_result` in `checklist.json` must be non-null on every run; a null is a wiring failure, not a pass. |

## 4. Single-writer rule (checklist)

`run_checklist.py --verifier` is the only writer of `verifier_exit`,
`verifier_result` and the `an-verifier` item. NE8's `goat_verify` CLI
had a `record_checklist` path that wrote those same fields; it was
removed in the integration (method + both call sites deleted; the CLI
keeps writing `goat_verify_run_<date>.json` and the verifier result
file). Pinned by `tests/test_goat_verify.py`: the CLI leaves a
pre-seeded `checklist.json` byte-identical on both PASS and WITHHELD
runs.

## 5. Proof (integrated, 2 Dec 2026, scratch only)

- **Full-board Goal Verifier run** (`~/workspace/scratch/neural-engine/integration/proof-run/`):
  PASS_LABELLED, exit 0, coverage 184/184. C1: 3 agree / 178 mismatch /
  3 unverifiable. Audit (real NE4): 143 SUPPORTED / 23 WEAKLY_SUPPORTED
  / 18 NOT_SUPPORTED. Actions: 10 SWAP (GOAL_AUDIT 6, GOAL_BOTH 1,
  GOAL_STORY 3, GOAL_S6 0), 20 KEEP_LABELLED, 154 KEEP. 1 swap reverted
  at the target-audit gate (M1, review 2 Dec 2026:
  sr:match:72221448's target audited NOT_SUPPORTED, so the swap
  reverted to KEEP_LABELLED — the pre-M1 numbers were 11 SWAP /
  19 KEEP_LABELLED; the gate revert is recorded on the leg's reason,
  not in the P1-re-run `reverted_swaps` field, which stays empty).
  S6 evaluated all 178
  MISMATCH legs (162 no_outlier, 16 no_fixture), 0 outliers found.
  Every SWAP carries `goal_verifier.swap_target_audit`
  (9 UNVERIFIABLE / 1 WEAKLY_SUPPORTED / 0 NOT_SUPPORTED — no shipped
  target audits NOT_SUPPORTED); every shipped target is at or above
  the 1.25 floor (lowest 1.35).
- **Checklist** (`~/workspace/scratch/neural-engine/integration/checklist-run/`):
  `verifier_exit: 0`, `verifier_result: PASS_LABELLED`, an-verifier PASS,
  st-shadow PASS in live mode. Overall checklist exit 1 is pre-existing
  board FAILs (slip-validate on the R11 phantoms, st-story-rules V-L1
  line steps), not verifier wiring.
- **Board** (`~/workspace/scratch/neural-engine/integration/board-proof/report.html`):
  184 fixtures rendered, 184 Goal Verifier blocks, no AGREE/MODIFY/REJECT
  labels; SWAP cards show before → after with both answers + evidence
  and the final pick's audit.

## 6. What the Goal Verifier run produces on 2 Dec (for the checklist reader)

`verifier_result_2026-12-02.json` (integrated full-board run):
PASS_LABELLED, exit 0. Coverage 184/184. C1 legs: 3 agree / 178 mismatch /
3 unverifiable (96.7% mismatch). Evidence audit: 143 SUPPORTED, 23
WEAKLY_SUPPORTED, 18 NOT_SUPPORTED, 0 UNVERIFIABLE. Actions: 10 SWAP,
20 KEEP_LABELLED, 154 KEEP. 1 swap reverted at the target-audit gate
(M1: sr:match:72221448, target audited NOT_SUPPORTED); P1 re-run over the swapped
board exit 1, same 5
findings (the R11 phantoms). 30 legs lack a
re-derived probability but were audit-judged, so the cannot-derive cap
basis is 0 unjudged legs. (NE5's stub run reported 67 swaps and 59
NOT_SUPPORTED — the stub delta is documented in INTEGRATION_REPORT.md.)

## 7. Per-run sidecar archive (D-16, 10 Dec 2026)

Every run keeps a compressed copy of its own capture, plus a hash that
proves the copy is the file that was written — one copy per run, never
overwritten by a later run:

- `files/sidecar_archive.py` — `archive_sidecar()` writes
  `<capture>_<date>_<UTC stamp>_<hash12>.json.gz` plus a `.sha256`
  file (bare hex, ORACLE's format: the hash is over the decompressed
  capture bytes, checked with `verify_sidecar()`) into
  `<run folder>/sidecar/`. It never raises; a failure is returned as
  `{"ok": False}` and logged, and the run carries on.
- Wired in at the point each capture reaches its final form:
  `sweep.py` snapshots `fixtures.json`, `acquire.py` snapshots the
  final `events.json` (at the end — stage 5c may rewrite it),
  `early_acquire.py` snapshots `early_events.json`.
- Retention: `SIDECAR_KEEP_DAYS = None` — keep indefinitely. D-16
  adopts the mechanism, not the 45-day policy: run data is kept,
  compressed, and used indefinitely by standing rule, and the gzipped
  sidecars are the compact form that bounds the disk. The 45-day rule
  is ORACLE-side only (D-09 restored ORACLE's own 2026-10-21 policy
  in `engineSeam.ts`); full raw run folders still follow the 90-day
  hosting-plan rule. Tests: `files/tests/test_sidecar_archive.py`.
