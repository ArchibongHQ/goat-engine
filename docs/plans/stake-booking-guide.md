# Stake.com — Fixture Mapping and Booking Guide

> Superseded note, 23 December 2026: stake booking is not a product path in the canonical record. Booking means generating a share code, never placing a bet and never staking money, per `docs/canonical-decisions-2026-12-23.md` and the README. This guide is history and probe record only. Do not build a stake booking product from it without a new explicit decision.

**Status:** Probed and verified 1 Dec 2026 (~01:30–02:45 WAT). All times in this guide are WAT (Africa/Lagos) unless marked UTC.
**Purpose:** The exact method for mapping the pipeline's fixtures to Stake.com and booking them there — and an honest statement of what is and is not possible.
**Related docs:** `daily-oracle-plan-final-2026-12-01.md` §4 (odds comparison), the Stake probe (1 Dec ~02:07 WAT), the stake.com browser check (1 Dec ~02:26 WAT).

---

## 0. Headline verdict — read this first

1. **The official Stake Sportsbook API is read-only.** It has 6 GET endpoints and zero write operations. There is **no API route to place a bet, build a slip, or create a share code**. Verified from the published OpenAPI spec (see §3a).
2. **Stake's share mechanism is the Bet Code** (a numeric Bet ID). Loading a code is documented by Stake itself: bet slip → "Use Bet Code" → paste the numeric ID → the slip fills with the same selections. That is the Stake equivalent of Bookie's "Load Booking Code".
3. **The critical unknown — RESOLVED for the logged-out case (live browser check, 1 Dec ~04:08 WAT): a Bet Code CANNOT be generated from an unplaced slip as a logged-out visitor.** The unplaced slip has no share/code control at all (only "Register to Bet"), and "Use Bet Code" does not even appear for a logged-out user. A code therefore requires an account and, on all documented paths, a placed bet — so producing a Stake code costs a real stake, and the pipeline's "codes only, never stake money" model **does not transfer to Stake**. The placed-bet side (whether a logged-in placed bet yields a shareable code) is still unverified — it could not be tested without placing a bet — but it no longer matters for the pipeline: Stake is a comparison source only, not a booking source, unless Peter decides otherwise. (Was open verification #1, §7.)
4. **Booking on Stake requires what Bookie booking does not:** a Stake account, login, and a funded balance (crypto-first). There is no anonymous, login-free code flow.
5. **Fixture mapping is solved and exact.** Stake's selection IDs embed the Sportradar match ID (`sr:match:NNNNNNNN`), which is identical to Bookie's eventId. Five fixtures were verified exact (§1).
6. **Market coverage is partial.** 1X2, DNB, BTTS, totals, Asian handicap and Double Chance map cleanly. Corners, cards, halves totals, Both Halves and team totals do **not** exist on Stake's default board — those picks cannot be booked on Stake at all (§2).

---

## 1. Fixture mapping

### 1.1 The method

1. **Start from the pipeline's `sr:match:` id** (Bookie eventId). Never match on team names alone.
2. **Fetch the tournament's matches page** from the official API (see §3a for endpoints) and find the match whose selections embed that `sr:match:` id.
3. **Record the tournament the match was actually found under** — Stake's categorisation is unreliable (§1.4).
4. **If the match is absent from the expected tournament**, search the sibling tournaments in the same country, then the website index (browser). Only after both fail, record `stake: no price` with the reason.
5. **Never construct a match id by hand as the primary method.** The id format is known (below) and works as a fallback/verification, but the authoritative match is the one returned by the API whose embedded `sr:match:` id matches.

### 1.2 Stake match id format (verified)

```
<startsAt epoch ms>-<home-slug>-<away-slug>
```

