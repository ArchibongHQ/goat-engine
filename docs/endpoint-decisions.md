# Known-not-called endpoint decisions (audit fix 9)

Date: 13 Dec 2026. Source: SportyBet + Sportradar data-completeness
audit, recommended fix 9 ("decide on KE/GH/ZM sister-country odds
comparison and `getOddsKey`; identify livescore statistics-tab API
or record as permanently unavailable").

The machine-readable register is `ENDPOINT_DECISIONS` in
`files/coverage_honesty.py`; acquire.py copies it into every run's
`coverage.json` as `known_not_called_endpoints`, and the board
report renders it in the payload-coverage section. This document
is the human-readable record. "Not called" below is a decision,
not an oversight. None of these endpoints is a pick input, and
none counts as an independent book (cross-book mispricing is
reference-only by standing rule).

## 1. Sister-country odds (KE/GH/ZM) — reference-only, no caller

Same operator and same feed as the NG book; prices are
near-identical by construction, so they add no independent
information to a consensus. Counting them as books would fake
independence — `files/build_consensus.py` already excludes sister
countries for exactly this reason, and `files/PIPELINE_WIRING.md`
records the exclusion. The independent cross-book reference that
already exists and is wired is **MSport Nigeria**
(`msport.py` → `msport_comparison.json` → `build_consensus.py`
2-book de-vigged consensus, board odds comparison, analyse/batch
comparison input). A sister-country caller would add per-fixture
load for margin-difference trivia only.

Revisit trigger: MSport capture fails for a run, or a
margin-difference audit is explicitly ordered. Then sampled
reference-only, never a consensus member or pick input.

Not probed in this slice: the 1 Dec 2026 probe already established
the surface (same S4 endpoint, near-identical prices); re-probing
three country domains adds load without changing the decision.

## 2. `flexiblebet/v2/getOddsKey` — reference-only, no caller

Probed logged-out 13 Dec 2026 (single GET, no login):
`GET /api/ng/factsCenter/flexiblebet/v2/getOddsKey?product=3`
returned HTTP 200, `bizCode` 10000. The payload is the
flexible-bet product's `oddsKey` multiplier ladder by leg count
(3–50 legs) plus an RTP multiplier — flexi-bet payout
parameters, not fixture odds. First probed working 1 Dec 2026
(`docs/plans/daily-oracle-plan-final-2026-12-01.md`).

No consumer exists: booking uses the standard `orders/share`
flow and slips are not flexi-bets. Wiring the ladder into pricing
would change payout maths for a product that is not offered;
that is a product decision, not an acquisition fix.

Revisit trigger: a flexible-bet slip product is explicitly
approved. Then the ladder is acquired per run and priced
explicitly, never folded into standard slip odds silently.

## 3. Livescore statistics-tab API — unavailable

The statistics-tab values on livescore match pages load
client-side; no data API for them has been identified from the
SSR page the pipeline already parses (referee, matchday, stadium,
league position, form rating/last-5 — `parse_livescore_html` in
`files/enrich_v2.py`, whose docstring records the tab as
deliberately not parsed). Identifying the API needs a browser
network capture, not a logged-out GET, so it was not probed in
this slice. Marginal value is low: per-match statistics for
played matches are already acquired from gismo `match_statistics`
and `stats_match_timeline` in enrichment.

Revisit trigger: a browser network capture identifies a stable
logged-out endpoint **and** a statistic it carries is shown
missing from gismo `match_statistics`.

## Coverage honesty (audit fix 8, companion)

`files/coverage_honesty.py` computes the non-empty payload share
per acquired family (fixture/team/season units, season and team
slots deduped). acquire.py writes it to `coverage.json` as
`payload_coverage` and into `report.md`; the board report renders
the table; run checklist item `acq-enrich` requires it for PASS
and quotes the worst families' usable share. The odds-coverage
gate (80%, analysis-blocking) is unchanged.
