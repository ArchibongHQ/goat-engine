# Daily ORACLE Replacement — Plan for Approval

> **Superseded in part — stamped 11 Dec 2026 (Batch H1).** Family counts and slip definitions in this plan predate the Phase 1–5 changes. Current truth is generated from code/config in `docs/generated-tables.md` (22-key family register, 13 slips, leading-digit odds bands [3,4) [100,200) [1000,2000) [20000,30000)); where this plan and that table disagree, the table wins. Regenerate the table after parallel batches land.

**Date:** 1 December 2026 · **Prepared by:** J.A.R.V.I.S for Peter
**Status:** AWAITING APPROVAL — nothing in this plan is built or scheduled yet.

## 1. Goal
Replace the ORACLE board with a daily report built by me, every morning at **06:00 WAT**, in this chat:
- Every scheduled fixture for the day, numbered and indented by kickoff time.
- Each fixture enriched with its own stats data (per `Stats_to_acquire.txt`).
- My market selection per fixture, with confidence % and a data-backed rationale.
- A full inventory of every market the bookmaker offers on that fixture, so the selected market is the one best supported by the story — not the first one listed.
- Booking codes for every approved slip category (codes only — **never staking money, never logging in**).
- One HTML report file, designed better than ORACLE's, with each fixture's raw data under a dropdown.

## 2. Schedule and delivery
| Step | Time (WAT) | What happens |
|---|---|---|
| Health checks | 04:15 | Ping every source; abort-and-retry rules if a primary source is down. |
| Fixture discovery | 04:20 | Pull the day's fixtures (FotMob API primary; ESPN + LiveScore cross-check). |
| Market inventory + odds | 04:30–05:15 | Live browser on Bookie Mexico reads every market per fixture; OddsPortal/BetExplorer for movement. |
| Enrichment | 04:30–05:30 | Stats, xG, rates, weather, Elo, injuries, referee — in parallel batches. |
| Analysis + slips | 05:30–05:50 | Verdicts, value gate, slip construction, booking codes via browser. |
| Report build + delivery | 05:50–06:00 | HTML report built; delivered here at 06:00 with the codes in the message. |

- **First live delivery:** the morning after approval (target 2 December 06:00 WAT), preceded by a **daytime dry run on 1 December** using that day's fixtures to prove the pipeline end to end (including booking codes — codes cost nothing to generate).
- **Run starts today (1 Dec):** the fixture list for 1 Dec is already acquired from Bookie (180 fixtures) and the dry run is underway the same day. The 06:00 WAT daily delivery begins 2 Dec.
- **Bookie-first rule (added 1 Dec):** Bookie is the first and primary source of acquisition, before any fallback. Only fixtures available on Bookie are analysed. Fallback sources enrich Bookie fixtures; they never add fixtures of their own.
- **If the run overruns:** the report is still sent at 06:00 and any outstanding codes follow as soon as they are ready, before the first kickoffs (usually ~09:30 WAT). Proposed default — see Q9.
- Daily outputs are archived under `out/YYYY-MM-DD/` (`fixtures.json`, `events.json`, `coverage.json`, `report.html`, `codes.txt`). A failed run never deletes a previous good run.

