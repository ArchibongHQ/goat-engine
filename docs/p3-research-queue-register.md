# P3 research queue — evidence-gate register (14 Dec 2026)

Owner: Peter Archibong (ArchibongHQ)

Source: FINAL-PLAN §P3 as amended by §8 (R11/R12). P3 items move only
on P0/P1 evidence. This register changes no doctrine, no selection, no
booking and no flag. It records, per item: current shadow state, the
exact gate that must clear before promotion, the sample that gate
needs, and who owns the decision. Clearing a gate makes an item
eligible for owner review; promotion is never automatic and always
needs explicit owner approval.

## The common bar (R12, §8 — overrides every weaker bar below)

Unless an item states a stricter bar, promotion requires **all** of:

- Primary: paired Brier/log-loss vs the de-vigged market (and vs the
  named incumbent) on **all candidate rows**, day-clustered 95% CI
  upper bound **< 0**.
- **≥28 scored days** and **≥3,000 paired rows**; no single family
  **>35%** of the proof sample.
- CLV secondary only: coverage **≥80%**, league tiers unpooled.
- ROI reported with CI, **never the gate**.
- Bar dated/hashed before the shadow window it judges; a changed bar
  starts a new window.
- Explicit owner approval. Doctrine items (selector, No-Under, blend
  applied live, corners flag) additionally need that approval to name
  the doctrine change.

Sample arithmetic that governs several items: detecting a 3-point ROI
difference at odds ~1.4 needs ≈3,600 picks; a calibration bin needs
≈900 picks for 3-point accuracy. Calendar time alone proves nothing;
counts below are the gate, dates are not.

## Register summary

| ID | Item | Shadow state at 14 Dec 2026 | Gate in one line | Sample needed | Owner |
|---|---|---|---|---|---|
| P3-1 | Conditional-dependence scoreline beyond Dixon–Coles ρ | Diagnostic only: ρ = −0.10 unfitted prior, mean draw-probability shift +0.0205 vs independent Poisson over 107 fixtures; no model fitted | Own hypothesis-registry entry, then R12 vs DC incumbent **and** market | ≥28 days, ≥3,000 paired rows | Owner decision; engine/Karpathy Loop measurement |
| P3-2 | Venn–Abers probability intervals on printed confidence | Eligibility record only: bins frozen 14 Dec 2026 (see P3-2), not eligible, counting window just opened; largest family n = 91 | ≥300 settled per occupied bin **and** frozen-holdout log-loss beats identity and market (vs Beta/Platt in same shadow) | ≥300/bin, every occupied bin | Owner decision; calibration shadow measurement |
| P3-3 | Learned blend weights per league tier | ŵ = 0.000 recorded, not applied live; n = 872 picks, 9 days | ŵ CI excludes 0 under R12 sample, per tier claimed | ≥28 days, ≥3,000 paired picks (shortfall at 14 Dec: 19 days, 2,128 picks) | Owner decision; information-test measurement |
| P3-4 | APWin xG promotion review | Shadow separate column, never blended; both-team coverage 42/107 fixtures; IPW/placebo insufficient | R12 paired vs live, IPW-adjusted, placebo must not reproduce the gain; ToS/counsel clearance for paid reliance | ≥28 days, ≥3,000 paired rows | Owner decision (+ counsel on ToS); xG shadow measurement |
| P3-5 | Goals-rich promotion/retention review | Already live on 3-odds + Goal Rush ahead of its bar; harm monitor INSUFFICIENT, 0 live paired units | Retention judged on R12; harm rule can force a same-day flag before that | ≥28 days, ≥3,000 paired picks; harm flag armed at ≥30 paired units | Owner decision (kill switch human-only); harm-monitor measurement |
| P3-6 | Corners promotion review | NB shadow record-only, flag OFF, every row selectable=False; dry run 107 fixtures / 406 rows, 20 fixtures with offered lines | R12 vs Poisson **and** market, then corners-flag decision | ≥28 scored days, ≥3,000 paired rows | Owner decision (flag); NB shadow measurement |

## P3-1 Conditional-dependence scoreline models beyond Dixon–Coles ρ

- **Current state:** cheap diagnostic in `p1_shadow_report.json`
  (PR #285 wiring): DC ρ = −0.10 is an unfitted prior (clamped
  [−0.2, 0.2] in `files/dixon_coles_shadow.py`), mean draw-probability
  shift +0.0205 vs independent Poisson over 107 fixtures, plus the
  story `count_serial_rho` summary. No conditional-dependence model is
  fitted; nothing prices live candidates from it.
- **Trigger to even fit one:** the draw diagnostic must first show a
  real anomaly out of sample — held-out log-loss gain **≥0.005 nats**
  vs a constant prior on **≥500** scored fixtures
  (`files/delta_measurement.py` bar). At 14 Dec: n = 2,694, base rate
  0.2661, mean stated draw probability 0.2403 (gap −2.59 pts), gain
  +0.0098 nats **in-sample only** — the held-out leg is unproven, so
  no fit is licensed yet.
