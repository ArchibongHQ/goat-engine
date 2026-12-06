# G.O.A.T. — Day-30 fit runbook (A8)

**Status:** RUNBOOK ONLY — a document, not code execution. No fit is run by
writing this runbook. The fit runs only when every prerequisite in §1 is
met, and only by the steps below, in order.

**Governing objective (approved by Peter 1 Dec 2026 ~19:39 WAT, Option 1,
accuracy first):** G.O.A.T. exists to produce, every morning, the most
accurate possible assessment of every SportyBet Nigeria fixture — and to
select, for each fixture, the market most likely to win at honest odds.
Success is measured first by hit rate against claimed confidence
(calibration), second by closing-line value, with expected value as a
ranking input, never a filter. The fitted model exists to serve
calibration. NO-FLIP is a legitimate outcome, not a failure.

**Time gate (absolute):** the fit runs **only after 30 scored days** of
G.O.A.T.'s own picks exist. It is never run on the 1-day archive, never
run early "to see", and never run on football-data history as the
production fit (D3 is method validation only). If day 30 arrives and a
prerequisite is unmet, the fit waits — the gate is a floor, not a deadline.

**Non-negotiables:** no Under-direction selections ever (rule 17 —
P(Under 2.5) stays model-internal only); codes only, never stake money,
never place a bet; SportyBet Nigeria only as fixture source; SRL never;
40-leg ceiling per slip; no Kelly/staking anywhere in the fit or its
evaluation.

---

## 0. What the fit decides (three separate decisions)

The day-30 fit is three independent decisions. Each has its own verdict,
its own gate, and its own fallback. One may ship while another NO-FLIPs.

| # | Decision | Candidates | Ship bar | Fallback (legitimate) |
|---|---|---|---|---|
| A | The learner | CatBoost + pi-ratings (+ Elo) vs judgement + market | §4: RPS band + pool weight w > 0 + Brier/log-loss + A4 gate | Keep judgement + market |
| B | The candidate model | Directive grid vs HFPTS blend (`p_comb`) | §5: `compare_candidates` on held-out + A4 gate | Keep the directive grid |
| C | The calibration map | Fitted temperature (Platt if bias shown; Dirichlet for 1X2) vs interim band map | §6: beats band map AND prior-shift null on held-out Brier AND log-loss + A4 gate | Keep the interim band map |

**Nothing auto-applies.** Every "ship" verdict from the point estimates
still needs the A4 harness PASS **plus Peter's approval**, then shadow
promotion (A7) before any live use.

---

## 1. Prerequisites (all must hold; if any fails, the fit waits)

1. **30 scored days** of G.O.A.T.'s own daily boards exist (2 Dec 2026
   through day 30), each with `results.json` settled from gismo +
   BetExplorer under the A5 score path.
2. **A5 all-candidate outcome rows** are complete: `learning.py` has
   written one row per candidate, picked or not, for every scored fixture
   (`learning_health_check.py` exit 0: closing rows ≥ 80% OK, outcomes
   ≥ 80%). Unpicked scoreline-derivable candidates (1X2 / Over-Under 2.5 /
   BTTS) are present with `picked=false` — otherwise the fit trains on
   selection-biased winners only. Verify the picked/unpicked counts
   before proceeding; a day with only picked rows is a data defect, not a
   training set.
3. **Closing prices** are present per A5/E2 priority (SportyBet own close
   → Pinnacle via OddsPapi history → Pinnacle live sampling → The Odds API
   fallback-only). The market benchmark is the **de-vigged** price; the
   de-vig method in force at fit time is the E5 method (OO-EPC now, FL-GLM
   fitted at the gate per P3) — record which one was used.
4. **Per-league counts:** ≥ 30 held-out fixtures per league claimed
   separately (see §2); leagues below that are pooled globally only.
5. **Pi-ratings enrichment live** (E1): `pi_ratings.py` publishes the
   §2.1 feature contract of `catboost_pi_ratings_design.md`, and the
   contract has been verified against real packets. If E1 has not
   published, Decision A does not run (Decisions B and C may still run).
6. **CatBoost fit environment available** (CatBoost installed, version
   pinned and recorded). If unavailable, Decision A does not run — never a
   from-scratch reimplementation, never a substitute learner.
7. **A4 gate harness ready:** `significance_gate.py`
   (`gate_check_for_review`, `significance_accept_gate`, `bootstrap_ci`)
   runs clean on the current scored population, and the 06:30 review has
   been reporting the triptych (P5 diagnostics) per family.
8. **Findings-register entry opened** for the fit (date, operator,
   scored-day range, n rows) before any step runs, so the outcome is
   recorded whatever it is.

---

## 2. Data build (steps 1–4, in order — no step is skipped)

