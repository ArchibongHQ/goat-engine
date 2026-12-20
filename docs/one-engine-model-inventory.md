# One engine and model input inventory (Q8, Q9)

Owner: Peter Archibong (ArchibongHQ)
Date: 19 Dec 2026. Status: built on branch feat/ds19-one-engine,
not merged, not live. Merge waits on the pair gate.

## What changed

The standalone story selector entry point is deprecated. New code
calls `files/one_engine.py`: `analyse_fixture` and `analyse_board`.
The engine itself finds the story, analyses and selects the market
in one pipeline: central estimate, story scores, arbitration with
a 0.10 lead, line by distance from the central estimate, never
Under or GG-No with the pivot recorded inside selection, blend
arms, then one published score.

The story maths was already in `files/story_selector.py`, a port of
the Oracle stats-v1 engine at HEAD 184ce80d with GOAT rules merged.
It stays as the internal maths library. Cron rewiring landed
19 Dec 2026: the 22:00 early pass, 12:00 midday refresh and 01:00
pipeline cron bodies, the regen driver and the Goal Verifier live
pick now call `files/one_engine.py` with the same schedule, inputs,
outputs and failure behaviour. Running `story_selector.py` directly
refuses with exit 2 and names the one-engine CLI, so a stale cron
body fails loudly instead of silently. `story_verdicts.json` keeps
its name because verifier, merge, checklist and report consumers
read it by that name, but each record is now the one-engine record:
handoff fields at top level, one_engine stamp, both blend arms, one
published score, and no legacy story_verdict field. The module
itself is not deleted. Exact blocker: the targeted tests and the
replay proof on a delivered day folder have not run yet under load
control (one minute load above 8 at build time), and deletion is
only allowed after both pass clean.

## Blend arms

Both arms are built and logged on every leg through
`leg_probabilities` and the one-engine stamp.

- Live: 20/80 model to market. Reason recorded in code: market
  rated legs at 80 percent or more hit 88.3 percent, while legs
  where the model beat the market by over 5 points hit 73.0
  percent in the 18 Dec analysis. The Oracle fortnight at 20/80
  hit 69.2 percent and still returned minus 5.1 percent, so this
  is a humility choice, not an edge claim.
- Logged: 35/65. Its evidence is a simulated lift on the narrower
  3-odds pool only. It is scored on every leg until fitted weights
  on scored rows settle the choice.

`fit_blend_weight` fits the model weight by Brier score on scored
rows at 300 rows or more. Below that the prior stands and the
result is flagged unfitted. No fitted claim is made on thin data.
Owner and schedule: the calibration scoring owner wires the call
at the C merge into the weekly calibration run that follows morning
scoring, first run once 300 or more scored rows carry both blend
arms. Until that caller lands the fitter is built and tested only,
the logged 35/65 arm is scored by nobody, and any live weight
change stays a proposal for Peter, never an automatic switch.

## One published score

Formula `published-score-v1`, 0 to 100: chance 40, headline EV 25
capped, story strength 20, coverage 10, odds freshness 5.
Components print beside the score. It never selects a market and
never admits a gate-failed leg to a slip.

Ranking is built but not live yet. `rank_slip_eligible` ranks by
the score inside slip eligibility only, and no live slip code calls
it on this branch. Eligibility itself is gate truth: the stamp
records unknown (null, state unknown_until_gates) or known
ineligible, never a default true, and the later board and pricing
gates set the real value. Exact C merge step: in
`files/slip_builder.py` `build_slips`, after the board gate and
pricing fences have set `slip_eligible` on the gated board records
and before pool ordering, order the eligible pool through
`rank_slip_eligible` with the existing order as tie-break, admit
only records whose gate eligibility is true (unknown and false
stay out), and add a slip builder test proving a high-score
gate-failed record cannot enter. Until that step lands, nothing in
the live slip path ranks by the published score.

## Model inputs, layers and coverage

Free data only. Missing is recorded as missing in the coverage
vector on every one-engine record, with present flags, a missing
list, a tier of full, partial, thin or missing, and odds age in
hours for card use. Missing means no feature packet was available
at stamp time, for example an early record merged from an older
folder; it is labelled missing, never thin, and scores a neutral
coverage midpoint rather than the measured-low thin value. Line
distance from central is recorded only for full-match goal-total
lines; Asian Handicap, corners and other lines record not
applicable instead of a number against expected total goals. Aggregate coverage counts must be read from the same
feature table the cards read, never a second count.

| Input | Source in packet | Layer | Weight or gate | When missing |
|---|---|---|---|---|
| Odds and de-vigged fair price | event odds markets | market | 0.80 live blend | no market, no bet reason recorded |
| Venue split rates | football-data row | venue form | 0.8 central model | league defaults, thin flag |
| Last 5 rates | enrichment last5 | venue form | 0.8 form goals | form model absent from central mean |
| League base rates | football-data derived | venue form | shrinkage target | defaults, recorded fallback |
| xG for and against | FotMob external block | xG | 1.0 central model, side weights by provenance | xG model absent, goals rates stand |
| Elo home and away | external elo block | Elo | gated by rating uncertainty and games | not blended, reason recorded |
| Rest days | football-data row | context | bounded rest factor | factor 1.0, no move |
| Injuries and availability | enrichment injuries | context | bounded 0.90 to 1.10 adjustment | no adjustment, availability missing |
| Head to head | stats block | context | weight n over n plus 20, move capped 10 percent | no pull |
| Goal timing halves | enrichment goal timing | context | first half share | default share 0.45 |
| Corners rates | last5 and extended rates | story, corners | negative binomial count model | market implied corners blend only |
| Weather | MET Norway external block, GeoNames city lookup where stadium coordinates are missing | none | zero weight by ruling, recorded only | recorded missing, never scales goals |
| Previews and news | preview search rows | news component | plus 0.2 news score when present | neutral 0.5, count never invented |
| Livescore form and position | livescore block | story signal | cited when present | nothing consumed, stated on card |

Measured coverage on record: on 12 Dec the data score took only
two values, 39 on 498 rows and 30 on 134 rows, with thin data on
632 of 632 rows, which is why the coverage vector replaces a
single opaque number. Per input coverage percentages for a given
day come from that day feature table through the coverage vector;
this doc does not invent a percentage no run produced.

## Provenance notes

- `files/model_core.py` in this repo is the GOAT fitted model
  foundation, Oracle import item 8, pure functions, not a live
  selector. It is not assumed to be the HP PC file of the same
  name in the DeepSeek plan. Its Dixon-Coles grid is cross-checked
  against the story selector grid in tests.
- Oracle copy routes tried 19 Dec 2026: the HP file server did
  not connect. The GitHub route
  ArchibongHQ/ORACLE-Agent answered, HEAD 40ddf8a, ahead of the
  184ce80d the port cites. A shallow clone was taken to scratch
  for reference only. Nothing was copied into this branch, so no
  secret from Oracle code can be in it. The port already in the repo cites its
  Oracle sources function by function.

## Still owed

- Replay on an existing day folder, read only, to show story and
  selection coherence end to end. Queued under load control.
- Targeted tests, then replay, then delete the internal maths
  module in a follow-up only if both pass clean. Queued commands
  are named in the slice report.
- Fitted blend weight once 300 or more scored rows with both arms
  logged are available.
