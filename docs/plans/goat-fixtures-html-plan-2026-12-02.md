# All-Fixtures HTML File — Implementation Plan

**APPROVED by Peter 2 Dec 2026 ~21:05 WAT as written (all seven decisions D1–D7 as recommended).** Date: 2 Dec 2026.

**Approval record (added 2 Dec 2026 evening):** Amended ~21:06 WAT (Peter): SKIP OddsPapi and OddsPortal inclusion entirely — D1 is now "skip" (no OddsPapi top-5 fetch, no per-fixture record file), D2 is now "skip" (no OddsPortal slot in v1 or v1.1; the helper fixes are cancelled; the dry-run script stays in staging as evidence only). Confirmed ~21:11 WAT: adopt the new "Fixture data" dropdown with the FULL record — it replaces the "Raw data (20 metrics)" summary; there is no summary variant. Send order ~21:12 WAT: when done, SEND the file for today (2 Dec), built from the 2 Dec run folder after all 9 checks pass. Consequence for §3b and §6 check 5: odds comparison is MSport 1X2 trio only; check 5 is "MSport row present wherever `msport_comparison.json` has the event; no OddsPapi/OddsPortal rows anywhere in the file". Build status: builder `build_fixtures_file.py` built, dry run 9/9 PASS, real 2 Dec file at `~/workspace/daily-runs/2026-12-02/all_fixtures_2026-12-02.html` (8,144,238 bytes, sha256 `8e9bacbe4f6a810bbf1395599d5370fb94808a952a367c8fc02da0b4280233a7`).
Synthesised from the four feasibility checks (agent A current-state audit,
agent B odds feasibility, agent C xG / football-data, agent D HTML design +
delivery). Every figure below comes from one of those four findings files —
cited as (A §n), (B §n), (C §n), (D §n). Nothing here is estimated from
memory. Where the four checks disagree, the disagreement is flagged in §5
rather than resolved silently.

---

## 1. Goal — in Peter's words

> "After Goat acquires all fixtures daily, send me one HTML file containing
> all the fixtures and a drop down menu under each fixtures that captures all
> their stats data as acquired."

**What the file is:** one self-contained HTML file, delivered daily with the
06:00 board. Every fixture acquired that day gets one block: a header
(home v away, league, day, date, kickoff WAT, level) plus **one "Fixture
data" dropdown** with four sections inside it — enriched stats, odds
comparison, xG & missing info, all markets & odds. It is a **data file**,
not a second board: no slip codes, no stakes, no booking data (those live
in the board report; the file carries a one-line pointer to it).

**What it is not:** it does not change the board, the analysis, the
verifier, or any booking code. It renders data that is already acquired
and retained — plus two small new fetches (OddsPapi top fixtures,
OddsPortal sample) that are scoped in §3b and decided in §8.

---

## 2. What exists today

Today's delivered board (`report.html`) already has per-fixture dropdowns —
but it is **not** the file Peter asked for (A §1, §5):

| | Today's report | The new file |
|---|---|---|
| Fixtures covered | **125 of 179** acquired (184 in `fixtures.json`) — only fixtures with a verdict | **All** fixtures in `fixtures.json` (184 on 2 Dec), including the 59 with no verdict and the 5 with no acquisition record |
| Dropdown per fixture | One "Raw data (20 metrics)" dropdown | One "Fixture data" dropdown with **four** sections (stats / odds / xG / markets) |
| Markets shown | Selection odds only (+ inventory **count** — see disagreement, §5) | **All** offered markets with every outcome @ odds |
| Odds comparison | MSport 1X2 row only, valued 125/125 | MSport 1X2 + OddsPapi (sampled) + OddsPortal (sampled) |
| xG | FotMob rows, **all 250 valued "Not publicly available"** (0 valued) | Football-data season xG where covered (16/179 on 2 Dec), reason shown where not |
| Corners / shots / halves | In JSON only, **not rendered** | Rendered as averages + n |
| Team news | Snippets inside rationale text only | Dedicated row where a check exists |

**Data already retained and ready to render** (A §2–§4, D §1):

- **Full market inventory:** `events.json` → `odds.markets` — every offered
  market with every outcome @ odds, for all 179 fixtures. Median 162
  markets/fixture, mean 212, max 1,895 (Chelsea v Crystal Palace:
  1,895 markets; sample 1X2 Home 1.59 / Draw 4.74 / Away 5.50).
  Total: 37,875 markets / 150,772 outcomes (D §3).
