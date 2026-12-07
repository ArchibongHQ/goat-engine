# FootyStats per-match xG fetcher — landed 7 Dec 2026

**Status: LANDED** (branch `closeout/xg`, PR closes #2). Built 7 Dec 2026
after Peter approved the build ("Yes, build the staged fetcher") and
landed in the 7 Dec closeout. The enrich join is `attach_xg()` in
`xg_fetcher.py`: it sets `verdict["xg"] = {"home", "away", "source"}`
from the fetcher's team-mode rows (mean of each team's own xG over its
most recent rows from one source; a side with no rows gets `None`).
No API key appears anywhere; all calls go through the Firecrawl MCP
client (`~/workspace/custom-connectors/custom.firecrawl/bin/client.py`),
which carries the stored key through the credential surrogate.

**Still open, NOT in this landing:** the 22:00 prep run calling the
fetcher and writing `verdict["xg"]` (caller wiring), the `xg_10` slip
reading `verdict["xg"]`, and the held-out test of issue #4 (see
"Held-out comparison" below — it could not be run on 7 Dec; the pilot
numbers are reported there, not presented as a decision).

Based on the two probes:
- `~/workspace/scratch/firecrawl-xg-probe-2026-12-07/PROBE_REPORT_2026-12-07.md`
  (team pages: FootyStats 5/5, FotMob 4/5)
- `~/workspace/scratch/firecrawl-xg-match-probe-2026-12-07/PROBE_REPORT_2026-12-07.md`
  (match pages: FootyStats 10/10, FotMob 8/10, zero blocked)

## What it does

Given candidate fixtures or teams, fetches per-match xG (expected goals)
for each team's recent completed matches:

- **FootyStats (PRIMARY):** per-match xG on the fixture's H2H page, in
  the labelled `| xG |` row of the stats table. Best coverage (10/10
  incl. Chilean 2nd tier); cheapest URL discovery (H2H URLs follow a
  slug pattern from team names + country).
- **FotMob (CROSS-CHECK, separate path):** per-match xG in the labelled
  `Expected goals (xG)` row on the match page. 8/10 (no xG for Chile
  Primera B). Match URLs need discovery: the numeric match id comes
  from the team page (1 scrape per team per cycle) — it cannot be
  guessed from the fixture.

## The no-mix rule (the most important rule in this fetcher)

The two sources are different models (FotMob's is Opta-powered;
FootyStats' is its own) and they DISAGREE: mean absolute difference
0.49 per team on the 8 matches both cover, worst 1.81 vs 3.24
(América–Monterrey away). There is no consistent direction, so this is
model difference, not a calibration offset. Therefore:

- Every xG value carries provenance: `source`, `url`, `fetched_at`.
- The two sources live in separate fields (`xg_footystats`,
  `xg_fotmob`) in the merged record. There is NO combined/averaged xG
  field anywhere in the output. A match with one source has the other
  as null. Never average, blend, or substitute one for the other.
- Which model helps G.O.A.T. picks is a separate held-out question —
  this fetcher does not answer it and must not be wired to change a
  pick until that test exists.

## Fail-closed verification (mandatory, on every fetch)

The FootyStats H2H page shows the most recent meeting between the pair.
The probe's control test (same URL with/without the `#match-id`
fragment returned identical content) does NOT prove the fragment is
ignored — that pair had only one recent meeting, so the test is
inconclusive for multi-meeting pairs. The fetcher therefore treats the
fragment as a HINT, never as proof, and verifies the rendered page
against the wanted fixture on every fetch:

- teams must match (in the source's own naming; `name_variants`
  covers FootyStats full names vs FotMob short names),
- date must match (exact for FootyStats; month/day for FotMob — see below),
- final score must match when both sides know it; a page whose score
  cannot be parsed fails verification when an expected score was supplied.

Any mismatch DROPS the result — it is never recorded as a value.
Dropped fetches are listed in the output under `dropped` with the
reason (`date_mismatch`, `score_mismatch`, `team_mismatch`,
`future_fixture`, or the parse error).

Known limitation: FotMob match titles carry no year
("# Boca Juniors vs Gimnasia LP — Sun, November 29, 6:30 PM"), so the
year is inferred from the fetch date and flagged
(`date_year_inferred: true`); verification compares month/day. In team
mode the FotMob team page supplies full dates with years in its link
titles, which is the more reliable path.

