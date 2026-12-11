# Per-family combined scores — batch instruction (NE13, fix 9)

Copy-paste this block into the batch prompt. It is the whole rule: every
`evaluated_families` entry must carry its family's combined score, or the
merge fails the run.

## The rule

`evaluated_families` is a dict keyed by the 16 canonical families, in
this order: `1x2`, `double_chance`, `draw_no_bet`, `asian_handicap`,
`handicap_3way`, `totals`, `asian_totals`, `team_totals`, `btts`,
`both_halves`, `halves`, `result_and_totals`, `goal_bounds`,
`to_qualify`, `corners`, `cards_shots_fouls_offsides`.

Every entry is `{"selected": bool, "reason": str, "combined_score": number}`.
No entry may omit `combined_score`, and it must be a number, never null.

## How the score is computed (same formula everywhere)

Use the rule-22 combined score you already compute for the pick (v4):

- `combined = 0.40 × Edge + 0.20 × Confidence + 0.15 × Data + 0.00 × LowVar + 0.10 × News` (Phase 7, 10 Dec 2026 — the 0.30/0.30 weights in the original draft were superseded by F-212 on 5 Dec 2026, and LowVar went to 0.00 on 10 Dec 2026). The LowVar number is still recorded in the breakdown (useful information) but weighs 0.00 and no longer moves the score. The combined score is reporting-only: it stays on the verdict and the board as a number and decides nothing — not the pick, not the slip order, not eligibility (plan §6 rule 22).
- Edge uses the **calibrated** edge: band-discounted confidence minus the
  margin-removed implied probability, clipped to [0, 20] and scaled ×5.
  For refund markets (DNB, DC, AH push lines, whole-number totals) the
  calibrated edge is the rule-25 EV edge recomputed with the
  band-discounted win probability — never the not-lose edge.
- Confidence is the raw probability minus the band gap for the
  margin-removed implied-probability band (0–10% −33, 10–20% −23,
  20–30% −18, 30–40% −15, 40–50% −11, 50–60% −11, 60–70% −9,
  70–80% −12, 80%+ −12), minus 4 for corner picks, minus any thin-data
  or weather extra. Do **not** subtract the band gap again inside the
  edge — the confidence already carries it.
- LowVar comes from the raw probability (≥75 → 100, 70–74 → 85,
  65–69 → 70, 60–64 → 50, <60 → 25). Data and News are the batch's usual
  components. Round the total to 2 decimal places.

## Which line's score a family records

- **The pick's family** records the **pick's own** combined score
  (exactly the verdict's top-level `combined_score`), even if another
  line in the same family scored higher.
- **Every other family** records its **best eligible line's** score:
  the highest combined score among that family's lines that are in the
  rule-19 low-variance set **and** not Under-direction (rule 17).
  Under-direction lines and out-of-set lines (e.g. near-certain 1.01–1.04
  shots, 1X2 Draw, favourite-side AH +1.5) never contribute — recording
  them flags the pick as outscored by a line that could never be picked.
- **A family with no eligible line records `0.0`** — never omit the
  field, never use null. (To Qualify on a non-cup tie, 3-way Handicap,
  cards/shots/fouls/offsides: almost always 0.0.)

## Selected marking (the merge enforces it)

- Exactly **one** family is marked `selected: true`: the pick's family.
- The selected family's `reason` must **not** contain the words
  "banned by rule 17" — the merge treats any family whose reason
  contains that phrase as rule-17-banned and excludes it, so a selected
  family carrying it has no eligible score and fails the run. (Say the
  Under lines are banned only on families that are not selected.)

## Worked example

Fixture with pick `Home O/U Over 0.5 @ 1.18`, combined score 61.24:

- `team_totals`: `{"selected": true, "reason": "Selected: ...", "combined_score": 61.24}`
- `totals`: best eligible line is Over 1.5 at 60.55 (Over 0.5 @ 1.03 is
  out-of-set, so it does not count) → `{"selected": false, "reason": "...", "combined_score": 60.55}`
- `to_qualify`: no such market → `{"selected": false, "reason": "Not offered on the live book", "combined_score": 0.0}`

## What the merge does with it

The merge checks that the selection is the top eligible score (within
0.5 points). If another family's eligible score is higher, the verdict
is kept but flagged `best_pick_flag: false` with `best_alternative`
naming that family, its market and its score — so pick the top eligible
line whenever the rules allow it. Missing scores, zero selected
families, or two selected families are hard failures: the run stops.

## Feature discipline feeding the confidence (D6 / D20 / D24 — Phase 1)

The confidence a combined score uses is the raw probability minus the
band gap, minus 4 for corner picks, minus any thin-data or weather
extra — and, from the Phase 1 engine build, minus the discipline
adjustments below, all of which flow through
`goat_scoring.confidence_from_raw(..., extra_discount_pts=...)` or
through the lambda path before the raw probability is computed. None
of them reads odds; no odds-derived criterion decides a selection.

- **Form (D6):** last-5 form enters only as a small nudge anchored on
  the season baseline (`feature_discipline.demote_form`: quarter
  weight on the deviation, capped at ±0.10 goals/game). A 5-match hot
  run cannot move a rate by itself.
- **Rest (D6):** thresholded (`rest_factor_thresholded`): 4–5 rest
  days have NO effect; ≤3 days costs 1% on lambda (2% with
  congestion); ≥6 days gains 1%. This replaces the old linear
  +1%/day rest factor.
- **Injuries (D6):** replacement gap (`injury_lambda_factor`):
  xG+xA share × replacement-quality gap; doubtful counts 50%,
  long-term absences 25% (mostly priced in already). An absence with
  no quantified share is recorded as unknown, never guessed.
- **Line-ups (D20):** any lineup-based lambda adjustment is shrunk to
  10% (`lineup_shrinkage.shrink_lineup_adjustment`); keeper quality
  (goals conceded vs expected, sample-shrunk) is the one lineup
  feature applied at full strength.
- **Home advantage (D24):** split by crowd regime (crowd 0.25 / partial
  0.18 / no-crowd 0.12 goals); no team-specific HFA — a team-specific
  value is refused, not averaged in. The referee-bias flag is recorded
  for cards/totals; its 1X2 lambda adjustment is 0.0 by design.
- **Ratings (D25):** league points / league position are NEVER a
  rating input. Pi-ratings take goals only. The regression tripwire
  (`rating_rules`, test_rating_rules.py) fails the run's tests if a
  points/position rating input comes back.
- **As-of (D6):** every feature block carries `as_of` (see
  evidence_convention.md §"As-of timestamps").
