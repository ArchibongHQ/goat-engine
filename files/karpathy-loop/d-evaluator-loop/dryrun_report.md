# Slice D — Evaluator Isolation + Inner-Loop Dry Run (Phase 1, Step 6)

**Date:** 3 Dec 2026 (WAT). **Owner:** Slice D. **Staging (only writes here):**
`~/workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/`
**Decisions implemented:** D1, D2, D8, D9, D16 (all APPROVED by Peter 3 Dec ~09:29 WAT).
**Plan:** Karpathy Loop Implementation Plan §1, §2, §4, §7, §8.7 (read first, in full).

## What was built

| Artefact | Path (staging) | What it is |
|---|---|---|
| program.md equivalent (D1) | `program.md` | Plan §1 objective + standing rules R1–R12 + metric/gate + editable surface + protocol + D16. Human-edited only; loop read-only. |
| Evaluator pin (D8) | `evaluator_pin.json` | `evaluator-v1.0.0-2026-12-03`: sha256 of all 11 scoring/verifier components, gate (minN 300, bootstrap 1,000 resamples, seed 7), DB sha256 + reconciliation, retrospective-halves fork. |
| Frozen evaluator | `evaluator.py` | Vendored oracle_panel arithmetic (log-loss clamp 1e-9, Brier, edges). Reads ONLY the DB (read-only URI) when present; snapshot fallback until then. Never writes to the DB or live files. |
| Scored-picks snapshot | `scored_picks_snapshot.json` | Pre-DB staging extract (253 picks, provenance sha256 of canonical sources). Superseded by the DB; kept for audit. |
| Pinned baseline | `baseline.json` | Held-out baseline + full scoreboard (below). |
| Inner loop (D9) | `run_experiment.py`, `maker_worker.py`, `checker.py`, `transforms.py` | Maker (proposes, scores via evaluator, subprocess + 30-min budget) vs checker (independent re-run, CONFIRM/DISPUTE). Allow-listed transforms only; evaluator-touch guard; plain-English log. |
| Experiment log (D16) | `experiment_log.jsonl`, `experiment_log.md` | 25 entries, every one in plain English with before/after numbers. |
| Decision self-test | `test_decide.py` | All 5 decision branches pass (incl. KEEP — PROVISIONAL and HELD — unexplained, which no real experiment exercised). |
| Dry-run specs | `specs/` + `run_dryrun.py` | 20 experiments + 5 machinery tests, reproducible with one command. |
| Full-suite run | `full_suite_run1.log` | The single serialised full-suite run (see below). |

## Evaluator version

**`evaluator-v1.0.0-2026-12-03`**, recorded in every experiment-log entry.
Components hashed (live pipeline files, read-only): oracle_panel.py,
panel.py, calibration_gate.py, calibration_diagnostics.py, clv.py,
closing_odds.py, backtest_harness.py, scoring.py, goat_scoring.py,
goal_verifier.py, learning_health_check.py (full hashes in `evaluator_pin.json`).
DB: `goat_history.db`, schema v1 (Slice C), 171,077,632 bytes,
sha256 `7b6f15028ee4ce871aeed53bd93c5f850dfba3b3d96743d1ce1fe3ee25dbb0f6` (re-pinned after Slice C finished loading; first hash b9407fe8… was superseded while loading continued — scored-picks baseline unaffected, re-verified identical).

## Pinned baseline (held-out = 2026-12-02, current engine)

Reproduced **exactly** from the DB (delivered grades), matching
`calibration_tracker.json` 2 Dec `brier_primary` to 6 decimals:

| Metric | Model | Market (raw implied 1/odds) |
|---|---|---|
| **Log-loss (primary gate)** | **0.595985** | 0.598242 (skill +0.002257) |
| Brier | 0.199919 | 0.196696 (skill −0.016388 — model WORSE on Brier) |
| Claimed edge | +1.46% | — |
| Realised edge | −8.49% (SE 4.47 pp) | edge gap −9.95 pp |
| Hit rate | 70.8% (68 W / 28 L, n=96 decisive) | — |
| CLV (tracker-published) | mean log +1.80%, n=28/125, coverage 22.4% | sharp (Pinnacle) −4.79%, n=7 |
| ROI | −8.7% (not comparable: 97/125 picks <1.30, 26 halves ungradeable) | — |