## Cost model

1 credit per scrape, 2 per search (Firecrawl Cloud rates). A finished
match's xG never changes, so fetched rows are cached forever
(`cache/xg_cache.json`) and the daily cost is only the increment of
newly finished matches.

| Shape | Cold start | Steady state (cached) |
|---|---|---|
| FootyStats, 1 team, last 5 | 1 team page + up to 10 match pages = 11 | ~0–1 new match pages when the team plays |
| FotMob, 1 team, last 5 | 1 team page + 5 match pages = 6 (+2 search fallback) | ~0–1 new match pages when the team plays |
| Fixture mode, 1 fixture, both sources | 2 scrapes | 0 (cached) |
| 20-team candidate pool, both sources | ~340 one-off | ~15 credits/day ≈ 450/month |

Full-board coverage (~600 fixtures/day ≈ 18,000 credits/month,
Standard $99/mo) is OUT OF SCOPE. The CLI refuses runs over 40 teams
and over the credit budget (default 300/run, hard cap 1000). Size the
fetcher to the xG-slip candidate pool only (tens of fixtures a day).

Credit guard: `firecrawl_credit_usage` is checked before every run;
the run is refused if the remaining credits are below the estimate.
A 402 mid-run stops the run and writes the partial output with what
finished — it does not silently fall back and pretend the paid tier
did the work (fallback chain: keyless Cloud / Local, then browser).

Billing honesty: the balance meter did NOT move during either probe
(1400 before and after). During this fetcher's smoke test it moved
for the first time — 1400 → 1398 — but the drop (2) does not match
the nominal spend (4 scrapes). Do not trust it as an exact meter;
verify billing before scaling.

## Files

- `xg_fetcher.py` — transport (client subprocess), parsers, verifier,
  discovery, fetchers, forever-cache, credit guard, no-mix merge.
- `xg_fetcher_cli.py` — CLI (team mode / fixture mode).
- `test_xg_fetcher.py` — 23 unit tests, all passing, no live calls.
- `fixtures/` — real probe markdown (FootyStats/FotMob match + team
  pages) plus mutated variants (wrong date, wrong score, bad xG).
- `smoke_fixtures.json`, `smoke_out.json` — live smoke test (see below).
- `cache/` — run cache (match rows forever, team pages 24h).

## Usage

```bash
# Fixture mode — explicit fixtures, verified against the rendered page
python3 xg_fetcher_cli.py --fixtures fixtures.json \
    --sources footystats,fotmob --out out.json

# Team mode — last 5 completed matches per team, per source
python3 xg_fetcher_cli.py --teams teams.json --n 5 \
    --sources footystats,fotmob --out out.json

# Estimate + credit check only, fetch nothing
python3 xg_fetcher_cli.py --fixtures fixtures.json --dry-run
```

`fixtures.json` entries:
`{home, away, date: "YYYY-MM-DD", score_home?, score_away?,
footystats_url?, fotmob_url?, footystats_country?, home_slug?,
away_slug?, name_variants?: {home: [...], away: [...]}}`
(`home`/`away` in FootyStats naming; `name_variants` gives the FotMob
short names.)

`teams.json` entries:
`{name, footystats_team_url?, fotmob_team_url?}`

Output JSON: `{mode, sources, recent_n, estimate_credits,
credit_before, credit_after, stopped_early, rows, merged, dropped}`.
One row per team-match:
`{home, away, fixture_date, score_home, score_away, home_xg, away_xg,
source, url, team, date_year_inferred, fetched_at}`.
Merged records group both sources per match with separate
`xg_footystats` / `xg_fotmob` fields.

## Smoke test (live, 7 Dec 2026 ~00:50 WAT)

2 fixtures × 2 sources = 4 scrapes + credit checks. All four numbers
reproduce the match-page probe exactly; 0 dropped; merge joined both
sources per match with separate fields. A re-run returned the same
4 rows from cache with 0 new scrapes (balance stayed 1398).

| Match | FootyStats | FotMob |
|---|---|---|
| Boca–Gimnasia, Nov 29, 1-0 | 2.24 / 1.60 | 2.53 / 0.71 |
| Once Caldas–Medellin, Dec 2, 2-1 | 2.43 / 1.97 | 2.23 / 1.18 |

## What landing did (7 Dec 2026, closeout/xg)

