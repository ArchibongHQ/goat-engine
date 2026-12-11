# G.O.A.T. — Game Outcome Analysis Technology

Maintained by Peter Archibong (ArchibongHQ).

<p>
  <a href="LICENSE"><img alt="Licence: AGPL-3.0" src="https://img.shields.io/badge/licence-AGPL--3.0-2ea44f?style=for-the-badge"></a>
  <img alt="Status: daily pipeline live" src="https://img.shields.io/badge/status-daily_pipeline_live-16a34a?style=for-the-badge">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776ab?style=for-the-badge">
</p>

[What It Is](#what-it-is) · [How a Day Runs](#how-a-day-runs) · [The Engine](#the-engine) · [Quick Start](#quick-start-fork) · [Rules](#product-principles) · [Status](#current-status) · [Licence](#licence)

## The Short Version

Every morning at 06:00 WAT, G.O.A.T. delivers a standalone HTML board of football selections: it takes every fixture a bookmaker in Nigeria offers that day, enriches each one with cross-verified data the bookmaker does not carry, evaluates every market family on offer, and books the selections as share codes. It never places a bet and never stakes money — booking means generating a share code, nothing more. Its governing objective is story-first: for each fixture, the story is the pick — the market whose line best matches the story's central estimate, among allowed markets with positive calibrated edge — and it is measured on it honestly — hit rate against claimed confidence first, closing-line value second, return third.

## Current Status

Verified 8 Dec 2026.

| Area | Status |
|---|---|
| Daily board | Live — delivered daily at 06:00 WAT. 8 Dec: the board was withheld, then corrected with the same eight codes. |
| Morning scoring | Live — 7 scored days (1–7 Dec 2026) in the calibration record. |
| Calibration | Interim band map in force; 7 of 30 scored days. Live fit due at ~30 scored days (~30 Dec). Backtest-fitted interim calibration approved, lands after the backfill and model work. |
| Grading coverage | Gaps F-233–F-238 being closed through the closeout queue (F-235 and F-238 merged 8 Dec). |
| Live-vs-repo sync | F1, F2 and F3 live-synced and diff-verified 8 Dec. PRs #56 (F1) and #57 (F3) open, awaiting the merge decision. |
| Test suite | 3,328 tests (9 Dec, PR #83). |
| CI | Live — GitHub Actions runs the portable subset on push/PR to main. Tests that need VM-only fixtures (live pipeline files, daily run folders, scratch boards, run backups) skip when those fixtures are absent; the full 3,328-test suite runs locally on the dev VM. |
| Releases | None yet — v0.1.0 release notes are prepared, held until the closeout queue finishes merging. |

Open item (8 Dec): the corrected 8 Dec board's Telegram re-delivery.

## Star History

<a href="https://www.star-history.com/?repos=ArchibongHQ%2Fgoat-engine&type=timeline&legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=ArchibongHQ/goat-engine&type=timeline&theme=dark&legend=top-left" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=Archibong/goat-engine&type=timeline&legend=top-left" />
    <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=ArchibongHQ/goat-engine&type=timeline&legend=top-left" />
  </picture>
</a>

0 stars at time of writing (verified 8 Dec 2026). The repository was made public on 7 Dec 2026.

## What It Is

A daily agentic workflow that acquires every daily fixture, enriches it with cross-verified data, evaluates every market family, books slip codes, and delivers a standalone HTML board at 06:00 WAT (Africa/Lagos).

Governing objective — **story-first**: for each fixture, the story is the pick — the market whose line best matches the story's central estimate, among allowed markets with positive calibrated edge. Success is measured first by hit rate against claimed confidence (calibration), second by closing-line value, third by return; the combined score is reporting-only (LowVar weighs 0.00) and decides nothing.

## What This Is Not

- Not a web app, not a hosted service. No server, no login, no accounts.
- No money is ever staked. Booking = Bookie share-code generation only.
- Bookie Nigeria is the only fixture source; other sources enrich only.
- Not a multi-user or paid product. The multi-user layer is a separate codebase and a separate decision; nothing in this repo launches it.
- Not betting advice. Nothing here tells anyone to place a bet, and the pipeline itself never places one.

## Visual Workflow

```mermaid
flowchart TD
    A[Acquire — Bookie Nigeria inventory + live odds] --> B[Enrich — form, xG, H2H, Elo, corners, weather]
    B --> C[Analyse — v4 selector + story selector]
    C --> D[Engine self-check — re-derivation from raw data]
    D --> E[Build slips — ranked by combined score]
    E --> F{Suite + validator + checklist green?}
    F -->|Yes| G[Book — share codes only]
    F -->|No| H[WITHHELD page delivered, fix loop runs]
    G --> I[Report — standalone HTML board]
    I --> J[Deliver 06:00 WAT]
    H --> C
```

## How a Day Runs

All times WAT (Africa/Lagos).

- 22:00 — early pass: tomorrow's 00:00–06:00 fixtures, Overnight slip.
- 02:00 — main pipeline: acquire → enrich → analyse → Goal Verifier → slips → book → checklist → report → deliver 06:00.
- 12:00 — midday refresh: re-scrape odds, late team news, re-issue slips whose legs were withdrawn.
- Every 5 min — closing-odds sweep and Telegram poller (inbound only).
- 06:25 / 22:45 — WITHHELD watchers (fix loop for failed gates).
- Sundays — weekly review; football-charts dataset refresh.

On any failed gate, a WITHHELD page is delivered instead of the board, naming the failing checks and what was withheld. The fix loop re-runs the failing checks; if they clear before the delivery deadline, the real board goes out with a short correction note. The run is never silent.

## The Engine

GOAT Engine (Python): story-first selector + Kaunitz screen + engine self-check — every leg re-derived from raw data, missing input flagged never passed, swaps on re-derivation mismatch, never removes a leg. (Phase 5, 10 Dec 2026: the standalone Goal Verifier was folded into the engine; the advisory LLM check lands with Phase 6.)

### The selector

Each batch driver builds an independent-Poisson goals model: total-goals λ recovered from the book's de-vigged Over 2.5 price, blended with preview xG where available, split home/away against de-vigged 1X2, then final 1X2 blended 60% model / 40% book. Candidate markets are priced off the Poisson grid and the pick is the maximum calibrated edge. A story selector may break near-ties within 5 points.

### The whitelist

Only whitelisted market families can be selected. The 16 canonical family keys (plan rule 23):

`1x2`, `double_chance`, `draw_no_bet`, `asian_handicap`, `handicap_3way`, `totals`, `asian_totals`, `team_totals`, `btts`, `both_halves`, `halves`, `result_and_totals`, `goal_bounds`, `to_qualify`, `corners`, `cards_shots_fouls_offsides`.

Anytime Goalscorer has since joined the whitelist (booking gated on story coverage). Draw-or-BTTS is queued as the next addition (approved 5 Dec 2026). Every market family the book offers for a fixture must be evaluated when the data meets the sample rule — corners, bookings, shots, fouls and offsides as well as goals — and an evaluation that does not select is recorded with its reason, so a zero in any family is auditable instead of silent.

### The calibration band map

Confidence is agent judgement synthesised from the data under the plan's rules, not a fitted statistical model — until 30 scored days exist. The interim map (approved 1 Dec 2026, effective from the 2 Dec run) discounts stated confidence by the implied-probability band before slip ranking:

| Implied band | Discount to stated confidence |
|---|---|
| 0–10% (odds 10+) | −33 pts (model said 39.1%, actual 5.6%) |
| 10–20% | −23 pts (36.7% vs 13.6%) |
| 20–30% | −18 pts (40.4% vs 22.7%) |
| 30–40% | −15 pts (48.0% vs 32.7%) |
| 40–50% | −11 pts (56.0% vs 44.7%) |
| 50–60% | −11 pts (64.1% vs 53.0%) |
| 60–70% | −9 pts (72.0% vs 62.7%) |
| 70–80% | −12 pts (79.4% vs 67.4%) |

Corner picks get a further ~4-point discount. There is no longshot anchoring cap: a pick anchors a slip on its combined score and support, at whatever odds.

Honest limit: these bands come from the mechanical Poisson model, not from G.O.A.T.'s own live picks. They are the interim map only. They are replaced by a calibration fitted on the engine's own results once 30 scored days exist (~30 Dec 2026), with a backtest-fitted interim calibration landing first, after the backfill and model work.

### The slip model

Ten slips. Tier 1 (3 odds, Over 1.5 only), Tier 2 (100 odds), Tier 3 (1000 odds), Tier 4 (40-leg lottery ticket), Tier 5 (six slips including 20,000 odds, Defensible 10, Match result 10, Halves 10, Corners 10, Overnight). Supported legs only; slips book short, never pad. Bookie allows at most 50 legs per slip; the pipeline ceiling is 40. Big accas are labelled lottery tickets with real hit rates.

### Value and edge

The calibrated value edge — band-discounted confidence above the margin-removed implied probability — is the Edge component of the combined score. It is a ranking input, never a filter: a fixture is never skipped for lack of value. There is no odds ceiling or floor deciding a selection. Whether a fixture with no positive calibrated edge should be a No bet is undecided until the fitted calibration lands and is measured on fresh numbers.

### The Karpathy Loop

The engine improves by a weekly loop, not by hand-tuning. Every Sunday the loop reads the scored record, proposes changes, and tests each one on held-out data with log-loss first. Only changes that measurably improve on held-out data are kept. The Goal Verifier is the frozen judge and is never improved by the loop.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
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
    ENR --> AN[analyse_batch*.py]
    AN --> SC[Engine self-check]
    SC --> SL[Slip builder]
    SL --> BK[book_slips_api.py]
    BK --> RP[build_report.py]
    RP --> DL[HTML board + Telegram]
    subgraph Stores
        RF[Run folders]
        DB[(History DB — SQLite)]
        GM[Golden master — Git LFS]
    end
    AN --> RF
    GV --> DB
    BK --> RF
```

| Layer | Technology |
|---|---|
| Language | Python 3.12 — standard library plus `requests` 2.31.0 (the only dependency) |
| History | SQLite history database (168,946 fixtures, 2001–2024) |
| Scheduling | cron — definitions in `crons/`, bodies reference absolute paths |
| Tests | unittest suite (`files/tests/run_tests.py`), golden-master behaviour lock |
| Delivery | Standalone HTML board + Telegram bot |

There is no MCP server or agent skill hosted here — the engine is a scheduled workflow, not a skill host. Its runbook surface is `crons/` and `docs/plans/`.

## Repository Map

- `files/` — the engine and pipeline scripts (the runnable code). This is the live layout, kept deliberately: the scheduled jobs reference `files/` by absolute path.
- `files/tests/` — the regression suite (`run_tests.py`), including the golden-master behaviour lock (`tests/test_golden_master_e7.py`).
- `files/golden_master/` — frozen corpus + manifests. The 176 MB `corpus/inputs/events.json` is stored via Git LFS (see below).
- `crons/` — the scheduled-job definitions (daily / hourly / minutely / weekly / runonce) that drive the pipeline. Bodies reference absolute VM paths; they are templates, not a portable install.
- `docs/plans/` — the plan docs (single copy of the daily-oracle-plan set).
- `docs/rescue-notes-2026-12-06.md` — how the §3.1 script rescue was done.
- `skills/` — skill definitions the workflow's own agents run on.
- `.env.example` — the full variable list; the real `.env` is never committed. Code reads it only through `files/goat_env.py`.
- `requirements.txt` — the single dependency: `requests==2.31.0`.

### Golden master and Git LFS

The golden-master suite needs `files/golden_master/corpus/inputs/events.json` (176 MB, over GitHub's 100 MB per-file limit), so it is stored with Git LFS:

```bash
git lfs install
git lfs pull   # after cloning, fetches the 176 MB fixture
python3 files/tests/run_tests.py
```

Without the fixture, `tests/test_golden_master_e7.py` fails its manifest check — that is by design (the master pins byte-for-byte reproduction), not a broken checkout. The rest of the suite runs without it.

## Quick start (fork)

This is a scheduled workflow, not an app you install. To run your own
copy, fork this repo and set it up on a VPS — not shared hosting (the
pipeline needs Python scripts, real cron jobs, a persistent filesystem,
and outbound API calls with custom headers).

Start from a versioned Release, not from a moving `main`:
https://github.com/ArchibongHQ/goat-engine/releases — pick the latest
tag and fork from that commit.

What you need: a VPS running Ubuntu 22.04+ with at least 2 vCPU, 4 GB
RAM and 50 GB disk; Python 3.12; git (with Git LFS), curl, cron;
outbound HTTPS, gismo, BetExplorer, OddsPapi and Telegram;
timezone Africa/Lagos.

1. Fork the repo on GitHub, then clone your fork.
2. Fetch the golden-master fixture (176 MB, Git LFS):
   `git lfs install && git lfs pull`
3. Set up Python: `pip install -r requirements.txt` (the pipeline is
   standard library plus `requests`).
4. Copy `.env.example` to `.env` and fill in your own values — your own
   Telegram bot token and chat id (create the bot via @BotFather), your
   own OddsPapi, The Odds API, football-data, API-Football, Kaggle,
   OpenWeather and Apify credentials, and your own mail/Slack details.
   Never commit your `.env`..
   One bot, one poller, one machine — a second poller returns HTTP 409
   and kills inbound delivery.
5. Install the schedule from `crons/` with `crontab`. The files in
   `crons/` are templates: copy the bodies, don't paraphrase them (the
   gates are part of the crons), and edit the absolute paths to match
   your machine.
6. Dry run first, with no booking. The full suite must be green
   (`python3 files/tests/run_tests.py`) before any run books anything.
   Keep at least 500 MB free in `/tmp` — a full `/tmp` looks like a
   gate failure.
7. Run your first live board by hand, then leave the crons to run.

Booking notes for a forker: use a browser User-Agent; curl with
retries; the E3 booking POST is not idempotent — retry only on curl
exit 6/7, max 3 attempts; journal every code; verify by share-code
read-back. Never place a bet, never call the E3 POST outside the
pipeline's gates, never `--force` a booking journal, and never silently
skip a failed step.

Full setup guide: `docs/plans/goat-github-hosting-plan-2026-12-02.md` §6.

## Development Commands

All commands run from the repo root. The full suite must be green before any run books anything.

```bash
pip install -r requirements.txt          # the only dependency: requests==2.31.0
python3 files/tests/run_tests.py         # full regression suite; exit non-zero on any failure
python3 files/verify_board.py --events <events.json> --enrichment <enrichment.json> --slips all --out report.json
                                         # independent re-derivation verifier (Goal Verifier)
python3 files/book_slips_api.py --dry-run --run-dir <run-folder>
                                         # booker dry-run: resolves every leg, never POSTs
python3 files/midday_value_gate.py --run-dir <run-folder>
                                         # midday value gate (re-price + re-issue)
git lfs install && git lfs pull           # fetch the 176 MB golden-master fixture
```

## Standard Procedure

Every change — code, docs, or fix — follows the same path:

1. Branch off `main`. Never commit directly to `main`. Branch names are descriptive: `feat/...`, `fix/...`, `docs/...`.
2. Small, atomic commits, one logical unit each, in Conventional Commits form (`feat: ...`, `fix: ...`, `docs: ...`, `test: ...`). Commits are signed.
3. Open a pull request against `main` with a brief summary of what was built and why that approach, plus `Closes #n` so merging closes the linked issue.
4. Update the README as you go, not just at the end.
5. Merging is the maintainer's decision. Never merge on a partial check, and never bypass a failing gate.

Findings lifecycle: a defect is filed as a finding (`F-NNN`), fixed on its own branch, and verified separately. A fix never marks itself verified — verification is a second pass by a different check (targeted tests, a re-run of the audit method, or a live diff), and the record names the evidence.

## Configuration and Privacy

Where the pipeline keeps its data:

- Run folders — one dated folder per day under the pipeline's daily-runs directory (e.g. `2026-12-08/`), holding that day's fixtures, verdicts, slips, codes, checklist and report. A delivered run folder is never modified.
- History database — SQLite (`goat_history.db`), holding the fixture and odds history plus the calibration record. It is read by the weekly improvement loop and the scoring pipeline; the daily run never rewrites history.
- `.env` — credentials live in `.env` (copied from `.env.example`), read only through `files/goat_env.py`, never committed, never pasted in chat, files, logs or code.

What never leaves the machine: run folders, the history database and `.env` stay on the machine that runs the pipeline. The only thing that leaves is the board itself, delivered to the maintainer's own chat and Telegram.

## Product Principles

### Rules that must never be broken

- SRL (simulated) fixtures are NEVER acquired, analysed or booked.
- No Under-direction selections, ever (pivot to Asian Handicap instead).
- Every fixture gets a selection; the value gate ranks, it never filters.
- Bookie allows at most 50 legs per slip; the pipeline ceiling is 40.
- Booking codes only — never place a bet, never stake money, never log in.
- Unavailable data is recorded as "Not publicly available", never invented.

## Contributing

Contributions follow the Standard Procedure above: branch, atomic signed commits, PR with `Closes #n`. The most useful contributions are findings with evidence — a failing case with the fixture, the market and the numbers — filed as `F-NNN` so the fix can be verified against it. Data corrections (a wrong rate, a stale source) are welcome with the same bar: the correction, its source, and the check that proves it.

## Roadmap

Sequencing verified 8 Dec 2026 (fix plan, Week 1 Phase C done except the merges).

- **Done — Week 1 (F1, F2, F3):** story-selector value fix, midday gate + booker landing, pricing verification. Implemented, live-synced and diff-verified 8 Dec. PRs #56 (F1) and #57 (F3) open, awaiting the merge decision; F2 has no PR (its repo half was already on main). Midday cron wired.
- **Next — Week 2:** F4 (backfill database into daily analysis), F5 (sharp price and CLV in selection), F11 (grading gaps F-233–F-238), F12 (xG fetcher into the live pipeline), F13 (lineup / team-news acquisition for the pre-kickoff re-price).
- **Then — Weeks 3–4:** F6 (independent λ + Experiment B), F7-interim (backtest-fitted calibration, after the F4/F6 machinery), F7 (live fitted calibration, ~30 Dec), F8 (power de-vig shadow trial), F9 (draw rule + market-coherence check), F10 (catch-up: Opp-1/Opp-2 slip opportunities, whitelist-18, team dossier, C1 model work).
- **Also:** v0.1.0 release (notes prepared; publishes after the closeout queue finishes merging), end-to-end dry run with zero hand patches, CI (not live yet).
- **Decision point:** whether a fixture with no positive calibrated edge should be a No bet — decided after F7 lands, on fresh numbers.

## Legal & Privacy

The code is dual-licensed (see Licence below). Data from a Nigerian bookmaker, Sportradar, BetExplorer, OddsPapi and football-data.co.uk is used to analyse fixtures; it is not republished. This is an analysis tool, not betting advice: nothing in this repo tells anyone to place a bet, and the pipeline itself never places one.

## Licence

Dual-licensed. The code is available under the GNU Affero General Public License v3.0 (see [LICENSE](LICENSE)) — use it, change it, share it, but share your changes back under the same terms, including when you run it as a service over a network. That network clause is the point of the AGPL: if you run a modified engine as a service, the people using it over the network are entitled to your source under the same terms.

If you want to use it without the share-back obligations — for example, to keep your changes private, or to run it as a service without disclosing your source — a commercial licence is available (see [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md)). You use one licence at a time for the same use: AGPL or commercial, not both. The commercial paths:

- **Commercial Indie — $500 per year, per project.** For organisations with annual gross revenue under $100,000. Keep your changes private. No revenue reporting.
- **Commercial Scale — $10,000 per year, flat, per organisation.** For organisations with annual gross revenue of $100,000 or more. Keep your changes private. No revenue reporting, no per-core or per-server metering.
- **Revenue-share alternative — 10% of gross revenue above $10,000 a year, paid quarterly.** A buyer may elect this instead of the flat fee — pay as you earn rather than up front.

Each commercial licence lasts one year from acceptance and renews automatically unless either side ends it with 30 days' notice. If payment is more than 60 days late, the licence ends and the AGPL terms apply to any further use. To buy, contact the licensor — Peter Archibong (ArchibongHQ) — through GitHub.

Copyright (c) 2026 Peter Archibong (ArchibongHQ).

## Maintainer Note

This engine is a work in progress, and the honesty record above is the point: a board that says what it does not know is worth more than one that pretends. If you fork it, run it, or find a case where it is wrong, file the finding with the evidence — the fixture, the market, the numbers — and the fix will be verified against it. That is how this gets better: one scored day at a time.
