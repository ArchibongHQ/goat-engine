# football-data.co.uk — Daily Acquisition Plan for G.O.A.T.

**Status:** APPROVED — Phases 1 and 2, by Peter 1 Dec 2026 ~03:44 WAT. Phase 1 build starts now (first live use 2 Dec run); Phase 2 backtest harness built after Phase 1. Phase 3 (CLV consensus) not yet approved.
**Correction, 1 Dec ~04:11 WAT (from the build): the site has 21 divisions, not 22** — the code list itself is 21 entries (E0 E1 E2 E3 SC0 SC1 SC2 SC3 D1 D2 SP1 SP2 I1 I2 F1 F2 N1 B1 P1 T1 G1). All counts in this plan now read 21. **Staleness threshold corrected to 3 days** (was 48h): lower divisions play weekly, so a Tuesday file current through Saturday is legitimately 3 days old; SC1/SC2/SC3 were 10 days old and F2 8 days old on 1 Dec and are flagged stale under either threshold.
**Verdict up front:** Yes — acquire and refresh it daily, and factor it into the analysis. It is free, no key, tiny (~1.4 MB/day for all 21 divisions), and it fills five gaps G.O.A.T. currently has. The honest limit is coverage: it covers 21 European divisions only, so on 1 Dec it touches 26 of 180 fixtures (14%) — but those are the leagues where the volume, the xG and the closing-line data live, and on a Saturday the covered share is several times higher.

## 1. What it is (verified live, 1 Dec 2026 ~03:26 WAT)