### Step 1 — Freeze the ledger snapshot
Copy (never move) the scored archive to a dated fit directory
`daily-runs/<fit-date>/fit_day30/`:
`learning_rows.jsonl` (all-candidate outcome rows), `results.json`,
`closing_rows.jsonl`, `manifest.json` per day. Record sha256 of each input
file in the fit manifest. The daily pipeline keeps running on the live
files; the fit reads only the frozen copies.

### Step 2 — Build the fixture-level dataset
One row per fixture with a result:
- **Target:** FT result (1X2 class 0/1/2) for Decision A; per-candidate
  binary outcomes (won/lost, push handled per the A5 grader — quarter
  lines split, Over 2.5 at exactly 2 goals is a half-loss, void is a push)
  for Decisions B and C.
- **Features (Decision A):** the §2.1 contract of
  `catboost_pi_ratings_design.md` (pi-ratings, Elo, model_core lambdas,
  league base rates, optional rest days). **No market odds as features.
  No post-kickoff information. No outcome-derived features.**
- **Point-in-time check:** for every fixture, assert each feature's
  source timestamp is strictly before kickoff. Rows failing the check are
  dropped and counted in the manifest (never repaired, never imputed).
- **Thin-data flag:** fixtures with a shrunk pi-rating (promoted/new
  team, thin league) carry `thin_data: true`; the evaluation reports thin
  vs covered separately (§4).

### Step 3 — Chronological split
- **Train:** scored days 1–23. **Held-out:** scored days 24–30
  (~1,260 fixtures at ~180/day). No random split.
- **Fitting uses train only. Judging uses held-out only.** Any number
  computed on train and reported as a result is labelled training, not
  evidence. The calibration-map fits (temperature/Platt/Dirichlet) are
  fitted on train and judged on held-out; the prior-shift null's strength
  is fitted on train and the null is evaluated on held-out.
- **MinN check:** held-out n must be ≥ 300 (A4 minN) for any verdict
  other than `insufficient-data`. At ~180 fixtures/day × 7 days this is
  satisfied with margin; if a data shortfall puts held-out n < 300, the
  verdict is `insufficient-data` and the fit stops (re-run at day 60).

### Step 4 — Baseline numbers (before any fit)
On held-out, compute and record for the record (no judgement yet):
- Market (de-vigged) RPS, Brier, log-loss on 1X2; market Brier/log-loss
  per binary candidate.
- Interim band map's held-out Brier/log-loss per family and overall.
- Prior-shift null (strength fitted on train,
  `model_core.fit_prior_shift_strength`, base rate = league long-run
  share from `league_anchor`): held-out Brier/log-loss. **The null is a
  benchmark only** — its fitted strength never ships (shipping any
  prior-shift calibration is NOT approved).
- The current judgement board's held-out RPS / Brier / log-loss and its
  log-pool weight vs the market (`model_core.log_pool_weight`).

---

## 3. Decision A — CatBoost + pi-ratings learner

Design: `catboost_pi_ratings_design.md`. Steps:

1. Train CatBoost on train (features §2.1, target 1X2, seed fixed and
   recorded, hyperparameters recorded). No feature search at the gate —
   the feature set is the design's, not a fresh search.
2. Predict held-out 1X2 probabilities. Compute **RPS** (football
   convention, for reporting), **Brier**, **log-loss**, and the
   **log-pool weight w** vs the de-vigged market
   (`model_core.log_pool_weight` on the held-out 1X2 home-win leg and,
   separately, on each leg as a binary outcome — report all three).
3. **Ship bar (ALL must hold):**
   - RPS in the realistic band **0.1925–0.21** and competitive with the
     market's ~0.19 bar (the model must be within striking distance of
     the market, not merely better than a coin flip; if it cannot beat
     the 0.2054–0.2087 ceiling band on G.O.A.T.'s leagues, the verdict
     is NO-FLIP — keep judgement + market);
   - pool weight **w > 0** with the A4 harness's paired-score CI
     excluding zero (w = 0.000 fails however good the RPS looks —
     Pitcan 2026 found exactly 0.000 for a tuned Dixon-Coles model);
   - held-out **Brier beats the market by ≥ 0.002 AND log-loss beats
     the market** (`model_core.evaluate_vs_market`, held-out);
   - **A4 gate passes** (`significance_gate.gate_check_for_review`:
     minN 300, effect floor 0.002, 95% bootstrap CI, trials-deflated).
4. **If all four hold:** verdict `ship` (point estimate). Still needs the
   harness PASS plus **Peter's approval**, then **shadow first (A7)**:
   shadow picks, promotion bar n ≥ 150 settled rows + log-loss beating
   the de-vigged fair + ROI ≥ 0, owner-gated flips.
5. **If any fails:** verdict `no-flip` (or `insufficient-data` if
   held-out n < 300). Record it in the findings register with the four
   numbers, keep judgement + market, and re-run the fit at day 60 with
   the deeper archive. **NO-FLIP is a legitimate outcome.**

