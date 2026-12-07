# D16 — Derived swap threshold (design now; fitted at the 30-day gate)

**Status:** DESIGN ONLY. No code changed, no fitted value produced, no pipeline or cron change.
**Date:** 3 Dec 2026 (WAT).
**Decision:** D16, approved by Peter Archibong 3 Dec 2026 — "Derived swap threshold from measured σs — design now, fitted at the gate (interim ε = 2pts)" (`~/workspace/user/files/goat-engine-verifier-decisions-2026-12-03.md`).
**Author:** Builder F (design docs), G.O.A.T. Phase 1 engine build.
**Staging:** `~/workspace/scratch/phase1-engine-build/slice-f-design-docs/`

## 0. What this document is

This document designs the **successor** to the current fixed swap threshold. It does **not** change the rule now. The pure-ĉ swap rule (NE32) stays exactly as it is:

- Swap iff the target's ĉ exceeds the selection's ĉ by more than **ε = 2 pts** (interim), and the target is honestly priced (EV ≥ −δ, δ = 5 pts). Live code: `goal_verifier.py:230` (`SWAP_MIN_CHAT_GAIN_PTS = 2.0`), `goal_verifier.py:723–791` (swap rule, no EV/price condition beyond honesty).
- The derived threshold in §2 replaces ε **only after** it is fitted on G.O.A.T.'s own scored picks at the 30-day calibration gate and passes the acceptance gate in §5.

## 1. Sources

| Source | What it contributes |
|---|---|
| Ahmadi, Alavi & Alavi 2026, arXiv:2611.11819, "When Should AI Overturn a Human Decision? Controversy at the 2026 World Cup and a √(2/π) Solution" | The threshold *form*: overturn iff the measurement exceeds √(2/π)·σ²_AI/σ_H. Verified on arxiv.org/abs/2611.11819 by the arXiv probe (probe §Q2). |
| arXiv probe 2, 3 Dec 2026, §Q2 (`~/workspace/research_notes/goat-arxiv-probe-20261203/ARXIV_PROBE_20261203.md`) | Mapping of the paper onto G.O.A.T.: σ_engine = engine's ĉ error from scored picks (spread of outcome − ĉ per family); σ_verifier = verifier's recomputation error from the adjudication re-grade; re-estimated at the weekly review. |
| NE30 objective design, §3.5 (`~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne30-objective-design/OBJECTIVE_DESIGN.md`) | Current swap rule: target ĉ exceeds selection ĉ by > ε (2 pts) and target honestly priced; swaps optimise win probability, not edge gain. |
| NE30 §1.2 / §4.3 | ε = 2 pts as the "within a hair" tie margin; weekly review as the only forum where a parameter changes; minN 300 significance gate. |
| D23 (approved) / Q15 (Passos 2025, arXiv:2512.04480) | Fitting rule: verifier + calibration fit on **outcomes**, never on past decisions. The σs below are estimated from scored outcomes and re-grades, never from the engine's past verdicts. |
| D15 (approved) / Q1 (Wheatcroft 2019, arXiv:1908.08980) | Log-loss is the primary gate metric; the P1 pool-weight gate (D1) is the acceptance gate for any fitted component. |

## 2. The rule (form, not a number)

Map the paper's roles onto G.O.A.T.:

- **Human call (σ_H)** → the **engine's** selection: its claimed calibrated probability ĉ carries error σ_engine.
- **AI measurement (σ_AI)** → the **verifier's** recomputation: its independent ĉ for the same market carries error σ_verifier.

The derived swap threshold is:

```
τ = √(2/π) · σ²_verifier / σ_engine
```

and the swap rule becomes:

```
swap iff  ĉ(target) − ĉ(selected) > τ   AND   target honestly priced (EV ≥ −δ)
```

with τ expressed in probability points (the same units as ε = 2 pts today).

**Direction of the scaling (the point of the formula):**

- When the verifier is much more precise than the engine (σ_verifier small relative to σ_engine), τ shrinks and more swaps fire — the verifier's disagreement is worth acting on.
- When the verifier is noisy (σ_verifier large), τ grows and fewer swaps fire — the verifier's disagreement is mostly its own error.
- When σ_verifier ≈ σ_engine, τ ≈ 0.8 · σ_engine — the threshold is on the order of the engine's own error scale, which is the right order of magnitude for a "is this gap real?" test.