football-data.co.uk (Joseph Buchdahl's site) publishes free CSVs of match results with odds for 22 European divisions, back to 1993/94. Current-season files live at `https://football-data.co.uk/mmz4281/2627/<DIV>.csv` (2627 = 2026/27).

Verified just now, all 21 divisions download cleanly:
- E0 (England Premier League): 120 rows, 21 Aug → 29 Nov 2026, 58,779 bytes, 114 columns. Last match in the file: 29 Nov, Arsenal 2–2 Man City — the file is current through yesterday.
- SP1 (Spain La Liga): 138 rows, 15 Aug → 29 Nov 2026.
- All 22 (E0–E3, SC0–SC3, D1–D2, SP1–SP2, I1–I2, F1–F2, N1, B1, P1, T1, G1): 84–217 rows each, ~36–105 KB each, ~1.4 MB total per day.
- Columns verified in E0: `Div, Date, Time, HomeTeam, AwayTeam, FTHG, FTAG, FTR, HTHG, HTAG, HTR, Referee, HxG, AxG, HS, AS, HST, AST, HF, AF, HC, AC, HY, AY, HR, AR`, odds from Bet365, Betfair, BetVictor, Betway, Paddy Power, SkyBet, plus `MaxH/D/A`, `AvgH/D/A`, Betfair Exchange odds (`BFE`), totals `>2.5/<2.5` (B365, Max, Avg, BFE), Asian Handicap columns and closing odds.
- **HxG/AxG (expected goals) are present and 100% populated** in E0 (120/120) and SP1 (138/138). This is new — football-data only recently added xG.
- **Referee is present in E0 (120/120) but absent in SP1 (0/138)** — referee coverage varies by division.
- **No Pinnacle columns.** `PSH/PSD/PSA` (Pinnacle) are absent from the 2026/27 files, confirming the earlier probe note (Pinnacle columns unreliable since 23 Jul 2025, absent since). There is no sharp closing line here; the consensus must come from Max/Avg/Betfair Exchange instead.

## 2. What it offers that G.O.A.T. currently lacks

| Data | G.O.A.T.'s current gap | What football-data adds |
|---|---|---|
| Long-run base rates (Over 2.5, BTTS, home win, draw) per league | The calibration map has no long-run base rates; the 30-day tracker only ever sees 30 days | True league base rates over thousands of matches — the prior every probability estimate should be anchored to |
| Both Halves Under 1.5 rates | The audit found Both Halves rates were *inferred*, never measured | `HTHG/HTAG` (half-time goals) for every match — Both Halves rates computed from actual half-time scores, per league and per team |
| Season-long team rates: corners, cards, shots, shots on target, fouls | The probe's `match_statistics` gives last-5 rates only; the shrinkage target ("league mean") is currently estimated from thin samples | Season-long per-team and per-league means for corners (HC/AC), cards (HY/AY/HR/AR), shots (HS/AS), shots on target (HST/AST), fouls (HF/AF) — the correct shrinkage targets |
| xG | xG coverage is 26.7% of fixtures (FotMob only, top leagues) | HxG/AxG for all 21 divisions, 100% populated — lifts xG coverage for the covered leagues to ~100% |
| Closing-line consensus | CLV tracking (approved addition 3) currently compares kickoff price vs analysis price on SportyBet only — no independent market closing line | `Max`/`Avg`/Betfair Exchange closing odds per match — an independent market consensus to measure closing-line value against |
| Referee data | Referee averages are "Not publicly available" almost everywhere | `Referee` per match in the divisions that carry it (E0 yes, SP1 no) — referee identity, and with history, referee averages (cards per game) computed from the file itself |
| Backtesting | The selection rules (value gate, 5-point margin, corner rule) have never been tested on history — they were set from one day's post-mortem | 30 seasons of results + odds per division: replay the rules over past seasons and measure whether they actually win before trusting them |

## 3. Coverage (measured on 1 Dec 2026)

- Covered: **26 of 180 fixtures (14.4%)** — E2 (England League One) 12, E3 (League Two) 11, SC1 (Scotland Championship) 2, E0 (Premier League) 1.
- Why so low on 1 Dec: it is a weekday dominated by cups (Copa del Rey 9, Turkiye Kupasi 6, Romania Cup 6, KNVB beker 6, DFB Pokal 4), U21/reserve fixtures and internationals — none of which are in the 21 divisions. 37 fixtures are national teams with no club country at all.
- On a Saturday, when all 21 divisions play, the covered share is several times higher — the covered divisions are exactly the leagues where most of the day's high-confidence picks and most betting volume sit.
- Not covered, ever: Jamaica, Ethiopia, Bangladesh, Saudi, Korea, Japan, India, Romania, Uganda, Israel, Vietnam, Azerbaijan, all cups, all U21/reserve/women's fixtures. For those, G.O.A.T. keeps using the existing sources; football-data is an addition, never a replacement.

## 4. How it gets wired in

**Daily refresh (inside the pipeline, ~04:00 WAT, before analysis):**
1. Download the 21 current-season CSVs (~1.4 MB, no key, ~10 seconds). Store raw under `daily-runs/<date>/football_data/raw/<DIV>.csv`.
2. Staleness check: every file's latest `Date` must be within 3 days of the run date; if a file is stale, flag it in coverage and do not use it as fresh.
3. Parse and normalise into `football_data.parsed.json`: per-division tables keyed by a normalised team name, with a **name-mapping table** (football-data's names vs Sportradar's — e.g. "Man City" vs "Manchester City", "Spurs" vs "Tottenham Hotspur") built once and maintained as new names appear. Unmapped teams are logged, never guessed.
4. Derive per run (cached, recomputed only when the raw files change):
   - Per-league base rates: home win / draw / away win, Over 2.5, BTTS, Both Halves Under 1.5 (from HT scores), average goals, corners, cards, shots per match.
   - Per-team season rates (home and away splits): goals for/against, xG for/against, corners for/against, cards, shots, shots on target, fouls.
   - Per-referee averages (divisions that carry referee data): cards per game.
   - Closing-line consensus per match: Avg and Max 1X2, Avg/Max totals — stored for CLV.
5. The analysis packet gains a `football_data` block per fixture (covered leagues only): league base rates, team season rates, the shrinkage targets, the measured Both Halves rate, xG where FotMob lacks it, and the closing consensus for CLV. Uncovered fixtures carry `football_data: not covered` and are analysed exactly as today.
6. The report's raw-data dropdown shows the football-data rows with source + retrieval timestamp, like every other source.

**Where it changes the analysis (the actual value):**
- The **shrinkage target** for small samples becomes the true league mean from thousands of matches instead of a thin estimate.
- **Both Halves** selections become measured (from HT scores) instead of inferred — this closes audit issue #4's Both Halves finding directly.
- **xG coverage** rises for the covered leagues, so totals and BTTS picks there are judged on chance quality, not just goal counts.
- **CLV** gets an independent market closing line (Avg/Max/Betfair Exchange) instead of only SportyBet's own kickoff price.
- **Calibration** gets real base rates, so a "65% confidence" can be checked against what actually happens at that price band in that league over seasons, not just over our 30 days.

## 5. Phase 2 — backtesting (the part that validates the rules)

With past seasons on disk, build a backtest harness that replays G.O.A.T.'s selection rules over history:
- Inputs: season CSVs (start with the last 5 seasons, 2021/22–2025/26, for the 21 divisions) + the rules (value gate, 5-point no-bet margin, corner rule, halves rule, H2H rule).
- Outputs: hit rate, ROI and calibration by market, league and odds band, for each rule — and, critically, what happens when each rule is switched off. That tells us which rules earn their keep and which are superstition.
- First run: one-off, after Phase 1. Then re-run monthly. The results feed the calibration map and the league performance gate (approved addition 8).

## 6. What it does NOT do (honest limits)

- Only 22 European divisions — it never covers the majority of the daily sweep by fixture count.
- No Pinnacle closing odds in current seasons — no true sharp line; Max/Avg/Betfair Exchange is a market consensus, not a sharp price.
- No injuries, no lineups, no in-play data, no odds movement within a match (only the closing snapshot).
- A day behind at best: yesterday's matches appear after the site updates (verified current through 29 Nov on 1 Dec — a 2-day lag at the time of checking, because 30 Nov matches had not been added yet at 03:26 WAT). The staleness check in §4 handles this; nothing is treated as fresh when it is not.
- Team names need mapping (see §4 step 3). Referee data is division-dependent.
- It is a results dataset, not a prediction feed — its value is base rates, calibration, xG, closing lines and backtesting, not tips.

## 7. Cost

- Money: £0, no key, no account.
- Bandwidth: ~1.4 MB/day for the current season; past seasons for the backtest are a one-off ~30–60 MB.
- Storage: daily snapshots ~1.4 MB/day (≈40 MB/month) plus the parsed tables — negligible next to the ~340 MB/day the run already stores.
- Pipeline time: ~5 minutes (download + parse + derive), inside the 04:15–06:00 window.
- Risk: the site is a one-person free service; if it goes down or changes format, the pipeline falls back to the existing sources and flags football-data as unavailable. Nothing depends on it exclusively.

## 8. Phases and approval asked

- **Phase 1 — daily refresh + derived tables + packet block (build now, first live use in the 2 Dec run).** Download, staleness check, parse, name mapping, derived base-rate/team/referee tables, the `football_data` block in the analysis packet, report dropdown rows. Built after the current rebuild lands, so it does not disturb the 06:00 delivery.
- **Phase 2 — backtest harness (build after Phase 1).** Last 5 seasons, rules replayed, hit rate/ROI/calibration by market, league and odds band, rule on/off comparison. Results feed the calibration map and the league gate.
- **Phase 3 — CLV consensus (from the 2 Dec run, once Phase 1 is live).** Closing-line value measured against Avg/Max/Betfair Exchange as well as SportyBet's own kickoff price.

**Approval asked:** Phase 1 now, or Phases 1+2 together, or not now. If approved, Phase 1 is built today and first used in the 2 Dec 04:15 run.
**Approved 1 Dec ~03:44 WAT: Phases 1 and 2.** Phase 1 build starts immediately (standalone module under `daily-runs/2026-12-01/football_data/`, wired into acquire.py after the current rebuild lands); Phase 2 backtest harness built after Phase 1. Phase 3 remains unapproved.