- **Promotion gate:** (1) a hypothesis-registry entry (hypothesis,
  falsifier, sample, window, Holm/FDR family) registered before
  fitting, ≤3 new hypotheses per ISO week; (2) R12 in full, paired
  against **both** the DC ρ = −0.10 incumbent space and the de-vigged
  market, on all candidate rows; (3) board replay diff explained
  pick-by-pick before any live use (same requirement as the DC space
  itself); (4) explicit owner approval.
- **Sample needed:** ≥28 scored days and ≥3,000 paired rows for the
  promotion test, on top of the ≥500-fixture held-out draw trigger.
- **Owner:** owner approves fit and promotion; measurement by the
  engine pipeline / Karpathy Loop registry.

## P3-2 Venn–Abers probability intervals

- **Current state:** eligibility record only (`files/p1_shadow_wiring.py`,
  PR #285): not eligible and never assumed. Overall calibration
  sample at 14 Dec: n = 872 over 9 days, every family
  `identity_only`, largest family n = 91 against a 300/family ladder
  bar. §8 reclassifies Venn–Abers from heavy machinery to a calibration
  candidate compared against Beta/Platt in shadow — it is not
  promoted ahead of that comparison.
- **Bins frozen 14 Dec 2026** (`venn-abers-bins-v1`,
  `files/venn_abers_bins.py`, registry H-2026-12-14-CAL
  `bin_definition`, SHA-256
  `887567a04144aa22c53d21666bcbd42f72ddb157fd9c6b61ece811f20b23167a`,
  validator-enforced): on printed confidence ĉ, per market family —
  `[0.00,0.50)`, `[0.50,0.60)`, `[0.60,0.70)`, `[0.70,0.80)`,
  `[0.80,1.00]`. Chosen a priori, no settled bin counts inspected
  (they were absent): 10-point bands matching `PLAN_BANDS`/scorecard
  bands in the 50–80 core, tails merged so a rare extreme cannot
  occupy a bin alone and block the gate. Counting window: decisive
  settled rows (W/L) dated on/after the freeze only — pre-freeze rows
  never count. The eligibility counter
  (`venn_abers_bins.eligibility_counter`, fed by
  `information_test.json` and `venn_abers_bins.py count <runs_root>`)
  reports per-family bin counts and shortfalls; a changed bin
  definition is a new hypothesis and a new window. This freezes the
  measuring stick only: no interval is printed, nothing is promoted.
- **Promotion gate:** (1) bins frozen as above **before** counting —
  done 14 Dec 2026; (2) **≥300 settled rows in every occupied bin**,
  per family (§8 R11: per bin, not per family total); (3)
  frozen-holdout log-loss beats both identity and the market, and is
  compared head-to-head with Beta/Platt on the same holdout (registry
  H-2026-12-14-CAL falsifier); (4) intervals printed only with their
  bin n; (5) explicit owner approval.
- **Sample needed:** ≥300 settled per occupied bin. With, say, five
  occupied bins that is ≥1,500 settled rows in the right places —
  bin occupancy, not total n, is the binding constraint. At 14 Dec
  the largest family total (91) does not clear even one bin.
- **Owner:** owner approves printing intervals; measurement by the
  calibration-ladder shadow.

## P3-3 Learned blend weights per league tier

- **Current state:** ŵ = **0.000** (no prior) recorded from the
  information test, **not applied live**; n = 872 picks with a
  de-vigged closing price over 9 days. Plain meaning: on this sample
  the engine showed no proven information beyond the market price, so
  a learned blend today would learn weight zero. Tiers are top5 / mid
  / obscure (`files/information_test.py`); claims language may only
  ever cover tiers where the test passes.
- **Promotion gate:** (1) R12 sample met — ≥28 scored days and ≥3,000
  paired picks; (2) ŵ day-clustered bootstrap CI **excludes 0**,
  reported with and without the prior (the prior mean 0.3 pulls ŵ
  away from 0, so the unpriorised fit is the deciding one);
  (3) the CI exclusion holds **in each league tier** whose weight
  would go live — a pooled pass does not license a tier weight;
  (4) family share ≤35%, CLV coverage ≥80% tiers unpooled;
  (5) explicit owner approval naming the live blend.
- **Sample needed:** ≥28 days / ≥3,000 paired picks minimum;
  shortfall at 14 Dec is 19 days and 2,128 picks before the sample
  leg alone can pass, and per-tier CIs may need more.
- **Owner:** owner approves any live blend; measurement by the
  information test.

## P3-4 APWin xG promotion review

- **Current state:** shadow only, separate tagged column, never
  blended into `xg`, picks unchanged. Both-team coverage 42/107
  fixtures at 14 Dec; missingness/IPW/placebo tooling exists
  (`files/p2_joint_xg.py`) and reports **insufficient**. Method is
  undocumented at source; identity and freshness gates enforced in
  `files/apwin_xg.py`.
- **Promotion gate:** (1) R12 sample — ≥28 scored days, ≥3,000 paired
  rows; (2) paired Brier/log-loss vs live (without APWin),
  **IPW-adjusted** for non-random missingness, day-clustered CI upper
  bound < 0; (3) **placebo test must not reproduce the gain** (a
  shuffled/placebo APWin column showing the same improvement falsifies
  the claim); (4) ROI reported, never the gate; (5) terms-of-service
  clearance for paid-service reliance — an owner/counsel call that
  shadow use does not settle; (6) explicit owner approval.
- **Sample needed:** ≥3,000 paired rows where APWin coverage is the
  only difference; at 42/107 both-team coverage the paired-row accrual
  rate, not the calendar, sets the date.
- **Owner:** owner approves promotion and owns the ToS/counsel
  decision; measurement by the xG shadow.

## P3-5 Goals-rich promotion/retention review

- **Current state:** unusual item — already **live** on 3-odds and
  Goal Rush ahead of its ≥14-day shadow bar, by owner order, so the
  review is retention/expansion, not promotion from shadow. The
  always-valid harm monitor (`files/goals_rich_harm_monitor.py`,
  PR #276/#281) is live and fed: status **INSUFFICIENT**, 0 live
  paired units settled at 14 Dec; reconstructed backfill (13 Dec: 5
  settled; 14 Dec: 27 pending) is kept separate and never counts
  toward the verdict.
- **Harm gate (can fire before the retention gate):** betting
  confidence sequence (α = 0.05) on pooled paired profit difference
  (with − without, per unit, bound R = 3.0); once **≥30 live paired
  units** exist, CS upper bound **< −0.02/unit** ⇒ HARM, flagged to
  the owner the same day with a recommendation. The monitor never
  flips the kill switch; that is human-only.
- **Retention/expansion gate:** R12 in full (≥28 scored days, ≥3,000
  paired picks, family share ≤35%, paired Brier/log-loss CI upper
  bound < 0; `files/promotion_bars.json` id `p0-goals-rich`). ROI is
  the harm-monitor quantity only; it is never the promotion gate.
  Expansion to any further slip category needs the same gate plus
  explicit owner approval.
- **Sample needed:** ≥30 live paired units to arm the harm flag;
  ≥28 days / ≥3,000 paired picks to judge retention.
- **Owner:** owner owns kill switch and retention/expansion;
  measurement by the harm monitor and morning scoring.

## P3-6 Corners promotion review

- **Current state:** NB corners shadow record-only
  (`files/nb_corners_shadow.py`), corners flag
  `GOAT_BATCHC_CORNERS_NB` **OFF**, every row `selectable=False`, no
  Under ever selectable. Dry run 14 Dec: 107 fixtures, 406 rows,
  only 20 fixtures offered corners lines. Dispersion per league,
  partial-pooled to prior variance ratio 1.19 (K = 30).
- **Promotion gate:** R12 in full, paired Brier/log-loss against
  **both** Poisson at the same mu **and** the de-vigged market, on
  all candidate rows, day-clustered CI upper bound < 0; ≥28 scored
  days; ≥3,000 paired rows; family share ≤35%; CLV secondary
  (coverage ≥80%); ROI with CI, never the gate. Clearing it still
  needs the corners-flag decision and explicit owner approval.
  The older `proof_bar_passes` bar in `files/corners_pricing.py`
  (≥7 held days, Brier ≤ implied, ROI ≥ 0, fair CLV ≥ 0) is
  **superseded** by R12 per §8 and must not be used to promote.
- **Sample needed:** ≥28 scored days and ≥3,000 paired corners rows;
  with ~20/107 fixtures offering lines on 14 Dec, row accrual is the
  binding constraint.
- **Owner:** owner owns the flag decision; measurement by the NB
  shadow.

## Adjacent gated items (not P3, recorded so they are not lost)

- **Copula / binary-ρ joint-slip upgrade (P2-1):** cheap honesty is
  live (naive + dependence-adjusted + conservative joint probability;
  measured ρ = 0.0458, day_sd = 0.1075, n = 2,797 settled). The heavy
  joint model is built **only if** measured residual correlation is
  materially > 0 on settled data and the upgrade clears R12; leg-sharing
  cap ≤70% stays warn-only (Goal Rush duplicate is sanctioned).
- **R22 reading list:** BLOCKED. The supplied audit file ends at §5;
  §6/§7/Appendix B are missing. Nothing is adopted sight-unseen.
  Unblocks only if the missing sections are supplied.

## How this register is used

Each morning scoring run that settles shadow rows moves the counts;
nothing in this register moves a flag. When an item's sample leg is
met, the measurement owner reports the primary metric with its
day-clustered CI against the gate above, the hypothesis-registry
outcome is recorded (rejected hypotheses stay), and the owner decides.
A failed gate is a result, not a delay: the item stays shadow, is
narrowed to where it passes, or is retired in the registry.
