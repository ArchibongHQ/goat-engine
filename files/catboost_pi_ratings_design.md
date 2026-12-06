# A8 — P4 design: CatBoost on pi-ratings as G.O.A.T.'s first fitted model

**Status:** DESIGN ONLY — no fit is run, no model is trained, no library is
installed. The fit happens only at the 30-day gate, under the A4 gate, per
the day-30 fit runbook (`day30_fit_runbook.md`). Approved by Peter
1 Dec 2026 ~19:50 WAT (arXiv proposals P4).

**Sources:** Yeung et al. 2023, "Evaluating Soccer Match Prediction Models:
A Deep Learning Approach and Feature Optimization for Gradient-Boosted
Trees", arXiv:2309.14807; Bunker, Yeung & Fujii 2024 (survey),
arXiv:2403.07669; Constantinou & Fenton 2013 (pi-ratings, JQAS — the
foundational paper, not on arXiv). Full citations in `research_note.md`.

## 1. The decision (settled in advance, not re-litigated at the gate)

- **First fitted model: CatBoost + pi-ratings (+ Elo).** Not a from-scratch
  feature search, not a neural net.
- **Why:** on the 2023 Soccer Prediction Challenge, CatBoost on pi-ratings
  was the optimal choice for win/draw/loss probabilities (validation RPS
  0.2085); deep models (Inception+Transformer+MLP 0.2098, LSTM 0.2105) did
  not clearly beat it. The survey's conclusion: "gradient-boosted tree
  models such as CatBoost, applied to soccer-specific ratings such as
  pi-ratings, are currently the best-performing models on datasets
  containing only goals as the match features" (best reported RPS 0.1925,
  accuracy 55.82%).
- **Gate metric:** RPS, realistic band **0.1925–0.21**, market bar **~0.19**
  — PLUS the P1 pool-weight test (**w > 0** vs the market, per the A4 gate).
  A model that beats the RPS band but earns pool weight 0.000 does not ship.
- **Realistic ceiling:** the 2017 Soccer Prediction Challenge head-to-head
  puts the ceiling for any goals-only rating at **RPS 0.2054–0.2087**. If
  CatBoost+pi-ratings cannot beat that band on G.O.A.T.'s leagues, the
  honest outcome is to **keep judgement + market** (NO-FLIP for the
  learner, recorded as such — not a failure).
- **Deep-learning rule:** deep-learning alternatives are NOT built unless
  they beat CatBoost on the **same held-out set** under the **same gate**.

## 2. Feature contract (what the learner takes — E1's schema handshake)

E1's `pi_ratings.py` enrichment publishes per-fixture pi-ratings. **E1 has
not published a schema yet** (checked 1 Dec 2026 ~19:54 WAT: E1's staging
dir holds football-data wiring only, no pi-ratings artifact). This design
states exactly what the learner takes, so E1 can publish to it. The
handshake is **pending**; the fit cannot run until E1 publishes and the
contract below is verified against real packets.

### 2.1 Features (goals-only, per fixture)

| # | Feature | Source | Notes |
|---|---|---|---|
| 1 | `pi_home` | E1 pi-ratings | Home team's **home** pi-rating (pi-ratings are venue-split: each team carries a home and an away rating) |
| 2 | `pi_away` | E1 pi-ratings | Away team's **away** pi-rating |
| 3 | `pi_diff` | derived (1 − 2) | Home minus away; the single most informative rating feature |
| 4 | `elo_home`, `elo_away` | beyondELO (already in packets) | As published; no re-derivation |
| 5 | `elo_diff` | derived (4) | Home minus away |
| 6 | `lambda_home`, `lambda_away` | `model_core.lambdas_from_team_records` (xG-first, goals fallback, rule 20) | The Dixon-Coles grid's marginals, as features — stats-only, never market-derived |
| 7 | `league_p_home`, `league_p_draw`, `league_p_away` | `model_core.league_anchor` (football-data league base rates) | Long-run base rates as features; the model learns deviations from base rate, it does not have to rediscover them |
| 8 | `rest_days_home`, `rest_days_away` (optional) | Packet / gismo | Only if present in the packet; missing is neutral (no imputation, no guessing) |

### 2.2 Hard exclusions (leakage / circularity)

- **NO market odds as features.** Not SportyBet odds, not Pinnacle, not any
  price. Pitcan's error checklist (arXiv:2608.11505 §1): supplying odds to
  a classifier and then comparing its accuracy against the book is an
  evaluation error. The market is the **benchmark only**.
- **NO post-kickoff information.** Every feature must be computable from
  data strictly before kickoff. Pi-ratings are point-in-time: the rating
  snapshot used for a fixture is computed from results strictly before
  that fixture's kickoff; the football-data refresh timing is recorded in
  the fit manifest so the point-in-time claim is checkable.
- **NO outcome-derived features.** Nothing built from the fixture's own
  result, scoreline, or closing price.

### 2.3 Target