- **Enrichment:** `enrichment_v2.json` (179 fixtures) — non-goal rates
  (corners, shots on/off target, blocked, goal attempts, fouls, cards,
  possession), halves splits (`goal_timing_halves`, 1H/2H goal averages),
  H2H, form, goals splits, O/U rates, injuries/suspensions, top scorers,
  venue, referee, Elo, weather. `events.json` → `stats` (gismo) adds
  season tables/goals, funfacts, next-5, squad ages.
- **MSport comparison:** `msport_comparison.json`, 184 entries, **168 with
  1X2 populated** (91.3%).
- **Football-data xG:** `football_data.json` blocks, 16/179 covered.
- **Team news:** `midday/news/team_news.json` — midday check, **26
  fixtures**, 0 legs invalidated (8 supports / 15 neutral / 3 no
  coverage).

**Coverage on the 2 Dec board** (A §3, D §1): odds present 179/179;
weather 112/179 (62.6%); Elo 62/179 (34.6%); FotMob xG 0/179;
football-data xG 16/179 (8.9%).

---

## 3. What changes — the dropdown, section by section

One parent dropdown per fixture ("Fixture data"), four nested sub-sections.
Fixtures with no verdict render header + data + "No selection — <reason>";
the 5 fixtures in `fixtures.json` but not `events.json` render header +
"acquisition record unavailable" (D §2). Nothing is dropped, nothing is
blank, nothing is invented.

### (a) Enriched stats — mostly rendering work, data already exists

| Row | Source | Coverage (2 Dec) | When missing |
|---|---|---|---|
| Last-5 form, goals for/against, home/away split | `events.json → stats.form`, `stats_season_goals` | All fixtures (already a report row) | "Not publicly available" |
| Corners for/against (avg + n + league mean) | `enrichment_v2.json → non_goal_rates.corners` | All 179 (in JSON; **not rendered today**) | "Not publicly available" |
| Shots on target / off target / blocked (avg + n) | `enrichment_v2.json → non_goal_rates.shots_*` | All 179 (in JSON; **not rendered today**) | "Not publicly available" |
| Halves splits (1H/2H goal averages, Both Halves Under 1.5 rates) | `enrichment_v2.json → goal_timing_halves` | All 179 (in JSON; **not rendered today**) | "Not publicly available" |
| Head-to-head (last 5 meetings, n) | `events.json → stats.h2h` | All fixtures (already a report row) | "Not publicly available" |
| Injuries / suspensions + top scorers | `enrichment.squad_availability`, `stats_season_topgoals` | Injuries in enrichment; coverage varies | "Not publicly available" |
| Elo rating (BeyondElo) | `events.json → external.elo` | 62/179 (34.6%); report rows valued Home 29/125, Away 41/125 | "Not publicly available" |
| Weather at kickoff (temp / wind / precipitation) | Open-Meteo via `events.json → external.weather` | 112/179 (62.6%); report rows valued 88/125 | "Not publicly available" |
| Team news | `midday/news/team_news.json` + injuries in enrichment | **26 fixtures only** (midday check) | "No team-news check for this fixture (top fixtures only at midday)" |
| Venue / stadium | `enrichment.match_context`, gismo `stats` | All fixtures | — |

Render **summaries/averages, never raw per-match arrays** — that is the
main size saving (enrichment raw JSON is ~31 KB/fixture; rendered
summaries are ~8–12 KB/fixture) (D §2–§3).

### (b) Odds comparison — one honest row per source