---

## 4. Decision B — Directive grid vs HFPTS blend

1. On held-out, compute per binary candidate:
   - **Grid probabilities:** the directive grid (Dixon-Coles-type 11×11
     goals grid from `model_core.match_probabilities` with the fitted
     per-league rho from §7 and lambdas from §2.2 of the B1 design).
   - **Blend probabilities:** `model_core.hfpts_blend` — the HFPTS blend
     `p_comb = (3·p_mkt + W·p_stats)/(3+W)` with W the summed
     reliability-weighted source weight, p_stats edge-ceilinged first
     (`hfpts_edge_ceiling`, +0.08).
   - **Market probabilities:** de-vigged (E5 method in force).
2. Run `model_core.compare_candidates(grid, blend, market, outcomes,
   held_out=True)` per market family and overall.
3. **Ship bar:** verdict `grid` or `blend` from `compare_candidates`
   (winner beats the market on Brier by ≥ 0.002 AND on log-loss, and
   beats the other candidate by ≥ 0.002) **AND** the A4 harness PASS on
   the winner-vs-market difference. A `tie` verdict keeps the incumbent
   (the directive grid). A `no-flip` verdict keeps the grid. An
   `insufficient-data` verdict stops the decision.
4. Record the verdict, the three Brier/log-loss numbers, and the gap in
   the findings register. A `blend` win still needs Peter's approval and
   shadow promotion (A7) before any live use.

---

## 5. Decision C — Fitted calibration map

Candidates, in order of preference (first that passes its bar ships; the
rest are not tried as fallbacks to shop for a pass):

1. **Temperature scaling** (`model_core.fit_temperature` /
   `apply_temperature`): 1-parameter T on logit(p). Fit T on train,
   judge on held-out.
2. **Platt (a, b)** (`model_core.fit_platt` / `apply_platt`): fitted
   separately, used **ONLY if a base-rate bias is shown** on scored rows
   (mean forecast minus base rate, per family, with the A4 CI excluding
   zero). Temperature cannot move the base rate (maps 0.5 → 0.5); the
   Platt intercept is the remedy. If no bias is shown, Platt is not
   fitted.
3. **Dirichlet calibration** (`model_core.fit_dirichlet` /
   `apply_dirichlet`): for **1X2 only** (3-class). Binary markets (O/U,
   BTTS, DNB) use temperature/Platt. Fit (W, b) on train with the L2 pull
   to identity, judge on held-out.
4. **Isotonic: last, if ever.** Manokhin & Grønhaug 2026: isotonic
   worsened log-loss on average (+3.22%); Platt improved it in only
   49.8% of runs. Isotonic is not fitted at this gate. If a future gate
   proposes it, it must beat temperature AND Platt AND the band map AND
   the prior-shift null on held-out Brier AND log-loss.

**Ship bar for the fitted map (ALL must hold):**
- Held-out **Brier improves AND log-loss improves** vs the **interim band
  map** (Foster & Hart 2026: beating the market on Brier alone does not
  guarantee beating it on log-loss — require both).
- Held-out **Brier improves AND log-loss improves** vs the **prior-shift
  null** (Zając & Dyrek 2026: a prior shift cut ECE 0.10 → 0.015 while
  Platt/isotonic made forecasts worse — the null is a strong benchmark,
  and the fitted map must beat it).
- **A4 gate passes** on both comparisons (minN 300, effect floor 0.002,
  95% bootstrap CI, trials-deflated — the two comparisons count as two
  trials).
- **Per-family parameters only with enough data:** a per-family map is
  fitted only for families with ≥ 300 held-out legs; thinner families
  keep the global map. No per-family fit on < 30 days of picks.

**If the bar holds:** verdict `ship` (point estimate) → harness PASS →
**Peter's approval** → the fitted map replaces the interim band map from
the next morning's run, with the old map recorded in the manifest for
rollback. **If any part fails:** verdict `keep-band-map` — the interim
band discounts stay live, the failure is recorded with all four numbers
(map vs band map, map vs null, Brier and log-loss), and the map is
re-fitted at day 60. **Keeping the band map is a legitimate outcome.**

---

## 6. Per-league rho and reliability cells

1. **Per-league rho:** `model_core.fit_rho_by_league` on train scorelines
   with model lambdas attached (same estimator as the live path).
   Leagues with < 30 matches return `insufficient-data` (rho 0.0) — never
   a fitted value from thin data. A fitted rho is used only inside the
   grid for Decision B and the live path after approval; rho is fitted
   per league because the low-score effect is league-dependent (and can
   be negative — Nolan et al. 2026 found negative goal dependence in the
   EPL; `fit_rho` searches rho in [−0.50, 0.50] in both directions, and
   the fit must never force λ₃ > 0: the bivariate-Poisson shared
   component cannot represent negative dependence, the Dixon-Coles τ can).
