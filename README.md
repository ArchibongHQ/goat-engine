# GOAT AI: Game Outcome AI Technologies

**GOAT AI is a daily football analysis service to help Nigerian football punters choose each day's selections from evidence instead of guesswork with a story-directed engine that analyses every fixture a Nigerian bookmaker offers and scores its own confidence against results.**

Maintained by Peter Archibong (ArchibongHQ).

<p>
  <a href="LICENSE"><img alt="Licence: Proprietary" src="https://img.shields.io/badge/licence-Proprietary-7c3aed?style=for-the-badge"></a>
  <img alt="Status: daily pipeline live" src="https://img.shields.io/badge/status-daily_pipeline_live-16a34a?style=for-the-badge">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776ab?style=for-the-badge">
</p>

[What It Is](#what-it-is) · [How a Day Runs](#how-a-day-runs) · [The Engine](#the-engine) · [Slips](#the-13-slips) · [Delivery and Scoring](#delivery-and-scoring) · [Research Grounding](#research-grounding) · [Quick Start](#quick-start-authorised-access-only) · [Rules](#product-principles) · [Status](#current-status) · [Licence](#licence)

## The Short Version

Every morning at 06:00 WAT, GOAT AI delivers a standalone HTML board of football selections: it takes every fixture a bookmaker in Nigeria offers that day, enriches each one with cross-verified data the bookmaker does not carry, evaluates the markets on offer, and books the selections as share codes. It never places a bet and never stakes money; booking means generating a share code, nothing more.

The governing objective is **story-first**: for each fixture, the story the combined data tells is the pick. The engine falls through the story-aligned markets in order until it finds one with a positive calibrated edge; if none has one, the fixture is an honest **No bet** with a written reason. It is measured on that honestly: hit rate against claimed confidence first, closing-line value second, return third.

## Current Status

Verified 11 Dec 2026.

| Area | Status |
|---|---|
| Daily board | Live: delivered daily at 06:00 WAT to main chat, Telegram and WhatsApp. 11 Dec: a second board was delivered the same day (172 fixtures, 139 selections, 33 no-bets), superseding the morning board through the delivery ledger. |
| Selection model | Story-first with fall-through to the next story-aligned market with positive calibrated edge; otherwise No bet with a written reason in one of five buckets. |
| Self-check | Phase 5 hard-integrity self-check live: hard-integrity legs are swapped/corrected or labelled and excluded from slips; the board withholds only on unrepaired hard legs above the systemic cap or an unlabelled hard leg. Model disagreement is labelled, never a withhold on its own. |
| Slips | 13 slips (see [The 13 Slips](#the-13-slips)), plus Feeling Lucky booked separately. Leading-digit odds bands; identical slips deduplicated. |
| Calibration | Interim band map in force. Calibration sample cleaned to 8 honest scored days; a calibration fitted on the engine's own results is due at ~30 scored days. |
| Test suite | ~4,300 tests. |
| CI | Green: GitHub Actions runs the portable subset on push/PR to `main`; tests needing VM-only fixtures skip when those fixtures are absent, and the full suite runs locally. |
| Repository | Private. Access is limited to authorised operators of the paid service. |
| Releases | Internal tagged versions are for authorised operators only. |

## What It Is

A daily agentic workflow that acquires every daily fixture, enriches it with cross-verified data, evaluates the markets on offer, books slip codes, and delivers a standalone HTML board at 06:00 WAT (Africa/Lagos).

Governing objective (**story-first**): for each fixture, the story is the pick. The engine works through the markets that match the story, in order, and selects the first with a positive calibrated edge (estimated chance, after calibration discount, above the chance the odds imply). If no story-aligned market has positive calibrated edge, the fixture ships as a No bet with the reason written out; it is never forced into a selection, and value is a gate, not just a ranking input. Success is measured first by hit rate against claimed confidence (calibration), second by closing-line value, third by return.

## What This Is Not

- The board engine is a scheduled pipeline. Around it sit canonical app surfaces, named in the Architecture section below and governed by `docs/canonical-decisions-2026-12-23.md`: `app/web-home/` public marketing, `app/public-app/` subscriber app and dashboard, `app/admin-ui/` God Mode admin, and in app support threads with the God Mode queue. Those surfaces exist in this repository. Public deployment, live money, and deployed proof are later gated steps, not claims this README makes today.
- No money is ever staked. Booking = bookmaker share-code generation only.
- The Nigerian bookmaker is the only fixture source; other sources enrich only and never add fixtures.
- Not launched as a paid product yet. Subscriber, payment, and admin code exists locally, and launch waits on the hosting, legal, support staffing, and staged rollout gates named in `docs/canonical-decisions-2026-12-23.md`. Nothing here takes live money today.
- Not betting advice. Nothing here tells anyone to place a bet, and the pipeline itself never places one.

## Visual Workflow

```mermaid
flowchart TD
    A[Acquire: Nigerian bookmaker inventory + live odds] --> B[Enrich: form, xG, H2H, Elo, corners, weather]
    B --> C[Analyse: story-first selector, fall through story-aligned markets]
    C --> D{Positive calibrated edge?}
    D -->|Yes| E[Selection: market, odds, confidence, edge, rationale]
    D -->|No| F[No bet: written reason, one of five buckets]
    E --> G[Phase 5 hard-integrity self-check]
    G --> H[Build 13 slips: max 40 legs, never pad]
    H --> I{Validator + checklist green?}
    I -->|Yes| J[Book: share codes only, reload-verified]
    I -->|No| K[WITHHELD page on the same channels, fix loop runs]
    J --> L[Report: standalone HTML board]
    L --> M[Deliver 06:00 WAT: main chat + Telegram + WhatsApp]
    K --> C
```

## How a Day Runs

All times WAT (Africa/Lagos).

- 22:00: early pass for tomorrow's 00:00 to 06:00 fixtures, Overnight slip.
- 01:00 to 02:00: main pipeline, acquire → enrich → analyse → Phase 5 self-check → slips → book → checklist → report → deliver 06:00.
- 06:05: pipeline health alert tick: a separate check confirms the morning stages actually ran and delivered; a silent failure raises an alert instead of passing unnoticed.
- 12:00: midday refresh, re-scrape odds, late team news, re-issue slips whose legs were withdrawn.
- Through the day: closing-odds sweeps capture closing prices for closing-line value, shipped legs first.
- Nightly: settlement and scoring of the day's selections (see [Delivery and Scoring](#delivery-and-scoring)).
- Sundays: weekly review; the improvement loop reads the scored record.

On any failed gate, a WITHHELD page is delivered instead of the board, on the same channels (main chat, Telegram, WhatsApp), naming the failing checks and what was withheld. The fix loop re-runs the failing checks; if they clear, the real board goes out and the delivery ledger records the supersession, so every channel shows which board replaced which. The run is never silent.

## The Engine

Python. A story-first selector, a board gate that decides what may ship, and the Phase 5 hard-integrity self-check folded into the engine; there is no standalone verifier product; verification is an internal stage of the pipeline.

### Story-first selection

Each fixture is enriched first (form, expected goals where available, head-to-head, Elo, corners, weather, team news), and the combined data tells a story: who controls the match, where the goals or corners are likely to come from, how open or tight it should be. That story, not a raw odds screen, decides the pick. The engine prices the story-aligned markets and falls through them in order until one carries a **positive calibrated edge**: the estimated chance, discounted by the calibration band map, still above the margin-removed chance implied by the odds. The first such market is the selection, shipped with its market, odds, confidence, value edge and rationale.

If no story-aligned market clears that gate, the fixture is a **No bet** with a written reason carrying the numbers (data score, markets offered, best edge found, the rule that stopped it) and one of five buckets:

| Bucket | Meaning |
|---|---|
| `no_data` | The data is too thin or void to price the fixture honestly. |
| `no_value` | Markets were priced; none had positive calibrated edge. |
| `story_value_conflict` | The story and the value point at different markets, and no story-aligned market has edge. |
| `kicked_off` | The fixture kicked off before it could ship. |
| `nonsenior_thin` | A non-senior fixture whose data is too thin to select. |

A below-floor longshot is labelled `longshot_watch` on its own list; it is not a sixth bucket and never enters a slip. No-bet records carry no market or confidence, and the written reason is reconciled with the shipped market and outcome before delivery, so the board never explains a different pick from the one it shows.

### The board gate: what may ship

- **Confidence floor 40%.** A selection below 40% claimed confidence does not ship as a selection; it is labelled a longshot watch and excluded from every slip.
- **Negative edge never ships.** A selection whose calibrated edge is negative is stopped at the gate, full stop.
- **Edge sanity cap 25 points.** A claimed raw edge above 25 points is treated as an estimation error, not value, and quarantined rather than shipped.
- **Story-agreement check.** The shipped market must agree with the fixture's story; a pick that contradicts its own rationale does not ship unexplained.
- **Reserve-team classification.** Reserve sides (a trailing 2, II, III, B or Reserves in the team name) are reclassified out of Senior, so they route with the non-senior pool instead of mixing into senior slips.
- **Reason reconciliation.** Every shipped reason is checked against the shipped market/outcome; stale reason text is rewritten or the leg is stopped.
- Equal home/away lambdas (the model knows nothing about the fixture) are flagged data-void, never silently priced.

### Phase 5 hard-integrity self-check

Before slips are built, every selection is re-derived from raw data and checked. The checks split into two kinds, and they are treated differently on purpose:

- **Hard-integrity checks (D2, D3, D7, D8 and M1)**: the leg does not match the raw data: wrong fixture, wrong market or specifier, a price that was never offered, a market the book does not carry. A hard leg is **swapped or corrected** where a correct story-aligned replacement exists; where it cannot be repaired it is labelled `VERIFIER_FLAG` and **excluded from every slip**. The board **withholds only** if unrepaired hard legs exceed the systemic cap of **0.40** of selections (the signature of a catastrophic payload or checker failure, not isolated bad legs) or if a hard leg would ship **unlabelled**. Isolated hard legs label and exclude; they do not take the whole board down.
- **Model-disagreement checks (D1, D4, D5, D6, D10)**: the re-derivation model disagrees with the story's estimate. These are **labelled** on the board with their shares computed over the **selections denominator**, and they never withhold the board on their own. A story-first engine will often disagree with a mechanical model; that disagreement is information to print, not a reason to suppress the board.

### Market coverage: priced, not-priced, and the register

The canonical family register holds **22 keys: 21 whitelist families plus 1 cut family** (`cards_shots_fouls_offsides`, recorded when offered, never selected). The whitelist:

`1x2`, `anytime_goalscorer`, `asian_handicap`, `asian_totals`, `both_halves`, `btts`, `clean_sheet`, `corners`, `double_chance`, `draw_no_bet`, `draw_or_btts`, `excluded_number_of_goals`, `goal_bounds`, `halves`, `handicap_3way`, `result_and_totals`, `second_half_goals`, `shots_on_target`, `team_totals`, `to_qualify`, `totals`.

Coverage is printed honestly: for each board, the families actually **priced** and the families offered but **not priced** are both shown, so a family with no selections is auditable: was it evaluated and rejected, or never priced at all? An evaluation that does not select is recorded with its reason. The generated family and slip tables in `docs/generated-tables.md` are regenerated from the code register, never hand-edited.

**Corners** have a negative-binomial pricing model (`corners_pricing.py`, flag `GOAT_BATCHC_CORNERS_NB`): corner counts are overdispersed relative to a Poisson, so the negative binomial's dispersion parameter fits corner-total tails better. **The flag is OFF and stays off**: the 11 Dec 2026 proof on recorded boards (2,550 lines, 170 best picks) failed every bar: picks ROI −15.5%, Brier worse than the bookie's implied chance (0.2562 vs 0.2201), fair CLV −6.54%. The distribution law is right; the team expectation (short-window multiplicative rates, weak shrinkage) is wrong. A refit (stronger shrinkage, season window, bookie blend, edge cap) has landed and the flag still stays off; it flips only after a re-proof on held-out days passes: calibration bins within 5 points, Brier at or below implied, picks ROI ≥ 0, fair CLV ≥ 0. Until then corners selections come from the priced story markets, never from this gate alone, and corner picks carry a further ~4-point calibration discount.

### The calibration band map

Confidence is judgement synthesised from the data under the plan's rules, not a fitted statistical model, until enough scored days exist. The interim map discounts stated confidence by the implied-probability band before the edge gate and slip ranking:

| Implied band | Discount to stated confidence |
|---|---|
| 0 to 10% | −33 pts |
| 10 to 20% | −23 pts |
| 20 to 30% | −18 pts |
| 30 to 40% | −15 pts |
| 40 to 50% | −11 pts |
| 50 to 60% | −11 pts |
| 60 to 70% | −9 pts |
| 70 to 80% | −12 pts |

Honest limit: these bands come from a mechanical Poisson model's backtest, not from this engine's own live picks. They are the interim map only. The calibration sample has been cleaned to 8 honest scored days (non-comparable early rows excluded), and the bands are replaced by a calibration fitted on the engine's own results at ~30 scored days.

### The 13 slips

Thirteen slips are built from the shipped selections, plus **Feeling Lucky**, a separate small slip booked on its own. One leg per fixture per slip. The bookmaker allows at most 50 legs per slip; the pipeline ceiling is **40 legs**, and 40 is a maximum, never a quota: on a thin day slips book **short rather than padding** with weaker legs; the single exception is the Lottery ticket, where filling toward 40 legs is the point of the slip and its honest, very low hit rate is printed. If two categories would produce the identical slip, the duplicate is removed rather than booked twice under two names.

| Slip | Max legs | Odds band |
|---|---|---|
| 3 odds | 5 | [3, 4) |
| Top 5 | 5 | n/a |
| 100 odds | 40 | [100, 200) |
| 1000 odds | 40 | [1000, 2000) |
| 20,000 odds | 40 | [20000, 30000) |
| Lottery ticket | 40 | n/a |
| Defensible 10 | 10 | n/a |
| Match result 10 | 10 | n/a |
| Halves 10 | 10 | n/a |
| Corners 10 | 10 | n/a |
| xG 10 | 10 | n/a |
| NONSENIOR | 40 | n/a |
| Overnight | 40 | n/a |

The odds-target slips use **leading-digit bands**: "3 odds" means total odds in [3, 4), "100 odds" means [100, 200), "1000 odds" means [1000, 2000), and "20,000 odds" means [20000, 30000). NONSENIOR carries the development and women's-club selections separately from the senior slips; Overnight carries the early-pass fixtures. Big accumulators are labelled lottery tickets with real hit rates printed; a sub-1% slip says so.

Slip eligibility is its own gate (`slip_eligibility.py`, wired into the report builder): only **hard-integrity** flags exclude a leg; model-disagreement labels ship labelled and stay eligible, judged by the same audit and vetoes as any other leg. A data-rich selection (Data ≥ 80, confidence ≥ 75) must reach a slip or carry a written exclusion reason; it is never routed in at negative value. Family pools (Match result, Halves, Corners, xG) draw their best priced line per fixture, the 20,000 slip extends with positive-edge legs until its band fits and is never a duplicate of the Lottery ticket, and **every category either builds legs or prints a counted empty reason**: no silent empty slips. Story fall-through takes the maximum calibrated edge among story-aligned markets, and a family-distribution guard flags any family above 35% of selections, so one market shape (for example "Draw or Over") cannot quietly dominate the board. Every booked code is reload-verified against the legs it claims to contain.

The board renders a **"Board honesty, eligibility and coverage"** section after the slip codes: per-category eligible/excluded counts with reason tallies, coherence flags, odds retrieved time and age, category contents with shortfall reasons, the per-family priced/not-priced coverage table, the family distribution with its guard, and a per-fixture data line (Data score, previews found, xG basis, odds age, thin-data label) on every fixture card.

### The improvement loop

The engine improves by a weekly loop, not by hand-tuning. Every Sunday the loop reads the scored record, proposes changes, and tests each one on held-out data, log-loss first. Only changes that measurably improve on held-out data are kept; the scoring record is the judge and is never edited to flatter a change.

### Audit batches A to I (11 Dec 2026)

A full board audit landed as nine batches, each through its own branch and PR:

| Batch | What it fixed |
|---|---|
| A | Board gate: 40% confidence floor, 25-point edge cap, negative edge never ships, five no-bet buckets with written reasons, reserve-team classification, reason reconciliation. |
| B | Slip eligibility: only shipped, eligible legs enter slips; scoped-flag eligibility reconciled with the eligibility layer. |
| C | Corners and coverage: negative-binomial corners pricing built and proof-tested; proof failed 11 Dec (picks ROI −15.5%, fair CLV −6.54%); refit landed, flag stays OFF pending held-out re-proof. Per-family pricing coverage printed (priced vs not-priced). |
| D | Board honesty: honesty checks, board-to-board diff summary, data lines, coherence checks. |
| E | Pipeline health and delivery: stage-result recording, 06:05 health alert, ledger notice deduplication by permanent business ID, closing-odds coverage with source tiers. |
| F | Calibration sample cleanup: non-comparable early rows excluded (8 honest days), backlog sweep, band-gap and Brier-skill reporting, quota/DB fixes. |
| G | Drift and retention: worktree-prune inventory, live-vs-repo drift report, compression keep-days floor, atomic publish. |
| H | Docs: generated family/slip tables from the code register; decision records reconciled. |
| I | Hygiene and acceptance: credential inventory and quarterly hygiene check, acceptance reusing the recorded suite result by board+code hash. |

## Delivery and Scoring

**Delivery.** The board goes to three channels: main chat, Telegram and WhatsApp. A WITHHELD page goes to the same three channels; a failed board is announced, never silent. Every delivery is written to an append-only **delivery ledger**; when a corrected or second board replaces an earlier one, the ledger records the supersession and duplicate notices are deduplicated by permanent business ID, so no channel receives the same notice twice and every board can be traced to the one it replaced.

**Pipeline health.** Each stage records its result, and a separate health tick (06:05 WAT, then hourly) checks that the morning stages ran and delivered. A stage that never ran, or a delivery that never landed, raises an alert; the failure mode this guards against is a quiet morning that looks like a quiet day.

**Delivery completeness guard (F-317).** The ledger checks absence, not just failure. On a ledger-recorded channel (Telegram), once any part of a board (codes, report or all-fixtures) is recorded as sent, every part must be sent; a part that was never attempted, or is stuck at intended, ambiguous or not-sent, is named in an alert from the 06:05 health tick the same morning. A withheld-only day counts as complete, and an unreadable ledger alerts instead of staying silent. This guard exists because on 8 December the codes message was never attempted and nothing noticed that day. Honest scope: WhatsApp and main-chat sends are not recorded in this ledger yet, so the guard cannot verify them.

**Scoring.** Selections settle nightly against results. Scoring reports:

- **Hit rate against claimed confidence**: the first objective, a 60% claim should land about 60% of the time.
- **Brier score** (with skill against the base rate): a proper scoring rule that penalises confident-and-wrong far more than honest uncertainty.
- **Closing-line value (CLV)**: the second objective, did the taken price beat the closing price? CLV is reported **by closing-source tier** (the bookmaker's own close, sharp reference, soft consensus, unknown) and the tiers are **never pooled** into one headline number; the headline is the bookmaker tier the picks were actually taken at.
- **Return:** third, reported plainly, including the losing days.

The calibration sample currently holds **8 honest scored days** after cleanup; the fitted calibration lands at ~30 scored days. Until then, confidence is discounted judgement under the interim band map, and the board says so.

## Research Grounding

Design choices here rest on published research, checked against current sources before adoption:

- **Favourite-longshot bias.** Betting odds systematically overprice longshots and underprice favourites: bets on longshots lose more, on average, than bets on favourites, in bookmaker markets as well as pari-mutuel ones. That is why this engine has a 40% confidence floor, labels below-floor picks as longshot watch instead of slipping them, and discounts low implied-probability bands hardest in the calibration map. Sources: "Market structure and prices in online betting markets: theory and evidence" (Oxford Economic Papers): https://academic.oup.com/oep/article/78/1/90/8244336?guestAccessKey= and Ottaviani & Sørensen, "The Favorite-Longshot Bias: An Overview of the Main Explanations": https://citeseerx.ist.psu.edu/document?doi=708d243b09b2aa146278b3d9b41cc99a35dd08ee&repid=rep1&type=pdf
- **Calibration and proper scoring.** A probability is only worth acting on if it is calibrated, so stated 60% events happen about 60% of the time, and the Brier score, a strictly proper scoring rule, is minimised only by reporting your true probability, with a reliability component that penalises exactly the gap between claimed confidence and observed frequency. That is why hit rate against claimed confidence is the first objective and Brier skill is reported nightly. Sources: "Calibration and the Brier Score in Sports Prediction Markets": https://fourthandvalue.com/research/brier-scores-and-calibration.html and "Does 30% mean 30%?", a reliability-diagram study of public forecasts: https://jakeliu.me/research/calibration/
- **Closing-line value.** Beating the closing price is the standard market-based test of whether a taken price held value, because the close aggregates the most information. CLV here is tiered by closing source and never pooled, so a recovered or soft close cannot flatter the headline.
- **Negative-binomial corners.** Corner counts are overdispersed, so their variance exceeds their mean, which a Poisson model cannot express and a negative binomial can. The model is built, but its 11 Dec 2026 proof failed on expectation accuracy (see Market coverage above), so the flag stays OFF until the refit re-proves on held-out days. Research grounding does not override a failed proof.
- **Estimation error and shrinkage.** A few points of probability-estimation error erase a typical claimed edge, so very large claimed edges are more likely error than value, which is the basis for the 25-point edge sanity cap and for discounting claimed confidence before the edge gate rather than after it.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        S1[Nigerian bookmaker]
        S2[Sportradar gismo]
        S3[BetExplorer]
        S4[OddsPapi]
        S5[football-data.co.uk]
    end
    S1 --> ACQ[acquire.py]
    S2 --> ACQ
    S3 --> ENR[enrich_v2.py]
    S4 --> ENR
    S5 --> ENR
    ACQ --> ENR
    ENR --> AN[analyse_batch*.py: story-first]
    AN --> BG[Board gate]
    BG --> SC[Phase 5 hard-integrity self-check]
    SC --> SL[Slip builder: 13 slips]
    SL --> BK[book_slips_api.py]
    BK --> RP[build_report.py]
    RP --> DL[HTML board: main chat + Telegram + WhatsApp]
    subgraph Stores
        RF[Run folders]
        DB[(History DB: SQLite)]
        GM[Golden master: Git LFS]
        LD[Delivery ledger]
    end
    AN --> RF
    BK --> RF
    DL --> LD
```

| Layer | Technology |
|---|---|
| Language | Python 3.12: standard library plus `requests` 2.34.2 (the only dependency) |
| History | SQLite history database (fixture and odds history, calibration record) |
| Scheduling | cron: definitions in `crons/`, bodies reference absolute paths |
| Tests | unittest suite (`files/tests/run_tests.py`, ~4,300 tests), golden-master behaviour lock |
| Delivery | Standalone HTML board to main chat, Telegram and WhatsApp, with an append-only delivery ledger |

Canonical surfaces, approved 23 December 2026 at 19:23 WAT in `docs/canonical-decisions-2026-12-23.md` (C-01 to C-05): `app/web-home/` is the only public marketing surface, rebuilt as Defter; `app/public-app/` is the only subscriber surface and holds the only subscriber dashboard; `app/admin-ui/` is God Mode, the only admin surface, including its tool protocol server; support is in app threads with the God Mode queue. Duplicate surfaces such as `app/user-dashboard/`, `app/admin/`, and the Next scaffolds under `app/apps/` carry stop-fix markers and archive only after a port check. `app/beta-ux/` is reference only. One store owns each data class under C-06 in that record: engine run folder files are the board publisher record, the app reads a signed bundle only, Clerk owns identity, and Neon Postgres owns subscriber, entitlement, payment, support, and audit truth in production, with local JSON as a development shape only. Older text in this repository that says there is no web app, no server, no login, no accounts, or no tool protocol is superseded by that record. The engine runbook surface is `crons/`; `docs/plans/` is history where a dated superseded note says so.

## Repository Map

- `files/`: the engine and pipeline scripts (the runnable code). This is the live layout, kept deliberately: the scheduled jobs reference `files/` by absolute path.
- `files/tests/`: the regression suite (`run_tests.py`), including the golden-master behaviour lock (`tests/test_golden_master_e7.py`).
- `files/golden_master/`: frozen corpus + manifests. The 176 MB `corpus/inputs/events.json` is stored via Git LFS (see below).
- `crons/`: the scheduled-job definitions (daily / hourly / minutely / weekly / runonce) that drive the pipeline. Bodies reference absolute VM paths; they are templates, not a portable install.
- `docs/plans/`: the plan docs (single copy of the daily-oracle-plan set).
- `docs/rescue-notes-2026-12-06.md`: how the §3.1 script rescue was done.
- `skills/`: skill definitions the workflow's own agents run on.
- `.env.example`: the full variable list; the real `.env` is never committed. Code reads it only through `files/goat_env.py`.
- `requirements.txt`: the single dependency: `requests==2.34.2`.

### Golden master and Git LFS

The golden-master suite needs `files/golden_master/corpus/inputs/events.json` (176 MB, over GitHub's 100 MB per-file limit), so it is stored with Git LFS:

```bash
git lfs install
git lfs pull   # after cloning, fetches the 176 MB fixture
python3 files/tests/run_tests.py
```

Without the fixture, `tests/test_golden_master_e7.py` fails its manifest check; that is by design (the master pins byte-for-byte reproduction), not a broken checkout. The rest of the suite runs without it.

## Quick start (authorised access only)

This is a scheduled workflow, not an app you install. It is proprietary
software for a paid service. Only authorised operators with written
permission may access, run or deploy it, on a VPS, not shared hosting
(the pipeline needs Python scripts, real cron jobs, a persistent
filesystem, and outbound API calls with custom headers).

Authorised operators start from the internal versioned release named by
the licensor, not from a moving `main`.

What you need: a VPS running Ubuntu 22.04+ with at least 2 vCPU, 4 GB
RAM and 50 GB disk; Python 3.12; git (with Git LFS), curl, cron;
outbound HTTPS, gismo, BetExplorer, OddsPapi and Telegram;
timezone Africa/Lagos.

1. With authorised access, clone the private repository.
2. Fetch the golden-master fixture (176 MB, Git LFS):
   `git lfs install && git lfs pull`
3. Set up Python: `pip install -r requirements.txt` (the pipeline is
   standard library plus `requests`).
4. Copy `.env.example` to `.env` and fill in your own values: your own
   Telegram bot token and chat id (create the bot via @BotFather), your
   own OddsPapi, The Odds API, football-data, API-Football, Kaggle,
   OpenWeather and Apify credentials, and your own mail/Slack details.
   Never commit your `.env`..
   One bot, one poller, one machine; a second poller returns HTTP 409
   and kills inbound delivery.
5. Install the schedule from `crons/` with `crontab`. The files in
   `crons/` are templates: copy the bodies, don't paraphrase them (the
   gates are part of the crons), and edit the absolute paths to match
   your machine.
6. Dry run first, with no booking. The full suite must be green
   (`python3 files/tests/run_tests.py`) before any run books anything.
   Keep at least 500 MB free in `/tmp`; a full `/tmp` looks like a
   gate failure.
7. Run your first live board by hand, then leave the crons to run.

Booking notes for authorised operators: use a browser User-Agent; curl with
retries; the E3 booking POST is not idempotent; retry only on curl
exit 6/7, max 3 attempts; journal every code; verify by share-code
read-back. Never place a bet, never call the E3 POST outside the
pipeline's gates, never `--force` a booking journal, and never silently
skip a failed step.

Full setup guide: `docs/plans/goat-github-hosting-plan-2026-12-02.md` §6.

## Development Commands

All commands run from the repo root. The full suite must be green before any run books anything.

```bash
pip install -r requirements.txt          # the only dependency: requests==2.34.2
python3 files/tests/run_tests.py         # full regression suite; exit non-zero on any failure
python3 files/verify_board.py --events <events.json> --enrichment <enrichment.json> --slips all --out report.json
                                         # Phase 5 hard-integrity self-check (internal stage)
python3 files/book_slips_api.py --dry-run --run-dir <run-folder>
                                         # booker dry-run: resolves every leg, never POSTs
python3 files/midday_value_gate.py --run-dir <run-folder>
                                         # midday value gate (re-price + re-issue)
git lfs install && git lfs pull           # fetch the 176 MB golden-master fixture
```

## Standard Procedure

Every change (code, docs, or fix) follows the same path:

1. Branch off `main`. Never commit directly to `main`. Branch names are descriptive: `feat/...`, `fix/...`, `docs/...`.
2. Small, atomic commits, one logical unit each, in Conventional Commits form (`feat: ...`, `fix: ...`, `docs: ...`, `test: ...`). Commits are signed.
3. Open a pull request against `main` with a brief summary of what was built and why that approach, plus `Closes #n` so merging closes the linked issue.
4. Update the README as you go, not just at the end.
5. Merging is the maintainer's decision. Never merge on a partial check, and never bypass a failing gate.

Findings lifecycle: a defect is filed as a finding (`F-NNN`), fixed on its own branch, and verified separately. A fix never marks itself verified; verification is a second pass by a different check (targeted tests, a re-run of the audit method, or a live diff), and the record names the evidence.

## Configuration and Privacy

Where the pipeline keeps its data:

- Run folders: one dated folder per day under the pipeline's daily-runs directory (e.g. `2026-12-08/`), holding that day's fixtures, verdicts, slips, codes, checklist and report. A delivered run folder is never modified.
- History database: SQLite (`goat_history.db`), holding the fixture and odds history plus the calibration record. It is read by the weekly improvement loop and the scoring pipeline; the daily run never rewrites history.
- `.env`: credentials live in `.env` (copied from `.env.example`), read only through `files/goat_env.py`, never committed, never pasted in chat, files, logs or code.

What never leaves the machine: run folders, the history database and `.env` stay on the machine that runs the pipeline. The only thing that leaves is the board itself, delivered to the maintainer's own chat and Telegram.

## Product Principles

### Rules that must never be broken

- SRL (simulated) fixtures are NEVER acquired, analysed or booked.
- No Under-direction selections, ever (pivot to a story-aligned alternative instead).
- The story is the pick: fall through story-aligned markets until positive calibrated edge, else an honest No bet with a written reason. A fixture is never forced into a selection.
- Negative calibrated edge never ships; confidence below 40% never enters a slip.
- The bookmaker allows at most 50 legs per slip; the pipeline ceiling is 40, a maximum and never a quota; slips book short on thin days rather than padding (Lottery ticket excepted).
- Booking codes only: never place a bet, never stake money, never log in.
- Unavailable data is recorded as "Not publicly available", never invented.
- A failed board is never silent: the WITHHELD page goes to the same channels as the board.

## Quality gates

QA Enforcement is adopted in this repo (`qa.toml`, `.qa/qa_enforcement.py`,
`AGENT-QA.md`). The full suite runs in CI on every push and pull request,
flags off and flags on, plus a nightly run. Pull requests that weaken tests
or change gate configuration without a named `Test-change-reason:` are
refused. Merges go through the QA merge gate, which requires green CI on
the exact head commit. Writing-scan refuses banned dash characters in
the cleaned prose surfaces named in `qa.toml` (this README, `AGENT-QA.md`,
the pull request template and the scaffold templates); code is exempt,
and legacy prose joins the scan surface by surface as it is cleaned to
zero. See `AGENT-QA.md` for the working rules.

## Contributing

Contributions follow the Standard Procedure above: branch, atomic signed commits, PR with `Closes #n`. The most useful contributions are findings with evidence (a failing case with the fixture, the market and the numbers), filed as `F-NNN` so the fix can be verified against it. Data corrections (a wrong rate, a stale source) are welcome with the same bar: the correction, its source, and the check that proves it.

## Roadmap

Sequencing verified 11 Dec 2026.

- **Done:** story-first selection with fall-through and honest No bets; Phase 5 hard-integrity self-check (hard legs label/exclude, systemic withhold cap 0.40, model disagreement labelled); 13 slips with leading-digit bands and identical-slip deduplication; board gate (40% floor, 25-point edge cap, five no-bet buckets); audit batches A to I; delivery to main chat, Telegram and WhatsApp with ledger supersession; 06:05 pipeline health alert with delivery completeness guard (F-317); nightly settlement with Brier and tiered CLV; negative-binomial corners pricing built, proof failed, refit landed, flag OFF pending re-proof; eligibility/honesty/coverage wiring rendered on the board; generated family/slip tables from the 22-key register with bands read from config.
- **Next:** fitted calibration at ~30 scored days (8 honest days in the cleaned sample today), replacing the interim band map; corners held-out re-proof of the refit before the corners flag can flip; widening priced-family coverage where the printed not-priced list shows gaps the data can support.
- **Ongoing:** the Sunday improvement loop: proposed changes kept only when they measurably improve on held-out data; findings filed, fixed and verified as separate passes.

### Planned feature releases: betting-gap features

Approved 18 Dec 2026 from bettor pain point research. All six are planned. None is live yet. The same six are seeded in the admin milestone releases, grouped by phase, so they stay visible until shipped.

- **Launch:** subscriber bankroll guardrail (unit size, daily loss limit, cool off after a losing run); slip trimmer warning (full slip win chance plus a shorter cleaner version before booking); best price before booking (same pick at a better price across bookies, with the break even win rate change shown).
- **Beta phase 2:** personal records view (profit, return on stakes, best and worst markets, closing line value). It sits in beta phase 2 because it needs subscriber bet history from beta phase 1 first.
- **Later, after beta:** bonus real value calculator (real value after wagering rules, minimum odds and stake limits); tilt warning (stake jump warning after a loss). Both wait for real user behaviour and real bonus terms to tune them.

## Legal & Privacy

The code is proprietary (see Licence below). Data from a Nigerian bookmaker, Sportradar, BetExplorer, OddsPapi and football-data.co.uk is used to analyse fixtures; it is not republished. This is an analysis tool, not betting advice: nothing in this repo tells anyone to place a bet, and the pipeline itself never places one.

## Licence

Proprietary. Copyright (c) 2026 Peter Archibong (ArchibongHQ). All
rights reserved.

GOAT AI is software for a strictly paid service. No licence is granted
to use, copy, modify, distribute, sublicense, sell, publish or run this
software or its outputs as a service, except under a separate written
agreement signed by the licensor. Access to this repository does not
grant any such right. See [LICENSE](LICENSE) for the full terms.

## Maintainer Note

This engine is a work in progress, and the honesty record above is the point: a board that says what it does not know is worth more than one that pretends. If an authorised operator finds a case where it is wrong, file the finding with the evidence (the fixture, the market, the numbers) and the fix will be verified against it. That is how this gets better: one scored day at a time.
