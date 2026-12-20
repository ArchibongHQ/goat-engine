# Metric definitions (frozen 14 Dec 2026)

Mirror of `files/metric_definitions.py` (version `2026-12-14.1`), the
single source every printed board number is computed and labelled
from. Changing a definition is a doctrine change: update the module,
this doc, and the tests in the same commit. Never drift a call site.

The 14 Dec 2026 board audit found denominator drift (story rates over
107 fixtures in one place, 68 selections in another), mixed
conditional/unconditional probability bases in one rationale
sentence (14/68), push probability folded into "Win" (Teplice Home
+2.0 printed Win 79.0% against a true win probability of 71.1%),
template constants dressed as fixture data, and de-vig fields
describing a pick that had since changed (>5 pts stale on 46/68).

## Probability bases

- **confidence** — calibrated *unconditional* P(win), percent. Push
  is not a win and is never folded into it.
- **p_win / p_push / p_lose** — unconditional payoff split, percent,
  summing to 100. Printed together or not at all: when the split
  cannot be recovered it is unknown, never fabricated from the value
  probability.
- **conditional win** — P(win | no push) = p_win / (p_win + p_lose),
  labelled "conditional" wherever printed.
- **value probability** (`c_hat_value_prob`) — calibrated probability
  on the implied basis: win + 0.5×push on whole-line markets, the
  conditional win on Draw No Bet. This is the number value-edge
  arithmetic uses, so it is printed beside the edge.
- **raw_prob** — uncalibrated value probability (conditional for
  Draw No Bet). On push markets it is *not* a hit rate.

## Edges and EV

- **value_edge** = c_hat_value_prob − implied_prob (points).
- **raw_edge** = raw_prob minus implied_prob (points). One named
  exception: a Tier 1 synthetic leg prints raw_edge on the c_hat
  basis, equal to its value_edge, so the printed number agrees with
  its printed confidence and price.
- **claimed_raw_edge_pts** = the model claim before any printing
  basis is applied (points). On a Tier 1 synthetic leg it is
  p_model minus p_market. Quarantine labels and the ranking haircut
  judge the larger of raw_edge and claimed_raw_edge_pts, so the
  c_hat print cannot hide a claim past the 10 point line.
- **ev_value** = p_win×odds + p_push − 100 (points, unconditional).
  `None` when the payoff split is unknown.
- **implied_prob** — de-vigged fair probability, percent, on the
  value-probability basis (conditional for push markets). Shin for
  3-way partition books, power otherwise. A non-partition outcome
  set (overlapping outcomes; booksum above 1.35) is never Shin/power
  de-vigged: the fallback is the raw implied 1/odds, labelled
  `raw_implied_no_devig`, margin included. De-vig fields
  (`p_fair_live`, `edge_live_pts`, `devig_method_live`) are repriced
  after the final pick change or cleared — never left describing an
  earlier pick.

## Rates and denominators

- **story exact / aligned rate** — numerator: shipped SELECTIONs
  matching the recorded story pick exactly (market+outcome) or by
  aligned fall-through. Denominator: shipped SELECTIONs. Never all
  fixtures, never analysed fixtures. A selection with no story pick
  recorded counts in the denominator as not exact/aligned and is
  also counted as `story_pick_missing`.
- **edge report selected subset** — candidate rows flagged selected
  against the final verdicts at render time. A stored
  `edge_report_*.json` from an earlier stage is stale by
  construction and is never quoted.

## Constants are labelled as constants

A fixed policy number (the −5.0 thin-data penalty, the 2.60
league-mean prior) is printed as a policy constant / default prior,
never as fixture- or league-measured data. A book-implied total that
merely repeats the model lambda total is not a cross-check and is
not printed as one.