## 3. Pipeline (adapted from `daily-fixture-acquisition.md`, after probing it twice)
**Re-probed 1 Dec ~01:00 WAT — the first probe was wrong on the key point. Bookie's own API DOES work from this environment, and it is the primary source:**
- **S2 listing sweep (`todayGames=false&timeline=24`) works:** 183 unique events returned, 180 kicking off 1 Dec 2026 (WAT). The `todayGames=true&timeline=1.4` variant (S1) returns an empty result — a boundary quirk, not a block — so S2 is the primary sweep, with a second S2 sweep at midday to catch late additions. The S3 three-day sweep (`timeline=3`) returns only 1 event and is not trusted; it is not used.
- **S4 event endpoint works with a real eventId:** 181 KB of odds/market data for a real match (tested on `sr:match:74695564`). Market inventory comes from S4, per event.
- **Sportradar gismo (S5) works with a real match number:** `match_info` returned a full record (season id, team ids, `uid` values). The full gismo query list in the guide is usable, with the guide's `uid` vs `_id` rules.
- **Mexico catalogue is a subset of Nigeria's (verified by live browser check 1 Dec 01:05 WAT):** the Mexico site's Daily view defaults to a popularity sort showing only popular fixtures — the full catalogue appears when the sort is switched to kickoff time, and "Futuras" is season outrights only. Kenya and Ethiopia leagues are **not offered on Bookie Mexico at all** (searches return nothing; neither country is in the league filter). Jamaica and Romania Cup are offered.
- **Booking source changed 1 Dec (Peter's decision): acquire, analyse and book from Nigeria Bookie, not Mexico.** Verified 1 Dec 01:13 WAT: the live browser opens sportybet.com and lands on the Nigeria site (/ng/, header "Nigeria" with flag, GMT+01:00, +234 login field, footer "Bookie Nigeria", NLRC licence); Football and the Today Games page load, showing 1 Dec fixtures (Coventry v Ipswich 21:00 at Nigeria odds 2.44 / 3.59 / 3.03 — different from Mexico's 2.42 / 3.42 / 2.90, so Nigeria odds are used throughout). Booking codes are therefore generated on Nigeria itself, and the Mexico subset problem disappears for booking.
- **Other probe results (1 Dec ~01:00):** FotMob matches API works (65 KB of fixtures for 20261201); ESPN scoreboard API works; **LiveScore API is dead (HTTP 410)** — dropped; **ClubElo is unreachable (connection fails)** — beyondELO becomes the Elo primary; football-data.co.uk CSVs work (58 KB); Open-Meteo forecast + elevation work; BetExplorer page loads; Sky, FootyMetrics, OddAlerts, APWin all load (after redirects); **Sofascore, SoccerStats, FootyStats, worldfootball and FBref are bot-walled on plain requests (403/captcha)** — browser-only; **Understat's `getLeagueData` path returns HTML, not JSON** — needs verification in the build phase, not assumed.

## 4. Sources — researched 1 Dec 2026 (free, public; keys only where noted)
| Data family | Primary (free) | Fallback / cross-check | Status |
|---|---|---|---|
| **Fixtures — Bookie is FIRST and PRIMARY** | **Bookie Nigeria API: S2 listing sweep (`todayGames=false&timeline=24`), paginated to empty page — probed working 1 Dec, 183 events, 180 on 1 Dec WAT. Only fixtures on Bookie are analysed.** | S1 `todayGames=true` sweep as a supplementary check (returns empty at 01:00 WAT — boundary quirk, re-checked at midday). FotMob / ESPN are cross-checks for identity only — they never add fixtures. | Working |
| **Odds + market inventory** | **Bookie S4 event endpoint per eventId — probed working with a real event (181 KB). This is the authoritative market list.** | OddsPortal, BetExplorer (movement, opening/closing) | Working |
| **Stats (tables, form, H2H, goals, over/under)** | **Sportradar gismo (S5) via Bookie — probed working (`match_info` returns full record).** Follow the guide's `uid` vs `_id` rules exactly. | FotMob, Flashscore / Soccerway (web) | Working |
| Fixtures (cross-check only) | FotMob unofficial API (500+ leagues, no key) | ESPN site API | Well covered — cross-check only |
| Tables, PPG, last-5 form, home/away splits | FotMob leagues endpoint | Flashscore / Soccerway / worldfootball.net / FootyStats web | Well covered |
| Head-to-head | FotMob matchDetails | Flashscore / Soccerway / BetExplorer (always 2 sources — 30 Nov audit found corrupted H2H) | Well covered |
| Goals totals, BTTS, Over/Under rates | FootyStats, FootyMetrics (115+ leagues), OddAlerts (2,249 leagues) | SoccerStats.com | Well covered |
| xG, npxG, xGA, shots | Understat (top 6 leagues only) + FotMob match xG | **PitchAPI** (free key, 15,000 req/day, 77 leagues — league list must be verified first); FootyStats xG | Partial (lower leagues) |
| Corners | APWin, FootyMetrics | FootyStats (detailed tables Premium-gated), OddAlerts | Well covered |
| Cards, fouls, offsides | FootyMetrics, OddAlerts | football-data.co.uk CSVs (22 divisions), Flashscore/Sofascore | Well covered |
| Goal timing (15-min bands, halves) | SoccerStats.com timing pages | FootyStats / FootyMetrics half splits | Well covered |
| Both Halves Under 1.5 rate | **Computed** from half-time + full-time scores (football-data.co.uk CSVs, Flashscore) — no free source publishes it ready-made | — | Computed, not bought |
| Injuries, suspensions, lineups | FotMob / Sofascore / Flashscore / ESPN (predicted + confirmed XIs) | API-Football free tier (100 req/day — top-up only), Forebet (lags) | Partial — top leagues only; lower leagues: "Not publicly available" |
| Referee averages | FootyMetrics referee profiles (115+ leagues) | OddAlerts, Tactix (6 leagues) | Partial — appointments outside the Premier League are rarely published in advance |
| Formations, possession, passing | FotMob / Sofascore match centres | WhoScored (top ~15 leagues), PitchAPI where covered | Partial — deep tactical data only top leagues |
| Weather + altitude | Open-Meteo (free, no key, 10,000 calls/day: forecast + elevation + geocoding) | — | Well covered |
| Team strength (Elo) | ClubElo (free CSV — 502 errors reported late 2026, health-check each run) | beyondELO (free key) | Well covered, with fallback |
| Odds + movement + market inventory | **Bookie Mexico via live browser (authoritative for market existence)** | OddsPortal, BetExplorer (movement, opening/closing) | Well covered |
| Historical results + closing odds | football-data.co.uk CSVs | OddsPortal | Well covered — caveat: Pinnacle columns unreliable since Jul 2025 and absent from 2026/27 files; private-use terms, no bots |