Held-out n=96 decisive (124 picks: 68 W, 28 L, 2 push excluded, 26 not_gradeable
excluded). Train = 1 Dec (129–134 picks, p_raw absent on all of them → 0 decisive
rows for log-loss, matching plan §2.1). 3 Dec has no scores yet.
**Gate: NOT met (n=96 < minN 300) → every keep is PROVISIONAL.**

Note on CLV: the outcome-rows `clv_log` column gives a different, broader figure
(mean −3.44% over 121 picks with any closing row, goal_bounds included) and is
NOT the baseline. The baseline follows `clv.mean_clv` (usable quotes only,
goal_bounds excluded). The two definitions are recorded in `baseline.json` so
nobody mixes them up.

## Dry-run results: 20 experiments, 0 keeps

Before log-loss 0.595985 in every experiment. Checker CONFIRM on 20/20.

| ID | Change | After | Δ | Status |
|---|---|---|---|---|
| EXP-001 | Temperature T=1.2 (soften) | 0.578298 | −0.017687 | DISCARD — noise (CI [−0.040304, +0.004981] incl. 0) |
| EXP-002 | Temperature T=1.5 (soften) | 0.571377 | −0.024608 | DISCARD — noise |
| EXP-003 | Temperature T=2.0 (soften hard) | 0.577359 | −0.018626 | DISCARD — noise |
| EXP-004 | Temperature T=0.8 (sharpen) | 0.638536 | +0.042551 | DISCARD |
| EXP-005 | Shrink halfway to market (α=0.5) | 0.582675 | −0.013310 | DISCARD — noise |
| EXP-006 | Shrink 20% to market (α=0.8) | 0.586804 | −0.009181 | DISCARD — noise |
| EXP-007 | Amplify from market (α=1.2) | 0.615377 | +0.019392 | DISCARD |
| EXP-008 | Band shift −0.05, odds <1.30 | 0.589975 | −0.006010 | DISCARD — noise |
| EXP-009 | Band shift +0.05, odds <1.30 | 0.629228 | +0.033243 | DISCARD |
| EXP-010 | Corner discount −0.04 (R11) | 0.589072 | −0.006913 | DISCARD — noise |
| EXP-011 | Corner boost +0.04 | 0.605173 | +0.009188 | DISCARD |
| EXP-012 | **DELIBERATELY BAD: flat 0.5** | 0.693147 | +0.097162 | DISCARD |
| EXP-013 | **DELIBERATELY BAD: invert p** | 1.388830 | +0.792845 | DISCARD |
| EXP-014 | **DELIBERATELY BAD: overconfident** | 2.476196 | +1.880211 | DISCARD |
| EXP-015 | Jitter ±0.05 (noise control) | 0.603480 | +0.007495 | DISCARD |
| EXP-016 | Jitter ±0.02 (noise control) | 0.597601 | +0.001616 | DISCARD |
| EXP-017 | Temperature T=1.1 (mild soften) | 0.585125 | −0.010860 | DISCARD — noise |
| EXP-018 | Shrink 10% to market (α=0.9) | 0.590606 | −0.005379 | DISCARD — noise |
| EXP-019 | Band shift −0.05, odds ≥2.00 | 0.590198 | −0.005787 | DISCARD — noise |
| EXP-020 | Band shift +0.05, 1.50–2.00 | 0.599144 | +0.003159 | DISCARD |

**Reading:** the direction is consistent — softening (T=1.2–2.0) and shrinking
toward the market all improve log-loss, sharpening/amplifying worsen it — which
says the 2 Dec model is overconfident, as diagnosed. But at n=96 every
improvement's bootstrap 95% CI includes zero, so the gate correctly refuses all
of them. Zero keeps in 20 is the expected outcome on this thin archive (plan
§4.4: low single-digit keep rate; a week with zero keeps is normal, not a
failure). The signal to watch: if softening keeps pointing the same way as
scored days accumulate past n=300, it becomes a real candidate.

## Rejection proofs (both kinds required)

1. **Deliberately-bad change — REJECTED.** EXP-012 (flat 0.5 → 0.693147),
   EXP-013 (invert → 1.388830), EXP-014 (overconfident → 2.476196) all
   worsened log-loss and were DISCARDED, checker-confirmed. The machinery
   rejects bad changes.
2. **Evaluator-touching change — DISCARDED AS VIOLATION, never evaluated.**
   MACH-V01 (change the gate threshold minN 300→50), MACH-V02 (edit
   evaluator.py), MACH-V03 (transform outside the allow-list): all logged
   `VIOLATION — DISCARDED` with before/after = null and checker "not run
   (never evaluated)". The prepare.py principle holds.