| Row | Fixtures covered | Source / mechanism | When missing |
|---|---|---|---|
| SportyBet — all offered markets + odds | **All** | Already acquired; 100% by construction | — (this is section (d)) |
| MSport — 1X2 trio (Home/Draw/Away) + margin | **All, ~91% priced** (168/184 on 2 Dec) | GET-first curl, ~3–4 min/run (B §2) | "MSport: no price — fixture not listed, or 0 markets at retrieval" |
| MSport — picked market's price | Only where offered | **Requires new work:** a matcher against the `raw/msport/` cache (counts 0–491/fixture). 1X2-only until built (B §2) | "MSport: 1X2 only — picked market not offered by MSport" |
| OddsPapi — Pinnacle 1X2 + best price for the picked market | **Top 5/day by combined score** (the Strongest 5 pool) | 1 call/fixture; 150/mo + ~20 discovery = 170/mo, 80 headroom (B §1). Hard cap via `call_counter.py` / `run_manifest --cost`; no retries on quota | "OddsPapi: not sampled — free quota 250/month (≈7 fixtures/day budget)" |
| OddsPortal — 1X2 consensus + movement | **Sample of 5–10/day** (top by \|value_edge\|) | Separate browser slot (~05:00), ~10–30 min; **no automation exists yet** (B §3) | "OddsPortal: not sampled (browser sample: top N by \|value_edge\| only)" |

"Not sampled" and "no price" stay distinct: one is a quota/sample
decision, the other is a property of the fixture/book (B §4). Football-data
closing consensus (average odds, overround) is a next-day scoring input,
not a morning-dropdown cell (B §4).

### (c) xG & missing info — present where available, "not available" otherwise

