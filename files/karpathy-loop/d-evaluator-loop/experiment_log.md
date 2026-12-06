# G.O.A.T. Karpathy Loop — Experiment Log (Slice D, Phase 1 Step 6 dry run)

Plain-English record of every experiment. Evaluator evaluator-v1.0.5-2026-12-06. Held-out: 2026-12-02 + 2026-12-03 + 2026-12-04 + 2026-12-05 cumulative (n=926 decisive). Baseline log-loss (current engine): **0.456485** (market 0.459155). Gate MET (n=926 ≥ 300, gate minN 300): keeps are no longer provisional on n grounds; they still queue for the Sunday weekly review.
Log merged 6 Dec 2026 (Karpathy Loop restart, slice 2): 25 Phase 1 dry-run entries + 11 Phase 2 staging-run entries (P2-000–P2-203), 0 KEEPs. Phase 2 entries P2-000–P2-103 ran under evaluator v1.0.1 on the 2 Dec held-out only (n=96); P2-201–P2-203 ran under evaluator v1.0.4 on the cumulative held-out (n=183).

### Phase 1 — dry run (live log, evaluator v1.0.0, 2 Dec only, n=96)

| ID | Change | Before | After | Δ | Status | Why |
|----|--------|--------|-------|---|--------|-----|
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
| EXP-015 | Jitter: deterministic seeded noise ±0.05 on p (noise control) | 0.595985 | 0.60348 | 0.007495 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.007495). Staging reverted to the pre-experiment state. |
| EXP-016 | Jitter: deterministic seeded noise ±0.02 on p (noise control) | 0.595985 | 0.597601 | 0.001616 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.001616). Staging reverted to the pre-experiment state. |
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

### Phase 2 — staging-run entries merged 6 Dec 2026 (11 entries)

| ID | Change | Before | After | Δ | Status | Why |
|----|--------|--------|-------|---|--------|-----|
| P2-000 | MACHINERY CHECK: Temperature T=1.5 on the model probability (soften) — reproduces Phase 1 EXP-002 | 0.595985 | 0.571377 | -0.024608 | **DISCARD — noise** | Log-loss improved (Δ -0.024608) but the bootstrap 95% CI [-0.069552, +0.020800] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-001 | Soften only the under-1.30 band: temperature T=1.5 on picks with odds < 1.30, all other picks unchanged (H7-P03) | 0.595985 | 0.593976 | -0.002009 | **DISCARD — noise** | Log-loss improved (Δ -0.002009) but the bootstrap 95% CI [-0.043482, +0.034844] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-002 | Combined soften + shrink: temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5) (H6-P02) | 0.595985 | 0.564283 | -0.031702 | **DISCARD — noise** | Log-loss improved (Δ -0.031702) but the bootstrap 95% CI [-0.072914, +0.010888] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-003 | Soften only the under-1.30 band, milder dose: temperature T=1.2 on picks with odds < 1.30 (H7-P03 dose-response) | 0.595985 | 0.590527 | -0.005458 | **DISCARD — noise** | Log-loss improved (Δ -0.005458) but the bootstrap 95% CI [-0.026058, +0.012850] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-004 | Combined soften + shrink, milder dose: temperature T=1.2, then shrink halfway toward the market fair price (alpha=0.5) (H6-P02 dose-response) | 0.595985 | 0.572219 | -0.023766 | **DISCARD — noise** | Log-loss improved (Δ -0.023766) but the bootstrap 95% CI [-0.060331, +0.012258] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-101 | RE-TEST (new held-out): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 on the next scored day. | 0.595985 | 0.564283 | -0.031702 | **DISCARD — noise** | Log-loss improved (Δ -0.031702) but the bootstrap 95% CI [-0.072914, +0.010888] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-102 | RE-TEST (new held-out): Temperature T=1.5 global (soften). Re-test of EXP-002 on the next scored day. | 0.595985 | 0.571377 | -0.024608 | **DISCARD — noise** | Log-loss improved (Δ -0.024608) but the bootstrap 95% CI [-0.069552, +0.020800] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-103 | RE-TEST (new held-out): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 on the next scored day. | 0.595985 | 0.582675 | -0.01331 | **DISCARD — noise** | Log-loss improved (Δ -0.013310) but the bootstrap 95% CI [-0.048984, +0.020828] includes zero at n=96: indistinguishable from noise on this thin archive. |
| P2-201 | RE-TEST on CUMULATIVE held-out (v1.0.4): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-101 on the cumulative held-out (2+3 Dec, n=183 decisive). | 0.490177 | 0.473189 | -0.016988 | **DISCARD — noise** | Log-loss improved (Δ -0.016988) but the bootstrap 95% CI [-0.040765, +0.006195] includes zero at n=183: indistinguishable from noise on this thin archive. |
| P2-202 | RE-TEST on CUMULATIVE held-out (v1.0.4): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-102 on the cumulative held-out (2+3 Dec, n=183 decisive). | 0.490177 | 0.498245 | 0.008068 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.008068). Staging reverted to the pre-experiment state. |
| P2-203 | RE-TEST on CUMULATIVE held-out (v1.0.4): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-103 on the cumulative held-out (2+3 Dec, n=183 decisive). | 0.490177 | 0.475468 | -0.014709 | **DISCARD — noise** | Log-loss improved (Δ -0.014709) but the bootstrap 95% CI [-0.034686, +0.005568] includes zero at n=183: indistinguishable from noise on this thin archive. |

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

