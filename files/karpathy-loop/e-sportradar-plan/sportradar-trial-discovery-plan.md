# Slice E — Sportradar Trial Discovery Plan (Karpathy Loop Phase 1, Step 3 / D7)

**Status: GATED — DOCUMENT ONLY. No trial key exists. Nothing in this plan may execute until the blocker in §1 clears.**
**Prepared:** 3 Dec 2026, ~09:50 WAT, by Slice E (subagent).
**Parent plan:** Karpathy Loop implementation plan §8.4 (`~/workspace/your_files/daily-oracle-plan/karpathy-loop-implementation-plan-2026-12-03.md`).
**Endpoint probe it builds on:** `~/workspace/scratch/karpathy-loop-plan-2026-12-03/agent-b-endpoints/endpoints.md` (Agent B, 3 Dec 2026).
**Staging dir (this slice only):** `~/workspace/scratch/karpathy-loop-phase1-2026-12-03/e-sportradar-plan/`
**Companion data (machine-readable, generated from the daily sweeps):**
- `league_universe_2026-12-01_to_03.json` — all 129 (league, utid) pairs over 1–3 Dec 2026, with per-day counts and gismo season ids.
- `league_universe_mapped.json` — the 71 pairs that resolve against the SportyBet results-tree snapshot, with country.

---

## 1. ⛔ BLOCKER — trial key does not exist (the 1 Dec blocker, still open)

**No Sportradar trial key exists. No Marketplace account has been created. No signup has been attempted by this slice, and none may be attempted under this plan.**

- The trial key is **BLOCKED until Peter supplies an email address** for the Sportradar Marketplace account. This is the same blocker recorded on 1 Dec 2026 and it is still open on 3 Dec 2026.
- **What this slice did NOT do:** no account created, no trial requested, no credentials issued, received, stored or used, no login, no API call to `api.sportradar.com`, no booking, no payment.
- **What unblocks execution:** Peter supplies an email → coordinator (or Peter) creates the Marketplace account, adds the **Soccer API** trial product, and issues the trial key. Only then may the call list in §5 run, starting with the first call in §6.
- **Clock warning:** the trial lasts **30 days from key creation**. Do not create the key until the executor is ready to run discovery promptly — an idle key burns the window. Once the key exists, run Phase D-01 + D-02 (discovery, §5) within days, not weeks; the Season Summaries pull (§5, D-03/D-04) is historical data and is not time-critical, but it should still land inside the trial window.

---

## 2. Trial terms (verified from primary Sportradar docs by Agent B)

| Term | Value | Source |
|---|---|---|
| Trial length | **30 days** (an older FAQ saying 90 days is superseded) | `developer.sportradar.com/getting-started/docs/your-account` (updated 2026-10-27) |
| Quota | **1,000 requests per rolling 30 days, per API product** (each product/key is separate) | Same |
| Rate limit | **1 QPS** | Same |
| Data | Trial data is the **same real production data** (not throttled/sampled); only rate limits differ | Same |
| Auth | `x-api-key` header. **Query-string keys are no longer accepted** (support ended 13 Nov 2026) | Same |
| Self-serve trial products | **Soccer API (Base)** and **Odds Comparison Prematch** are self-serve via the Marketplace. Live Odds, Probabilities, push feeds, Insights, Betting Splits are **sales-only** | Same + Marketplace listing |
| Catalogue size | **650+ unique competitions** in the Soccer API v4 package | `developer.sportradar.com/soccer/reference/soccer-overview` |
| Season window | **Maximum 3 seasons per competition** (current + 2 previous), via Competition Seasons / Seasons | Soccer Overview (verified 3 Dec 2026) |
| Pricing beyond trial | **Quote-only.** No published list prices. Third-party estimates (~$10k–$30k+/mo, ~$25k+/yr) are **not vendor-confirmed and must not be planned around** | Agent B probe §2 |

**Product / path-prefix check (pre-flight P-02, §5.0):** the developer docs publish **two** Season Summaries pages — base Soccer (`/soccer/reference/soccer-season-summaries`) and Soccer Extended (`/soccer/reference/soccer-extended-season-summaries`, path prefix `/soccer-extended/`). Agent B recorded the base path. At execution, confirm which Marketplace product the trial key belongs to and use the matching prefix (`/soccer/trial/...` for the base Soccer API trial, `/soccer-extended/trial/...` for an Extended trial). If the base trial key returns 403 on Season Summaries, that is the first thing to check — do not burn quota retrying.

---

## 3. The focused league set — derived from what SportyBet actually books

### 3.1 Method (evidence, not guesswork)

1. **Daily sweeps, 1–3 Dec 2026** (`~/workspace/daily-runs/{2026-12-01,2026-12-02,2026-12-03}/events.json`, read-only): **484 events** — 180 + 179 + 125. Each event carries a `league` name string and, via its gismo `match_info`, a Sportradar unique-tournament id (`_utid`) and a gismo season id (`_seasonid`). Grouping by (league, `_utid`) gives **129 distinct competitions** and **113 distinct league-name strings** (the name alone is ambiguous — "Premier League" appears for England, Uganda, Israel, Nigeria, Ukraine, Rwanda, Bahrain and others; the `_utid` disambiguates).
2. **SportyBet results catalogue snapshot** (Agent B `probe_raw/resultoption_get.json`, 30 Nov 2026): 796 tournaments across 24 sports; **311 football tournaments** in 128 categories. Joining on tournament number resolves **71 of the 129** `_utid`s to (country, tournament name, `sr:tournament:N`). The other 58 are **not** "absent from SportyBet" — the snapshot is a single-day pull and Agent B did not test whether the tree varies by date, so cups and internationals not playing in that window are simply missing from the snapshot. The frozen backfill tournament tree (Phase 1 Step 1, not yet landed at plan time — `backfill/raw/` did not exist on 3 Dec ~09:50 WAT) is the authoritative enumeration when it lands; see the refresh rule in §3.4.
3. **Standing core (plan §8.4 mandate: "top European leagues + NPFL + the long tail"):** a 3-day midweek window is **cup-heavy and biased** — Copa del Rey (28 events) and Turkiye Kupasi (23) dominate, while Serie A and the Bundesliga have **zero** events and LaLiga only 2, because those leagues did not play 1–3 Dec. A focused set built on raw 3-day counts alone would be wrong. The standing core (Tier 1A–1B) is therefore added on the plan's mandate, with expected competition ids taken from the results-tree snapshot where present and marked **resolve from D-01** where absent (UEFA competitions and Primeira Liga are not in the 30 Nov snapshot).