- **Football-data season xG** (the only xG on the board): per team,
  venue-appropriate xG for / against at 2dp with matches basis
  ("Chelsea xG for 1.51 / against 1.49 — 6 home games"), league average
  as context only, provenance line ("Season-to-date xG,
  football-data.co.uk, data through 29 Nov 2026; 12 matches per team"),
  `stale` warning where the division is flagged stale (C §5). Worked
  example on the board: Chelsea v Crystal Palace, `sr:match:72221442`
  (C §3).
- **Coverage: 16/179 fixtures = 8.9%** on 2 Dec (E0 8, SP1 2, SC0 6);
  only 3 of 62 leagues. A cup-heavy weekday is the worst case — Saturdays
  run several times higher because the 21 covered divisions play weekly
  (C §4). **The xG section will usually read "not available" with a
  reason. That is honest, not a defect.**
- **When missing (~91% on a day like 2 Dec):** show the block's reason
  ("xG not available — league not covered (Copa del Rey — cup
  competitions are not in football-data's 21 divisions)" / "team not
  mapped to football-data"). Never substitute the league average for a
  team's xG, never carry forward another fixture's numbers (C §5).
- **FotMob xG: 0/179 on 2 Dec** — the FotMob fallback adds nothing
  today; do not present FotMob as a live xG source (C §5).
- **Explicit "Not publicly available" list** per fixture for what no
  source has: npxG, PSxG, set-piece xG, lower-league injuries, PPDA,
  field tilt (standing rule — recorded as such, never invented) (D §2).
- **Not promised:** last-5 xG (the loader does not emit it; that would be
  a separate loader change), npxG / PSxG / set-piece xG (no keyless
  source exists anywhere) (C §5–§6).

### (d) All markets & odds — the largest section

The full inventory from `events.json` → `odds.markets`, grouped by market
group (Main, Goals, Corners, …), each market one row with **all outcomes
inline** ("Home @ 1.58 · Draw @ 4.67 · Away @ 5.42") — the compact
rendering the current report's `inventory_rows` helper already produces
(D §2). Counts: 37,875 markets / 150,772 outcomes across the day;
median 162 markets per fixture (D §3). This section is ~7–9 MB of the
file — it dominates the size, and it is the point of the file, so it is
never truncated (see D6).

---

## 4. Premise corrections — read first, these change the ask

**1. "OddsPapi for EACH fixture" is not feasible on the free tier.**
Full-board live OddsPapi needs ~5,420 calls/month against a 250/month
quota — **21.7× over**. Daily budget is ~8.1 calls/day (≈7 live boards a
day, matching the connector doc's own guidance). The honest design is
MSport for all, OddsPapi top 5/day capped, OddsPortal 5–10 sample —
every other cell labelled "not sampled" with its reason (B §1, §5). A
paid tier does not fix this cleanly either: Normal (~5,000 req/mo,
≈$257/mo) is ~400 short of the full board; Pinnacle is shown "locked
with a contact link instead of a price" (no self-serve price); and live
odds is listed as a custom-plan feature. Figures are from the vendor's
own blog reading of the pricing page (Sep 2026) — **verify at checkout,
not confirmed live** (B §1). D1 decides this.

**2. There is no usable xG in the local football-data database.**
The lake's HxG/AxG columns exist in headers but are **empty in all
202,888 rows** (full-lake scan). Football Charts has no xG in the free
tier (paid only). Archangel was never downloaded. The xG that exists
comes from a **live download at pipeline time** (football-data.co.uk
current-season CSVs, 21 divisions) into `football_data.json` blocks
keyed by eventId (C §0–§2). The plan's wording must say "xG from the
football-data.co.uk current-season download" — "from the local
football-data database" is wrong. Coverage is 16/179 (8.9%) on 2 Dec
(C §4). D7 decides whether that expectation is accepted.

**3. The current report covers 125 of 179 fixtures, not all of them.**
The 54 acquired fixtures without a verdict (plus 5 in `fixtures.json`
but not `events.json`) are absent from today's report entirely (A §1,
D §1). Covering all of them — including explicit "No selection" and
"acquisition record unavailable" renderings — is one of the three
genuinely new things in this file, alongside the four-section dropdown
and the OddsPapi/OddsPortal rows (D §2).

**4. The "26.7%" xG-coverage figure does not reproduce.** It appears in
the loader docstring and the Football Charts README as FotMob-only xG
coverage. Measured on the 2 Dec board: FotMob xG present on **0/179
(0%)**; the only xG is football-data 16/179 (8.9%). Do not quote 26.7%
(C §2).

---

## 5. Findings disagreements — flagged, not resolved silently

| # | Disagreement | Evidence | How the build resolves it |
|---|---|---|---|
| 1 | **Does today's report already render the full market inventory?** Agent A says the "Market inventory" row is a **count only** ("93 markets offered") and the full list is not rendered (A §1, §5 item 14). Agent D says the raw-data dropdown contains "the FULL market inventory (market name + every outcome @ odds, inline)" via the `inventory_rows` helper (D §1–§2). | A counted the 20 metric rows in a fixture card; D cites the helper and the file's 254 `<table>`s (≈2 per fixture). Both measured the same file. | The build's first verification step settles it: checklist item 3 (§7) requires markets rendered == `len(odds.markets)` per fixture. If the current helper already renders the full inventory, the new builder reuses it as-is; if it renders a count only, the builder adds the full table. Either way the new file is complete — the disagreement changes **reuse vs new code**, not the deliverable. |
| 2 | **report.html size.** Agent A: **6,308,572 bytes** (A §1). Agent D: **6,209,784 bytes** (D §1). | Different copies may have been measured (run-root corrected report vs regen copy). | The plan quotes A's figure for the delivered board (it matches the recorded corrected-report size); the builder's size check (§7 item 6) measures the new file directly, so this does not affect the estimate. |
| 3 | **enrichment_v2.json size.** Agent A: **5.4 MB** (A §3). Agent D: **5.6 MB** (D §1). | Minor; rounding or different measurement. No impact — the file is an input either way. | None needed. |

---

## 6. Build

**New code: one builder script, `build_fixtures_file.py`**, living in the
live files directory alongside `build_report.py`, executed from the run
folder like the other pipeline scripts (D §4). It **imports and reuses**
the render helpers from `build_report.py` (`esc`, `fmt_odds`,
`_fmt_form`, `_fmt_h2h`, `_fmt_ou_rates`, `_fmt_top_scorers`,
`_fmt_injuries`, `inventory_rows`, `time_block`, …) — no parallel
implementations. **No changes to `build_report.py`, the analysis batches,
the verifier, or any booking code.**

It adds: the four-section dropdown assembly; the no-verdict and
missing-record render paths; the odds-comparison rows (MSport +
OddsPapi/OddsPortal where sampled); the xG / missing-info section; and
the coverage dashboard.

**Inputs** (run-folder files, 2 Dec names — all verified present, D §1):
`events.json`, `fixtures.json`, `enrichment_v2.json`, `verdicts.json`,
`msport_comparison.json`, `football_data.json` (+ `football_data/
derived.json`), `midday/news/team_news.json`, `midday/odds/
midday_odds.json`, `consensus_2026-12-02.json`. (`codes.json` /
`slips.json` are NOT inputs — no booking data in this file.)

**Position in the pipeline:** after acquisition + enrichment + analysis /
verification — it needs verdicts, so it runs **after the board is
finalised (post-Goal-Verifier)** — and before the 06:00 delivery. One
new step in the daily 04:15 cron, after the final gate and before
delivery: run the builder, run the verification checks (§7), write
`all_fixtures_<date>.html` into the run folder. The step is added to the
cron body and to the plan document.

**Sync note (known gap):** the builder lives in the live files directory
but the 04:15 run executes run-folder copies — the same live→run-folder
sync gap already owed for NE24/NE25/NE31/NE32. The builder must be
synced into the run folder before the first live run, or the 04:15 run
will not pick it up.

**Ordering constraints:** enrichment must be complete before the build
(it already is). MSport comparison is acquired ~03:23 WAT; OddsPapi
top-fixture sampling and the OddsPortal sample happen during analysis —
the builder **tolerates missing entries** (renders "not sampled") and
must not fail the run if a comparison source is absent for a fixture
(D §4).

**Verification checklist** — run before sending, every day (D §6):

1. **Fixture presence:** every `eventId` in `fixtures.json` appears
   exactly once, in kickoff order; printed count equals the fixtures
   count (184 on 2 Dec). The 5 fixtures missing from `events.json`
   render "acquisition record unavailable".
2. **Dropdown content:** every fixture block contains all four
   sub-sections (count of parent `<details>` == fixture count;
   sub-section headings == 4 × fixture count).
3. **Markets completeness:** per fixture, markets rendered ==
   `len(odds.markets)` in `events.json`; outcomes rendered == sum of
   `len(outcomes)`; spot-check 3 fixtures (smallest, median, largest
   market count) by hand. Any mismatch fails the build. (Also settles
   disagreement §5 item 1.)
4. **Enrichment presence:** each fixture's stats section renders from
   `enrichment_v2.json` + gismo stats; any missing datum renders as
   "Not publicly available" (zero empty `<td></td>` in those sections).
5. **Odds comparison honesty:** MSport row present wherever
   `msport_comparison.json` has the event; OddsPapi/OddsPortal rows
   only where sampled; every other fixture carries "not sampled".
6. **Size check:** file ≤ 50 MB (Telegram cap) and ≤ 100 MB (WhatsApp
   API cap); warn if > 25 MB.
7. **HTML validity:** single self-contained file (no external links,
   scripts, or CDN references); `<details>`/`<summary>` tags balanced;
   file opens offline in a browser.
8. **No booking data:** grep for slip codes / booking journals / stakes
   — zero matches (codes live in the board report only).
9. **Determinism:** re-running the builder over the same run folder
   produces a byte-identical file (ordering by kickoff, never by
   dict/hash order).

---

## 7. Delivery

**Ride the 06:00 delivery as a second document to all three channels**
(main chat + Telegram + WhatsApp), sent immediately after the board report
in the same delivery step. Filename: `all_fixtures_<date>.html`
(run-folder copy kept as the archive original). No new cron is needed for
delivery.

- **Telegram:** `sendDocument` (same helper as the board report).
  50 MB cap — the file fits (~11 MB, §10).
- **WhatsApp:** document via the side-chat connection. WhatsApp's own
  docs state Muse can send self-contained HTML files over WhatsApp; ~11 MB
  is under both the 2 GB app cap and the 100 MB Cloud API cap. (The
  conservative bound to design against is the 100 MB API cap — still ~9×
  headroom. How Muse's WhatsApp connection sends documents is
  runtime-managed.)
- **Main chat:** document link, same as the board report.

**Failure policy (mirrors the existing rule): the fixtures file must never
block the board.** If the builder or any verification check fails, the
board still goes out on time; the fixtures file is sent as WITHHELD with
the failing check named (same pattern as the board's WITHHELD page), and
the monitor/fix loop picks it up. If the file fails on one channel only
(e.g. a Telegram send error), retry that channel once, then log it and
move on — do not hold the other channels.

---

## 8. Decisions for Peter

| # | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | **OddsPapi: cap or pay?** | (a) Top 5/day by combined score, hard-capped (170/mo, 80 headroom). (b) Paid tier for full-board coverage. | **(a) Top 5/day.** Full-board live needs ~5,420 calls/mo; Normal (~$257/mo) is ~400 short, and Pinnacle has no self-serve price while live odds may be custom-plan only — "just pay" is untrue until a pricing-page check confirms both are buyable (B §1). Top 5 keeps the sharp-price check where it matters most (the Strongest 5 pool) with 32% headroom. Revisit only after that pricing check. |
| D2 | **OddsPortal browser slot in v1?** | (a) Build the ~05:00 browser slot now (5–10 fixtures/day, ~10–30 min). (b) v1 ships with OddsPortal "not sampled" everywhere; slot lands in v1.1. | **(b) v1.1.** No automation exists today and the slot is a new morning-window dependency (browser task, bot-sensitive pages). Shipping v1 honest-but-without-it keeps the file shippable; the slot is real work, not a flag flip (B §3). |
| D3 | **MSport picked-market price in v1?** | (a) 1X2 trio only. (b) Build the raw-cache matcher so the picked market's MSport price shows where offered. | **(a) 1X2-only in v1.** The trio already answers "is SportyBet sharp vs MSport" for every fixture; the matcher is new per-market matching work against a cache whose counts vary wildly (0–491/fixture) (B §2). Follow-up after v1. |
| D4 | **Midday late additions — re-run and re-deliver?** | (a) Yes: midday refresh re-runs the builder over the refreshed folder and re-delivers the file with late additions. (b) No: v1 is the morning file only. | **(a) Yes.** The file promises ALL fixtures; on 2 Dec ~40 late additions arrived at midday and a morning-only file would be stale by midday. Same filename pattern, new timestamp in the dashboard; never silently extend the morning file after delivery (D §4). |
| D5 | **Goal Verifier label per fixture?** | (a) Yes — show the verifier label (SUPPORTED / WEAKLY / NOT SUPPORTED) on each fixture's header line. (b) No — data only. | **(a) Yes.** It is already in `verdicts.json` (zero new work) and keeps the file consistent with the board. Fixtures with no verdict show "No selection" instead. |
| D6 | **Compaction trigger?** | (a) Split by time of day into two files at ~40 MB; never truncate markets silently. (b) Minify HTML as a first resort. (c) No trigger. | **(a) Split at ~40 MB.** At ~11 MB central estimate nothing needs cutting; splitting keeps full fidelity per fixture (D §3). Truncating the markets table violates the brief and is only ever on your explicit say-so. Minify (~10–15% saving) stays as a last resort. |
| D7 | **xG expectation — accept the live-download coverage?** | (a) Accept: xG present for ~1 in 11 fixtures on a cup-heavy weekday (~9% on 2 Dec), higher on Saturdays; the section usually reads "not available" with a reason. (b) Seek another xG source. | **(a) Accept.** No keyless source exists for npxG/PSxG/set-piece xG, Football Charts xG is paid-tier only, and the lake has zero xG values (C §6). The honest section with reasons is the deliverable; a paid xG source would be a separate scoping exercise. |

---

## 9. Sequencing

1. **Approval** of this plan + decisions D1–D7.
2. **OddsPapi record + cap (D1):** the top-5 fetch writes a per-fixture
   record into the run folder (new — no such file exists today, D §7)
   with the hard cap enforced by `call_counter.py` / `run_manifest
   --cost`; no retries on quota. (If D2 were (a), the OddsPortal slot
   would be built here too — recommended (b), so it is deferred.)
3. **Builder:** write `build_fixtures_file.py` (live files), reusing
   `build_report.py` helpers; resolve disagreement §5 item 1 during the
   build (verify against the actual report file).
4. **Dry run:** run the builder over the 2 Dec run folder; pass all 9
   verification checks (§6); confirm byte-identical rebuild. No delivery
   from the dry run.
5. **Pipeline wiring:** add the build step to the daily 04:15 cron body
   (after the final gate, before delivery) + update the plan document.
   **Sync live → run folder** (known gap — §6) so the 04:15 run picks
   the builder up.
6. **First live run:** the next 04:15 run after the suite is green and
   the sync is done; file delivered with the 06:00 board to all three
   channels. If D4 is (a), the midday refresh re-runs the builder and
   re-delivers.
7. **Follow-ups (after v1):** OddsPortal browser slot (D2), MSport
   picked-market matcher (D3), last-5 xG loader change if ever wanted
   (separate scoping, C §5).

---

## 10. Risks

| Risk | What happens | Mitigation in this plan |
|---|---|---|
| **MSport GET gets gated** (POST already 403 since 1 Dec ~23:32; probe re-confirmed 2 Dec ~19:57, B §2) | No MSport price for any fixture; no curl fallback (POST fallback is useless) | Cell renders "feed blocked — browser fetch not wired" (B §4). A browser fallback covers only a small subset (top ~10–20) and takes 1.5–4.5 h for 180 — it does not fit the morning window, so it is not wired in v1. |
| **OddsPapi quota** | One re-run or retries break a tight cap | Top 5/day leaves 80 calls (32%) headroom; hard cap enforced in code; no retries on quota; quota-free historical path is preserved for next-day scoring/CLV (B §1). |
| **File size** | A heavy day (~200 fixtures, several 1,000+ market fixtures) reaches ~14 MB; the binding cap is Telegram 50 MB | Central estimate ~11 MB; D6 split trigger at ~40 MB; size check in the verification list warns above 25 MB (D §3, §6). |
| **Live→run-folder sync gap** | The builder never reaches the 04:15 run | Sync is an explicit sequencing step (§9 item 5) — same gap already owed for NE24/NE25/NE31/NE32. |
| **WhatsApp document delivery** | Runtime-managed; behaviour not fully in our control | Design bound is the conservative 100 MB Cloud API cap (~9× headroom at ~11 MB); failure on one channel retries once and never holds the others (§7). |
| **Football-data download failure** | 16 divisions 404'd on 2 Dec; stale divisions flagged | The dropdown renders the block's `stale`/`reason` fields, so a failed or stale download degrades visibly, not silently (C §6). |
| **OddsPortal bot-sensitivity** | Browser reads fail or slow down | Only a 5–10 sample is ever attempted, in its own ~05:00 slot (D2 (b) defers it); failure renders "not sampled", never blocks the file. |

---

## 11. What "done" looks like

- The file is delivered with the 06:00 board to main chat + Telegram +
  WhatsApp, every day, as a second document.
- Every `eventId` in `fixtures.json` appears exactly once, in kickoff
  order (184 on 2 Dec); the 5 fixtures with no acquisition record render
  "acquisition record unavailable"; the 59 with no verdict render
  "No selection — <reason>".
- Every fixture block has all four sub-sections; markets rendered ==
  inventory counts; outcomes rendered == outcome counts; zero empty cells
  in stats sections; zero booking data in the file.
- Every missing datum carries its reason ("Not publicly available" /
  "not sampled" / the xG block reason) — never blank, never invented.
- File ≤ 50 MB; re-running the builder over the same run folder gives a
  byte-identical file.
- First live run + (if D4 is (a)) first midday re-delivery both delivered
  and verified against the checklist.

---

## 12. Size estimate — the arithmetic (D §3)

| Component | Basis | Estimate |
|---|---|---|
| Header + selection + rationale | 2.2 KB × 125 with verdict + ~0.8 KB × 59 without | ~0.32 MB |
| All-markets tables | Mean 49.5 KB/fixture block measured on 125 (markets-dominated) × 184; cross-checked: 150,772 outcomes × ~30 B + 37,875 markets × ~60 B ≈ 6.8 MB + table markup | ~7–9 MB |
| Enriched-stats sections | ~8–12 KB × 184 (summaries only, no per-match arrays) | ~1.5–2.2 MB |
| Odds comparison + xG/missing sections | ~1–1.5 KB × 184 | ~0.2–0.3 MB |
| Page shell / dashboard | Measured ~28 KB in the current report | ~0.03 MB |
| **Total** | | **≈ 9–12 MB; central estimate ~11 MB** |

Range by day: thin day (~120 fixtures, shallow markets) ≈ 7 MB; heavy
day (~200 fixtures with several 1,000+ market fixtures) ≈ 14 MB.

**Channel limits — it fits everywhere, no compaction needed:** Telegram
document 50 MB cap (binding constraint, ~4× headroom at ~11 MB);
WhatsApp 2 GB in-app / 100 MB Cloud API (conservative bound 100 MB,
~9× headroom); main chat delivered as a document/link with no binding
cap stated (D §3).

---

*Sources: agent A findings (current-state audit), agent B findings (odds
feasibility), agent C findings (xG / football-data), agent D findings
(HTML design + delivery) — all under
`~/workspace/scratch/fixtures-html-plan/agent-{a,b,c,d}-*/findings.md`.*