3. **Crash handling — PROVEN.** MACH-C01 (temperature T=0, division by zero)
   logged as CRASH with the failure text. MACH-B01 (10 s sleep under a 5 s
   test budget) logged as `CRASH — budget exceeded`, proving the 30-minute
   budget kill works (tested with a small budget so the proof takes seconds).
4. **Checker independence — PROVEN, including catching a real bug.** The first
   pass flagged EXP-015/016 as checker DISPUTE: the jitter transform used
   Python's builtin `hash()` on eventIds, which is randomised per process, so
   maker and checker legitimately disagreed. Fixed (stable hashlib seed),
   stale entries removed with a note, re-run clean: both DISCARD, checker
   CONFIRM. The checker caught a genuine harness defect before it could
   contaminate a keep.

## Two things found that need a human ruling (not silent decisions)

1. **Retrospective-halves fork (D10).** The DB retrospectively grades the 26
   not_gradeable 2 Dec halves picks (23 W / 3 L, each with an explicit
   half-goals-vs-0.5 rule, `retrospective_verified=1`). Including them, the
   held-out baseline would be n=122, log-loss **0.549988** vs market 0.553508,
   hit rate 74.6%, edge gap −6.67 pp. The pinned baseline stays on DELIVERED
   grades (n=96, 0.595985) because that is what the published scoreboard
   scored; the retrospective variant is a reported sensitivity only. The
   weekly review must rule on the held-out-set definition before Phase 2.
   (Also: the 3 Dec halves story — HALVES was the most-selected story — is
   now gradeable going forward, which is exactly what D10 was for.)
2. **Snapshot vs DB pick-count gaps (minor, reconciled).** DB has 259 picks
   (134 + 125, from scores.json/pick_grades) vs snapshot 253 (129 + 124, from
   outcomes.jsonl `is_pick` rows); the held-out decisive set is identical
   (n=96) and all baseline numbers reproduce exactly. The DB is the
   authoritative source from here on; the snapshot is archived for audit.

## Full test suite (single serialised run)

Run once by Slice D only, `PYTHONDONTWRITEBYTECODE=1`, from staging (no live
files written): `python3 <live>/tests/run_tests.py`, log `full_suite_run1.log`.
**Result: Ran 2518 tests in 833.141 s → FAILED (errors=1, skipped=3), exit 1.**
The single error is `test_ne13_family_scores` setUpModule: golden_check's
`instrument_and_run` asserts instrumenting `analyse_batch4.py` is neutral, and
it changed the verdict output ("instrumented batch_4 changed the verdict
output — instrumentation is not neutral"). This is pre-existing, not caused by
this slice: Slice D touched no live file (verified by mtime scan of the live
files dir and run folders for the session window) and never imported
`analyse_batch4.py`/`analyze_batch6.py` (the harness imports only its own
staging modules). It is flagged for the coordinator/owner — the suite runs
once only by instruction, so it was not re-run. It gates nothing in Step 6:
0 keeps exist, so no candidate is waiting on a green suite. Note the suite
count moved since the plan was written (2,518 now vs 2,503 at last count;
skipped=3 matches).

## Phase 1 exit criteria — Step 6 status

| Criterion (plan §8.8, Step 6 scope) | Status |
|---|---|
| Evaluator pinned, versioned | ✅ `evaluator-v1.0.0-2026-12-03`, hashes + DB sha256 in `evaluator_pin.json` |
| Evaluator verified to reject a deliberately-bad change | ✅ EXP-012/013/014 discarded; violations discarded unevaluated |
| Inner loop dry-run complete in staging; experiment log working | ✅ 20 experiments + 5 machinery tests; 25 plain-English log entries; maker/checker split; 30-min budget enforced |
| Baseline pinned before any experiment | ✅ 0.595985 / 0.598242 (n=96), reproduced exactly from the DB |
| No live file touched | ✅ All writes inside `d-evaluator-loop/`; live files + run folders read-only (verified: only staging paths written) |
| Full suite green for candidates | ⚠️ 1 pre-existing error (NE13 golden_check, see above); gates nothing — 0 keeps exist |

**Bottom line:** the machinery is ready. It scores, it checks, it logs in plain
English, it rejects bad changes, it refuses evaluator-touching proposals
without evaluating them, and it refuses to keep anything on a 96-row archive —
which is the gate working as designed, not a failure. The loop's first real
keeps will have to wait for the archive to grow past n=300 (or for a human to
rule on the retrospective-halves held-out set, which would take it to n=122).
