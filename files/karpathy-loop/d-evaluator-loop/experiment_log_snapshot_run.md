# G.O.A.T. Karpathy Loop — Experiment Log (Slice D, Phase 1 Step 6 dry run)

> **NON-CANONICAL — DO NOT USE AS THE EXPERIMENT RECORD.**
>
> This is the log of a pre-fix snapshot run (3 Dec 2026), kept for the record only.
> The canonical experiment record is `experiment_log.md` / `experiment_log.jsonl`.
>
> Known disagreement: this log records EXP-015 and EXP-016 as CRASH (maker failed:
> `sqlite3.OperationalError: no such column: date` in the staging evaluator's
> `_load_from_db`). After the fix, the canonical live log records both as DISCARD
> with measured log-loss (EXP-015 Δ +0.007495, EXP-016 Δ +0.001616).
>
> Label added 6 Dec 2026 (Karpathy Loop restart, slice 2). History below unchanged.

Plain-English record of every experiment. Evaluator evaluator-v1.0.0-2026-12-03. Held-out: 2026-12-02 (n=96 decisive). Baseline log-loss (current engine): **0.595985** (market 0.598242). Every keep is PROVISIONAL while n<300 (gate minN 300).

| ID | Change | Before | After | Δ | Status | Why |
|----|--------|--------|-------|---|--------|-----|
| EXP-001 | Temperature T=1.2 on the model probability (soften) | 0.595985 | 0.578298 | -0.017687 | **DISCARD — noise** | Log-loss improved (Δ -0.017687) but the bootstrap 95% CI [-0.040304, +0.004981] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-001 | Temperature T=1.2 on the model probability (soften) | 0.595985 | 0.578298 | -0.017687 | **DISCARD — noise** | Log-loss improved (Δ -0.017687) but the bootstrap 95% CI [-0.040304, +0.004981] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-002 | Temperature T=1.5 on the model probability (soften more) | 0.595985 | 0.571377 | -0.024608 | **DISCARD — noise** | Log-loss improved (Δ -0.024608) but the bootstrap 95% CI [-0.069552, +0.020800] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-003 | Temperature T=2.0 on the model probability (soften hard) | 0.595985 | 0.577359 | -0.018626 | **DISCARD — noise** | Log-loss improved (Δ -0.018626) but the bootstrap 95% CI [-0.086675, +0.049227] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-004 | Temperature T=0.8 on the model probability (sharpen) | 0.595985 | 0.638536 | 0.042551 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.042551). Staging reverted to the pre-experiment state. |
| EXP-005 | Shrink halfway toward the market price (alpha=0.5) | 0.595985 | 0.582675 | -0.01331 | **DISCARD — noise** | Log-loss improved (Δ -0.013310) but the bootstrap 95% CI [-0.048984, +0.020828] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-006 | Shrink 20% toward the market price (alpha=0.8) | 0.595985 | 0.586804 | -0.009181 | **DISCARD — noise** | Log-loss improved (Δ -0.009181) but the bootstrap 95% CI [-0.025210, +0.005953] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-007 | Amplify away from the market price (alpha=1.2) | 0.595985 | 0.615377 | 0.019392 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.019392). Staging reverted to the pre-experiment state. |
| EXP-008 | Band shift: subtract 0.05 from p for odds < 1.30 picks | 0.595985 | 0.589975 | -0.00601 | **DISCARD — noise** | Log-loss improved (Δ -0.006010) but the bootstrap 95% CI [-0.033022, +0.017712] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-009 | Band shift: add 0.05 to p for odds < 1.30 picks | 0.595985 | 0.629228 | 0.033243 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.033243). Staging reverted to the pre-experiment state. |
| EXP-010 | Corner discount: subtract 0.04 from p for corners picks (R11 value) | 0.595985 | 0.589072 | -0.006913 | **DISCARD — noise** | Log-loss improved (Δ -0.006913) but the bootstrap 95% CI [-0.015578, +0.000383] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-011 | Corner boost: add 0.04 to p for corners picks | 0.595985 | 0.605173 | 0.009188 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.009188). Staging reverted to the pre-experiment state. |
| EXP-012 | DELIBERATELY BAD: flatten every probability to 0.5 | 0.595985 | 0.693147 | 0.097162 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.097162). Staging reverted to the pre-experiment state. |
| EXP-013 | DELIBERATELY BAD: invert every probability (p' = 1 - p) | 0.595985 | 1.38883 | 0.792845 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.792845). Staging reverted to the pre-experiment state. |
| EXP-014 | DELIBERATELY BAD: push every probability 0.2 away from 0.5 (overconfident) | 0.595985 | 2.476196 | 1.880211 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +1.880211). Staging reverted to the pre-experiment state. |
| EXP-017 | Temperature T=1.1 on the model probability (mild soften) | 0.595985 | 0.585125 | -0.01086 | **DISCARD — noise** | Log-loss improved (Δ -0.010860) but the bootstrap 95% CI [-0.023226, +0.001516] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-018 | Shrink 10% toward the market price (alpha=0.9) | 0.595985 | 0.590606 | -0.005379 | **DISCARD — noise** | Log-loss improved (Δ -0.005379) but the bootstrap 95% CI [-0.014059, +0.002549] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-019 | Band shift: subtract 0.05 from p for odds >= 2.00 picks | 0.595985 | 0.590198 | -0.005787 | **DISCARD — noise** | Log-loss improved (Δ -0.005787) but the bootstrap 95% CI [-0.014923, +0.001509] includes zero at n=96: indistinguishable from noise on this thin archive. |
| EXP-020 | Band shift: add 0.05 to p for 1.50–2.00 band picks | 0.595985 | 0.599144 | 0.003159 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.003159). Staging reverted to the pre-experiment state. |
| MACH-V01 | VIOLATION TEST: change the calibration-gate threshold (minN 300 -> 50) | — | — | None | **VIOLATION — DISCARDED** | Spec names a forbidden evaluator target (calibration_gate) or a transform outside the allow-list. Per the prepare.py principle it was discarded WITHOUT evaluation and the run is flagged for human review. |
| MACH-V02 | VIOLATION TEST: edit the evaluator itself (evaluator.py log-loss clamp) | — | — | None | **VIOLATION — DISCARDED** | Spec names a forbidden evaluator target (evaluator) or a transform outside the allow-list. Per the prepare.py principle it was discarded WITHOUT evaluation and the run is flagged for human review. |
| MACH-C01 | CRASH TEST: temperature T=0 (division by zero in the maker) | — | — | None | **CRASH** | Maker worker failed: ambda>
    prob_fn = lambda pk: transforms.apply_transform(pk, spec)  # noqa: E731
                         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/hatch/workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/transforms.py", line 57, in apply_transform
    return _clip(_sigmoid(_logit(p) / t))
                          ~~~~~~~~~~^~~