- `startsAt` is the kickoff in epoch milliseconds (UTC). Example: `1796155200000` = 2026-12-01T20:00:00.000Z = 21:00 WAT.
- Slug: team name lowercased, spaces → hyphens, punctuation stripped. `Coventry City` → `coventry`, `Ipswich Town` → `ipswich-town`, `FC Iberia 1999` → `fc-iberia-1999`.
- The match record also carries `path`, which is the website URL path, e.g. `/sports/soccer/england/premier-league/1796155200000-coventry-ipswich-town` → `https://stake.com` + path.
- Match record fields: `id`, `path`, `name` ("Coventry - Ipswich Town"), `type` ("match"), `status` ("upcoming"), `startsAt`, `endsAt` (null pre-match), `props` (boolean — false on all sampled matches), `competitors` ([{name, role: home/away}]), `offers`.

### 1.3 Verified samples (1 Dec 2026)

| # | Fixture | Bookie eventId | Stake match id | Found under | Offers | Starts (WAT) |
|---|---|---|---|---|---|---|
| 1 | Coventry City v Ipswich Town | `sr:match:72221444` | `1796155200000-coventry-ipswich-town` | England Premier League (NOT Championship) | 13 | 21:00 |
| 2 | Antequera CF v Levante | `sr:match:77107434` | `1796148000000-antequera-cf-levante` | Spain Copa del Rey | 9 | 19:00 |
| 3 | SD Ponferradina v FC Andorra | `sr:match:77107414` | `1796151600000-sd-ponferradina-andorra` | Spain Copa del Rey | 9 | 20:00 |
| 4 | Huesca v Girona | `sr:match:77107408` | `1796149800000-huesca-girona` | Spain Copa del Rey | 9 | 19:30 |
| 5 | FC Iberia 1999 v FC Dinamo Batumi | `sr:match:75674344` | `1796137200000-fc-iberia-1999-fc-dinamo-batumi` | Georgia Erovnuli Liga | 3 | 16:00 |

All five embedded `sr:match:` ids match Bookie's eventIds exactly (checked against `daily-runs/2026-12-01/events.json`). Sample 1 was also confirmed on the website (2.26/3.45/2.95, +123 markets) and samples 2–5 via the API. Hull City v Nottingham Forest (2 Dec) was also found on Stake (`sr:match:72221446`, 13 offers) but is not in the 1 Dec Bookie slate, so it is not counted as a verified cross-match.

**How to get `startsAt` and the tournament from the API:** `startsAt` is a field on every match record (ISO UTC). The tournament is the one whose matches page returned the match — record its `id`, `name`, `category` and `path` from the tournaments list. There is no per-match tournament field; the tournament is implied by the call you made.

### 1.4 Miscategorisation — the Coventry lesson

Coventry v Ipswich is a Championship fixture in reality. Stake files it under **England Premier League**; its separate Championship tournament lists only 4–6 Dec fixtures (12 matches) and contains no 1 Dec fixture. The API's single-match call under the Championship tournament returned 404 — the same match id works under the Premier League tournament.

Rules that follow:
- **Never trust the tournament name.** Stake's "Premier League" tournament on 1 Dec contained a mix of real Premier League fixtures (Liverpool–Sunderland, Man City–Leeds) AND Championship fixtures (Hull–Forest, Leeds–Ipswich, Man Utd–Coventry).
- **Search order for a missing fixture:** (1) the expected tournament; (2) sibling tournaments in the same country category (England: `premier-league`, `championship`, `fa-cup`, `efl-cup`); (3) the website's own league index/search via the live browser; (4) only then record `stake: no price (match absent)`.
- **Tournament ids are not globally unique.** `premier-league` exists for both England and Armenia; `bundesliga` exists for both Germany and Austria. The API path takes only the tournament id, so disambiguate with the `path` field (`/sports/soccer/england/premier-league` vs `/sports/soccer/armenia/premier-league`) and always verify the competitors of the returned match before using it.

### 1.5 When a fixture has no Stake match