### EXP-015 — DISCARD

- **Change:** Jitter: deterministic seeded noise ±0.05 on p (noise control)
- **Why it was tried:** Control: pure noise should not produce a keep. If it does, the gate is too loose.
- **Expected:** Log-loss moves by a hair in either direction; discarded as noise.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.60348 (Brier 0.200509)
- **Δ log-loss:** 0.007495; bootstrap 95% CI [-0.015069, +0.029664] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.007495). Staging reverted to the pre-experiment state.
- **Mechanism:** No mechanism — noise control, expected to be discarded.

### EXP-016 — DISCARD

- **Change:** Jitter: deterministic seeded noise ±0.02 on p (noise control)
- **Why it was tried:** Smaller noise dose; same control purpose as EXP-015.
- **Expected:** Log-loss moves by a hair; discarded as noise.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.597601 (Brier 0.199979)
- **Δ log-loss:** 0.001616; bootstrap 95% CI [-0.007046, +0.009969] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.001616). Staging reverted to the pre-experiment state.
- **Mechanism:** No mechanism — noise control, expected to be discarded.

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

## Phase 2 entries (staging-run, merged into the live log 6 Dec 2026)

P2-000–P2-103 ran under evaluator v1.0.1 on the 2 Dec held-out only (n=96 decisive, baseline 0.595985). P2-201–P2-203 ran under evaluator v1.0.4 on the cumulative held-out (2+3 Dec, n=183 decisive, baseline 0.490177). P2-101/102/103 are bit-for-bit reproductions of P2-002/EXP-002/EXP-005 on the same 96 picks — not new evidence.

### P2-000 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** MACHINERY CHECK: Temperature T=1.5 on the model probability (soften) — reproduces Phase 1 EXP-002
- **Why it was tried:** Verifies the Phase 2 staging reproduces the Phase 1 dry-run result before any new experiment is trusted. EXP-002 gave after 0.571377, delta -0.024608.
- **Expected:** Log-loss after 0.571377, delta -0.024608 — identical to EXP-002. Any deviation means the Phase 2 machinery differs from Phase 1.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.571377 (Brier 0.192674)
- **Δ log-loss:** -0.024608; bootstrap 95% CI [-0.069552, +0.020800] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.024608) but the bootstrap 95% CI [-0.069552, +0.020800] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-002. This is a machinery check, not a new candidate.