1. Fetcher + CLI landed as `files/xg_fetcher.py` /
   `files/xg_fetcher_cli.py`; tests as `files/tests/test_xg_fetcher.py`
   (30 tests: the staged 23 plus 7 for the join below) with fixtures
   under `files/tests/fixtures/xg_fetcher/`.
2. The enrich join landed as `attach_xg()` in `xg_fetcher.py`:
   `verdict["xg"] = {"home", "away", "source"}` — mean of each team's
   own xG over its most recent team-mode rows from one source; a side
   with no rows gets `None`; fixture-mode rows never join (they would
   leak the fixture's own post-match xG into a pre-match verdict).
   Minimal and additive: no existing file was modified.

## Still to wire (not in this landing)

1. A caller that turns xG-slip candidate legs into a fixtures/teams
   input (candidate pool only — never the full board).
2. A scheduled run (22:00 prep window fits: fetch the day's newly
   finished matches, cache does the rest) that calls `attach_xg()` and
   writes `verdict["xg"]` into the run folder's enrichment data.
3. The xG slip (`xg_10`) reading `verdict["xg"]` only.
4. A held-out test of whether either xG model improves picks BEFORE
   any xG value is allowed to change a pick (issue #4 — see below).
5. A decision on the FootyStats fragment question: if a future probe
   shows the fragment is genuinely ignored for multi-meeting pairs,
   the fetcher already handles it correctly (verification drops the
   wrong meeting) — no code change needed, only the README note.

## Held-out comparison (issue #4) — could NOT be run on 7 Dec

The test as specified (FootyStats-xG vs FotMob-xG vs no-xG on held-out
scored picks) needs, per pick, each team's last-5 per-match xG **as of
the pick date** from each source. What exists today:

- Scored picks Dec 1–6: 1,839 picks, 1,405 graded W/L (scores.json
  summaries: 126 + 96 + 87 + 199 + 544 + 353).
- Per-match xG on hand: the probe's 10 matches (FootyStats 10/10,
  FotMob 8/10) for 5 teams only — and exactly **2** graded picks
  involve any of those teams (Boca Juniors away, Dec 3; Monterrey
  home, Dec 4). Two picks cannot run a held-out test.
- Cost to fetch what the test needs: ~38 credits per pick cold
  (2 teams × FootyStats 11 + FotMob 8). A 100-pick held-out subset is
  ~3,800 credits; the full 1,405 graded picks ~53,000. The free tier
  is 1,000/month. Even a 30-pick subset (~1,140 credits) exceeds it.
- Leakage: the fetcher has no as-of-date filter — a fetch today
  returns form as of 7 Dec, not as of each pick's date, so a
  retrospective test would leak post-pick results. The fetcher needs
  an as-of cutoff before any retrospective run.
- No xG decision rule exists to test yet ("helps picks" needs a rule,
  e.g. an xG tilt to the model or an xG-only baseline vs the pick).

Pilot only (n = 10 / 8, NOT a decision): on the probe matches
themselves, does the higher-xG side win? FootyStats: favourite-correct
7/10, exact-1X2 6/10 vs always-home baseline 6/10. FotMob:
favourite-correct 6/8, exact-1X2 6/8 vs always-home 5/8. One match
swings FotMob by 12.5pp at this n — and this pilot uses each match's
OWN post-match xG, which is not the prior-form signal a pick would
use. It is a sanity check that xG correlates with results at all,
nothing more.

What the real test needs: (a) a defined xG decision rule; (b) an
as-of-date cutoff in the fetcher; (c) credits — a paid tier, or a
much smaller subset plus the keyless/local route; (d) the cleanest
path is prospective: land the fetcher now, let the 22:00 prep run
accumulate cached xG in run folders, then run the held-out test on
later days' picks with xG fetched before kickoff. Issue #4 stays open.

## What is still unverified

- Which xG model (if either) helps G.O.A.T. picks — needs a held-out
  test, not more fetching.
- Lower-league coverage beyond Chile Primera B.
- Live billing: the meter moved for the first time in the smoke test
  but not by the nominal amount (see above).
- FotMob year inference around the New Year boundary.
- Whether the FootyStats form lists are always newest-last (the
  fetcher does not depend on it — it scrapes all candidates and sorts
  by parsed date — but the assumption is worth one confirmation).
