# GOAT AI Karpathy Loop — Experiment Log (Slice D, Phase 1 Step 6 dry run)

Plain-English record of every experiment. Evaluator evaluator-v1.0.5-2026-12-06. Held-out: 2026-12-02 + 2026-12-03 + 2026-12-04 + 2026-12-05 cumulative (n=926 decisive). Baseline log-loss (current engine): **0.456485** (market 0.459155). Gate MET (n=926 ≥ 300, gate minN 300): keeps are no longer provisional on n grounds; they still queue for the Sunday weekly review.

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
| P2-201-R1279 | RE-TEST on RE-PINNED v1.0.5 held-out (2-6 Dec, n=1279 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R926 on the expanded held-out after the 7 Dec re-pin (6 Dec scored day landed). | 0.523694 | 0.517079 | -0.006615 | **DISCARD — noise** | Log-loss improved (Δ -0.006615) but the bootstrap 95% CI [-0.013320, +0.000014] includes zero at n=1279: indistinguishable from noise on this thin archive. |
| P2-202-R1279 | RE-TEST on RE-PINNED v1.0.5 held-out (2-6 Dec, n=1279 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 on the expanded held-out after the 7 Dec re-pin (6 Dec scored day landed). | 0.523694 | 0.532651 | 0.008957 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.008957). Staging reverted to the pre-experiment state. |
| P2-203-R1279 | RE-TEST on RE-PINNED v1.0.5 held-out (2-6 Dec, n=1279 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 on the expanded held-out after the 7 Dec re-pin (6 Dec scored day landed). | 0.523694 | 0.518709 | -0.004985 | **DISCARD — noise** | Log-loss improved (Δ -0.004985) but the bootstrap 95% CI [-0.010401, +0.000403] includes zero at n=1279: indistinguishable from noise on this thin archive. |
| P2-201-R1334 | RE-TEST on RE-PINNED v1.0.5 held-out (2-7 Dec, n=1334 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 on the expanded held-out after the 8 Dec re-pin (7 Dec scored day landed). | 0.529465 | 0.521445 | -0.00802 | **KEEP** | Log-loss improved (Δ -0.008020, CI [-0.014460, -0.001400]), checker confirmed, mechanism explained. Gate MET (held-out n=1334 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-202-R1334 | RE-TEST on RE-PINNED v1.0.5 held-out (2-7 Dec, n=1334 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 on the expanded held-out after the 8 Dec re-pin (7 Dec scored day landed). | 0.529465 | 0.537624 | 0.008159 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.008159). Staging reverted to the pre-experiment state. |
| P2-203-R1334 | RE-TEST on RE-PINNED v1.0.5 held-out (2-7 Dec, n=1334 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 on the expanded held-out after the 8 Dec re-pin (7 Dec scored day landed). | 0.529465 | 0.523207 | -0.006258 | **KEEP** | Log-loss improved (Δ -0.006258, CI [-0.011580, -0.001101]), checker confirmed, mechanism explained. Gate MET (held-out n=1334 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-201-R1334-REVAL-2026-12-09 | re-validation of keep P2-201-R1334 (temp_shrink) | 0.538319 | 0.528974 | -0.009345 | **REVALIDATED** | Re-validated on the current held-out set (n=1436 decisive): before 0.538319, after 0.528974, delta -0.009345, bootstrap 95% CI [-0.015946, -0.003270]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1334-REVAL-2026-12-09 | re-validation of keep P2-203-R1334 (shrink_to_fair) | 0.538319 | 0.530937 | -0.007382 | **REVALIDATED** | Re-validated on the current held-out set (n=1436 decisive): before 0.538319, after 0.530937, delta -0.007382, bootstrap 95% CI [-0.012834, -0.002036]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1436 | RE-TEST on RE-PINNED v1.0.5 held-out (2-8 Dec, n=1436 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 on the expanded held-out after the 9 Dec re-pin (8 Dec scored day landed). | 0.538319 | 0.528974 | -0.009345 | **KEEP** | Log-loss improved (Δ -0.009345, CI [-0.015946, -0.003270]), checker confirmed, mechanism explained. Gate MET (held-out n=1436 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-202-R1436 | RE-TEST on RE-PINNED v1.0.5 held-out (2-8 Dec, n=1436 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 on the expanded held-out after the 9 Dec re-pin (8 Dec scored day landed). | 0.538319 | 0.545211 | 0.006892 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.006892). Staging reverted to the pre-experiment state. |
| P2-203-R1436 | RE-TEST on RE-PINNED v1.0.5 held-out (2-8 Dec, n=1436 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 on the expanded held-out after the 9 Dec re-pin (8 Dec scored day landed). | 0.538319 | 0.530937 | -0.007382 | **KEEP** | Log-loss improved (Δ -0.007382, CI [-0.012834, -0.002036]), checker confirmed, mechanism explained. Gate MET (held-out n=1436 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-201-R1334-REVAL-2026-12-10 | re-validation of keep P2-201-R1334 (temp_shrink) | 0.544329 | 0.533564 | -0.010765 | **REVALIDATED** | Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.533564, delta -0.010765, bootstrap 95% CI [-0.016635, -0.004575]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1334-REVAL-2026-12-10 | re-validation of keep P2-203-R1334 (shrink_to_fair) | 0.544329 | 0.535377 | -0.008952 | **REVALIDATED** | Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.535377, delta -0.008952, bootstrap 95% CI [-0.013846, -0.004017]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1436-REVAL-2026-12-10 | re-validation of keep P2-201-R1436 (temp_shrink) | 0.544329 | 0.533564 | -0.010765 | **REVALIDATED** | Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.533564, delta -0.010765, bootstrap 95% CI [-0.016635, -0.004575]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1436-REVAL-2026-12-10 | re-validation of keep P2-203-R1436 (shrink_to_fair) | 0.544329 | 0.535377 | -0.008952 | **REVALIDATED** | Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.535377, delta -0.008952, bootstrap 95% CI [-0.013846, -0.004017]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1630 | RE-TEST on RE-PINNED v1.0.5 held-out (2-9 Dec, n=1630 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 / P2-201-R1436 on the expanded held-out after the 10 Dec re-pin (9 Dec scored day landed). | 0.544329 | 0.533564 | -0.010765 | **KEEP** | Log-loss improved (Δ -0.010765, CI [-0.016635, -0.004575]), checker confirmed, mechanism explained. Gate MET (held-out n=1630 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-202-R1630 | RE-TEST on RE-PINNED v1.0.5 held-out (2-9 Dec, n=1630 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 / P2-202-R1436 on the expanded held-out after the 10 Dec re-pin (9 Dec scored day landed). | 0.544329 | 0.550275 | 0.005946 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.005946). Staging reverted to the pre-experiment state. |
| P2-203-R1630 | RE-TEST on RE-PINNED v1.0.5 held-out (2-9 Dec, n=1630 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 / P2-203-R1436 on the expanded held-out after the 10 Dec re-pin (9 Dec scored day landed). | 0.544329 | 0.535377 | -0.008952 | **KEEP** | Log-loss improved (Δ -0.008952, CI [-0.013846, -0.004017]), checker confirmed, mechanism explained. Gate MET (held-out n=1630 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-201-R1630-REVAL-2026-12-10 | D-55 fold-in re-validation of keep P2-201-R1630 (temp_shrink) on the CORRECTED held-out (2-9 Dec, n=1681 decisive): 7 Dec corrected grades folded in. | 0.546451 | 0.535668 | -0.010783 | **REVALIDATED** | Re-validated on the current held-out set (n=1681 decisive): before 0.546451, after 0.535668, delta -0.010783, bootstrap 95% CI [-0.016772, -0.004638]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1630-REVAL-2026-12-10 | D-55 fold-in re-validation of keep P2-203-R1630 (shrink_to_fair) on the CORRECTED held-out (2-9 Dec, n=1681 decisive): 7 Dec corrected grades folded in. | 0.546451 | 0.537441 | -0.00901 | **REVALIDATED** | Re-validated on the current held-out set (n=1681 decisive): before 0.546451, after 0.537441, delta -0.009010, bootstrap 95% CI [-0.013665, -0.004244]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1334-REVAL-2026-12-11 | re-validation of keep P2-201-R1334 (temp_shrink) | 0.553415 | 0.539885 | -0.01353 | **REVALIDATED** | Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.539885, delta -0.013530, bootstrap 95% CI [-0.019654, -0.007093]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1334-REVAL-2026-12-11 | re-validation of keep P2-203-R1334 (shrink_to_fair) | 0.553415 | 0.542386 | -0.011029 | **REVALIDATED** | Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.542386, delta -0.011029, bootstrap 95% CI [-0.016009, -0.005721]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1436-REVAL-2026-12-11 | re-validation of keep P2-201-R1436 (temp_shrink) | 0.553415 | 0.539885 | -0.01353 | **REVALIDATED** | Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.539885, delta -0.013530, bootstrap 95% CI [-0.019654, -0.007093]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1436-REVAL-2026-12-11 | re-validation of keep P2-203-R1436 (shrink_to_fair) | 0.553415 | 0.542386 | -0.011029 | **REVALIDATED** | Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.542386, delta -0.011029, bootstrap 95% CI [-0.016009, -0.005721]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1630-REVAL-2026-12-11 | re-validation of keep P2-201-R1630 (temp_shrink) | 0.553415 | 0.539885 | -0.01353 | **REVALIDATED** | Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.539885, delta -0.013530, bootstrap 95% CI [-0.019654, -0.007093]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1630-REVAL-2026-12-11 | re-validation of keep P2-203-R1630 (shrink_to_fair) | 0.553415 | 0.542386 | -0.011029 | **REVALIDATED** | Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.542386, delta -0.011029, bootstrap 95% CI [-0.016009, -0.005721]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1778 | RE-TEST on RE-PINNED v1.0.5 held-out (2-10 Dec, n=1778 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 / P2-201-R1436 / P2-201-R1630 on the expanded held-out after the 11 Dec re-pin (10 Dec scored day landed). | 0.553415 | 0.539885 | -0.01353 | **KEEP** | Log-loss improved (Δ -0.013530, CI [-0.019654, -0.007093]), checker confirmed, mechanism explained. Gate MET (held-out n=1778 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-202-R1778 | RE-TEST on RE-PINNED v1.0.5 held-out (2-10 Dec, n=1778 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 / P2-202-R1436 / P2-202-R1630 on the expanded held-out after the 11 Dec re-pin (10 Dec scored day landed). | 0.553415 | 0.556967 | 0.003552 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.003552). Staging reverted to the pre-experiment state. |
| P2-203-R1778 | RE-TEST on RE-PINNED v1.0.5 held-out (2-10 Dec, n=1778 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 / P2-203-R1436 / P2-203-R1630 on the expanded held-out after the 11 Dec re-pin (10 Dec scored day landed). | 0.553415 | 0.542386 | -0.011029 | **KEEP** | Log-loss improved (Δ -0.011029, CI [-0.016009, -0.005721]), checker confirmed, mechanism explained. Gate MET (held-out n=1778 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-201-R1334-REVAL-2026-12-12 | re-validation of keep P2-201-R1334 (temp_shrink) | 0.539425 | 0.525688 | -0.013737 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1334-REVAL-2026-12-12 | re-validation of keep P2-203-R1334 (shrink_to_fair) | 0.539425 | 0.528398 | -0.011027 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1436-REVAL-2026-12-12 | re-validation of keep P2-201-R1436 (temp_shrink) | 0.539425 | 0.525688 | -0.013737 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1436-REVAL-2026-12-12 | re-validation of keep P2-203-R1436 (shrink_to_fair) | 0.539425 | 0.528398 | -0.011027 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1630-REVAL-2026-12-12 | re-validation of keep P2-201-R1630 (temp_shrink) | 0.539425 | 0.525688 | -0.013737 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1630-REVAL-2026-12-12 | re-validation of keep P2-203-R1630 (shrink_to_fair) | 0.539425 | 0.528398 | -0.011027 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R1778-REVAL-2026-12-12 | re-validation of keep P2-201-R1778 (temp_shrink) | 0.539425 | 0.525688 | -0.013737 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-203-R1778-REVAL-2026-12-12 | re-validation of keep P2-203-R1778 (shrink_to_fair) | 0.539425 | 0.528398 | -0.011027 | **REVALIDATED** | Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands. |
| P2-201-R2177 | RE-TEST on RE-PINNED v1.0.5 held-out (2-11 Dec, n=2177 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 / P2-201-R1436 / P2-201-R1630 / P2-201-R1778 on the expanded held-out after the 12 Dec re-pin (11 Dec scored day landed). | 0.539425 | 0.525688 | -0.013737 | **KEEP** | Log-loss improved (Δ -0.013737, CI [-0.019329, -0.007872]), checker confirmed, mechanism explained. Gate MET (held-out n=2177 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-202-R2177 | RE-TEST on RE-PINNED v1.0.5 held-out (2-11 Dec, n=2177 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 / P2-202-R1436 / P2-202-R1630 / P2-202-R1778 on the expanded held-out after the 12 Dec re-pin (11 Dec scored day landed). | 0.539425 | 0.542683 | 0.003258 | **DISCARD** | Log-loss did not improve on held-out picks (Δ +0.003258). Staging reverted to the pre-experiment state. |
| P2-203-R2177 | RE-TEST on RE-PINNED v1.0.5 held-out (2-11 Dec, n=2177 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 / P2-203-R1436 / P2-203-R1630 / P2-203-R1778 on the expanded held-out after the 12 Dec re-pin (11 Dec scored day landed). | 0.539425 | 0.528398 | -0.011027 | **KEEP** | Log-loss improved (Δ -0.011027, CI [-0.015367, -0.006713]), checker confirmed, mechanism explained. Gate MET (held-out n=2177 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| P2-201-R2193 | RE-TEST on RE-PINNED held-out (2-12 Dec, n=2193 decisive): combined soften T=1.5 + shrink alpha=0.5 after 13 Dec re-pin (12 Dec scored day landed). | 0.539674 | 0.526186 | -0.013488 | **KEEP** | Log-loss improved (Δ -0.013488, CI [-0.019230, -0.007857]), checker confirmed, mechanism explained. Gate MET (held-out n=2193 >= gate minN 300). Queued for the weekly review only — never promoted by the loop. |
| H7-RT01-R2193 | H7-RT01 conditional_temperature first graded run on re-pinned held-out (2-12 Dec, n=2193): walk-forward T from prior scored day calibration gap only. | 0.539674 | 0.538005 | -0.001669 | **DISCARD — noise** | Log-loss improved (Δ -0.001669) but the bootstrap 95% CI [-0.004329, +0.000813] includes zero at n=2193: indistinguishable from noise on this thin archive. |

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
- **Why it was tried:** The market beat GOAT AI on Brier on 2 Dec; meeting the market halfway may borrow its calibration.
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

### P2-000 — DISCARD — noise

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

### P2-201-R1279 — DISCARD — noise

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-6 Dec, n=1279 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R926 on the expanded held-out after the 7 Dec re-pin (6 Dec scored day landed).
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. P2-201 re-tested it on n=183 (delta -0.016988, DISCARD-noise). The staging rehearsal P2-201-R926 on the v1.0.5 held-out (n=926) showed delta -0.000958, DISCARD-noise. This is the first LIVE run after the restart, on the re-pinned held-out (2-6 Dec, n=1279) — it tests whether the combined change now clears the bootstrap CI.
- **Expected:** If the delta is again negative and the CI narrows (larger n), the combined change strengthens as the leading hypothesis. If it reverses or the CI still includes zero, it stays held.
- **Before log-loss:** 0.523694 (Brier 0.173082, n=1279)
- **After log-loss:** 0.517079 (Brier 0.170213)
- **Δ log-loss:** -0.006615; bootstrap 95% CI [-0.013320, +0.000014] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.006615) but the bootstrap 95% CI [-0.013320, +0.000014] includes zero at n=1279: indistinguishable from noise on this thin archive.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.
- **Data provenance:** db_sha256_live=b58a4ab2f447..., heldout_digest=9b32d93856e9... (match)

### P2-202-R1279 — DISCARD

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-6 Dec, n=1279 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 on the expanded held-out after the 7 Dec re-pin (6 Dec scored day landed).
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. P2-202 re-tested it on n=183 (delta +0.008068, DISCARD — it worsened log-loss). This run tests it on the re-pinned held-out (2-6 Dec, n=1279), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n.
- **Before log-loss:** 0.523694 (Brier 0.173082, n=1279)
- **After log-loss:** 0.532651 (Brier 0.175623)
- **Δ log-loss:** 0.008957; bootstrap 95% CI [-0.000861, +0.018472] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.008957). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-002.
- **Data provenance:** db_sha256_live=b58a4ab2f447..., heldout_digest=9b32d93856e9... (match)

### P2-203-R1279 — DISCARD — noise

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-6 Dec, n=1279 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 on the expanded held-out after the 7 Dec re-pin (6 Dec scored day landed).
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. P2-203 re-tested it on n=183 (delta -0.014709, DISCARD-noise). This run tests it on the re-pinned held-out (2-6 Dec, n=1279), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, shrinkage is a robust component of the combined change.
- **Before log-loss:** 0.523694 (Brier 0.173082, n=1279)
- **After log-loss:** 0.518709 (Brier 0.171067)
- **Δ log-loss:** -0.004985; bootstrap 95% CI [-0.010401, +0.000403] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.004985) but the bootstrap 95% CI [-0.010401, +0.000403] includes zero at n=1279: indistinguishable from noise on this thin archive.
- **Mechanism:** As EXP-005.
- **Data provenance:** db_sha256_live=b58a4ab2f447..., heldout_digest=9b32d93856e9... (match)

### P2-201-R1334 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-7 Dec, n=1334 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 on the expanded held-out after the 8 Dec re-pin (7 Dec scored day landed).
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. P2-201 re-tested it on n=183 (delta -0.016988, DISCARD-noise). P2-201-R1279 re-tested it on the re-pinned held-out (n=1279, delta -0.006615, DISCARD-noise — CI still included zero, upper bound +0.000014, nearly excluding zero). This is the first live run on the re-pinned held-out (2-7 Dec, n=1334) — it tests whether the combined change now clears the bootstrap CI.
- **Expected:** If the delta is again negative and the CI narrows (larger n), the combined change strengthens as the leading hypothesis. If it reverses or the CI still includes zero, it stays held.
- **Before log-loss:** 0.529465 (Brier 0.175692, n=1334)
- **After log-loss:** 0.521445 (Brier 0.172174)
- **Δ log-loss:** -0.00802; bootstrap 95% CI [-0.014460, -0.001400] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.008020, CI [-0.014460, -0.001400]), checker confirmed, mechanism explained. Gate MET (held-out n=1334 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.
- **Data provenance:** db_sha256_live=f06f467d35e2..., heldout_digest=f7dd8e017b1c... (match)

### P2-202-R1334 — DISCARD

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-7 Dec, n=1334 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 on the expanded held-out after the 8 Dec re-pin (7 Dec scored day landed).
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. P2-202 re-tested it on n=183 (delta +0.008068, DISCARD — it worsened log-loss). P2-202-R1279 re-tested it on n=1279 (delta +0.008957, DISCARD — it worsened log-loss again). This run tests it on the re-pinned held-out (2-7 Dec, n=1334), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n.
- **Before log-loss:** 0.529465 (Brier 0.175692, n=1334)
- **After log-loss:** 0.537624 (Brier 0.177911)
- **Δ log-loss:** 0.008159; bootstrap 95% CI [-0.001392, +0.017103] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.008159). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-002.
- **Data provenance:** db_sha256_live=f06f467d35e2..., heldout_digest=f7dd8e017b1c... (match)

### P2-203-R1334 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-7 Dec, n=1334 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 on the expanded held-out after the 8 Dec re-pin (7 Dec scored day landed).
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. P2-203 re-tested it on n=183 (delta -0.014709, DISCARD-noise). P2-203-R1279 re-tested it on n=1279 (delta -0.004985, DISCARD-noise). This run tests it on the re-pinned held-out (2-7 Dec, n=1334), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, shrinkage is a robust component of the combined change.
- **Before log-loss:** 0.529465 (Brier 0.175692, n=1334)
- **After log-loss:** 0.523207 (Brier 0.173122)
- **Δ log-loss:** -0.006258; bootstrap 95% CI [-0.011580, -0.001101] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.006258, CI [-0.011580, -0.001101]), checker confirmed, mechanism explained. Gate MET (held-out n=1334 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As EXP-005.
- **Data provenance:** db_sha256_live=f06f467d35e2..., heldout_digest=f7dd8e017b1c... (match)

### P2-201-R1334-REVAL-2026-12-09 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1334 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.538319 (Brier —, n=1436)
- **After log-loss:** 0.528974 (Brier —)
- **Δ log-loss:** -0.009345; bootstrap 95% CI [-0.015946, -0.003270] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1436 decisive): before 0.538319, after 0.528974, delta -0.009345, bootstrap 95% CI [-0.015946, -0.003270]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1334-REVAL-2026-12-09 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1334 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.538319 (Brier —, n=1436)
- **After log-loss:** 0.530937 (Brier —)
- **Δ log-loss:** -0.007382; bootstrap 95% CI [-0.012834, -0.002036] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1436 decisive): before 0.538319, after 0.530937, delta -0.007382, bootstrap 95% CI [-0.012834, -0.002036]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1436 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-8 Dec, n=1436 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 on the expanded held-out after the 9 Dec re-pin (8 Dec scored day landed).
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. P2-201 re-tested it on n=183 (delta -0.016988, DISCARD-noise). P2-201-R1279 re-tested it on n=1279 (delta -0.006615, DISCARD-noise — CI still included zero, upper bound +0.000014, nearly excluding zero). P2-201-R1334 re-tested it on n=1334 (delta -0.009145, KEEP — CI excluded zero). Decision 8 re-validation on 9 Dec confirmed the keep on the re-pinned held-out (n=1436, delta -0.009345, CI [-0.015946, -0.003270], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-8 Dec, n=1436).
- **Expected:** If the delta is again negative and the CI still excludes zero, the combined change strengthens as the leading hypothesis. If it reverses or the CI includes zero, it stays held.
- **Before log-loss:** 0.538319 (Brier 0.179773, n=1436)
- **After log-loss:** 0.528974 (Brier 0.175598)
- **Δ log-loss:** -0.009345; bootstrap 95% CI [-0.015946, -0.003270] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.009345, CI [-0.015946, -0.003270]), checker confirmed, mechanism explained. Gate MET (held-out n=1436 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.
- **Data provenance:** db_sha256_live=c6d7b0505bc5..., heldout_digest=2bd386ddc53b... (match)

### P2-202-R1436 — DISCARD

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-8 Dec, n=1436 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 on the expanded held-out after the 9 Dec re-pin (8 Dec scored day landed).
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. P2-202 re-tested it on n=183 (delta +0.008068, DISCARD — it worsened log-loss). P2-202-R1279 re-tested it on n=1279 (delta +0.008957, DISCARD — it worsened log-loss again). P2-202-R1334 re-tested it on n=1334 (delta +0.008159, DISCARD — it worsened log-loss a third time). This run tests it on the re-pinned held-out (2-8 Dec, n=1436), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n. Prior re-tests all worsened log-loss, so a negative delta here would be the first sign of a reversal.
- **Before log-loss:** 0.538319 (Brier 0.179773, n=1436)
- **After log-loss:** 0.545211 (Brier 0.181462)
- **Δ log-loss:** 0.006892; bootstrap 95% CI [-0.002523, +0.015299] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.006892). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-002.
- **Data provenance:** db_sha256_live=c6d7b0505bc5..., heldout_digest=2bd386ddc53b... (match)

### P2-203-R1436 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-8 Dec, n=1436 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 on the expanded held-out after the 9 Dec re-pin (8 Dec scored day landed).
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. P2-203 re-tested it on n=183 (delta -0.014709, DISCARD-noise). P2-203-R1279 re-tested it on n=1279 (delta -0.004985, DISCARD-noise). P2-203-R1334 re-tested it on n=1334 (delta -0.006258, KEEP — CI excluded zero). Decision 8 re-validation on 9 Dec confirmed the keep on the re-pinned held-out (n=1436, delta -0.007382, CI [-0.012834, -0.002036], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-8 Dec, n=1436), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative and the CI still excludes zero, shrinkage strengthens as a robust component of the combined change.
- **Before log-loss:** 0.538319 (Brier 0.179773, n=1436)
- **After log-loss:** 0.530937 (Brier 0.176692)
- **Δ log-loss:** -0.007382; bootstrap 95% CI [-0.012834, -0.002036] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.007382, CI [-0.012834, -0.002036]), checker confirmed, mechanism explained. Gate MET (held-out n=1436 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As EXP-005.
- **Data provenance:** db_sha256_live=c6d7b0505bc5..., heldout_digest=2bd386ddc53b... (match)

### P2-201-R1334-REVAL-2026-12-10 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1334 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.544329 (Brier —, n=1630)
- **After log-loss:** 0.533564 (Brier —)
- **Δ log-loss:** -0.010765; bootstrap 95% CI [-0.016635, -0.004575] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.533564, delta -0.010765, bootstrap 95% CI [-0.016635, -0.004575]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1334-REVAL-2026-12-10 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1334 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.544329 (Brier —, n=1630)
- **After log-loss:** 0.535377 (Brier —)
- **Δ log-loss:** -0.008952; bootstrap 95% CI [-0.013846, -0.004017] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.535377, delta -0.008952, bootstrap 95% CI [-0.013846, -0.004017]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1436-REVAL-2026-12-10 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1436 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.544329 (Brier —, n=1630)
- **After log-loss:** 0.533564 (Brier —)
- **Δ log-loss:** -0.010765; bootstrap 95% CI [-0.016635, -0.004575] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.533564, delta -0.010765, bootstrap 95% CI [-0.016635, -0.004575]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1436-REVAL-2026-12-10 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1436 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.544329 (Brier —, n=1630)
- **After log-loss:** 0.535377 (Brier —)
- **Δ log-loss:** -0.008952; bootstrap 95% CI [-0.013846, -0.004017] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1630 decisive): before 0.544329, after 0.535377, delta -0.008952, bootstrap 95% CI [-0.013846, -0.004017]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1630 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-9 Dec, n=1630 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 / P2-201-R1436 on the expanded held-out after the 10 Dec re-pin (9 Dec scored day landed).
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. P2-201 re-tested it on n=183 (delta -0.016988, DISCARD-noise). P2-201-R1279 re-tested it on n=1279 (delta -0.006615, DISCARD-noise — CI still included zero, upper bound +0.000014, nearly excluding zero). P2-201-R1334 re-tested it on n=1334 (delta -0.009145, KEEP — CI excluded zero). Decision 8 re-validation on 9 Dec confirmed the keep on the re-pinned held-out (n=1436, delta -0.009345, CI [-0.015946, -0.003270], REVALIDATED). P2-201-R1436 re-tested it as a fresh experiment on the re-pinned held-out (n=1436, delta -0.009345, KEEP). Decision 8 re-validation on 10 Dec confirmed the keep again on the re-pinned held-out (n=1630, delta -0.010765, CI [-0.016635, -0.004575], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-9 Dec, n=1630).
- **Expected:** If the delta is again negative and the CI still excludes zero, the combined change strengthens as the leading hypothesis. If it reverses or the CI includes zero, it stays held.
- **Before log-loss:** 0.544329 (Brier 0.18277, n=1630)
- **After log-loss:** 0.533564 (Brier 0.177833)
- **Δ log-loss:** -0.010765; bootstrap 95% CI [-0.016635, -0.004575] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.010765, CI [-0.016635, -0.004575]), checker confirmed, mechanism explained. Gate MET (held-out n=1630 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.
- **Data provenance:** db_sha256_live=ae9a49d2fd35..., heldout_digest=4ad9ec5034d1... (match)

### P2-202-R1630 — DISCARD

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-9 Dec, n=1630 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 / P2-202-R1436 on the expanded held-out after the 10 Dec re-pin (9 Dec scored day landed).
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. P2-202 re-tested it on n=183 (delta +0.008068, DISCARD — it worsened log-loss). P2-202-R1279 re-tested it on n=1279 (delta +0.008957, DISCARD — it worsened log-loss again). P2-202-R1334 re-tested it on n=1334 (delta +0.008159, DISCARD — it worsened log-loss a third time). P2-202-R1436 re-tested it on n=1436 (delta +0.006892, DISCARD — it worsened log-loss a fourth time). This run tests it on the re-pinned held-out (2-9 Dec, n=1630), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n. Prior re-tests all worsened log-loss, so a negative delta here would be the first sign of a reversal.
- **Before log-loss:** 0.544329 (Brier 0.18277, n=1630)
- **After log-loss:** 0.550275 (Brier 0.183927)
- **Δ log-loss:** 0.005946; bootstrap 95% CI [-0.002545, +0.013949] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.005946). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-002.
- **Data provenance:** db_sha256_live=ae9a49d2fd35..., heldout_digest=4ad9ec5034d1... (match)

### P2-203-R1630 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-9 Dec, n=1630 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 / P2-203-R1436 on the expanded held-out after the 10 Dec re-pin (9 Dec scored day landed).
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. P2-203 re-tested it on n=183 (delta -0.014709, DISCARD-noise). P2-203-R1279 re-tested it on n=1279 (delta -0.004985, DISCARD-noise). P2-203-R1334 re-tested it on n=1334 (delta -0.006258, KEEP — CI excluded zero). Decision 8 re-validation on 9 Dec confirmed the keep on the re-pinned held-out (n=1436, delta -0.007382, CI [-0.012834, -0.002036], REVALIDATED). P2-203-R1436 re-tested it as a fresh experiment on the re-pinned held-out (n=1436, delta -0.007382, KEEP). Decision 8 re-validation on 10 Dec confirmed the keep again on the re-pinned held-out (n=1630, delta -0.008952, CI [-0.013846, -0.004017], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-9 Dec, n=1630).
- **Expected:** If the delta is again negative and the CI still excludes zero, shrinkage strengthens as a robust component of the combined change.
- **Before log-loss:** 0.544329 (Brier 0.18277, n=1630)
- **After log-loss:** 0.535377 (Brier 0.179035)
- **Δ log-loss:** -0.008952; bootstrap 95% CI [-0.013846, -0.004017] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.008952, CI [-0.013846, -0.004017]), checker confirmed, mechanism explained. Gate MET (held-out n=1630 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As EXP-005.
- **Data provenance:** db_sha256_live=ae9a49d2fd35..., heldout_digest=4ad9ec5034d1... (match)

### P2-201-R1630-REVAL-2026-12-10 — REVALIDATED

- **Change:** D-55 fold-in re-validation of keep P2-201-R1630 (temp_shrink) on the CORRECTED held-out (2-9 Dec, n=1681 decisive): 7 Dec corrected grades folded in.
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; this re-validation is on the D-55 corrected set (n=1681, +51 7 Dec legs, 34W/17L) rather than a new scored day. A keep that no longer beats the baseline is discarded; the Sunday review decides on the new evidence.
- **Expected:** The keep still beats the baseline on the corrected held-out set.
- **Before log-loss:** 0.546451 (Brier —, n=1681)
- **After log-loss:** 0.535668 (Brier —)
- **Δ log-loss:** -0.010783; bootstrap 95% CI [-0.016772, -0.004638] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + corrected held-out data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1681 decisive): before 0.546451, after 0.535668, delta -0.010783, bootstrap 95% CI [-0.016772, -0.004638]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1630-REVAL-2026-12-10 — REVALIDATED

- **Change:** D-55 fold-in re-validation of keep P2-203-R1630 (shrink_to_fair) on the CORRECTED held-out (2-9 Dec, n=1681 decisive): 7 Dec corrected grades folded in.
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; this re-validation is on the D-55 corrected set (n=1681, +51 7 Dec legs, 34W/17L) rather than a new scored day. A keep that no longer beats the baseline is discarded; the Sunday review decides on the new evidence.
- **Expected:** The keep still beats the baseline on the corrected held-out set.
- **Before log-loss:** 0.546451 (Brier —, n=1681)
- **After log-loss:** 0.537441 (Brier —)
- **Δ log-loss:** -0.00901; bootstrap 95% CI [-0.013665, -0.004244] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + corrected held-out data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1681 decisive): before 0.546451, after 0.537441, delta -0.009010, bootstrap 95% CI [-0.013665, -0.004244]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1334-REVAL-2026-12-11 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1334 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.553415 (Brier —, n=1778)
- **After log-loss:** 0.539885 (Brier —)
- **Δ log-loss:** -0.01353; bootstrap 95% CI [-0.019654, -0.007093] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.539885, delta -0.013530, bootstrap 95% CI [-0.019654, -0.007093]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1334-REVAL-2026-12-11 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1334 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.553415 (Brier —, n=1778)
- **After log-loss:** 0.542386 (Brier —)
- **Δ log-loss:** -0.011029; bootstrap 95% CI [-0.016009, -0.005721] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.542386, delta -0.011029, bootstrap 95% CI [-0.016009, -0.005721]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1436-REVAL-2026-12-11 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1436 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.553415 (Brier —, n=1778)
- **After log-loss:** 0.539885 (Brier —)
- **Δ log-loss:** -0.01353; bootstrap 95% CI [-0.019654, -0.007093] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.539885, delta -0.013530, bootstrap 95% CI [-0.019654, -0.007093]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1436-REVAL-2026-12-11 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1436 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.553415 (Brier —, n=1778)
- **After log-loss:** 0.542386 (Brier —)
- **Δ log-loss:** -0.011029; bootstrap 95% CI [-0.016009, -0.005721] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.542386, delta -0.011029, bootstrap 95% CI [-0.016009, -0.005721]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1630-REVAL-2026-12-11 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1630 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.553415 (Brier —, n=1778)
- **After log-loss:** 0.539885 (Brier —)
- **Δ log-loss:** -0.01353; bootstrap 95% CI [-0.019654, -0.007093] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.539885, delta -0.013530, bootstrap 95% CI [-0.019654, -0.007093]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1630-REVAL-2026-12-11 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1630 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.553415 (Brier —, n=1778)
- **After log-loss:** 0.542386 (Brier —)
- **Δ log-loss:** -0.011029; bootstrap 95% CI [-0.016009, -0.005721] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=1778 decisive): before 0.553415, after 0.542386, delta -0.011029, bootstrap 95% CI [-0.016009, -0.005721]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1778 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-10 Dec, n=1778 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 / P2-201-R1436 / P2-201-R1630 on the expanded held-out after the 11 Dec re-pin (10 Dec scored day landed).
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. P2-201 re-tested it on n=183 (delta -0.016988, DISCARD-noise). P2-201-R1279 re-tested it on n=1279 (delta -0.006615, DISCARD-noise — CI still included zero, upper bound +0.000014, nearly excluding zero). P2-201-R1334 re-tested it on n=1334 (delta -0.009145, KEEP — CI excluded zero). Decision 8 re-validation on 9 Dec confirmed the keep on the re-pinned held-out (n=1436, delta -0.009345, CI [-0.015946, -0.003270], REVALIDATED). P2-201-R1436 re-tested it as a fresh experiment on the re-pinned held-out (n=1436, delta -0.009345, KEEP). Decision 8 re-validation on 10 Dec confirmed the keep again on the re-pinned held-out (n=1630, delta -0.010765, CI [-0.016635, -0.004575], REVALIDATED). P2-201-R1630 re-tested it as a fresh experiment on the re-pinned held-out (n=1630, delta -0.010765, KEEP). Decision 8 re-validation on 10 Dec confirmed the keep on the corrected held-out (n=1681, delta -0.010783, CI [-0.016772, -0.004638], REVALIDATED). Decision 8 re-validation on 11 Dec confirmed the keep again on the re-pinned held-out (n=1778, delta -0.013530, CI [-0.019654, -0.007093], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-10 Dec, n=1778).
- **Expected:** If the delta is again negative and the CI still excludes zero, the combined change strengthens as the leading hypothesis. If it reverses or the CI includes zero, it stays held.
- **Before log-loss:** 0.553415 (Brier 0.186638, n=1778)
- **After log-loss:** 0.539885 (Brier 0.180643)
- **Δ log-loss:** -0.01353; bootstrap 95% CI [-0.019654, -0.007093] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.013530, CI [-0.019654, -0.007093]), checker confirmed, mechanism explained. Gate MET (held-out n=1778 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.
- **Data provenance:** db_sha256_live=4d1ed0e25923..., heldout_digest=b4bcaa5a9fa0... (match)

### P2-202-R1778 — DISCARD

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-10 Dec, n=1778 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 / P2-202-R1436 / P2-202-R1630 on the expanded held-out after the 11 Dec re-pin (10 Dec scored day landed).
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. P2-202 re-tested it on n=183 (delta +0.008068, DISCARD — it worsened log-loss). P2-202-R1279 re-tested it on n=1279 (delta +0.008957, DISCARD — it worsened log-loss again). P2-202-R1334 re-tested it on n=1334 (delta +0.008159, DISCARD — it worsened log-loss a third time). P2-202-R1436 re-tested it on n=1436 (delta +0.006892, DISCARD — it worsened log-loss a fourth time). P2-202-R1630 re-tested it on n=1630 (delta +0.005946, DISCARD — it worsened log-loss a fifth time). This run tests it on the re-pinned held-out (2-10 Dec, n=1778), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n. Prior re-tests all worsened log-loss, so a negative delta here would be the first sign of a reversal.
- **Before log-loss:** 0.553415 (Brier 0.186638, n=1778)
- **After log-loss:** 0.556967 (Brier 0.186985)
- **Δ log-loss:** 0.003552; bootstrap 95% CI [-0.004365, +0.011785] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.003552). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-002.
- **Data provenance:** db_sha256_live=4d1ed0e25923..., heldout_digest=b4bcaa5a9fa0... (match)

### P2-203-R1778 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-10 Dec, n=1778 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 / P2-203-R1436 / P2-203-R1630 on the expanded held-out after the 11 Dec re-pin (10 Dec scored day landed).
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. P2-203 re-tested it on n=183 (delta -0.014709, DISCARD-noise). P2-203-R1279 re-tested it on n=1279 (delta -0.004985, DISCARD-noise). P2-203-R1334 re-tested it on n=1334 (delta -0.006258, KEEP — CI excluded zero). Decision 8 re-validation on 9 Dec confirmed the keep on the re-pinned held-out (n=1436, delta -0.007382, CI [-0.012834, -0.002036], REVALIDATED). P2-203-R1436 re-tested it as a fresh experiment on the re-pinned held-out (n=1436, delta -0.007382, KEEP). Decision 8 re-validation on 10 Dec confirmed the keep again on the re-pinned held-out (n=1630, delta -0.008952, CI [-0.013846, -0.004017], REVALIDATED). P2-203-R1630 re-tested it as a fresh experiment on the re-pinned held-out (n=1630, delta -0.008952, KEEP). Decision 8 re-validation on 10 Dec confirmed the keep on the corrected held-out (n=1681, delta -0.00901, CI [-0.013665, -0.004244], REVALIDATED). Decision 8 re-validation on 11 Dec confirmed the keep again on the re-pinned held-out (n=1778, delta -0.011029, CI [-0.016009, -0.005721], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-10 Dec, n=1778).
- **Expected:** If the delta is again negative and the CI still excludes zero, shrinkage strengthens as a robust component of the combined change.
- **Before log-loss:** 0.553415 (Brier 0.186638, n=1778)
- **After log-loss:** 0.542386 (Brier 0.182096)
- **Δ log-loss:** -0.011029; bootstrap 95% CI [-0.016009, -0.005721] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.011029, CI [-0.016009, -0.005721]), checker confirmed, mechanism explained. Gate MET (held-out n=1778 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As EXP-005.
- **Data provenance:** db_sha256_live=4d1ed0e25923..., heldout_digest=b4bcaa5a9fa0... (match)

### P2-201-R1334-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1334 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.525688 (Brier —)
- **Δ log-loss:** -0.013737; bootstrap 95% CI [-0.019329, -0.007872] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1334-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1334 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.528398 (Brier —)
- **Δ log-loss:** -0.011027; bootstrap 95% CI [-0.015367, -0.006713] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1436-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1436 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.525688 (Brier —)
- **Δ log-loss:** -0.013737; bootstrap 95% CI [-0.019329, -0.007872] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1436-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1436 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.528398 (Brier —)
- **Δ log-loss:** -0.011027; bootstrap 95% CI [-0.015367, -0.006713] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1630-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1630 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.525688 (Brier —)
- **Δ log-loss:** -0.013737; bootstrap 95% CI [-0.019329, -0.007872] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1630-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1630 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.528398 (Brier —)
- **Δ log-loss:** -0.011027; bootstrap 95% CI [-0.015367, -0.006713] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R1778-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-201-R1778 (temp_shrink)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.525688 (Brier —)
- **Δ log-loss:** -0.013737; bootstrap 95% CI [-0.019329, -0.007872] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.525688, delta -0.013737, bootstrap 95% CI [-0.019329, -0.007872]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.

### P2-203-R1778-REVAL-2026-12-12 — REVALIDATED

- **Change:** re-validation of keep P2-203-R1778 (shrink_to_fair)
- **Why it was tried:** Decision 8: re-check keeps as the held-out set grows; a keep that no longer beats the baseline is discarded.
- **Expected:** The keep still beats the baseline on the current held-out set.
- **Before log-loss:** 0.539425 (Brier —, n=2177)
- **After log-loss:** 0.528398 (Brier —)
- **Δ log-loss:** -0.011027; bootstrap 95% CI [-0.015367, -0.006713] (1,000 resamples, seed 7)
- **Checker:** recomputed from spec + live data (independent re-run)
- **Status:** REVALIDATED
- **Rationale:** Re-validated on the current held-out set (n=2177 decisive): before 0.539425, after 0.528398, delta -0.011027, bootstrap 95% CI [-0.015367, -0.006713]. Still beats the baseline (delta < 0, CI excludes zero) — keep stands.
- **Mechanism:** As EXP-005.

### P2-201-R2177 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-11 Dec, n=2177 decisive): Combined soften + shrink — temperature T=1.5, then shrink halfway toward the market fair price (alpha=0.5). Re-test of P2-002 / P2-201 / P2-201-R1279 / P2-201-R1334 / P2-201-R1436 / P2-201-R1630 / P2-201-R1778 on the expanded held-out after the 12 Dec re-pin (11 Dec scored day landed).
- **Why it was tried:** P2-002 was the best experiment so far (delta -0.031702 on 2 Dec, n=96) but its bootstrap CI included zero, so it was held per H6-P05. P2-201 re-tested it on n=183 (delta -0.016988, DISCARD-noise). P2-201-R1279 re-tested it on n=1279 (delta -0.006615, DISCARD-noise). P2-201-R1334 re-tested it on n=1334 (delta -0.009145, KEEP). P2-201-R1436 re-tested it on n=1436 (delta -0.009345, KEEP). P2-201-R1630 re-tested it on n=1630 (delta -0.010765, KEEP). P2-201-R1778 re-tested it on n=1778 (delta -0.013530, CI [-0.019654, -0.007093], KEEP). Decision 8 re-validation on 12 Dec confirmed all 8 keeps again on the re-pinned held-out (n=2177, this transform delta -0.013737, CI [-0.019329, -0.007872], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-11 Dec, n=2177).
- **Expected:** If the delta is again negative and the CI still excludes zero, the combined change strengthens as the leading hypothesis. If it reverses or the CI includes zero, it stays held.
- **Before log-loss:** 0.539425 (Brier 0.180831, n=2177)
- **After log-loss:** 0.525688 (Brier 0.174866)
- **Δ log-loss:** -0.013737; bootstrap 95% CI [-0.019329, -0.007872] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.013737, CI [-0.019329, -0.007872]), checker confirmed, mechanism explained. Gate MET (held-out n=2177 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports the market's calibration; the two stack.
- **Data provenance:** db_sha256_live=6eaead295174..., heldout_digest=61d38a48b5b2... (match)

### P2-202-R2177 — DISCARD

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-11 Dec, n=2177 decisive): Temperature T=1.5 global (soften). Re-test of EXP-002 / P2-202 / P2-202-R1279 / P2-202-R1334 / P2-202-R1436 / P2-202-R1630 / P2-202-R1778 on the expanded held-out after the 12 Dec re-pin (11 Dec scored day landed).
- **Why it was tried:** EXP-002 was the best single-transform soften (delta -0.024608 on 2 Dec, n=96), held per H6-P05/H7-P01. P2-202 re-tested it on n=183 (delta +0.008068, DISCARD). P2-202-R1279 on n=1279 (delta +0.008957, DISCARD). P2-202-R1334 on n=1334 (delta +0.008159, DISCARD). P2-202-R1436 on n=1436 (delta +0.006892, DISCARD). P2-202-R1630 on n=1630 (delta +0.005946, DISCARD). P2-202-R1778 on n=1778 (delta +0.003552, DISCARD — it worsened log-loss a sixth time, though the penalty is shrinking as n grows). This run tests it on the re-pinned held-out (2-11 Dec, n=2177), the component re-test alongside the combined change.
- **Expected:** If the delta is again negative, softening is a robust direction; the dose can then be refined at larger n. Prior re-tests all worsened log-loss, so a negative delta here would be the first sign of a reversal.
- **Before log-loss:** 0.539425 (Brier 0.180831, n=2177)
- **After log-loss:** 0.542683 (Brier 0.181007)
- **Δ log-loss:** 0.003258; bootstrap 95% CI [-0.004201, +0.010766] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD
- **Rationale:** Log-loss did not improve on held-out picks (Δ +0.003258). Staging reverted to the pre-experiment state.
- **Mechanism:** As EXP-002.
- **Data provenance:** db_sha256_live=6eaead295174..., heldout_digest=61d38a48b5b2... (match)

### P2-203-R2177 — KEEP

- **Change:** RE-TEST on RE-PINNED v1.0.5 held-out (2-11 Dec, n=2177 decisive): Shrink halfway toward the market fair price (alpha=0.5). Re-test of EXP-005 / P2-203 / P2-203-R1279 / P2-203-R1334 / P2-203-R1436 / P2-203-R1630 / P2-203-R1778 on the expanded held-out after the 12 Dec re-pin (11 Dec scored day landed).
- **Why it was tried:** EXP-005 (delta -0.013310 on 2 Dec, n=96) was the shrink-only anchor for the combined change. P2-203 re-tested it on n=183 (delta -0.014709, DISCARD-noise). P2-203-R1279 on n=1279 (delta -0.004985, DISCARD-noise). P2-203-R1334 on n=1334 (delta -0.006258, KEEP). P2-203-R1436 on n=1436 (delta -0.007382, KEEP). P2-203-R1630 on n=1630 (delta -0.008952, KEEP). P2-203-R1778 on n=1778 (delta -0.011029, CI [-0.016009, -0.005721], KEEP). Decision 8 re-validation on 12 Dec confirmed all 8 keeps again on the re-pinned held-out (n=2177, this transform delta -0.011027, CI [-0.015367, -0.006713], REVALIDATED). This run re-tests it as a fresh experiment on the re-pinned held-out (2-11 Dec, n=2177).
- **Expected:** If the delta is again negative and the CI still excludes zero, shrinkage strengthens as a robust component of the combined change.
- **Before log-loss:** 0.539425 (Brier 0.180831, n=2177)
- **After log-loss:** 0.528398 (Brier 0.176337)
- **Δ log-loss:** -0.011027; bootstrap 95% CI [-0.015367, -0.006713] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.011027, CI [-0.015367, -0.006713]), checker confirmed, mechanism explained. Gate MET (held-out n=2177 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As EXP-005.
- **Data provenance:** db_sha256_live=6eaead295174..., heldout_digest=61d38a48b5b2... (match)

### P2-201-R2193 — KEEP

- **Change:** RE-TEST on RE-PINNED held-out (2-12 Dec, n=2193 decisive): combined soften T=1.5 + shrink alpha=0.5 after 13 Dec re-pin (12 Dec scored day landed).
- **Why it was tried:** P2-201 KEEP at n=2177 delta -0.013737 CI excludes zero, approved landing HELD pending landing-surface test. This re-test is the Slice 6 disposition evidence on the new pin.
- **Expected:** Delta negative, CI excludes zero: keep stands, landing still held for surface test.
- **Before log-loss:** 0.539674 (Brier 0.180964, n=2193)
- **After log-loss:** 0.526186 (Brier 0.175106)
- **Δ log-loss:** -0.013488; bootstrap 95% CI [-0.019230, -0.007857] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** KEEP
- **Rationale:** Log-loss improved (Δ -0.013488, CI [-0.019230, -0.007857]), checker confirmed, mechanism explained. Gate MET (held-out n=2193 >= gate minN 300). Queued for the weekly review only — never promoted by the loop.
- **Mechanism:** As P2-002. Softening corrects overconfidence; shrinkage imports market calibration; the two stack.
- **Data provenance:** db_sha256_live=e7fd5888caa7..., heldout_digest=ce1c07933395... (match)

### H7-RT01-R2193 — DISCARD — noise

- **Change:** H7-RT01 conditional_temperature first graded run on re-pinned held-out (2-12 Dec, n=2193): walk-forward T from prior scored day calibration gap only.
- **Why it was tried:** Staged since 4 Dec, transform not allow-listed until Slice 6 implemented it 13 Dec with no-same-day-leakage tests.
- **Expected:** Per proposal falsifier: must beat raw and global T=1.5 or retire.
- **Before log-loss:** 0.539674 (Brier 0.180964, n=2193)
- **After log-loss:** 0.538005 (Brier 0.180084)
- **Δ log-loss:** -0.001669; bootstrap 95% CI [-0.004329, +0.000813] (1,000 resamples, seed 7)
- **Checker:** CONFIRM
- **Status:** DISCARD — noise
- **Rationale:** Log-loss improved (Δ -0.001669) but the bootstrap 95% CI [-0.004329, +0.000813] includes zero at n=2193: indistinguishable from noise on this thin archive.
- **Mechanism:** Adaptive temperature under distribution shift (Guo 2017; Ovadia 2019; Gibbs & Candes 2021): yesterday overconfidence softens today, under-claiming sharpens.
- **Data provenance:** db_sha256_live=e7fd5888caa7..., heldout_digest=ce1c07933395... (match)