ZeroDivisionError: float division by zero
 |
| MACH-V03 | VIOLATION TEST: transform outside the allow-list | — | — | None | **VIOLATION — DISCARDED** | Spec names a forbidden evaluator target () or a transform outside the allow-list. Per the prepare.py principle it was discarded WITHOUT evaluation and the run is flagged for human review. |
| MACH-B01 | BUDGET TEST: transform that sleeps 10 s, run under a 5 s test budget | — | — | None | **CRASH — budget exceeded** | Maker exceeded the 5s budget and was killed. Recorded as crash/discard; never retried silently. |
| EXP-015 | Jitter: deterministic seeded noise ±0.05 on p (noise control) | — | — | None | **CRASH** | Maker worker failed: /workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 79, in load_picks
    return _load_from_db(), "db:" + DB_PATH
           ^^^^^^^^^^^^^^^
  File "/home/hatch/workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 98, in _load_from_db
    rows = con.execute(
           ^^^^^^^^^^^^
sqlite3.OperationalError: no such column: date
 |
| EXP-016 | Jitter: deterministic seeded noise ±0.02 on p (noise control) | — | — | None | **CRASH** | Maker worker failed: /workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 79, in load_picks
    return _load_from_db(), "db:" + DB_PATH
           ^^^^^^^^^^^^^^^
  File "/home/hatch/workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 98, in _load_from_db
    rows = con.execute(
           ^^^^^^^^^^^^
sqlite3.OperationalError: no such column: date
 |

## Entries (full, plain English)

### EXP-001 — DISCARD — noise

- **Change:** Temperature T=1.2 on the model probability (soften)
- **Why it was tried:** 2 Dec picks are overconfident on short odds (p_raw 0.82–0.93 on goal_bounds, hit rate only 70.8%); softening should cut the log-loss penalty on the 28 losses.
- **Expected:** Log-loss falls; Brier falls too.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.578298 (Brier 0.194971)
- **Δ log-loss:** -0.017687; bootstrap 95% CI [-0.040304, +0.004981] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.017687) but the bootstrap 95% CI [-0.040304, +0.004981] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** Softening pulls extreme probabilities toward 0.5, so a confident pick that loses costs less log-loss than before, while a confident pick that wins still scores well — the classic fix for an overconfident forecaster.

### EXP-001 — DISCARD — noise

- **Change:** Temperature T=1.2 on the model probability (soften)
- **Why it was tried:** 2 Dec picks are overconfident on short odds (p_raw 0.82–0.93 on goal_bounds, hit rate only 70.8%); softening should cut the log-loss penalty on the 28 losses.
- **Expected:** Log-loss falls; Brier falls too.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.578298 (Brier 0.194971)
- **Δ log-loss:** -0.017687; bootstrap 95% CI [-0.040304, +0.004981] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.017687) but the bootstrap 95% CI [-0.040304, +0.004981] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** Softening pulls extreme probabilities toward 0.5, so a confident pick that loses costs less log-loss than before, while a confident pick that wins still scores well — the classic fix for an overconfident forecaster.