**Honest gaps (recorded as "Not publicly available" per fixture, never invented):** PPDA, field tilt, progressive passes/carries, set-piece xG, xGChain (only where PitchAPI covers the league); injuries/suspensions in lower leagues; referee appointments outside the Premier League; pitch dimensions (no public database). **FBref is no longer an xG source** — Stats Perform ended its Opta feed on 20 Jan 2026; any guide listing it for xG is out of date. **The Odds API free tier (500 credits/month) is too small for a daily ~100-fixture job — not used.** API-Football free (100/day) is used only as an injuries top-up.

## 4b. Odds comparison stack (probed 1 Dec ~01:20 WAT)
Bookie Nigeria odds are compared against these, per fixture:
1. **Primary — Bookie sister countries (KE/GH/ZM) via the same S4 endpoint.** Free, no key, bulk, same fixtures and markets. Detects margin differences and confirms market existence. Limitation: prices are near-identical (same feed), so this cannot validate value against the wider market. Probed: Coventry 2.45/3.60/3.00 on Kenya vs 2.44/3.59/3.03 on Nigeria.
2. **Primary comparison — OddsPortal via browser read.** Best opening/current/closing odds and movement charts across hundreds of books and all leagues. Sampled only (top ~20 fixtures by confidence plus any fixture whose price disagrees widely with the model) — one match page per fixture, so it cannot cover all 180 in the morning window.
3. **Fallback — OddsPapi (free key, 250 requests/month).** One call per fixture returns 300+ books including Pinnacle, Betfair Exchange, 1xBet and bet365, with history. Used for the day's Strongest 5 / Top 10 singles only (~8 fixtures/day). **Needs a free signup key from Peter.**
4. **Fallback — The Odds API (free key, 500 credits/month) and TheRundown (free key, 20,000 points/day).** Top leagues only; spot-checks on EPL/top-5 fixtures.
5. **Spot-check consensus — Legalbet.uk / Betwatch.io / TheOddsGap via search.** Zero setup; used when a single fixture's price looks anomalous. Probed: Coventry market average 2.25/3.60/3.05 (margin ~5.0%) vs Bookie NG 2.44/3.59/3.03 (margin ~1.8%) — Bookie was notably generous on Coventry, a real, checkable disagreement.
- **Not used:** Betfair/Pinnacle direct (account-gated), 1xBet (geo-blocked here), The Odds API / OddsPapi / API-Football free tiers alone (quotas cover 8–90 fixtures a day against a 180-fixture slate). For lower-league fixtures (Jamaica, Kenya, Ethiopia, Bangladesh, Saudi U21, Brazil state cups) no independent comparison source exists — the honest record is "Bookie cross-country only — no independent market found" (probed: no source returned Arnett Gardens odds).