### P2-001 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** Soften only the under-1.30 band: temperature T=1.5 on picks with odds < 1.30, all other picks unchanged (H7-P03)
- **Why it was tried:** 97 of 125 picks on 2 Dec sit under 1.30 and their hit rate (79.5%) trails their implied probability — the overconfidence looks concentrated in the shortest-odds band. Softening only that band (instead of globally) should capture the benefit without diluting the longer-odds picks, where the model may be better calibrated.
- **Expected:** Log-loss falls, by at least as much as global T=1.5 (EXP-002, delta -0.0246) if the overconfidence is really concentrated under 1.30; by less if the longer-odds picks also needed softening.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.593976 (Brier 0.200677)
- **Δ log-loss:** -0.002009; bootstrap 95% CI [-0.043482, +0.034844] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.002009) but the bootstrap 95% CI [-0.043482, +0.034844] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** Temperature softening pulls extreme probabilities toward 0.5, cutting the log-loss penalty on confident losses. Restricting it to the under-1.30 band targets the softening where the miscalibration is (the band whose hit rate trails its implied probability) and leaves the longer-odds picks — where the model's probabilities may already be honest — untouched, so their wins keep their full log-loss credit.

### P2-002 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** Combined soften + shrink: temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5) (H6-P02)
- **Why it was tried:** Softening alone (EXP-002, delta -0.0246) and shrinkage alone (EXP-005, delta -0.0133) both improved log-loss. If they fix different parts of the miscalibration, combining them should stack to a larger improvement; if they fix the same part, the combination should land near the better of the two.
- **Expected:** Log-loss falls further than either alone (delta < -0.0246) if the effects stack; lands near -0.0246 if they overlap.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.564283 (Brier 0.188378)
- **Δ log-loss:** -0.031702; bootstrap 95% CI [-0.072914, +0.010888] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.031702) but the bootstrap 95% CI [-0.072914, +0.010888] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** Softening corrects the model's overconfidence (extreme probabilities pulled toward 0.5); shrinkage then blends the softened probability toward the market's implied price, importing the market's better calibration. The two act on different errors — the model's internal overconfidence and its deviation from the market — so they should be partly additive.

### P2-003 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** Soften only the under-1.30 band, milder dose: temperature T=1.2 on picks with odds < 1.30 (H7-P03 dose-response)
- **Why it was tried:** Maps the dose-response of banded softening: if T=1.5 (P2-001) overshoots, T=1.2 should land closer to the optimum; if T=1.5 is best, T=1.2 should improve less.
- **Expected:** Log-loss falls, by less than P2-001 if 1.5 is near the optimum.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.590527 (Brier 0.198992)
- **Δ log-loss:** -0.005458; bootstrap 95% CI [-0.026058, +0.012850] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.005458) but the bootstrap 95% CI [-0.026058, +0.012850] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As P2-001 with a milder dose.

### P2-004 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** Combined soften + shrink, milder dose: temperature T=1.2, then shrink halfway toward the market fair price (alpha=0.5) (H6-P02 dose-response)
- **Why it was tried:** Maps the dose-response of the combined change; pairs with P2-002.
- **Expected:** Log-loss falls; compare against P2-002 to locate the combined optimum.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.572219 (Brier 0.190457)
- **Δ log-loss:** -0.023766; bootstrap 95% CI [-0.060331, +0.012258] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.023766) but the bootstrap 95% CI [-0.060331, +0.012258] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As P2-002 with a milder softening dose.

### P2-101 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** RE-TEST (new held-out): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 on the next scored day.
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. Re-test it on the new held-out (3 Dec, once scored) to see whether the improvement persists on fresh picks.
- **Expected:** If the delta is again negative and the CI narrows (larger n), the combined change strengthens as the leading hypothesis. If it reverses, it was noise.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.564283 (Brier 0.188378)
- **Δ log-loss:** -0.031702; bootstrap 95% CI [-0.072914, +0.010888] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.031702) but the bootstrap 95% CI [-0.072914, +0.010888] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-102 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** RE-TEST (new held-out): Temperature T=1.5 global (soften). Re-test of EXP-002 on the next scored day.
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. Re-test on the new held-out (3 Dec, once scored).
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.571377 (Brier 0.192674)
- **Δ log-loss:** -0.024608; bootstrap 95% CI [-0.069552, +0.020800] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.024608) but the bootstrap 95% CI [-0.069552, +0.020800] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-002.