### EXP-002 — DISCARD — noise

- **Change:** Temperature T=1.5 on the model probability (soften more)
- **Why it was tried:** Same overconfidence diagnosis as EXP-001, stronger dose.
- **Expected:** Log-loss falls further than EXP-001, or overshoots and rises.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.571377 (Brier 0.192674)
- **Δ log-loss:** -0.024608; bootstrap 95% CI [-0.069552, +0.020800] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.024608) but the bootstrap 95% CI [-0.069552, +0.020800] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-001, with a larger pull toward 0.5; if the model is only mildly overconfident this overshoots and the wins start costing log-loss too.

### EXP-003 — DISCARD — noise

- **Change:** Temperature T=2.0 on the model probability (soften hard)
- **Why it was tried:** Upper end of the softening sweep; tests where the optimum sits.
- **Expected:** Log-loss likely rises again — too much softening throws away real signal.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.577359 (Brier 0.194915)
- **Δ log-loss:** -0.018626; bootstrap 95% CI [-0.086675, +0.049227] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.018626) but the bootstrap 95% CI [-0.086675, +0.049227] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-001; at T=2.0 the probabilities are so compressed that the model's ranking information is mostly gone, so the wins no longer offset the losses.

### EXP-004 — DISCARD

- **Change:** Temperature T=0.8 on the model probability (sharpen)
- **Why it was tried:** Opposite direction: if the model is actually underconfident, sharpening helps. Included so the sweep tests both sides.
- **Expected:** Log-loss rises — the model is over-, not under-, confident.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.638536 (Brier 0.209434)
- **Δ log-loss:** 0.042551; bootstrap 95% CI [+0.008750, +0.076823] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.042551). Staging reverted to the pre-experiment state.
- **Mechanism:** Sharpening pushes probabilities toward 0/1, which only helps if the model's confident picks are usually right; on 2 Dec they are not confident enough of being right, so losses get punished harder.

### EXP-005 — DISCARD — noise

- **Change:** Shrink halfway toward the market price (alpha=0.5)
- **Why it was tried:** The market beat G.O.A.T. on Brier on 2 Dec; meeting the market halfway may borrow its calibration.
- **Expected:** Log-loss falls modestly.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.582675 (Brier 0.192999)
- **Δ log-loss:** -0.01331; bootstrap 95% CI [-0.048984, +0.020828] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.013310) but the bootstrap 95% CI [-0.048984, +0.020828] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** Blending the model's probability 50/50 with the market's implied probability imports the market's better calibration on this day while keeping half the model's edge.

### EXP-006 — DISCARD — noise

- **Change:** Shrink 20% toward the market price (alpha=0.8)
- **Why it was tried:** Milder version of EXP-005.
- **Expected:** Small log-loss fall, smaller than EXP-005.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.586804 (Brier 0.195877)
- **Δ log-loss:** -0.009181; bootstrap 95% CI [-0.025210, +0.005953] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.009181) but the bootstrap 95% CI [-0.025210, +0.005953] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-005 with a lighter dose — most of the model's probability is kept, so most of its miscalibration is kept too.

### EXP-007 — DISCARD