### 3.2 ID mapping — read this before touching any call

- **Hypothesis H1 (to be verified by call D-01):** Sportradar v4 competition id = `sr:competition:{N}` where N is the SportyBet/gismo tournament number (`_utid` / `sr:tournament:N`). The v3→v4 migration guide states `sr:tournament:` → `sr:competition:` with the same number, and the docs' own example is `sr:competition:17` for the Premier League — which matches `_utid=17` exactly. **Expected NPFL competition id under H1: `sr:competition:2112`.** If D-01 contradicts H1 for any league, H1 is discarded for that league and the D-01 value rules.
- **Trap — gismo season ids are NOT Sportradar season ids.** The `_seasonid` values in the sweep data (e.g. EPL `140756`, NPFL `145338`) are gismo's internal ids. Sportradar season ids look like `sr:season:105353`. **Never use a gismo `_seasonid` as a `season_id` path parameter.** Season ids come only from the D-02 Competition Seasons responses.
- **Trap — league names are not keys.** Always carry (country, name, `_utid`, expected `sr:competition:N`) together. "Premier League" without a country is meaningless in this set.

### 3.3 The tiers

**Tier 1 — MUST PULL: 32 competitions × 3 seasons = 96 Season Summaries calls.**
**Tier 2 — PULL IF BUDGET REMAINS AFTER TIER 1 LANDS CLEANLY: 15 competitions × 3 seasons = 45 calls.**
**Tier 3 — DEFERRED to the expansion ladder (§5.5) / production quota: everything else observed (youth, women, reserves, amateur, internationals, single-window minor cups/leagues).**