## 5. Yesterday's recommendations — applied in the new engine
Every fix from the 30 Nov audit (20 issues) and post-mortem (10 changes) is built into the pipeline, not bolted on:
1. **Implied probability fixed:** 100 ÷ odds, margin removed; the value gate runs on true implied probability.
2. **Calibration:** "our chance" is backtested against actual hit rates by odds band; a calibration map is applied and no chance ships if the backtest contradicts it by more than 5 points. (30 Nov: ORACLE's chances were understated by ~12.5 points; mine by ~11–15.)
3. **Rejection needs a margin:** reject only when confidence is at least 5 points below implied probability, or the market is unavailable/mislabelled. Price-shorts are labelled "lean, no value", not NO BET. (30 Nov: 71% of my rejected originals won.)
4. **Both Halves computed** from half-level data (goals by half, last 10 games), never inferred from first-half share; glossary definition corrected.
5. **Head-to-head:** minimum 5 meetings, small samples shrunk toward season rates, absurd values quarantined (average above 4 goals/game, win % contradicting the model by more than 20 points), team identity verified.
6. **Small-sample rates** (fewer than 10 games) regressed toward the league mean.
7. **Market-existence check** on the bookmaker before publishing a pick (30 Nov: Punjab +1.5, Premier League 2 1.5-goal lines, Korona corners Over 8.5 did not exist).
8. **Accumulator caps:** no slip published below a 1% engine-estimated hit rate; combined odds and expected hit rate printed honestly on every slip.
9. **Odds re-scraped twice** (morning run and a pre-kickoff check where the midday pass is approved); legs whose price moved past the gate are dropped.
10. **Daily post-mortem:** every morning's report opens with yesterday's results vs picks, hit rate and calibration by odds band, and a rolling 30-day calibration table; every costly miss becomes a regression test.
11. **Identity verification:** no blanket "non-senior" exclusion — women's senior internationals, U21 and reserve fixtures are classified from official sources, not from names (30 Nov: Algeria v Nigeria and Germany v USA were senior women's fixtures; the Saudi U21 12s were two of the day's strongest legs).
12. **Provenance:** every figure carries its source and retrieval timestamp; the verifier runs on every board (it was off on 30 Nov); zero sources named is a publication-blocking failure.

## 6. Analysis method (per fixture)
- Verdict per fixture: **AGREE** (keep the natural market), **MODIFY** (downgraded/changed market, with the price condition if any), or **REJECT** (with the reason: price, no value, market does not exist, insufficient data).
- Confidence % is a calibrated probability, not a feeling — checked nightly against outcomes.
- Every selection names the market, the odds used, the value edge (confidence minus true implied probability), and the 2–3 facts that drive it, each with its source.
- DNB and handicap chances are computed from win/draw probabilities with the refund stated, never conflated with win %.

## 7. Slip categories — improved list for approval
Yesterday's categories had three defects: Top 20 and the "1000 odds" slip shared one code (TBH3MK); the "100 odds" slip actually totalled 139.85 and "1000 odds" 835.00; Top Best 40 (price only) had no code. Proposed improved list (18 categories):
1. **All verdicts** — every decided leg (AGREE + MODIFY), rejects removed
2. **Agree only**
3. **Modify only**
4. **Strongest 5**
5. **Top 3 treble**
6. **Top 10 singles** — 10 separate codes, one per single
7. **Defensible 15 acca**
8. **Top Best 40** — optimised acca, one leg per match, confidence-ranked
9. **Goals** — all Over/Under goals legs
10. **BTTS**
11. **Halves**
12. **Corners**
13. **Result & handicap**
14. **Team goals**
15. **Ladder Over 1.5**
16. **Ladder Over 2.5**
17. **Morning kickoffs** — before 14:00 WAT
18. **Evening kickoffs** — 14:00 WAT onwards
- **Retired:** "100 odds" and "1000 odds" as named targets — replaced by one **High-odds acca** built to the nearest achievable total and labelled with its real combined odds (no invented target).
- **Retired:** "Ladder Either team win a half" as a separate category — folded into Halves (it duplicated it).
- Every code is generated on Bookie Mexico via the live browser and verified to load; codes also work on Bookie Nigeria (confirmed 30 Nov). No money is ever staked.

## 8. HTML report design (improved over ORACLE's)
- **Header:** date, fixture count, coverage summary (how many fixtures fully enriched, how many with gaps), and yesterday's post-mortem strip (hit rate, ROI, calibration).
- **Dashboard:** verdict tally (AGREE / MODIFY / REJECT), value summary, strongest 5 at a glance.
- **Slip codes table:** category, legs, combined odds, engine-estimated hit rate, code.
- **Fixture list:** numbered and indented by kickoff time, grouped by time block (morning / afternoon / evening); each fixture is a card with: teams, league, kickoff (WAT), verdict badge (colour-coded), selected market + odds + confidence + value edge, 2–3 sentence rationale with sources, and a **collapsible "Raw data" dropdown** containing the full Stats_to_acquire dataset for that fixture (every metric with source, retrieval timestamp and quality status: Verified / Not publicly available / Conflicting).
- **Market inventory per fixture:** a table of every market the bookmaker offers on that fixture with its price; the selected market is highlighted and the reason the others were not chosen is stated in one line.
- **Design:** clean, mobile-first, readable on the iOS app, colour-coded verdicts, sticky section navigation, print stylesheet, works in dark mode. No decorative data (weather/altitude shown only where they change a pick).
- **Footer:** data-quality notes, sources used, what was not available and why, and the post-mortem update note for any fixture still in play at build time.

## 9. Out-of-scope proposals (need your approval)
1. **Midday refresh pass (~12:00 WAT):** re-scrape odds, pick up late-added fixtures, re-run the value gate, issue updated codes. *Proposed: yes.*
2. **Next-morning post-mortem inside each report:** yesterday's results vs picks, calibration update. *Proposed: yes (it is also item 10 in §5).*
3. **Rolling 30-day calibration & performance tracker:** a spreadsheet kept up to date each morning (hit rate and ROI by verdict, market type and odds band). *Proposed: yes.*
4. **Free API keys:** PitchAPI (free signup, 15,000 req/day) and API-Football (free signup, 100 req/day). Keys go in secure storage, never in files or chat. *Proposed: set up PitchAPI only if its 77-league list covers our leagues; API-Football only as injuries top-up.*
5. **Stake plan:** flat 1 unit per single; accumulators labelled lottery tickets; no Kelly staking until calibration proves out over 30 days. *Proposed: yes.*
6. **Second bookmaker odds comparison:** already in scope as a movement source (OddsPortal/BetExplorer) — no extra approval needed.

## 10. Risks and mitigations
| Risk | Mitigation |
|---|---|
| Unofficial APIs change or block (FotMob, ESPN, gismo) | Health checks at 04:15; two independent sources per fact; fallback chain per family (§4); never invent a value. |
| Bookie Mexico geo-block / browser failure at 04:30 | Retry once on the second cloud environment; if both fail, deliver the report at 06:00 with analysis and re-attempt codes before first kickoffs; never fake a code. |
| Fixture volume (~100–120) exceeds the morning window | Parallel research batches; season-level queries cached once per league; report at 06:00 even if a few late fixtures are marked "pending enrichment". |
| Lower-league data gaps | Record "Not publicly available" with the reason; lower the confidence instead of inventing data (as on 30 Nov). |
| Odds move between 05:30 and kickoff | Re-scrape at the midday pass (if approved); legs that moved past the gate are flagged in the midday update. |
| A fixture is misidentified (wrong team/league/sex/age group) | Identity verification per fixture (§5 item 11); two-source confirmation for any fixture whose label is ambiguous. |

## 11. Questions needing your answers
- **Q1 — Scope:** same breadth as ORACLE (~100–120 fixtures a day including lower tiers, U21, women's) or a defined league list? *Recommended: same breadth, identity verified per fixture.*
- **Q2 — Kickoff window:** fixtures kicking off 00:00–23:59 WAT on the day? *Recommended: yes.*
- **Q3 — Codes:** generate booking codes only, never stake money, via Bookie Mexico browser (codes work on Nigeria)? *Recommended: yes.*
- **Q4 — Slip categories:** approve the 18-category list in §7 (with "100 odds"/"1000 odds" retired and "Either team win a half" folded into Halves)? *Recommended: yes.*
- **Q5 — First run:** daytime dry run on 1 Dec, first live delivery 2 Dec 06:00 WAT? *Recommended: yes.*
- **Q6 — Keys:** set up the free PitchAPI key (and API-Football as injuries top-up), or run keyless first? *Recommended: keyless first; add PitchAPI only if its league list covers our leagues.*
- **Q7 — Extras:** approve the midday refresh, the morning post-mortem and the 30-day tracker? *Recommended: yes to all three.*
- **Q8 — Stakes:** flat 1 unit per single, accumulators as lottery tickets? *Recommended: yes.*
- **Q9 — Overrun rule:** report at 06:00 with codes to follow, rather than holding everything? *Recommended: yes.*

## 12. Implementation steps after approval
1. Build the acquisition + enrichment pipeline (fixture feed, market inventory via browser, enrichment batches, coverage checks).
2. Verify gismo and the PitchAPI league list live; drop what does not work, record the substitution.
3. Build the analysis engine with §5 and §6 baked in (value gate, calibration, rejection margin, halves computation, H2H rules).
4. Build the HTML report template to §8.
5. Daytime dry run on 1 Dec fixtures (full pipeline, codes included); fix what breaks.
6. Create the daily cron (04:15 start, 06:00 delivery, Africa/Lagos) and confirm it is set.
7. First live delivery 2 Dec 06:00 WAT; first post-mortem inside the 3 Dec report.