- **1X2 outcome** (3-class: home / draw / away) for RPS. The CatBoost
  model predicts 1X2 only. Other markets (totals, BTTS, AH, DNB) continue
  to come from the Dixon-Coles grid (B1) — the learner does not price
  them, and the fit does not judge it on them.

## 3. Training data

- **One row per fixture with a result**, built from the A5 all-candidate
  outcome rows (`learning.py` — one row per candidate, picked or not).
  The fixture row takes the fixture's FT result as the target and the
  kickoff-time feature snapshot above. Unpicked candidates matter for the
  calibration-map fit (Part C of the runbook); the CatBoost fit uses the
  fixture-level outcome.
- **Chronological split:** train on scored days 1–23, held-out on scored
  days 24–30 (~1,260 fixtures held out at ~180/day). No random split —
  a random split leaks the future into training (form, ratings, and
  league state are all time-ordered).
- **Per-league minimums:** a league contributes to a per-league claim only
  with ≥30 held-out fixtures; below that, the league is pooled into the
  global evaluation only and carries no per-league verdict.
- **Never train on:** the 1-day archive; football-data history as the
  production fit (D3 is method validation only — it may check that the
  pipeline runs and that rho ranges are sane, never as the production
  training set); any row whose feature snapshot is not provably
  pre-kickoff (such rows are dropped and counted, never repaired).

## 4. Thin data (promoted/new teams, thin leagues)

- Pi-ratings need goal history. A promoted team, a new team, or a thin
  league gets a **noisy rating**: shrink it toward the league mean with
  `model_core.shrink_to_league_base` / `shrink_rate_to_league_mean`
  (10-match prior, as in the backtest) and flag the fixture `thin_data`.
- A thin-data fixture still gets a prediction (every fixture gets a
  market), but the fit's held-out evaluation **reports thin vs covered
  separately** — a model that looks good only because it never faces thin
  fixtures has not been measured honestly.
- A team with **zero** prior matches in the rating history gets the league
  mean rating exactly (n = 0 → league mean) and the strongest thin flag;
  no rating is invented.

## 5. Runtime (honest dependency statement)

- **Verified 1 Dec 2026 in this VM: `sklearn`, `catboost`, and `numpy`
  are all absent** (all three imports fail; Python 3.12.3). `model_core.py`
  is stdlib-only by design and stays that way.
- The CatBoost fit therefore runs in a **separate fit environment** with
  CatBoost installed (e.g. `pip install catboost`, pinned version recorded
  in the fit manifest), or it does not run at all.
- **If CatBoost is unavailable at day 30, the fit does not run.**
  The outcome is NO-FLIP / keep judgement + market — never a
  from-scratch reimplementation of gradient boosting in stdlib, never a
  substitute learner chosen at the gate. The learner is CatBoost or
  nothing, by this design.
- **Artifacts of a fit (if it runs):** the saved CatBoost model file +
  feature-schema version + training manifest (scored-day range, n train /
  n held-out, point-in-time checks passed, CatBoost version, seed,
  hyperparameters, RPS + pool weight + Brier + log-loss on held-out) in
  the dated run archive. No artifact, no claim.

## 6. Evaluation (what "wins" means — all four must hold)

1. **RPS** on held-out 1X2 beats the realistic band (0.1925–0.21) **and**
   the market's ~0.19 bar is the comparison — the model must be within
   striking distance of the market, not merely better than a coin flip.
2. **Log-pool weight w > 0** vs the market (`model_core.log_pool_weight`),
   with the A4 harness's paired-score CI excluding zero. w = 0.000 fails
   however good the RPS looks.
3. **Brier and log-loss** on held-out 1X2 beat the market's (the same bar
   as `evaluate_vs_market`: Brier by ≥ 0.002 and log-loss strictly better).
4. **A4 significance gate passes** (`significance_gate.gate_check_for_review`:
   minN 300, effect floor 0.002, 95% bootstrap CI, trials-deflated,
   never auto-apply). A "ship" from the point estimates still needs the
   harness PASS **plus Peter's approval** before anything flips.

## 7. Ship path (if all four hold)

- **Shadow first (A7):** the fitted model's picks are recorded as shadow
  (`track: shadow`), priced and settled like real ones, never in a real
  slip, never booked. Promotion bar: n ≥ 150 settled rows + log-loss
  beating the de-vigged fair + ROI ≥ 0, with demotion rules and kill
  switches, owner-gated flips.
- The interim band map stays live until the fitted calibration map ships
  under Part C of the runbook. The learner and the calibration map are
  separate ship decisions; either can NO-FLIP independently.

## 8. What this design does NOT do

- No fit now. No training on the 1-day archive. No Kelly/staking.
- No Under-direction selections (rule 17) — the learner predicts 1X2;
  nothing in it can emit an Under pick.
- No market-odds features, no post-kickoff features, no invented ratings.
- No deep net, no from-scratch feature search, no GBM other than CatBoost.