**SRL is excluded from every tier, permanently** (Peter's 1 Dec 2026 guard: SRL fixtures are NEVER acquired, analysed or booked). One SRL competition appeared in the window — England "Premier League SRL", `_utid=32215`, 1 event on 1 Dec — and it is listed in Appendix A only as EXCLUDED.

#### Tier 1A — Standing core top flights (13)

| # | Country | Competition | Expected `sr:competition:N` | Evidence |
|---|---|---|---|---|
| 1 | England | Premier League | `sr:competition:17` | 10 events, 3/3 days; docs example |
| 2 | Spain | LaLiga | `sr:competition:8` | 2 events, 2 Dec; tree `sr:tournament:8` |
| 3 | Italy | Serie A | `sr:competition:23` | 0 events in window (did not play); tree `sr:tournament:23` |
| 4 | Germany | Bundesliga | `sr:competition:35` | 0 events in window; tree `sr:tournament:35` |
| 5 | France | Ligue 1 | `sr:competition:841` | 3 events, 1 Dec; sweep `_utid=841` |
| 6 | Netherlands | Eredivisie | `sr:competition:37` | 0 events in window; tree `sr:tournament:37` |
| 7 | Portugal | Primeira Liga | **resolve from D-01** | 0 events in window; absent from tree snapshot |
| 8 | Scotland | Premiership | `sr:competition:36` | 6 events, 2 Dec; tree `sr:tournament:36` |
| 9 | England | Championship | `sr:competition:18` | 0 events in window under `_utid=18`; tree `sr:tournament:18` (note: a separate "Championship" `_utid=206` appeared 1 Dec and is unresolved — see Appendix A; do not confuse the two) |
| 10 | Brazil | Brasileiro Serie A | `sr:competition:325` | 10 events, 3 Dec; sweep `_utid=325` |
| 11 | USA | MLS | `sr:competition:242` | 3 events, 3 Dec; sweep `_utid=242` |
| 12 | Mexico | Liga MX | `sr:competition:27464` | 1 event, 3 Dec; sweep `_utid=27464` |
| 13 | Saudi Arabia | Saudi Pro League | `sr:competition:955` | 3 events, 3 Dec; sweep `_utid=955` |

#### Tier 1B — Continentals (4)

| # | Competition | Expected `sr:competition:N` | Evidence |
|---|---|---|---|
| 14 | UEFA Champions League | **resolve from D-01** | 0 events in window (matchdays 25–26 Nov / 9–10 Dec); absent from tree snapshot |
| 15 | UEFA Europa League | **resolve from D-01** | As above |
| 16 | UEFA Conference League | **resolve from D-01** | As above |
| 17 | AFC Champions League Elite | `sr:competition:463` | 8 events, 2/3 days; sweep `_utid=463` |

#### Tier 1C — NPFL (1 — strategic; the point of the D-01 test)

| # | Country | Competition | Expected `sr:competition:N` | Evidence |
|---|---|---|---|---|
| 18 | Nigeria | Premier League (NPFL) | `sr:competition:2112` (H1) | **1 event, 2 Dec** (season 145338 in gismo); tree `sr:category:532` Nigeria → `sr:tournament:2112` Premier League. NPFL matchday 15 was 27–29 Nov, next fixtures 4–6 Dec — a 1–3 Dec window is expected to be near-empty for NPFL. Its Tier 1 place is strategic (Peter's home league), not volume-based. |

#### Tier 1D — Domestic cups of the core countries + recurring observed cups (10)

| # | Country | Competition | Expected `sr:competition:N` | Evidence |
|---|---|---|---|---|
| 19 | Spain | Copa del Rey | `sr:competition:329` | 28 events, 3/3 days — highest-volume competition in the window |
| 20 | Germany | DFB Pokal | `sr:competition:217` | 8 events, 2/3 days |
| 21 | Italy | Coppa Italia | `sr:competition:328` | 3 events, 3/3 days |
| 22 | France | Coupe de France | `sr:competition:335` | 0 events in window; tree `sr:tournament:335` |
| 23 | Netherlands | KNVB beker | `sr:competition:330` | 12 events, 3/3 days |
| 24 | Turkiye | Turkiye Kupasi | `sr:competition:96` | 23 events, 3/3 days |
| 25 | Romania | Romania Cup | `sr:competition:355` | 11 events, 3/3 days |
| 26 | Switzerland | Schweizer Cup | `sr:competition:399` | 8 events, 3/3 days |
| 27 | Poland | Puchar Polski | `sr:competition:281` | 6 events, 3/3 days |
| 28 | Greece | Greece Cup | `sr:competition:375` | 8 events, 2 Dec |

#### Tier 1E — Recurring observed leagues (4)

| # | Country | Competition | Expected `sr:competition:N` | Evidence |
|---|---|---|---|---|
| 29 | England | League One | `sr:competition:24` | 12 events, 1 Dec |
| 30 | England | League Two | `sr:competition:25` | 11 events, 1 Dec |
| 31 | Asia | AFC Champions League Two | `sr:competition:668` | 7 events, 2/3 days |
| 32 | Denmark | DBU Pokalen | `sr:competition:76` | 4 events, 3/3 days |

#### Tier 2 — Recurring long tail (15)

| # | Country | Competition | Expected `sr:competition:N` | Evidence |
|---|---|---|---|---|
| 33 | Uganda | Premier League | `sr:competition:14864` | 8 events, 3/3 days |
| 34 | Israel | Premier League | `sr:competition:266` | 7 events, 3/3 days |
| 35 | Cyprus | 1st Division | `sr:competition:171` | 7 events, 3/3 days |
| 36 | Bolivia | Division Profesional | `sr:competition:33980` | 6 events, 3/3 days |
| 37 | Uzbekistan | Superliga | `sr:competition:772` | 7 events, 2/3 days |
| 38 | Korea Republic | K-League 1 | `sr:competition:410` | 2 events, 2 Dec |
| 39 | Portugal | Liga Portugal 2 | `sr:competition:239` | 2 events, 2 Dec |
| 40 | Sweden | Allsvenskan | `sr:competition:40` | 1 event, 3 Dec |
| 41 | Croatia | HNL | `sr:competition:170` | 1 event, 3 Dec |
| 42 | Hungary | NB I | `sr:competition:187` | 1 event, 3 Dec |
| 43 | Argentina | Primera Nacional | `sr:competition:703` | 2 events, 3 Dec |
| 44 | Africa | CAF Confederations Cup | `sr:competition:1115` | 1 event, 1 Dec |
| 45 | Colombia | Liga DIMAYOR | `sr:competition:27070` | 4 events, 2/3 days |
| 46 | Cameroon | Elite One | `sr:competition:1006` | 4 events, 2/3 days |
| 47 | Jordan | Jordan League | `sr:competition:929` | 3 events, 2/3 days |

**Tier 1 + Tier 2 = 47 competitions. Discovery needs 1 + 47 = 48 calls; bulk needs 47 × 3 = 141 calls; total 189 of 1,000.**

### 3.4 Refresh rule (read at execution time, before spending any Summaries call)

- The backfill tournament tree (Phase 1 Step 1) had **not landed** when this plan was written. If `~/workspace/scratch/karpathy-loop-phase1-2026-12-03/backfill/raw/` exists at execution time, the executor MUST re-derive the league universe from the frozen tree + the most recent daily sweeps and diff it against §3.3 before running D-03/D-04. Rules for the diff: (a) any Tier 1/2 league whose competition id D-01 contradicts is corrected to the D-01 value; (b) a league in the frozen tree with high SportyBet recurrence that is missing from §3.3 may be **promoted into Tier 2** (never by displacing a Tier 1 league); (c) no promotion may push the planned total past the §5.5 stop rule; (d) record the diff in the run log.
- The 3-day window is a **December midweek cup window**. It is not a representative sample of a full season. Tier 1A–1B exist precisely to correct for that bias; do not "fix" the set by re-sorting on 3-day counts.
- NPFL's Tier 1 place does not depend on volume. If NPFL's December fixtures fall outside sampled days, that is expected, not a reason to demote it.

---

## 4. Budget arithmetic

All figures are calls against the single Soccer API trial product (1,000 requests / rolling 30 days, 1 QPS).

| Job | Calls | Fits in one trial? |
|---|---|---|
| **Discovery (this plan, §5):** 1 × Competitions + 47 × Competition Seasons | **48** | Yes |
| **Bulk Tier 1:** 32 competitions × 3 seasons of Season Summaries | **96** | Yes |
| **Bulk Tier 2:** 15 competitions × 3 seasons of Season Summaries | **45** | Yes |
| **Discovery + bulk (planned total)** | **189** | **Yes — 811 spare** |
| Full catalogue: ~650 competitions × 3 seasons of Season Summaries | **~1,950** | **NO — ~2× the trial** |
| Full catalogue discovery only: 1 + ~650 Competition Seasons | ~651 | Borderline/no — and pointless without the Summaries budget behind it |
| Daily Summaries for 3 years of days | ~1,095 | No (just over), and redundant with Season Summaries |
| Per-match `Summary` / `Timeline` for every match in scope (e.g. 47 leagues × ~380 matches × 3 seasons ≈ 50k+) | **tens of thousands** | **NO — production quota only** |
| Odds Comparison Prematch board per event for one day's slate (~180 events) | ~180/day | One day's slate only; a 30-day trial ≈ 5–6 days of boards — **and odds vanish 24 h after completion, so this can never backfill** |

**Time cost at 1 QPS:** pace calls ≥1.0 s apart (use 1.2 s). Discovery 48 calls ≈ 1–2 min; bulk 141 calls ≈ 3–5 min; whole plan ≈ 10 min of pacing plus transfer time. Season Summaries responses are large (a full season with match-level stats); save raw JSON to disk per call and parse afterwards — do not hold the loop open parsing inline.

**Spare-quota policy:** 811 calls remain after the planned 189. They are reserve for retries, re-pulls of failed/corrupt responses, shape-validation spot checks (a handful of `Season Information` / `Season Competitors` calls), and the Tier 3 expansion ladder (§5.5). **Hard stop: 700 total calls.** Never plan past 700 in the trial; the remaining 300 stay unspent as insurance against a miscounted quota, a retry storm, or a second discovery pass.

### What NOT to call (and why)

| Do NOT call | Why |
|---|---|
| **Odds Comparison** (Prematch or Live) for backfill | Odds are removed from all OC endpoints **24 h after completion** (official OC FAQ, verified by Agent B). It can only capture live boards, which G.O.A.T. already captures via SportyBet itself. Zero backfill value; ~180 calls per day's slate would burn the trial for nothing. |
| Per-match `Sport Event Summary` / `Timeline` at scale | Tens of thousands of calls. The only part of the archive that truly needs a production quota. A couple of spot-check calls (≤5) to validate shape are fine; a bulk pull is not. |
| `Season Probabilities` | Model probabilities, not odds; needs the Probabilities package, whose trial is **sales-only** (not self-serve). Not needed for the outcomes/stats archive. |
| Full-catalogue `Competition Seasons` (~650) | ~650 calls to enumerate seasons for competitions G.O.A.T. will never book, leaving no room for the Summaries that matter. |
| `Daily Summaries` for multi-year backfill | ~1,095 calls for 3 years of days, exceeds the trial alone, and duplicates Season Summaries. |
| Any `soccer-extended` path unless the key's product is Extended | Wrong product prefix = 403s that burn quota and confuse the log. See pre-flight P-02. |
| Anything on the `liveResult`/SportyBet side under this plan | Out of scope — Steps 1–2 (free routes) belong to other slices. This plan spends **only** Sportradar trial calls. |

---

## 5. Ordered call list

Base URL template (substitute the product prefix confirmed at P-02; `trial` is the access level; `en` is the language; `.json` is the format):

```
https://api.sportradar.com/{soccer|soccer-extended}/trial/v4/en/...
```

Auth on **every** call: header `x-api-key: $SPORTRADAR_TRIAL_KEY` (key from the environment / secret store only — **never** written into this plan, a log, a file, or a chat message). Pace: **≥1.2 s between calls** (1 QPS limit). Log every call to the run log (§7): sequence number, endpoint, params, HTTP status, bytes, quota used/remaining (track locally — the trial has no published live quota endpoint; count from 1,000 downward).

### 5.0 Pre-flight (0 API calls)

| Check | Action |
|---|---|
| P-01 | Confirm the trial key exists and which Marketplace product it belongs to (Soccer API Base vs Soccer Extended). Record product + key-creation date (trial day 0) + trial expiry date (day 30). |
| P-02 | Set the path prefix from P-01 (`/soccer/trial/` vs `/soccer-extended/trial/`). If the product is Extended, all paths in §5.1–§5.4 use the `/soccer-extended/` prefix. |
| P-03 | Refresh the focused set per §3.4 (backfill tree, if landed; latest sweeps). Diff and record. |
| P-04 | Create the run directory and the call log. Verify the key is read from the environment, never pasted. |

### 5.1 Phase D-01 — Competitions (1 call) — **THIS IS THE FIRST CALL; see §6**

| Seq | Method + path | Purpose | Success criteria |
|---|---|---|---|
| D-01 | `GET /soccer/trial/v4/en/competitions.json` | Enumerate all ~650 competitions; **decisive NPFL presence test**; resolve every expected `sr:competition:N` in §3.3 (incl. the four marked "resolve from D-01": Primeira Liga, UCL, UEL, UECL) and verify/falsify H1 (§3.2) | HTTP 200; response contains `competitions[]`; each §3.3 league found (or recorded absent); NPFL verdict recorded per §6 |

**After D-01, before any further call:** write the resolved competition-id map (expected → actual, per league) to the run log. If H1 fails for a league, use the D-01 id and note the correction. If a Tier 1/2 league is **absent** from D-01, follow §8 — do not silently substitute a similarly-named competition.

### 5.2 Phase D-02 — Competition Seasons (47 calls, Tier 1 then Tier 2 order)

| Seq | Method + path | Purpose |
|---|---|---|
| D-02-01 … D-02-32 | `GET /soccer/trial/v4/en/competitions/{competition_id}/seasons.json` — one call per Tier 1 competition, in §3.3 order (EPL first, NPFL 18th — its seasons call is D-02-18) | Confirm the 3-season window per league; capture exact `sr:season:` ids, season names, `year`, `start_date`, `end_date` |
| D-02-33 … D-02-47 | Same path, one call per Tier 2 competition, in §3.3 order | Same |

**Per-league record:** competition id, the seasons returned (expect 3: current 26/27 — or 2026 for calendar-year leagues such as Brasileiro, MLS, Allsvenskan — plus the 2 previous), and any `disabled: true` seasons. **If a competition returns fewer than 3 seasons, pull what exists and record why** (new competition, discontinued, disabled season). Do **not** spend extra calls hunting older seasons through other feeds — the 3-season window is a product limit, not a discovery failure. (Deeper history is the Extended Historical package / production quote — Step 4, out of scope here.)

### 5.3 Phase D-03 — Season Summaries, Tier 1 (96 calls)

| Seq | Method + path | Purpose |
|---|---|---|
| D-03-001 … D-03-096 | `GET /soccer/trial/v4/en/seasons/{season_id}/summaries.json` — for each Tier 1 competition, its 3 season ids **in priority order: current season first, then previous, then oldest** | All matches of the season incl. scoring + match-level team/player stats — the bulk-history feed |

**Order within a competition:** current → previous → oldest, so that if the trial is interrupted, the most valuable (most recent) seasons are already banked. **Order across competitions:** §3.3 Tier 1 order (core leagues first, NPFL 18th in line — its 3 Summaries calls are D-03-052 … D-03-054 if all preceding competitions return 3 seasons; recompute sequence numbers from the actual D-02 results, do not assume).

### 5.4 Phase D-04 — Season Summaries, Tier 2 (45 calls)

| Seq | Method + path | Purpose |
|---|---|---|
| D-04-001 … D-04-045 | `GET /soccer/trial/v4/en/seasons/{season_id}/summaries.json` — for each Tier 2 competition, its 3 season ids, current → previous → oldest | Same as D-03, for the recurring long tail |

**Gate:** D-04 runs only after D-03 is complete and validated (all 96 responses saved, spot-checked for match counts and score fields). If D-03 surfaces a systematic problem (wrong product, empty seasons, quota miscount), stop and report — do not spend Tier 2 calls on a broken pipeline.

### 5.5 Phase D-05 — Tier 3 expansion ladder (OPTIONAL, only inside the §4 hard stop)

Only after D-01…D-04 land cleanly **and** the executor has re-derived the set from the frozen backfill tree (§3.4). Expansion order (first in line first; each competition = 1 Seasons call + 3 Summaries calls = 4 calls):

1. CAF Champions League (`sr:competition:1054` expected) — major continental, 1 event in window.
2. Turkiye Super Lig (`sr:competition:52` expected), 2. Bundesliga (`44`), Serie B (`53`), LaLiga 2 (`54`) — second tiers of core countries.
3. Remaining observed top flights: V-League 2 (771), Premijer Liga (222), Kategoria Superiore (720), Zambia Super League (2142), 1. MFL (199), Arabian Gulf League (971), Stars League Qatar (825), Stars League Iraq (26974), Omani League (965), Liga Nacional Guatemala (27396), Liga Nacional Honduras (27414), Primera B Chile (1240), Division de Honor Paraguay (27098), Pro League Iran (915), Philippines Football League (1654), Rwanda Premier League (20162), Bahrain Premier League (846), Ukraine Premier League (218), PrvaLiga Slovenia (212), Parva Liga Bulgaria (247), Vysshaya Liga Belarus (169), 1. Liga Czechia (172), Erovnuli Liga Georgia (704), National League Myanmar (19248), Liga Alef Israel (1970), II Liga Poland (515), Kategoria e Pare Albania (722), K-League 1 is Tier 2 already — see §3.3.
4. Remaining observed domestic cups: Serbian Cup (314), Czech Cup (282), Copa Chile (1221), Copa Argentina (1024), Copa Venezuela (19282), 2. CFL (717), 2. Liga (532).
5. Youth / women / reserve / amateur / international friendlies & qualifiers — **last, and only if a specific calibration need is stated**. These add thin, short-season data; default is to skip them in the trial.

**Stop rule:** stop the ladder the moment projected total calls would exceed **700**. The remaining ~300 calls stay unspent.

---

## 6. The exact FIRST call (D-01) — run this the moment a key exists

**Purpose:** one call that (a) tests the key and the product/path, (b) decisively answers NPFL-in-Soccer-API, and (c) yields the authoritative competition-id map for everything downstream. No other call runs before it.

```bash
# Key from the environment / secret store only. Never paste the key into a file or chat.
curl -s -o d01_competitions.json -w "HTTP %{http_code}  %{size_download} bytes\n" \
  -H "x-api-key: $SPORTRADAR_TRIAL_KEY" \
  "https://api.sportradar.com/soccer/trial/v4/en/competitions.json"
```

- **If the product is Soccer Extended** (P-01/P-02), replace `/soccer/trial/` with `/soccer-extended/trial/`.
- **NPFL test (immediately after D-01 returns 200):** search `competitions[]` for an entry whose `category` is Nigeria (`sr:category:532`) and whose `name` is "Premier League". Record verbatim: present/absent, the exact `id` (expected `sr:competition:2112` under H1), the exact `category` id/name, and the raw JSON fragment. **This is the decisive test Agent B could not run without a key** — the Coverage Matrix loads empty, third-party pages claim coverage, and sportradar.com consumer pages show NPFL fixtures, but none of that proves the Soccer API trial carries it.
- **Also from the same response, resolve:** Primeira Liga, UEFA Champions League, UEFA Europa League, UEFA Conference League (the four "resolve from D-01" entries), and verify H1 for all 43 other expected ids.
- **If D-01 returns 401/403:** stop. Do not retry with a different prefix more than once (the P-02 alternate), do not guess at other products. Record the status + response body and report back — the key or product is wrong, and that is a coordinator/Peter decision, not an executor improvisation.
- **If D-01 returns 429:** stop for the day. The trial is 1 QPS; a 429 means the pacing failed or the quota is exhausted. Do not sleep-retry in a loop.

---

## 7. What the executor must record (run log)

For every call: sequence id (D-01, D-02-01…), timestamp (WAT), endpoint + params, HTTP status, bytes, seconds, and a running quota count (1,000 − calls made). Save **raw response JSON per call** (one file per call, named by sequence id) — never overwrite a raw file. Additionally record:

- D-01: the resolved competition-id map (expected → actual) for all 47 Tier 1/2 leagues; H1 verdict per league; **NPFL verdict (yes/no + exact ids)**.
- D-02: per league, the seasons returned (id, name, year, start/end dates, disabled flag); any league returning <3 seasons + reason if visible.
- D-03/D-04: per season, matches returned, date range of matches, and a spot-check that score fields are populated (a Summaries file with zero scored matches is a failure to flag, not a success to bank).
- End of run: total calls used, calls remaining (by local count), trial days remaining, and the handoff to the DB loader (Step 3 yield → `external_matches` in the 14-table sketch, with `price_basis: none` — Sportradar Summaries carry **no odds**).

## 8. What the discovery answers — and the decision tree

| Question | Answered by | Possible answers |
|---|---|---|
| Is NPFL in the Soccer API trial? | D-01 | **Yes** → NPFL stays in Tier 1; its 3 Summaries calls run at D-03-052…054 (sequence recomputed from D-02). **No** → §8.1 |
| What are the exact competition ids for every league G.O.A.T. books? | D-01 | The resolved map (§7). Any league absent from D-01 is recorded absent — never substituted by name similarity |
| What is the 3-season window per league? | D-02 | Season ids + year labels per league; <3 seasons recorded with reason |
| Do Season Summaries carry usable match stats? | D-03 spot-checks | Match counts + populated score/stat fields per season |
| Can the full ~650-competition catalogue be pulled in-trial? | Budget arithmetic (§4) | No — ~1,950 calls vs 1,000. Production quota or a later trial decision (Step 4) |

### 8.1 If NPFL comes back negative (D-01 finds no Nigeria / Premier League competition)

1. **Step 3's focused pull drops NPFL.** Do not spend its 1 Seasons call + 3 Summaries calls; reallocate them to the head of the Tier 3 ladder (§5.5) or leave them unspent.
2. **NPFL history stays on the free SportyBet-results route only** (Phase 1 Step 1: `eventResultList` + E2, ~6–12 months, FT + HT scores, no odds) and the current-season gismo route (Step 2). That route already proves NPFL exists on SportyBet (tree: Nigeria `sr:category:532` → Premier League `sr:tournament:2112`; 1 event in the 2 Dec sweep).
3. **Record the negative precisely:** whether the Competitions feed lacks a Nigeria category entirely, or has Nigeria but no Premier League, or has it under a different name/id. That distinction decides the Step 4 quote question (ask Sportradar sales, in writing, which package/tier carries NPFL — the Extended Historical package's depth/coverage is unstated, and NPFL's package placement is exactly what a quote request should pin down).
4. **Do not** treat a negative as evidence that Sportradar lacks NPFL data altogether — consumer sportradar.com pages show NPFL fixtures/results ("Premier League 26/27", 28 Aug 2026–30 May 2027). The question is package/trial placement, not existence in Sportradar's universe.

### 8.2 If a Tier 1 league other than NPFL is absent from D-01

Record it absent, skip its D-02/D-03 calls, and promote the head of the Tier 3 ladder in its place only if the league's absence is structural (not in the API at all). If the absence looks like a naming mismatch (e.g. a competition present under an alternative name), verify by `alternative_name` / `parent_id` in the D-01 response before concluding absence — do not guess.

---

## 9. Sources

- Plan §8.4 (Karpathy Loop implementation plan, 3 Dec 2026) — Step 3 shape, budget, trial terms.
- Agent B endpoint probe (`agent-b-endpoints/endpoints.md`, 3 Dec 2026) — trial terms from primary docs, Season Summaries / Competition Seasons / Competitions paths, NPFL-unverified status, OC 24 h deletion rule, results-tree snapshot.
- Daily sweeps (`~/workspace/daily-runs/2026-12-01|02|03/events.json`, read-only) — 484 events; league universe derivation (§3.1).
- SportyBet results catalogue snapshot (Agent B `probe_raw/resultoption_get.json`, 30 Nov 2026) — 796 tournaments; Nigeria → Premier League `sr:tournament:2112`.
- Sportradar developer docs, re-verified 3 Dec 2026 by this slice: Soccer Overview (`developer.sportradar.com/soccer/reference/soccer-overview` — 650+ competitions; max 3 seasons per competition), Competition Seasons (`.../soccer-competition-seasons` — `https://api.sportradar.com/soccer//v4//competitions//seasons`), Season Summaries base (`.../soccer-season-summaries`) and Extended (`.../soccer-extended-season-summaries` — `https://api.sportradar.com/soccer-extended//v4//seasons//summaries`), v3→v4 Migration Guide (`sr:tournament:` → `sr:competition:`, same number; base URL `https://api.sportradar.com/soccer/{access_level}/v4/{language_code}/...`).

---

## Appendix A — Full observed universe (1–3 Dec 2026) with tier assignments

Generated from `league_universe_2026-12-01_to_03.json` + `league_universe_mapped.json`. `n` = events in the 3-day window; `days` = number of distinct days the competition appeared on. `_utid` is the gismo/SportyBet tournament number; expected competition id is `sr:competition:{_utid}` under H1 (§3.2). Competitions marked **UNMAPPED** were not in the 30 Nov results-tree snapshot (see §3.1 point 2 — snapshot, not absence).

### Tier 1 — observed in window (23 of 32; + 9 not in window: Serie A, Bundesliga, Eredivisie, Championship, Coupe de France, Primeira Liga, UCL, UEL, UECL — ids from the tree snapshot or D-01) (23)

| Events | Days | Country (tree) | Competition (sweep name) | _utid / expected `sr:competition:N` |
|---:|---:|---|---|---|
| 28 | 3 | UNMAPPED | Copa del Rey | 329 / `sr:competition:329` |
| 23 | 3 | UNMAPPED | Turkiye Kupasi | 96 / `sr:competition:96` |
| 12 | 3 | UNMAPPED | KNVB beker | 330 / `sr:competition:330` |
| 12 | 1 | England | League One | 24 / `sr:competition:24` |
| 11 | 1 | England | League Two | 25 / `sr:competition:25` |
| 11 | 3 | UNMAPPED | Romania Cup | 355 / `sr:competition:355` |
| 10 | 1 | Brazil | Brasileiro Serie A | 325 / `sr:competition:325` |
| 10 | 3 | England | Premier League | 17 / `sr:competition:17` |
| 8 | 2 | UNMAPPED | AFC Champions League Elite | 463 / `sr:competition:463` |
| 8 | 2 | UNMAPPED | DFB Pokal | 217 / `sr:competition:217` |
| 8 | 1 | UNMAPPED | Greece Cup | 375 / `sr:competition:375` |
| 8 | 3 | UNMAPPED | Schweizer Cup | 399 / `sr:competition:399` |
| 7 | 2 | UNMAPPED | AFC Champions League Two | 668 / `sr:competition:668` |
| 6 | 1 | Scotland | Premiership | 36 / `sr:competition:36` |
| 6 | 3 | UNMAPPED | Puchar Polski | 281 / `sr:competition:281` |
| 4 | 3 | UNMAPPED | DBU Pokalen | 76 / `sr:competition:76` |
| 3 | 3 | UNMAPPED | Coppa Italia | 328 / `sr:competition:328` |
| 3 | 1 | UNMAPPED | Ligue 1 | 841 / `sr:competition:841` |
| 3 | 1 | USA | MLS | 242 / `sr:competition:242` |
| 3 | 1 | Saudi Arabia | Saudi Pro League | 955 / `sr:competition:955` |
| 2 | 1 | Spain | LaLiga | 8 / `sr:competition:8` |
| 1 | 1 | Mexico | Liga MX | 27464 / `sr:competition:27464` |
| 1 | 1 | Nigeria | Premier League | 2112 / `sr:competition:2112` |

### Tier 2 — observed in window (15) (15)

| Events | Days | Country (tree) | Competition (sweep name) | _utid / expected `sr:competition:N` |
|---:|---:|---|---|---|
| 8 | 3 | Uganda | Premier League | 14864 / `sr:competition:14864` |
| 7 | 3 | Cyprus | 1st Division | 171 / `sr:competition:171` |
| 7 | 3 | Israel | Premier League | 266 / `sr:competition:266` |
| 7 | 2 | Uzbekistan | Superliga | 772 / `sr:competition:772` |
| 6 | 3 | Bolivia | Division Profesional | 33980 / `sr:competition:33980` |
| 4 | 2 | Cameroon | Elite One | 1006 / `sr:competition:1006` |
| 4 | 2 | Colombia | Liga DIMAYOR | 27070 / `sr:competition:27070` |
| 3 | 2 | Jordan | Jordan League | 929 / `sr:competition:929` |
| 2 | 1 | Republic of Korea | K-League 1 | 410 / `sr:competition:410` |
| 2 | 1 | Portugal | Liga Portugal 2 | 239 / `sr:competition:239` |
| 2 | 1 | Argentina | Primera Nacional | 703 / `sr:competition:703` |
| 1 | 1 | Sweden | Allsvenskan | 40 / `sr:competition:40` |
| 1 | 1 | International Clubs | CAF Confederations Cup | 1115 / `sr:competition:1115` |
| 1 | 1 | Croatia | HNL | 170 / `sr:competition:170` |
| 1 | 1 | Hungary | NB I | 187 / `sr:competition:187` |

### Tier 3 — expansion ladder, in window order of volume (90)

| Events | Days | Country (tree) | Competition (sweep name) | _utid / expected `sr:competition:N` |
|---:|---:|---|---|---|
| 13 | 3 | International Youth | U19 European Championship, Women, Qualification | 746 / `sr:competition:746` |
| 11 | 2 | International | Int. Friendly Games W | 852 / `sr:competition:852` |
| 8 | 2 | San Marino | Campionato Sammarinese | 738 / `sr:competition:738` |
| 8 | 2 | UNMAPPED | Coppa Italia Primavera | 1554 / `sr:competition:1554` |
| 8 | 1 | UNMAPPED | FIFA World Cup, Women, Qualification, UEFA | 780 / `sr:competition:780` |
| 8 | 2 | UNMAPPED | U23 Liga Next Gen | 26080 / `sr:competition:26080` |
| 7 | 2 | UNMAPPED | Azerbaijan Cup | 740 / `sr:competition:740` |
| 6 | 1 | UNMAPPED | U21 Professional Development League | 29842 / `sr:competition:29842` |
| 6 | 2 | Vietnam | V-League 2 | 771 / `sr:competition:771` |
| 5 | 2 | Albania | Kategoria Superiore | 720 / `sr:competition:720` |
| 5 | 2 | Bosnia and Herzegovina | Premijer Liga | 222 / `sr:competition:222` |
| 5 | 1 | UNMAPPED | Serbian Cup | 314 / `sr:competition:314` |
| 5 | 2 | Spain Amateur | Tercera Federacion, Group 15 | 26046 / `sr:competition:26046` |
| 5 | 3 | UNMAPPED | U21 Premier League International Cup | 39285 / `sr:competition:39285` |
| 4 | 2 | North Macedonia | 1. MFL | 199 / `sr:competition:199` |
| 4 | 2 | UNMAPPED | 2. Division | 19228 / `sr:competition:19228` |
| 4 | 1 | UNMAPPED | 2. Division A | 19492 / `sr:competition:19492` |
| 4 | 2 | International | CONCACAF Championship, Women | 1954 / `sr:competition:1954` |
| 4 | 1 | UNMAPPED | Division 1 | 2298 / `sr:competition:2298` |
| 4 | 1 | UNMAPPED | First Division | 24073 / `sr:competition:24073` |
| 4 | 1 | Albania | Kategoria e Pare | 722 / `sr:competition:722` |
| 4 | 2 | UNMAPPED | League Cup | 36193 / `sr:competition:36193` |
| 4 | 2 | Zambia | Super League | 2142 / `sr:competition:2142` |
| 3 | 1 | International | FIFA World Cup, Women, Qualification | 27362 / `sr:competition:27362` |
| 3 | 1 | UNMAPPED | First Division | 19724 / `sr:competition:19724` |
| 3 | 1 | NO-UTID | Knockout Cup | — / — |
| 3 | 2 | UNMAPPED | League Cup | 54002 / `sr:competition:54002` |
| 3 | 1 | England Amateur | National League North | 176 / `sr:competition:176` |
| 3 | 1 | UNMAPPED | Premier League | 2386 / `sr:competition:2386` |
| 3 | 2 | Austria Amateur | Wiener Stadtliga | 43831 / `sr:competition:43831` |
| 2 | 1 | United Arab Emirates | Arabian Gulf League | 971 / `sr:competition:971` |
| 2 | 1 | UNMAPPED | Azadegan League | 23551 / `sr:competition:23551` |
| 2 | 2 | UNMAPPED | CONCACAF Caribbean Cup | 40251 / `sr:competition:40251` |
| 2 | 1 | UNMAPPED | Championship | 206 / `sr:competition:206` |
| 2 | 2 | UNMAPPED | Copa Chile | 1221 / `sr:competition:1221` |
| 2 | 2 | Paraguay | Division de Honor | 27098 / `sr:competition:27098` |
| 2 | 1 | NO-UTID | Federation Cup | — / — |
| 2 | 1 | UNMAPPED | IFL | 848 / `sr:competition:848` |
| 2 | 1 | England Amateur | Isthmian League, Pr. Div | 1131 / `sr:competition:1131` |
| 2 | 1 | Guatemala | Liga Nacional | 27396 / `sr:competition:27396` |
| 2 | 1 | UNMAPPED | Omani League | 965 / `sr:competition:965` |
| 2 | 1 | Philippines | Philippines Footb. League | 1654 / `sr:competition:1654` |
| 2 | 1 | UNMAPPED | Premier League | 1002 / `sr:competition:1002` |
| 2 | 1 | UNMAPPED | Premier League | 1644 / `sr:competition:1644` |
| 2 | 1 | Rwanda | Premier League | 20162 / `sr:competition:20162` |
| 2 | 1 | Bahrain | Premier League | 846 / `sr:competition:846` |
| 2 | 2 | Chile | Primera B | 1240 / `sr:competition:1240` |
| 2 | 1 | Nicaragua | Primera Division | 19242 / `sr:competition:19242` |
| 2 | 2 | Iran | Pro League | 915 / `sr:competition:915` |
| 2 | 1 | England Amateur | Southern League Premier Central | 26056 / `sr:competition:26056` |
| 2 | 1 | Qatar | Stars League | 825 / `sr:competition:825` |
| 2 | 1 | Iraq | Stars League | 26974 / `sr:competition:26974` |
| 1 | 1 | Czechia | 1. Liga | 172 / `sr:competition:172` |
| 1 | 1 | UNMAPPED | 2. CFL | 717 / `sr:competition:717` |
| 1 | 1 | UNMAPPED | 2. Liga | 532 / `sr:competition:532` |
| 1 | 1 | NO-UTID | Bangalore Super Division | — / — |
| 1 | 1 | UNMAPPED | CONCACAF Central American Cup | 40249 / `sr:competition:40249` |
| 1 | 1 | NO-UTID | Central League Cup | — / — |
| 1 | 1 | UNMAPPED | Copa Argentina | 1024 / `sr:competition:1024` |
| 1 | 1 | UNMAPPED | Copa Venezuela | 19282 / `sr:competition:19282` |
| 1 | 1 | UNMAPPED | Coppa Italia Serie D | 39221 / `sr:competition:39221` |
| 1 | 1 | UNMAPPED | Cymru Championship, North | 29244 / `sr:competition:29244` |
| 1 | 1 | UNMAPPED | Czech Cup | 282 / `sr:competition:282` |
| 1 | 1 | UNMAPPED | Erovnuli Liga | 704 / `sr:competition:704` |
| 1 | 1 | Poland | II Liga | 515 / `sr:competition:515` |
| 1 | 1 | Israel | Liga Alef | 1970 / `sr:competition:1970` |
| 1 | 1 | Honduras | Liga Nacional | 27414 / `sr:competition:27414` |
| 1 | 1 | UNMAPPED | Ligue 2 | 14321 / `sr:competition:14321` |
| 1 | 1 | UNMAPPED | Ligue 3 | 183 / `sr:competition:183` |
| 1 | 1 | Myanmar | National League | 19248 / `sr:competition:19248` |
| 1 | 1 | England Amateur | Northern Premier League Premier | 1111 / `sr:competition:1111` |
| 1 | 1 | Bulgaria | Parva Liga | 247 / `sr:competition:247` |
| 1 | 1 | UNMAPPED | Premier League | 1892 / `sr:competition:1892` |
| 1 | 1 | UNMAPPED | Premier League | 23785 / `sr:competition:23785` |
| 1 | 1 | Ukraine | Premier League | 218 / `sr:competition:218` |
| 1 | 1 | UNMAPPED | Premier League Cup | 1592 / `sr:competition:1592` |
| 1 | 1 | Northern Ireland | Premiership | 200 / `sr:competition:200` |
| 1 | 1 | UNMAPPED | Primera LPF, Reserves | 36945 / `sr:competition:36945` |
| 1 | 1 | Slovenia | PrvaLiga | 212 / `sr:competition:212` |
| 1 | 1 | Germany Amateur | Regionalliga Bavaria | 1085 / `sr:competition:1085` |
| 1 | 1 | Germany Amateur | Regionalliga North | 42 / `sr:competition:42` |
| 1 | 1 | UNMAPPED | Serie D, Group B | 1376 / `sr:competition:1376` |
| 1 | 1 | England Amateur | Southern League Premier South | 26058 / `sr:competition:26058` |
| 1 | 1 | UNMAPPED | Superliga, Women | 48235 / `sr:competition:48235` |
| 1 | 1 | Spain Amateur | Tercera Federacion, Group 11 | 26038 / `sr:competition:26038` |
| 1 | 1 | Slovakia | U19 1. Liga | 1327 / `sr:competition:1327` |
| 1 | 1 | Portugal | U19 Campeonato Nacional | 1133 / `sr:competition:1133` |
| 1 | 1 | Croatia | U19 Prva NL Juniori | 48060 / `sr:competition:48060` |
| 1 | 1 | UNMAPPED | U21 Elite League | 48513 / `sr:competition:48513` |
| 1 | 1 | Belarus | Vysshaya Liga | 169 / `sr:competition:169` |

### EXCLUDED — SRL (permanent guard) (1)

| Events | Days | Country (tree) | Competition (sweep name) | _utid / expected `sr:competition:N` |
|---:|---:|---|---|---|
| 1 | 1 | Simulated Reality League | Premier League SRL | 32215 / `sr:competition:32215` |


_Notes: (1) `_utid` values come from gismo `match_info` in the daily sweeps; expected competition ids assume H1 (§3.2) and must be verified against D-01. (2) 9 Tier 1 competitions did not appear in the 1–3 Dec window (Serie A, Bundesliga, Eredivisie, Championship, Coupe de France — ids from the tree snapshot; Primeira Liga, UEFA Champions League, UEFA Europa League, UEFA Conference League — absent from the snapshot, ids from D-01), so they have no row above. (3) A competition appearing under a different name in the tree than in the sweep (e.g. sweep 'Turkiye Kupasi' vs tree naming) is matched by `_utid`, not by name. (4) 7 events had no gismo `match_info` (`NO-UTID`: Knockout Cup, Federation Cup, Bangalore Super Division, Central League Cup) and cannot be mapped to a competition without a further lookup — they sit in Tier 3 and are the first candidates to drop if the ladder is cut._