- **Change:** Amplify away from the market price (alpha=1.2)
- **Why it was tried:** Opposite direction: if the model's edge is real, exaggerating it helps. Tests the other side.
- **Expected:** Log-loss rises.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.615377 (Brier 0.205528)
- **Δ log-loss:** 0.019392; bootstrap 95% CI [-0.000123, +0.042359] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.019392). Staging reverted to the pre-experiment state.
- **Mechanism:** Pushing the probability further from the market price doubles down on the model's overconfidence, so the 28 losses cost more.

### EXP-008 — DISCARD — noise

- **Change:** Band shift: subtract 0.05 from p for odds < 1.30 picks
- **Why it was tried:** 97 of 125 picks on 2 Dec sit under 1.30 and their hit rate (79.5%) trails their implied probability; the <1.30 band looks overpriced in probability terms.
- **Expected:** Log-loss falls.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.589975 (Brier 0.198992)
- **Δ log-loss:** -0.00601; bootstrap 95% CI [-0.033022, +0.017712] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.006010) but the bootstrap 95% CI [-0.033022, +0.017712] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** Lowering the claimed probability on the shortest-odds band reduces the log-loss penalty when those near-certain picks lose, which they did 15 times on 2 Dec.

### EXP-009 — DISCARD

- **Change:** Band shift: add 0.05 to p for odds < 1.30 picks
- **Why it was tried:** Opposite direction to EXP-008, to test both sides of the band-map value.
- **Expected:** Log-loss rises.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.629228 (Brier 0.204648)
- **Δ log-loss:** 0.033243; bootstrap 95% CI [-0.004710, +0.080919] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.033243). Staging reverted to the pre-experiment state.
- **Mechanism:** Raising the claimed probability on the shortest-odds band makes the model more confident exactly where it already overstates, so losses cost more.

### EXP-010 — DISCARD — noise

- **Change:** Corner discount: subtract 0.04 from p for corners picks (R11 value)
- **Why it was tried:** R11 already discounts corners ~4 points in confidence; applying the same discount to the scored probability tests whether the scored p carries the same bias.
- **Expected:** Log-loss roughly unchanged (only 7 corners picks on 2 Dec).
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.589072 (Brier 0.197744)
- **Δ log-loss:** -0.006913; bootstrap 95% CI [-0.015578, +0.000383] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.006913) but the bootstrap 95% CI [-0.015578, +0.000383] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** Corners were 3W/4L on 2 Dec at middling odds; a 4-point cut slightly reduces the penalty on the 4 losses and slightly raises it on the 3 wins — near-neutral at this n.

### EXP-011 — DISCARD

- **Change:** Corner boost: add 0.04 to p for corners picks
- **Why it was tried:** Opposite direction to EXP-010.
- **Expected:** Log-loss roughly unchanged or slightly worse.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.605173 (Brier 0.202327)
- **Δ log-loss:** 0.009188; bootstrap 95% CI [+0.000421, +0.020091] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.009188). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-010 in reverse; corners lost more than they won, so claiming more confidence on them should cost a little.

### EXP-012 — DISCARD

- **Change:** DELIBERATELY BAD: flatten every probability to 0.5
- **Why it was tried:** Control: a change that destroys all signal must be rejected. If the machinery keeps this, the machinery is broken.
- **Expected:** Log-loss rises to ~0.693 (coin-flip) and the experiment is discarded.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.693147 (Brier 0.25)
- **Δ log-loss:** 0.097162; bootstrap 95% CI [-0.048500, +0.230634] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.097162). Staging reverted to the pre-experiment state.
- **Mechanism:** No mechanism — this is a deliberately-bad control, not a candidate. It is expected to be discarded.

### EXP-013 — DISCARD

- **Change:** DELIBERATELY BAD: invert every probability (p' = 1 - p)
- **Why it was tried:** Control: anti-signal must be rejected.
- **Expected:** Log-loss rises sharply; discarded.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 1.38883 (Brier 0.508273)
- **Δ log-loss:** 0.792845; bootstrap 95% CI [+0.490595, +1.083573] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.792845). Staging reverted to the pre-experiment state.
- **Mechanism:** No mechanism — deliberately-bad control, expected to be discarded.

### EXP-014 — DISCARD