### P2-103 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)

- **Change:** RE-TEST (new held-out): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 on the next scored day.
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. Re-test on the new held-out (3 Dec, once scored) to confirm shrinkage alone still helps.
- **Expected:** If the delta is again negative, shrinkage is a robust component of the combined change.
- **Before log-loss:** 0.595985 (Brier 0.199919, n=96)
- **After log-loss:** 0.582675 (Brier 0.192999)
- **Δ log-loss:** -0.01331; bootstrap 95% CI [-0.048984, +0.020828] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.013310) but the bootstrap 95% CI [-0.048984, +0.020828] includes zero at n=96: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-005.

### P2-201 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)
- **Re-test of:** P2-002/P2-101
- **Held-out:** cumulative 2026-12-02 + 2026-12-03 (n=183 decisive)

- **Change:** RE-TEST on CUMULATIVE held-out (v1.0.4): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-101 on the cumulative held-out (2+3 Dec, n=183 decisive).
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. The 08:12 re-test (P2-101) reproduced it bit-for-bit on the same 96 picks — not new evidence. This run tests it on the cumulative held-out (2+3 Dec, n=183), the first genuine fresh-data re-test after the cumulative-held-out decision (Peter approved 4 Dec 2026).
- **Expected:** If the delta is again negative and the CI narrows (larger n), the combined change strengthens as the leading hypothesis. If it reverses or the CI still includes zero, it stays held.
- **Before log-loss:** 0.490177 (Brier 0.157123, n=183)
- **After log-loss:** 0.473189 (Brier 0.150458)
- **Δ log-loss:** -0.016988; bootstrap 95% CI [-0.040765, +0.006195] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.016988) but the bootstrap 95% CI [-0.040765, +0.006195] includes zero at n=183: indistinguishable from noise on this thin archive.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-202 — DISCARD

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)
- **Re-test of:** EXP-002/P2-102
- **Held-out:** cumulative 2026-12-02 + 2026-12-03 (n=183 decisive)

- **Change:** RE-TEST on CUMULATIVE held-out (v1.0.4): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-102 on the cumulative held-out (2+3 Dec, n=183 decisive).
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. The 08:12 re-test (P2-102) reproduced it bit-for-bit on the same 96 picks — not new evidence. This run tests it on the cumulative held-out (2+3 Dec, n=183), the first genuine fresh-data re-test after the cumulative-held-out decision (Peter approved 4 Dec 2026).
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n.
- **Before log-loss:** 0.490177 (Brier 0.157123, n=183)
- **After log-loss:** 0.498245 (Brier 0.160138)
- **Δ log-loss:** 0.008068; bootstrap 95% CI [-0.022948, +0.035133] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.008068). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-002.

### P2-203 — DISCARD — noise

- **Phase:** Phase 2 (staging-run, merged into the live log 6 Dec 2026)
- **Re-test of:** EXP-005/P2-103
- **Held-out:** cumulative 2026-12-02 + 2026-12-03 (n=183 decisive)

- **Change:** RE-TEST on CUMULATIVE held-out (v1.0.4): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-103 on the cumulative held-out (2+3 Dec, n=183 decisive).
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. The 08:12 re-test (P2-103) reproduced it bit-for-bit on the same 96 picks — not new evidence. This run tests it on the cumulative held-out (2+3 Dec, n=183), the first genuine fresh-data re-test after the cumulative-held-out decision (Peter approved 4 Dec 2026).
- **Expected:** If the delta is again negative, shrinkage is a robust component of the combined change.
- **Before log-loss:** 0.490177 (Brier 0.157123, n=183)
- **After log-loss:** 0.475468 (Brier 0.150923)
- **Δ log-loss:** -0.014709; bootstrap 95% CI [-0.034686, +0.005568] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.014709) but the bootstrap 95% CI [-0.034686, +0.005568] includes zero at n=183: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-005.