**τ is a threshold on the ĉ gap, not a new selection key.** Selection stays the NE30 §1.2 objective function (honest set → max ĉ → EV tie-break within ε). The derived τ replaces only the swap clause (C) gap test and, by symmetry, the tie margin ε used in the verifier's best-pick check (NE30 §3.5, Q2) — see §6, open question 2, which is a decision for Peter, not something this design settles silently.

## 3. How σ_engine is estimated

**Definition.** σ_engine is the standard deviation of the engine's ĉ error on scored picks:

```
e_i = outcome_i − ĉ_i,   outcome_i ∈ {0, 1} (settled W/L only; pushes excluded),
σ_engine = sd(e)  over the scored population, per family.
```

**Data source.** The scored outcome rows the pipeline already produces: `learning.py` / `outcomes.jsonl` (one row per candidate, picked or not — the anti-selection-bias dataset; `learning.py:47–58`), graded by `scoring.py` (`grade_pick`, `score_board`). Use **picked selections only** for σ_engine (the swap rule governs picks, and unpicked candidates' ĉs were never exposed to the swap decision). This is estimation on outcomes, per D23 — never on the engine's past verdicts or on whether past swaps were "right".

**Per family, not global.** The probe specifies "the spread of outcome − ĉ per family". A totals pick's ĉ error and a corners pick's ĉ error are different quantities (different base rates, different λ paths, different calibration bands). Estimate σ_engine separately for each rule-19 low-variance family with enough scored picks; pool families only where the per-family n is below the minimum in §4. Pooling rule (to be fixed at the gate, not now): pool the smallest families into a single "other" bucket only if per-family n < 50; never pool a family with n ≥ 50 into another family's σ.

**Estimator details.**

- Use the **sample standard deviation** of e_i (Bessel-corrected, ddof=1). Do not use RMSE: RMSE conflates bias (mean error, i.e. miscalibration) with spread, and the threshold formula wants the spread. Report the mean error (bias) alongside σ_engine as a diagnostic — a large bias means the calibration map, not the swap threshold, is the thing to fix.
- Because outcome is binary and ĉ ∈ [0,1], e_i is bounded in [−1, 1] and its distribution is two-point per ĉ level, not Gaussian (see §7 caveats). The standard deviation is still the correct scale parameter for the formula's shape; the Gaussian assumption is about the *derivation*, not about requiring the data to be Gaussian.
- **Minimum sample:** no σ_engine is estimated for a family with fewer than 100 settled picks (minN discipline; NE30 §4.3 uses minN 300 for weight/rule changes — σ estimation is a parameter estimate, and 100 is the floor below which the estimate is too noisy to trust; the gate in §5 applies the stricter test). Below the floor, that family keeps the interim ε = 2 pts.
- **Window:** rolling scored population (the same rolling window the calibration map uses, NE30 §4.3), so old-data decay (Q12: the market gets sharper; Maimone & Yasseri 2019) is respected. Do not accumulate indefinitely.

## 4. How σ_verifier is estimated

**Definition.** σ_verifier is the standard deviation of the verifier's recomputation error: the difference between the verifier's independently recomputed ĉ for a market and the "true" ĉ for that market as established by the adjudication re-grade.

```
d_i = ĉ_verifier,i − ĉ_adjudicated,i,   σ_verifier = sd(d)  over re-graded picks, per family.
```

**Data source — the adjudication re-grade.** The verifier's Q2 already recomputes ĉ from the record (`goal_verifier_evidence.py`, `_recompute` family branches; Skellam cross-check, MODEL_INCONSISTENT if > 3 pts apart). The adjudication (independent re-grade of selections against their own data + full-market mapping, NE30 §4.3 monthly adjudication; the 2 Dec adjudications are the precedent) produces an independent ĉ per pick. The difference between the two is the verifier's error **as measured against an independent re-grade**, not against the engine — that independence is what makes σ_verifier meaningful rather than a restatement of engine–verifier agreement.

**Practical procedure (to be run at the gate, not now):**

1. Take the scored population's picks that were independently adjudicated (the monthly full-board adjudication sample; at the gate, the first scored month's adjudication).
2. For each adjudicated pick, record ĉ_verifier (the verifier's Q2 recomputed ĉ from the run record) and ĉ_adjudicated (the adjudicator's recomputed ĉ from the same fixture's data).
3. d_i = ĉ_verifier,i − ĉ_adjudicated,i; σ_verifier = sd(d) per family, same family split and minimum-n floor as §3.
4. Report the mean of d_i (verifier bias) alongside σ_verifier. A systematic verifier bias (e.g. the verifier consistently recomputes 2 pts high on corners) is a verifier bug to fix, not a σ to absorb into τ.

**Fallback if the adjudication sample is too small.** If fewer than 100 adjudicated picks exist per family at the gate, σ_verifier may be estimated provisionally from the verifier's own internal cross-check: the gap between the verifier's recomputed ĉ and the engine's ĉ on picks where the adjudication later confirmed the engine's number (i.e. adjudicated SUPPORTED with no best-alternative). This is explicitly second-best — it conditions on agreement, which biases σ_verifier downward — and must be labelled provisional in the gate report, with the full adjudication-based estimate replacing it at the next weekly review. Do not silently use the fallback as if it were the primary estimate.

**What σ_verifier is NOT.** It is not the engine–verifier disagreement rate (17.6% story agreement on the regen board is a different quantity), not the swap rate, and not the Q1 probability gap (`q1_prob_gap`, NE30 §3.5) — though the distribution of `q1_prob_gap` over scored picks is a useful sanity check on the fitted σ_verifier (same order of magnitude expected; a 10× discrepancy means one of the two is mis-measured).

## 5. Estimation procedure, cadence, and acceptance gate

**Procedure (run at the 30-day gate, then weekly):**

1. Assemble the scored population: settled picks from `outcomes.jsonl` (via `learning.py` rows), with ĉ_claimed, outcome, family, date.
2. Assemble the adjudicated subset: picks with an independent adjudication ĉ.
3. Compute σ_engine and σ_verifier per family (§3, §4), with n, mean error/bias, and the floor check.
4. Compute τ per family: τ_f = √(2/π) · σ²_verifier,f / σ_engine,f.
5. **Sanity bounds (clamps, to be confirmed at the gate — values below are proposed, not fitted):** τ is clamped to [1 pt, 8 pts]. Below 1 pt the threshold is below the noise floor of the ĉ arithmetic itself (probabilities are recorded to ~0.1 pt but the λ inputs are not that precise); above 8 pts the verifier would almost never fire and the swap path is effectively dead. A τ that hits a clamp is reported as clamped, with the unclamped value shown — a clamped τ is a signal the σs need investigation, not a number to hide.
6. Backtest on the scored population: re-run the swap decision with τ_f in place of ε = 2 pts on the historical picks and report (a) swap count vs the interim rule, (b) hit rate of swapped picks vs kept picks, (c) the engine-vs-verifier cohort comparison (`verifier_comparison.py`, NE30 §4.2) under the new threshold. This backtest is on outcomes (D23-compliant).
7. Report to the weekly review (Sundays) with the per-family table: n, σ_engine, σ_verifier, τ (clamped or not), swap-count delta, cohort hit-rate delta.

**Cadence.** Re-estimated at the **weekly review** from the scored population, like every other parameter (NE30 §4.3; probe §Q2). τ never moves daily, never moves on a single day's evidence, and never moves outside the weekly review. The interim ε = 2 pts stays in force until the first fitted τ passes the gate — including through the whole first 30 days.

**Acceptance gate (P1 pool-weight gate, D1).** The fitted τ ships only if **all** of these hold:

1. **P1 pool-weight gate (D1):** the verifier (with the fitted τ) earns log-pool weight w > 0 against the market on the scored population — i.e. the verifier's swapped picks beat the market's implied probabilities by log-loss. If w = 0, no model influences a pick, and τ stays interim. This is the same gate every fitted component must pass.
2. **Minimum sample:** every family using a fitted τ has n ≥ 100 settled picks for σ_engine and n ≥ 100 adjudicated picks for σ_verifier (or the documented provisional fallback in §4, which itself must pass the gate on its own numbers).
3. **Backtest improvement:** on the scored population, the τ-rule's swapped cohort has a hit rate no worse than the interim ε-rule's swapped cohort, and the board cohort (kept + swapped) is no worse calibrated (Brier reliability term, NE29 decomposition) than under the interim rule. "No worse" is the bar — τ is a principled replacement for a guessed constant, not a promise of a large gain.
4. **Stability:** τ does not move by more than 50% week-on-week at the first re-estimation after the gate; a larger jump triggers a re-check of the σ estimates before the new τ ships (a jump that big means the σs were unstable, not that the truth moved).
5. **Human approval:** Peter approves the fitted τ values at the weekly review before they ship (parameters change only by Peter's approval, NE30 §4.3). The gate report names the numbers; nothing auto-ships.

**If the gate fails:** ε = 2 pts stays, the σ estimates are reported as diagnostics, and the failure reason is recorded. A failed gate is not re-run the next day — it is re-run at the next weekly review with more scored data.

## 6. Interaction with the rest of the engine (what this design does and does not touch)

- **Selection (NE30 §1.2):** untouched. The objective function keeps ε = 2 pts as its internal tie margin (highest EV within ε of max ĉ) unless Peter separately decides to derive that too — see open question 2.
- **Verifier Q1 (NE30 §3.4):** untouched. Q1 compares the story engine's ĉ for the selected market with the engine's ĉ within 5 pts; τ governs swaps, not Q1 agreement.
- **Verifier Q2 best-pick check (NE30 §3.5):** the best-pick check flags an alternative beating the selection by > ε. Whether that ε becomes τ is open question 2.
- **Calibration map (NE29/D10):** untouched, but note the dependency — σ_engine is measured on ĉ, which is the calibrated probability. When the fitted beta map replaces the interim band discount (D10, at the gate), σ_engine must be re-estimated on the new ĉ; a σ_engine fitted on band-discounted ĉ does not transfer to beta-mapped ĉ. The τ fit and the calibration-map fit happen at the same gate and must use the same ĉ.
- **De-vig (D2/NE29):** untouched, but the honesty condition (EV ≥ −δ) uses the de-vigged implied probability q; a de-vig change moves EV and therefore which targets are honestly priced, independent of τ.
- **Fitting rule (D23/Q15):** the σs are fitted on outcomes and adjudication re-grades only. Never fit τ (or either σ) on the engine's past swap decisions, past verdicts, or past slip outcomes — that would bake in the decider's bias (Passos 2025, Imitation Incompleteness).

## 7. Caveats — stated plainly

1. **Gaussian/independence assumptions do not literally hold for ĉ.** Ahmadi et al. derive the threshold for independent additive Gaussian errors. G.O.A.T.'s ĉ is bounded in [0,1] (a Gaussian error model can push a probability outside [0,1] and is wrong at the boundaries — exactly where most of G.O.A.T.'s picks live, at ĉ 0.65–0.95), and the verifier's errors **correlate with the engine's** because both read the same fixture record, the same λs, and the same enrichment. The correlation means the effective independent-error variance is smaller than σ²_verifier alone suggests, so the formula as written likely **overstates** the threshold when the two engines share inputs. Treat the formula as the **shape** of the rule — threshold proportional to verifier-variance over engine-scale — not as a plug-in number.
2. **Never import √(2/π) as a magic constant.** The constant comes from the Gaussian derivation (E|Z| for a standard normal). If the error distributions are not Gaussian, the constant is wrong even if the shape is right. The fitted τ must be validated by the backtest in §5 step 6 and the P1 gate — if the backtest says a different constant (or a different shape) fits G.O.A.T.'s data better, the data wins and the constant is revised at the weekly review. The paper gives the functional form to start from, not a number to enshrine.
3. **The paper is explicitly educational, not a validated sports result.** Ahmadi et al. state the paper is intended for educational purposes; the threshold is derived for a binary offside call (referee + VAR), not a market choice among dozens of candidates on a fixture. There is no sports-betting validation in the paper. The only validation that counts is G.O.A.T.'s own scored picks passing the P1 gate (§5).
4. **σ_engine is a property of the current ĉ, not of the engine in general.** It moves when the calibration map changes (D10), when the λ construction changes, and when the league mix changes. A τ fitted on December's board does not automatically hold for January's. That is why re-estimation is weekly, not once.
5. **Small-sample σs are noisy, and τ squares the noise.** τ depends on σ²_verifier, so a 20% error in σ_verifier is a 44% error in τ. The minimum-n floors (§3, §4) and the clamps (§5 step 5) exist for this reason. Do not fit τ on a thin scored population to meet a calendar date — the gate is a data gate, not a date gate.
6. **The verifier's error is measured against the adjudication, which is itself an estimate.** ĉ_adjudicated is an independent re-grade, not ground truth. If the adjudication shares a bias with the verifier (e.g. both use the same λ path), σ_verifier is understated. The adjudication's independence (different method, full-market mapping, NE30 §4.3) is what limits this; it does not eliminate it.

## 8. Waits for the gate

Everything in this section is **not done now** and must not be started before the 30-day calibration gate:

- [ ] Estimating σ_engine and σ_verifier from scored picks (needs ~30 scored days; only 1 scored day exists as of 3 Dec 2026).
- [ ] Computing any fitted τ value, per family or global.
- [ ] Changing `SWAP_MIN_CHAT_GAIN_PTS` (2.0) or any swap-threshold code in `goal_verifier.py`.
- [ ] Changing the tie margin ε in the selection function or the Q2 best-pick check.
- [ ] The backtest in §5 step 6 and the P1 gate run for τ.
- [ ] Any weekly re-estimation cadence for τ (starts after the gate, at the first weekly review following it).

**Stays in force until the gate:** ε = 2 pts interim swap threshold; the pure-ĉ swap rule (NE32) as built.

## 9. Open questions (for Peter — do not guess)

1. **Clamp bounds for τ.** §5 proposes [1 pt, 8 pts] as sanity clamps. Are these bounds acceptable, or should τ be allowed to go to 0 (verifier always trusted) or above 8 pts (verifier effectively silenced)? The clamp choice decides how much damage a mis-estimated σ can do.
2. **One threshold or two?** Should the derived τ replace ε in **both** the swap rule (clause C) and the verifier's Q2 best-pick check (NE30 §3.5), or should the Q2 check keep ε = 2 pts while only the swap rule uses τ? One threshold is cleaner (one margin, one meaning — NE30 §7.4 recommends the same ε everywhere); two thresholds lets the audit stay sensitive while swaps stay conservative.
3. **Should the selection function's own tie margin ε (NE30 §1.2) also become derived?** This design leaves it at 2 pts. Deriving it from the same σs would unify all three margins, but the selection tie-break is a ranking choice, not an overturn decision, and the Ahmadi derivation does not cover it.
4. **Per-family τ or one global τ?** §3–§4 specify per-family estimation (the probe says "per family"). A global τ is simpler and needs less data. The per-family route is recommended because families differ materially, but if per-family n stays below the floor for thin families, Peter may prefer a global τ with per-family reporting.

## 10. Decisions — Peter-approved 3 Dec 2026

Peter approved all four questions in §9 on 3 Dec 2026, exactly as decided by the main agent from the research. These are decisions only; nothing in this document is fitted or changed until the 30-day calibration gate (§8 still applies in full).

1. **τ clamps [1, 8] pts — ACCEPTED.** The §5 sanity clamps stand as proposed. τ may not go to 0 (verifier never automatically trusted) or above 8 pts (verifier never effectively silenced).
2. **ONE τ for the swap rule AND the Q2 best-pick check.** The derived τ replaces ε in both clause C of the swap rule and the verifier's Q2 best-pick check (NE30 §3.5). No second threshold: one margin, one meaning.
3. **Selection-function tie margin stays 2 pts.** The selection function's own tie margin ε (NE30 §1.2) is NOT derived from the same σs; it remains 2 pts. It is a ranking choice, not an overturn decision, and the Ahmadi derivation does not cover it.
4. **Per-family τ with an n ≥ 100 floor.** τ is estimated per family as §3–§4 specify. Thin families whose scored n stays below 100 keep the interim ε = 2 pts until they reach the floor; there is no fallback to a global τ.

**Explicitly unchanged by these decisions:** the pure-ĉ swap rule (NE32) is untouched — this design only ever sets the threshold τ that the rule compares against, never the rule itself. The δ question (whether the swap gain should be measured on ĉ or on something else) is also untouched and stays exactly as it is.

## 11. Sources cited

- Ahmadi, Alavi & Alavi 2026, arXiv:2611.11819 — threshold form √(2/π)·σ²_AI/σ_H; educational intent; verified on arxiv.org/abs/2611.11819.
- G.O.A.T. arXiv probe 2, 3 Dec 2026, §Q2.
- NE30 objective design §1.2, §3.5, §4.3 (`~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne30-objective-design/OBJECTIVE_DESIGN.md`).
- Decision sheet D16, D1, D15, D23 (`~/workspace/user/files/goat-engine-verifier-decisions-2026-12-03.md`).
- Live code (read-only reference): `goal_verifier.py:207, 723–791` (swap rule, ε = 2 pts); `learning.py` (outcome rows); `goal_verifier_evidence.py` (Q2 recomputation).