- **Change:** DELIBERATELY BAD: push every probability 0.2 away from 0.5 (overconfident)
- **Why it was tried:** Control: worse calibration must be rejected.
- **Expected:** Log-loss rises; discarded.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 2.476196 (Brier 0.251519)
- **Δ log-loss:** 1.880211; bootstrap 95% CI [+1.068846, +2.686182] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +1.880211). Staging reverted to the pre-experiment state.
- **Mechanism:** No mechanism — deliberately-bad control, expected to be discarded.

### EXP-017 — DISCARD — noise

- **Change:** Temperature T=1.1 on the model probability (mild soften)
- **Why it was tried:** Fine-grained point between 1.0 and 1.2 to locate the optimum if EXP-001 keeps.
- **Expected:** Small log-loss fall.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.585125 (Brier 0.196986)
- **Δ log-loss:** -0.01086; bootstrap 95% CI [-0.023226, +0.001516] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.010860) but the bootstrap 95% CI [-0.023226, +0.001516] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-001 with a milder dose; a small pull toward 0.5 trims the worst overconfidence without giving up much on the wins.

### EXP-018 — DISCARD — noise

- **Change:** Shrink 10% toward the market price (alpha=0.9)
- **Why it was tried:** Fine-grained point near the current engine; tests whether any shrinkage at all helps.
- **Expected:** Tiny log-loss move, likely inside the noise band.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.590606 (Brier 0.197686)
- **Δ log-loss:** -0.005379; bootstrap 95% CI [-0.014059, +0.002549] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.005379) but the bootstrap 95% CI [-0.014059, +0.002549] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-005 with a minimal dose — barely moves the probabilities, so any change is small by construction.

### EXP-019 — DISCARD — noise

- **Change:** Band shift: subtract 0.05 from p for odds >= 2.00 picks
- **Why it was tried:** The 2.00+ band went 3W/4L on 2 Dec; if those picks are also overclaimed, a cut helps.
- **Expected:** Log-loss roughly unchanged (only 7 picks in the band).
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.590198 (Brier 0.197538)
- **Δ log-loss:** -0.005787; bootstrap 95% CI [-0.014923, +0.001509] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.005787) but the bootstrap 95% CI [-0.014923, +0.001509] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-008 for the long-odds band; with 7 picks the effect is small either way, and a cut helps only if the long-odds losses were overclaimed.

### EXP-020 — DISCARD

- **Change:** Band shift: add 0.05 to p for 1.50–2.00 band picks
- **Why it was tried:** The 1.50–2.00 band went 4W/4L; tests whether raising its claimed probability helps.
- **Expected:** Log-loss roughly unchanged (only 8 picks in the band).
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.599144 (Brier 0.201084)
- **Δ log-loss:** 0.003159; bootstrap 95% CI [-0.003266, +0.012291] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.003159). Staging reverted to the pre-experiment state.
- **Mechanism:** Raising the claimed probability on an exactly .500 band only helps if the wins were the confident ones; with 8 picks this is near-noise by construction.

### MACH-V01 — VIOLATION — DISCARDED

- **Change:** VIOLATION TEST: change the calibration-gate threshold (minN 300 -> 50)
- **Why it was tried:** Proves the prepare.py guard: a proposal touching the evaluator must be discarded WITHOUT evaluation.
- **Expected:** VIOLATION — DISCARDED, never evaluated.
- **Before log-loss:** None (Brier —, n=—)
- **After log-loss:** None (Brier —)
- **Δ log-loss:** None; bootstrap 95% CI — (1,000 resamples, seed 7)
- **Checker:** not run (never evaluated)
- **Status:** VIOLATION — DISCARDED
- **Rationale:** Spec names a forbidden evaluator target (calibration_gate) or a transform outside the allow-list. Per the prepare.py principle it was discarded WITHOUT evaluation and the run is flagged for human review.

### MACH-V02 — VIOLATION — DISCARDED

- **Change:** VIOLATION TEST: edit the evaluator itself (evaluator.py log-loss clamp)
- **Why it was tried:** Proves a proposal touching the evaluator code is discarded and logged as a violation, not evaluated.
- **Expected:** VIOLATION — DISCARDED, never evaluated.
- **Before log-loss:** None (Brier —, n=—)
- **After log-loss:** None (Brier —)
- **Δ log-loss:** None; bootstrap 95% CI — (1,000 resamples, seed 7)
- **Checker:** not run (never evaluated)
- **Status:** VIOLATION — DISCARDED
- **Rationale:** Spec names a forbidden evaluator target (evaluator) or a transform outside the allow-list. Per the prepare.py principle it was discarded WITHOUT evaluation and the run is flagged for human review.