2. **Per-league reliability cells:** `model_core.calibration_by_league`
   on held-out rows, banded on market probability (the plan SS15 map
   bands are implied-probability bands). Cells are descriptive — the
   fitted map replaces the interim one only under §5's bar.
3. Record per-league rho, n matches, n low scorelines, and log-likelihood
   improvement vs rho = 0 in the fit manifest.

---

## 7. The A4 gate (applies to every decision)

- `significance_gate.py`: `significance_accept_gate` /
  `gate_check_for_review` — minN 300, effect floor 0.002, 95% bootstrap
  CI (1,000 bootstraps), **never auto-apply**. Trial counts deflate the
  bar (`deflated_floor`, `adjusted_ci_level`) — Decisions A, B, and C
  together are multiple trials; the gate is run with the trial count.
- The gate's verdict is recorded in the findings register and cannot be
  overridden except by Peter.
- **Calibration gate (C13):** any calibration factor is accepted only if
  0.7 ≤ factor ≤ 1.0 **AND** Brier improves (`b_after < b_before`)
  (`model_core.calibration_factor_accepted`).
- **RPS** is the football convention for reporting; **log-loss** is a
  primary gate metric alongside Brier (Wheatcroft 2019).

---

## 8. NO-FLIP — what it means and how it is recorded

NO-FLIP means: the fitted model (or map, or blend) does not beat the
market / the incumbent on held-out data under the gate, so nothing
changes. It is recorded, not hidden:

- **Where:** the findings register (one entry per decision: verdict,
  n, the four numbers, the gate result, the date) + the fit report file
  `daily-runs/<fit-date>/fit_day30/fit_report.md` + the fit manifest.
- **What stays:** the interim band map, the judgement board, the
  directive grid, the current slips. Nothing is reverted because nothing
  was changed.
- **What happens next:** the fit is re-run at day 60 with the deeper
  archive. A NO-FLIP at day 30 does not cancel the day-60 fit, and a
  NO-FLIP at day 60 does not cancel day 90. The honest expectation,
  given Pitcan 2026 (pool weight 0.000 for a tuned Dixon-Coles model vs
  the close), is that NO-FLIP is the **likely** outcome for Decision A
  on top leagues — the fitted model's legitimate roles are a calibrated
  fallback, a totals/handicap engine, and a cross-check, never a claimed
  edge over the market.

---

## 9. If the fit fails (not NO-FLIP — an actual failure)

| Failure | Response |
|---|---|
| Held-out n < 300 | Verdict `insufficient-data`; stop; re-run at day 60. |
| Data defect (missing days, picked-only rows, failed point-in-time check on > 5% of rows) | Stop; fix the pipeline (A5/A4 owners); re-run the fit only after the defect is fixed and recorded. No fit on defective data. |
| Fit crashes / runs out of time | No partial application. The live board is unaffected (the fit never touches live files). Diagnose, record, re-run. |
| Gate harness errors | Stop; the gate is the decider — a fit without a working gate is not a fit. |
| A fitted map ships and then miscalibrates live | Roll back to the interim band map (recorded in the manifest), record the rollback in the findings register, and suspend that map pending review. The 06:30 review's triptych (P5 diagnostics) is the detector. |

---

## 10. Fit artifacts (what a fit leaves behind)

`daily-runs/<fit-date>/fit_day30/`:
- `fit_manifest.json` — input file sha256s, scored-day range, n train /
  n held-out (overall + per league), feature-schema version, CatBoost
  version + seed + hyperparameters (if Decision A ran), de-vig method in
  force, point-in-time check counts, thin-data counts.
- `fit_report.md` — the three verdicts with all numbers, the gate
  results, the NO-FLIP/ship recording, Peter's approval (or its absence).
- `fit_decision_a.json` / `fit_decision_b.json` / `fit_decision_c.json` —
  machine-readable verdicts (verdict, winner, n, Brier, log-loss, RPS,
  pool weight, gate result).
- Saved CatBoost model file, **only if Decision A ran and shipped**
  (plus its feature-schema version). No artifact, no claim.

---

## 11. What is NOT in the fit

- No Kelly/staking, no sizing, no portfolio logic (the 16-item
  NOT-to-import list stands — all Kelly/staking papers excluded).
- No Under-direction selections, no Under-direction markets as fit
  targets (rule 17). P(Under 2.5) is computed model-internally only.
- No Kaunitz consensus-outlier screen (P8 — NOT approved, NOT built).
- No shipped prior-shift calibration (NOT approved — the prior-shift
  function exists only as the §2/§5 null benchmark).
- No isotonic calibration at this gate. No deep net. No market-odds
  features. No fit on the 1-day archive or on football-data history as
  production training data.