Record `stake: no price` plus one of these reasons — never treat absence as evidence about the fixture, and never let it block the Bookie-based verdict:
- `tournament absent` — the league is not in Stake's catalogue (verified absent: Jamaica, Ethiopia, Bangladesh, Romania Cup, Brazil state cups).
- `match absent` — the tournament exists but the fixture is not listed (e.g. a fixture outside Stake's current window).
- `no offers` — the match is listed but carries no usable offers yet (markets open progressively near kickoff; Dec 3 Copa del Rey matches carried only 3 offers).
- `tournament empty` — the tournament exists but its matches page returns 0 matches (Romania Liga I returned 0 matches on 1 Dec 2026).

---

## 2. Market and outcome mapping

### 2.1 How a Stake selection is identified

A selection id has five segments after the fixed prefix:

```
gid://stake/sportsbook/selection/v2/<matchId>/betradar/sr:match:<SRID>/<marketTypeId>/<lineSpecifier>/<outcomeId>
```

| Segment | Meaning | Example (Coventry Over 2.5) |
|---|---|---|
| `<matchId>` | §1.2 | `1796155200000-coventry-ipswich-town` |
| `sr:match:<SRID>` | Sportradar match id = Bookie eventId | `sr:match:72221444` |
| `<marketTypeId>` | Betradar market type (see table) | `18` = Asian Total |
| `<lineSpecifier>` | `none` for line-free markets; an opaque 12-hex hash for line markets | `23c49bc6bfa3` = the 2.5 line |
| `<outcomeId>` | Outcome within the market | `12` = Over |

**The line hash cannot be constructed.** It is an opaque identifier minted by Stake's feed. The human-readable line is in the selection's `line` field (numeric, e.g. `2.5`, `-0.25`, `0`) and its `name` (e.g. `"Over 2.5"`, `"Coventry (-0.5)"`). **Mapping must always be done by reading the live offers and matching on (offer name, `line`, selection `name`) — never by building a selection id from parts.**

A selection record has exactly these fields: `name`, `decimalOdds` (the odds — note the field name is `decimalOdds`, not `odds`), `available` (boolean), `line` (number or null), `id`.
An offer record has: `name`, `status` (`"open"`), `selections[]`.

### 2.2 Market mapping table (verified on Coventry 13 offers, Antequera 9, Georgia 3)

| Pipeline market | Stake offer name | Market type id | Line specifier | Outcome ids | Status |
|---|---|---|---|---|---|
| 1X2 (Home/Draw/Away) | `1x2` | `1` | `none` | 1 = home, 2 = draw, 3 = away | ✅ Direct |
| Draw No Bet | `Draw No Bet` | `11` | `none` | 4 = home, 5 = away | ✅ Direct |
| BTTS Yes / No | `Both Teams to Score` | `29` | `none` | 74 = Yes, 76 = No | ✅ Direct |
| Over / Under X.5 (match total) | `Asian Total` | `18` | hash (line in `line` field) | 12 = Over, 13 = Under | ✅ Direct. Lines offered in 0.25 steps (Coventry: 1.5–4.0); thin fixtures may offer only 2.5 |
| Asian Handicap (incl. +1, DNB = AH 0) | `Asian Handicap` | `16` | hash (line in `line` field) | 1714 = home side, 1715 = away side | ✅ Direct. Coventry offered 0, ±0.25, ±0.5, ±0.75, ±1, ±1.25, ±1.5 |
| Double Chance (1X / 12 / X2) | `Double Chance` | `10` | `none` | 9 = home-or-draw, 10 = home-or-away, 11 = draw-or-away | ✅ Direct |
| 1X2 (1up) / (2up) | `1x2 (1up)`, `1x2 (2up)` | `1601` | hash | 1 / 2 / 3 | ⚠️ NOT plain 1X2 — early-payout variants (win if the team goes 1 or 2 goals up). Do not use for 1X2 picks |
| Halftime / Fulltime | `Halftime/Fulltime` | `47` | `none` | 418–434 (even) | No pipeline use (result only, not goals) |
| 1st Goal | `1st Goal` | `8` | hash | 6 = home, 7 = none, 8 = away | No pipeline use |
| 1X2 & BTTS | `1x2 & Both Teams to Score` | `35` | `none` | 78–88 (even) | No pipeline use |
| Correct Score | `Correct Score` | `45` | `none` | 274–324 (even), 324 = Other | No pipeline use |
| Anytime Goalscorer | `Anytime Goalscorer` | `40` | hash | `sr:player:NNNN`, 1716 = No Goal | No pipeline use |
| **Corners (total / handicap / team)** | — | — | — | — | ❌ **Not offered** on any sampled match |
| **Cards / bookings** | — | — | — | — | ❌ **Not offered** |
| **Halves totals (1st/2nd half O/U)** | — | — | — | — | ❌ **Not offered** |
| **Both Halves Under/Over X.5** | — | — | — | — | ❌ **Not offered** |
| **Team totals (Home O/U, Away O/U)** | — | — | — | — | ❌ **Not offered** |
| **Early Goals (goals by 30 min)** | — | — | — | — | ❌ **Not offered** |

**Closest substitutes (and their limits):** for a totals pick, `Asian Total` is the only substitute — it covers the match total only, never a half or a single team. For a halves/Both-Halves pick there is no substitute. For a corners pick there is no substitute. Picks in the ❌ rows cannot be booked on Stake; they stay Bookie-only.

**Offer-set size varies by fixture and by time.** Coventry (top fixture, day of match): 13 offers. Antequera / Copa del Rey (day of match): 9 offers — no goalscorer offer, no 1up/2up, no 1x2&BTTS. Georgia Erovnuli Liga: 3 offers only (1x2, Asian Total 2.5, Asian Handicap ±0.5). Dec 3 Copa del Rey matches carried only 3 offers. **Markets open progressively as kickoff nears — re-read the offers at booking time; never assume the morning's offer set is the final one.**

**Props:** the match record's `props` flag was `false` on every sampled match. The `.../matches/{matchId}/props` endpoint exists, but a props call for Antequera returned 0 items (prior probe). Player props appear only on bigger matches.

### 2.3 Odds

- Odds are decimal, in the selection's `decimalOdds` field. Verified: API odds for Coventry (2.26/3.45/2.95) are identical to the website's displayed odds; Antequera API (4.20/3.90/1.65) identical to the website.
- **Always compare margin-removed fair odds, never raw prices.** Stake's 1X2 margin is heavy: ~10% on the Copa del Rey sample, ~6.7% on Coventry (2.26/3.45/2.95 → overround 1.0713). Bookie Nigeria's margin on Coventry was ~1.8%. Fair odds = price ÷ overround. Example: Stake fair Coventry home 2.26 ÷ 1.0713 = 2.11 vs Bookie fair 2.44 ÷ 1.0184 = 2.40 — a genuine disagreement on the home leg even after margin removal.
- No odds history exists in the API (current odds only, plus `lastUpdatedAt` on the page). Opening/closing/movement must come from OddsPortal, not Stake.

---

## 3. Booking / bet slip process

### 3a. Official Sportsbook API — read-only (verified)

Downloaded and read in full: `https://sportsbook-api.stake.com/openapi.json` (OpenAPI 3.1.0, "Stake Sportsbook API" v2.0.0). The spec's own description states: **"All data endpoints are read-only and support optional API-key authentication."**

| Method | Path | Purpose |
|---|---|---|
| GET | `/{language}/sports` | Sports catalogue |
| GET | `/{language}/sports/{sportId}/tournaments` | Tournament list (limit 1–30, offset paging) |
| GET | `/{language}/sports/{sportId}/tournaments/{tournamentId}/matches` | Matches for one tournament |
| GET | `/{language}/sports/{sportId}/tournaments/{tournamentId}/outrights` | Outright fixtures |
| GET | `/{language}/sports/{sportId}/tournaments/{tournamentId}/matches/{matchId}` | Single match |
| GET | `/{language}/sports/{sportId}/tournaments/{tournamentId}/matches/{matchId}/props` | Player/team props |

**Write operations in the spec: NONE.** There is no bet-placement endpoint, no slip-creation endpoint and no share-code endpoint. The API key (`X-API-Key`, affiliate-gated, 100/min up to 1,000/hour) only raises the read rate limit. **There is no Bookie-E3 equivalent on Stake's public API.**

Other API facts: base URL `https://sportsbook-api.stake.com`; language is the first path segment (`en`, `es`, `pt`, … 19 codes); pagination via `limit`/`offset` with `pagination.hasNextPage` / `nextOffset`; responses cached (sports/tournaments up to 7 days old; matches 15 s live to 1 h ended; odds up to ~2 min); errors use a JSON envelope with `error.code` (`401` bad key, `404` not found, `429` rate limited with `Retry-After`, `503` retry with backoff). **Rate limit without a key: 4 requests/hour — and it is enforced.** This probe hit `{"error":{"code":"rate_limit_exceeded"}}` on the 4th call inside a few minutes; calls a minute later succeeded, so the window appears short/rolling, but plan for 4/hour and treat anything more as luck. Without a key, a full-slate sweep is impossible (one call per tournament; ~55+ calls to cover the slate's tournaments).

### 3b. The Bet Code — Stake's share mechanism

Stake's own blog (`stake.com/blog/same-game-multi-bet-builder`, confirmed in search 1 Dec 2026):

> "We've designed a way to make sharing and following bets much easier. Instead of manually hunting for every individual leg of a multi, you can now use a Bet ID to easily replicate a slip. To do this, **in your bet slip select 'Use Bet Code', copy the numeric ID from a shared bet and simply paste it into the platform.** The tool automatically lets you fill out your slip with the exact same selections as the original."

Stake's bet-tracker blog (`stake.com/blog/stake-sgm-bet-tracker-explained`):

> "You can also copy your Stake bets from your bet slip, letting you recreate your bets or share them with friends. Simply tap on the selection name within your bet slip to open the full bet preview. Here you can see the full details of the bet. **Tap the share or copy button to add it to a new bet slip or share your winning bets with friends.**"

Stake Help Center (`help.stake.com/en/articles/5167756-how-to-find-your-sports-bet-id`): every **placed** sports bet has a bet ID and a direct link — Sports → My Bets → Active/Settled → open the bet → copy the bet ID or copy the direct link to the bet.

**What this establishes:**
- **Loading a code is verified by Stake's own documentation.** A recipient with a Stake account opens their bet slip, selects "Use Bet Code", pastes the numeric Bet ID, and their slip fills with the same selections. No money moves at load time — the recipient still has to enter a stake and confirm.
- **Generating a code from an unplaced slip — TESTED LIVE, 1 Dec ~04:08 WAT, and the answer is NO (logged-out).** In the live browser, logged out: Coventry City v Ipswich Town, Coventry @2.22 added to the slip. The unplaced slip showed "Bet Slip 1", "Single Bet", the selection, stake $0.00, payout $0.00, and one call-to-action: "Register to Bet". No Bet ID, no numeric code, no "Share" / "Copy code" / "Get Bet Code" control anywhere on the slip; Bet Slip Settings held only slip order and odds settings; "Use Bet Code" did not appear anywhere on the page for a logged-out user. The code-generation point is gated twice over: no code control on an unplaced slip, and even placing requires an account.
- **Consequence:** if the Bet Code only exists after placement, generating a Stake code requires placing the bet with real money first. That is the opposite of Bookie's flow, where a code is created from an unplaced slip at zero cost. **Do not assume a free code-generation step exists on Stake until open verification #1 is resolved.**

### 3c. What placing a bet on Stake actually requires

Sources: Stake Help Center and third-party reviews, cross-checked 1 Dec 2026. Points marked (affiliate) come from affiliate/review sites, not Stake itself.

- **An account, and a login.** Register with email + password (about 15 seconds; no ID at signup). Email verification is required before any deposit. There is no guest/anonymous betting.
- **A funded balance.** Stake is crypto-first: BTC, ETH, LTC, USDT, DOGE, XRP, TRX, BCH, EOS and others. No fixed crypto minimum (a deposit under $0.01 is not auto-processed). Fiat payment methods exist in some regions; Naira options (bank transfer, cards, Opay, Flutterwave/Paga, Paystack) are reported by affiliate sources for Nigeria — unverified by Stake's own pages in this probe. You can also buy crypto inside the wallet via MoonPay/Swapped (higher fees).
- **KYC:** Level 1 (email verified) lets you deposit. **Level 2 (government photo ID) is mandatory before your first withdrawal.** Level 3 (proof of address) and Level 4 (source of funds) can be triggered by deposit thresholds. Complete Level 2 early or the first withdrawal is held.
- **100% of a deposit must be wagered before it can be withdrawn.** (Stake's own terms, reported by multiple reviews.)
- **Minimum stake:** no single published figure. Third-party reviews report **~$1** for sports bets (footballwhispers); a Nigeria-focused review reports ₦0.01 minimum bet. Stake's own table-limits page covers casino Originals only ($0.0001). Treat ~$1 as indicative and verify the actual minimum in the slip at booking time.
- **No maximum bet published** for sports; limits are per event/market and winners have reported restrictions on community forums.
- **Geo-restrictions:** Stake is blocked in the US, UK, Australia, France and Germany. Using a VPN to get around that breaches its terms. Nigeria access is verified in this probe (site loads in the browser, API works).
- **18+.** Minimum age 21 in some jurisdictions per Stake's referral material.
- **Support:** 24/7 live chat on the site, support@stake.com, Help Center at help.stake.com. No phone line.

### 3d. Website flow — the only confirmed route (click by click)

All steps are logged-in (there is no logged-out slip building on Stake).

1. Log in to stake.com.
2. Go to Sports → Soccer, then the country/league — **or use the site search for the fixture by team name**. Remember §1.4: check sibling tournaments if the fixture is not under its real league (Coventry is under Premier League, not Championship).
3. Open the match page. Its URL is `https://stake.com` + the match `path` from the API (e.g. `/sports/soccer/england/premier-league/1796155200000-coventry-ipswich-town`).
4. Click the odds of each selection you want. Each click adds that selection to the bet slip (right-hand panel). For same-game multiples use the Bet Builder tab on the match page.
5. Review the slip: every leg, its market and current odds, the combined odds and the potential payout. Check `available` — a selection can be suspended.
6. Enter the stake amount and confirm the bet. **This is the only point at which money moves.**
7. To share the bet: open the bet in the bet slip / My Bets and use the share/copy button, or copy the numeric Bet ID. Give the recipient the numeric Bet Code.
8. Recipient: opens their own bet slip → "Use Bet Code" → pastes the numeric ID → their slip fills with the same selections → they enter their own stake and confirm.

**Steps that still need a live-browser verification (see §7):** whether an *unplaced* slip has a share button that yields a Bet Code (open verification #1); the exact on-screen location of "Use Bet Code"; whether a logged-out visitor can add selections to a slip at all; the Bet Code's exact format/length and whether it expires; whether the code carries the odds at creation time or re-prices on load.

### 3e. The unofficial GraphQL user-key route (not recommended)

Stake's main site runs on GraphQL (`stake.com/_api/graphql`). Third-party documentation (stakecruncher.com, stakeapi wrappers) shows that a user API key — generated in the account under Settings → API, looking like `sk_live_…`, about 40 characters — authenticates as the user via the `x-access-token` header and **can place bets programmatically**, read balances and bet history, and initiate withdrawals. It needs a `cf_clearance` cookie + matching User-Agent to get past Cloudflare on stake.com.

**Position for the pipeline: do not use this route without an explicit decision from Peter.** It is unofficial, it is a powerful permanent credential that can move money (including withdrawals), and it requires a login, an account, a funded balance and Cloudflare clearance — i.e. it is not the anonymous code flow Bookie provides. If it is ever used, it must be a dedicated key, stored in the secure vault, never in a file, with the smallest scope Stake allows, and only for the operations Peter approves.

---

## 4. Limits and risks

1. **Heavy margin.** Stake's 1X2 margin is ~6.7–10% (Coventry 6.7%, Copa del Rey sample ~10%) vs Bookie Nigeria's ~1.8% on Coventry and ~5% market average. Raw Stake prices almost always look worse. Compare margin-removed fair odds only. On Coventry the fair odds genuinely disagree (Stake fair home 2.11 vs Bookie fair 2.40) — a real second opinion, but a weak signal given the margin and the misfiling.
2. **Rate limit.** 4 requests/hour without a key (enforced — hit during this probe). The affiliate key (100/min, 1,000/hour) is not self-serve; it comes from an Affiliate Manager. Without it, a full-slate sweep is impossible; sampled use only (top ~20 by confidence + wide disagreements).
3. **Miscategorisation.** Tournament labels are unreliable (Coventry under Premier League; the "Premier League" tournament mixes EPL and Championship fixtures). Always verify by `sr:match:` id and competitors, never by tournament name.
4. **Duplicate tournament ids.** `premier-league` (England + Armenia), `bundesliga` (Germany + Austria). Disambiguate with the `path` field.
5. **Thin offer sets on lower leagues.** Georgia Erovnuli Liga: 3 offers. Dec 3 Copa del Rey matches: 3 offers. Markets open progressively as kickoff nears — re-read offers at booking time.
6. **No corners, cards, halves, Both Halves or team totals.** Those pipeline picks have no Stake equivalent (§2.2).
7. **No odds history.** Current odds only. Movement/closing lines must come from OddsPortal.
8. **No bulk date endpoint.** One API call per tournament; no "all matches for 1 Dec" call.
9. **Catalogue drift.** The tournament list is cached up to 7 days per the docs and the count moves (114 reported by the earlier probe; 84 fetched across offsets 0–90 in this probe). Re-fetch the catalogue weekly and always page to `hasNextPage == false`.
10. **Cloudflare.** The website and GraphQL are Cloudflare-protected from curl; only the official sportsbook API and the live browser work from this environment.
11. **Code expiry (unverified for Stake).** Bookie codes typically last ~48 hours and die when a match kicks off. Stake Bet Codes have no published expiry found in this probe — verify before relying on a code hours after creation.
12. **The Bet Code generation question (§3b) is the single biggest risk.** If it requires placement, the entire "Stake codes" idea collapses into "place the bets on Stake with real money", which is a different product from what the pipeline does on Bookie.

---

## 5. What Stake booking requires that Bookie booking does not

| Requirement | Bookie Nigeria (current flow) | Stake.com |
|---|---|---|
| Account / login | Not needed for codes (API creates them anonymously) | Required |
| Funded balance | Not needed to create a code | Required before any bet can be placed |
| Money staked to create a code | None — code creation is free | Unknown — possibly the full stake (open verification #1) |
| KYC | Not needed for codes | Level 2 (photo ID) before first withdrawal; Levels 3/4 can be triggered by deposits |
| Currency | Naira (NGN) | Crypto-first; fiat/Naira options reported but unverified |
| Code mechanism | Share code (6 chars, e.g. `P54GN1`) via POST `/api/ng/orders/share` | Bet Code (numeric Bet ID) via the website's "Use Bet Code" |
| API booking route | Yes — E3 share-code endpoint, verified live | No — official API is read-only |
| Markets bookable | Full Bookie inventory (corners, halves, team totals…) | 1X2 / DNB / BTTS / totals / AH / Double Chance only |
| Deposit turnover rule | None | 100% of deposit must be wagered before withdrawal |

---

## 6. Implementation notes for the pipeline (when booking is approved)

1. **Mapping module (API, keyless):** cache the tournament list weekly (page to `hasNextPage == false`). Build the league map once: Bookie league → Stake tournament id(s), noting duplicates and miscategorisations. Per fixture: fetch that tournament's matches page, find the match by embedded `sr:match:` id, record the tournament actually found in, and extract the needed selections by (offer name, `line`, selection `name`). Never construct selection ids. Budget 4 API calls/hour without a key — sample top ~20 fixtures only; the midday pass re-checks the same sampled fixtures.
2. **Odds comparison:** use `decimalOdds` and compare margin-removed fair odds. Record Stake's margin alongside. Record `stake: no price` + reason when absent.
3. **Slip building:** the website flow (§3d) is the only confirmed route, and it needs a logged-in session — so Stake slips are built in the live browser, not by a script, until open verification #1 is resolved. If #1 resolves to "code can be generated from an unplaced slip", the flow becomes: build the slip in the browser → share/copy → record the numeric Bet Code → deliver it like a Bookie code.
4. **What to book on Stake:** only the subset of the day's picks whose markets exist on Stake (§2.2) and whose fixtures are listed. Corners/halves/team-total picks stay Bookie-only. Large accas should be re-checked leg by leg — a leg that has no Stake equivalent drops out of the Stake version of the slip, and the delivered Stake code must say so.
5. **Verification of a delivered Stake code:** load it via "Use Bet Code" in a second browser session (or the recipient's account) and confirm the leg count and markets match the intended slip before handing it over.

---

## 7. Open verifications (need a live browser or Peter)

1. **Can a Bet Code be generated from an UNPLACED slip? — RESOLVED for the logged-out case (live browser, 1 Dec ~04:08 WAT): NO.** No share/code control exists on an unplaced slip and the only action is "Register to Bet". Remaining sub-question (needs a logged-in placed bet to test, out of scope for a read-only check): whether a placed bet's My Bets entry yields a shareable code. The pipeline consequence stands regardless: Stake is a comparison source only, not a booking source, unless Peter decides otherwise.
2. **Exact "Use Bet Code" location and behaviour:** where in the bet slip it sits; whether it works logged-out; whether it re-prices selections at load time or keeps creation-time odds.
3. **Bet Code format and expiry:** exact format (numeric, how many digits), whether it expires, and whether it dies when a leg kicks off.
4. **Logged-out slip building:** can a visitor add selections to a slip without logging in, or does the first click force a login?
5. **Minimum sports stake:** the actual minimum in the slip (reported ~$1; verify in NGN/crypto at booking time).
6. **Naira funding:** whether the account offers Naira deposit/withdrawal (bank transfer/cards/Opay/Paystack) or is crypto-only in practice.
7. **Romania Liga I match sample:** the tournament exists (`liga-i`) but returned 0 matches on 1 Dec — re-check on a matchday to confirm a lower-league mapping sample.
8. **Duplicate tournament ids:** confirm which tournament the API returns for `premier-league` and `bundesliga` when both exist, and whether the `path` field is the reliable disambiguator.
9. **Whether the sportsbook API key can be obtained without an Affiliate Manager** (docs say no — confirm there is no self-serve route).

---

## 8. Ready to book? — checklist

Before the first Stake booking run, ALL of these must be true:

- [ ] Open verification #1 resolved: a Bet Code CAN be generated from an unplaced slip without staking — or Peter has explicitly approved placing real-money bets on Stake to generate codes.
- [ ] Peter has a Stake account, is logged in, and the account is funded (crypto or verified Naira route) — or he has confirmed who is placing.
- [ ] KYC Level 2 is complete (or Peter accepts that withdrawals will be held until it is).
- [ ] The day's picks have been filtered to the Stake-bookable subset (§2.2): 1X2, DNB, BTTS, totals, Asian handicap, Double Chance only; corners/halves/team totals excluded.
- [ ] Every leg has been mapped by `sr:match:` id to a live Stake match, with the tournament actually found in recorded, and the selections re-read at booking time (offers open progressively).
- [ ] Fair-odds comparison done (margin removed); no leg is booked on raw Stake prices alone.
- [ ] The Bet Code has been loaded back via "Use Bet Code" and its leg count/markets verified against the intended slip.
- [ ] The delivered code is labelled as a Stake code (numeric Bet ID), distinct from Bookie share codes, with the honest note that it was built in a logged-in browser session.

**If verification #1 fails (no code without placement), the Stake booking product is: "place the bets on Stake with real money in the browser" — not "Stake booking codes". That needs a separate, explicit go-ahead from Peter, and the pipeline's Bookie code flow stays the primary route.**

---

*Sources probed 1 Dec 2026: `https://sportsbook-api.stake.com/openapi.json` (spec v2.0.0); live API calls (tournaments, Premier League / Copa del Rey / Liga I / Erovnuli Liga matches); `https://stake.com/blog/same-game-multi-bet-builder`; `https://stake.com/blog/stake-sgm-bet-tracker-explained`; `https://help.stake.com/en/articles/5167756-how-to-find-your-sports-bet-id`; Stake Help Center and third-party reviews for account/deposit/KYC/minimum-stake facts (marked where affiliate-sourced). No sign-ups, logins, bets, deposits or purchases were made during this probe.*