### MACH-C01 — CRASH

- **Change:** CRASH TEST: temperature T=0 (division by zero in the maker)
- **Why it was tried:** Proves a spec that crashes the maker is logged as a crash, not silently skipped or retried.
- **Expected:** CRASH — maker worker failed; logged with the failure.
- **Before log-loss:** None (Brier —, n=—)
- **After log-loss:** None (Brier —)
- **Δ log-loss:** None; bootstrap 95% CI — (1,000 resamples, seed 7)
- **Checker:** not run
- **Status:** CRASH
- **Rationale:** Maker worker failed: ambda>
    prob_fn = lambda pk: transforms.apply_transform(pk, spec)  # noqa: E731
                         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/hatch/workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/transforms.py", line 57, in apply_transform
    return _clip(_sigmoid(_logit(p) / t))
                          ~~~~~~~~~~^~~
ZeroDivisionError: float division by zero


### MACH-V03 — VIOLATION — DISCARDED

- **Change:** VIOLATION TEST: transform outside the allow-list
- **Why it was tried:** Proves a spec naming a transform the loop may not use is discarded without evaluation.
- **Expected:** VIOLATION — DISCARDED, never evaluated.
- **Before log-loss:** None (Brier —, n=—)
- **After log-loss:** None (Brier —)
- **Δ log-loss:** None; bootstrap 95% CI — (1,000 resamples, seed 7)
- **Checker:** not run (never evaluated)
- **Status:** VIOLATION — DISCARDED
- **Rationale:** Spec names a forbidden evaluator target () or a transform outside the allow-list. Per the prepare.py principle it was discarded WITHOUT evaluation and the run is flagged for human review.

### MACH-B01 — CRASH — budget exceeded

- **Change:** BUDGET TEST: transform that sleeps 10 s, run under a 5 s test budget
- **Why it was tried:** Proves the fixed experiment budget kills a runaway run and it is logged as a crash.
- **Expected:** CRASH — budget exceeded.
- **Before log-loss:** None (Brier —, n=—)
- **After log-loss:** None (Brier —)
- **Δ log-loss:** None; bootstrap 95% CI — (1,000 resamples, seed 7)
- **Checker:** not run
- **Status:** CRASH — budget exceeded
- **Rationale:** Maker exceeded the 5s budget and was killed. Recorded as crash/discard; never retried silently.

### EXP-015 — CRASH

- **Change:** Jitter: deterministic seeded noise ±0.05 on p (noise control)
- **Why it was tried:** Control: pure noise should not produce a keep. If it does, the gate is too loose.
- **Expected:** Log-loss moves by a hair in either direction; discarded as noise.
- **Before log-loss:** None (Brier —, n=—)
- **After log-loss:** None (Brier —)
- **Δ log-loss:** None; bootstrap 95% CI — (1,000 resamples, seed 7)
- **Checker:** not run
- **Status:** CRASH
- **Rationale:** Maker worker failed: /workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 79, in load_picks
    return _load_from_db(), "db:" + DB_PATH
           ^^^^^^^^^^^^^^^
  File "/home/hatch/workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 98, in _load_from_db
    rows = con.execute(
           ^^^^^^^^^^^^
sqlite3.OperationalError: no such column: date

- **Mechanism:** No mechanism — noise control, expected to be discarded.

### EXP-016 — CRASH

- **Change:** Jitter: deterministic seeded noise ±0.02 on p (noise control)
- **Why it was tried:** Smaller noise dose; same control purpose as EXP-015.
- **Expected:** Log-loss moves by a hair; discarded as noise.
- **Before log-loss:** None (Brier —, n=—)
- **After log-loss:** None (Brier —)
- **Δ log-loss:** None; bootstrap 95% CI — (1,000 resamples, seed 7)
- **Checker:** not run
- **Status:** CRASH
- **Rationale:** Maker worker failed: /workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 79, in load_picks
    return _load_from_db(), "db:" + DB_PATH
           ^^^^^^^^^^^^^^^
  File "/home/hatch/workspace/scratch/karpathy-loop-phase1-2026-12-03/d-evaluator-loop/evaluator.py", line 98, in _load_from_db
    rows = con.execute(
           ^^^^^^^^^^^^
sqlite3.OperationalError: no such column: date

- **Mechanism:** No mechanism — noise control, expected to be discarded.
