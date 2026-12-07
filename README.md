# G.O.A.T. — Game Outcome Analysis Technology

Maintained by Peter Archibong (ArchibongHQ).

## What this is

A daily agentic workflow that acquires every daily fixture,
enriches it with cross-verified data, evaluates
every market family, books slip codes, and delivers a standalone HTML board
at 06:00 WAT (Africa/Lagos).

Governing objective — **accuracy first**: produce the most accurate
possible assessment of every fixture and select, for each fixture, the
market most likely to win at honest odds. Success is measured first by hit
rate against claimed confidence (calibration), second by closing-line
value; expected value is a ranking input, never a filter.

## What this is not

- Not a web app, not a hosted service. No server, no login, no accounts.
- No money is ever staked. Booking = Bookie share-code generation only.
- Bookie Nigeria is the only fixture source; other sources enrich only.
- Not a multi-user or paid product. The multi-user layer is a separate
  codebase and a separate decision; nothing in this repo launches it.

## How a day runs (all times WAT)

- 22:00 — early pass: tomorrow's 00:00–06:00 fixtures, Overnight slip.
- 02:00 — main pipeline: acquire → enrich → analyse → Goal Verifier →
  slips → book → checklist → report → deliver 06:00.
- 12:00 — midday refresh: re-scrape odds, late team news, re-issue slips
  whose legs were withdrawn.
- Every 5 min — closing-odds sweep and Telegram poller (inbound only).
- 06:25 / 22:45 — WITHHELD watchers (fix loop for failed gates).
- Sundays — weekly review; football-charts dataset refresh.

## The engine

GOAT Neural Engine (Python): v4 selector + story selector + Kaunitz
screen + Goal Verifier (second-engine agreement + evidence audit on every
leg; it can swap a market on strong disagreement, never removes a leg).
10-slip structure: Tier 1 (3 odds, Over 1.5 only), Tier 2 (100 odds),
Tier 3 (1000 odds), Tier 4 (40-leg lottery ticket), Tier 5 (six slips
including 20,000 odds, Defensible 10, Match result 10, Halves 10,
Corners 10, Overnight). Supported legs only; slips book short, never pad.

## Rules that must never be broken

- SRL (simulated) fixtures are NEVER acquired, analysed or booked.
- No Under-direction selections, ever (pivot to Asian Handicap instead).
- Every fixture gets a selection; the value gate ranks, it never filters.
- Bookie allows at most 50 legs per slip; the pipeline ceiling is 40.
- Booking codes only — never place a bet, never stake money, never log in.

## Layout

- `files/` — the engine and pipeline scripts (the runnable code). This is
  the live layout, kept deliberately: the scheduled jobs reference
  `files/` by absolute path.
- `files/tests/` — the regression suite (`run_tests.py`), including the
  golden-master behaviour lock (`tests/test_golden_master_e7.py`).
- `files/golden_master/` — frozen corpus + manifests. The 176 MB
  `corpus/inputs/events.json` is stored via Git LFS (see below).
- `crons/` — the scheduled-job definitions (daily / hourly / minutely /
  weekly / runonce) that drive the pipeline. Bodies reference absolute
  VM paths; they are templates, not a portable install.
- `docs/plans/` — the plan docs (single copy of the daily-oracle-plan set).
- `docs/rescue-notes-2026-12-06.md` — how the §3.1 script rescue was done.
- `.env.example` — the full variable list; the real `.env` is never
  committed. Code reads it only through `files/goat_env.py`.

## Quick start (fork)

See `docs/plans/goat-github-hosting-plan-2026-12-02.md` §6 (fork setup
guide): a VPS, not shared hosting; Python 3.12; `.env` from
`.env.example` with your own values; your own Telegram bot via
@BotFather; install the schedule from `crons/`; dry run with no booking
first. The full suite must be green before any run books anything.

## Golden master and Git LFS

The golden-master suite needs `files/golden_master/corpus/inputs/events.json`
(176 MB, over GitHub's 100 MB per-file limit), so it is stored with Git LFS:

```bash
git lfs install
git lfs pull   # after cloning, fetches the 176 MB fixture
python3 files/tests/run_tests.py
```

Without the fixture, `tests/test_golden_master_e7.py` fails its manifest
check — that is by design (the master pins byte-for-byte reproduction),
not a broken checkout. The rest of the suite runs without it.

## Status / honesty

Confidence is agent judgement synthesised from the data under the plan's
rules, not a fitted statistical model, until 30 scored days exist. Big
accas are labelled lottery tickets with real hit rates. Unavailable data
is recorded as "Not publicly available", never invented.

## Licence

Dual-licensed. The code is available under the GNU Affero General Public
License v3.0 (see LICENSE) — use it, change it, share it, but share your
changes back under the same terms, including when you run it as a service.
If you want to use it without the share-back obligations, a commercial
licence is available (see COMMERCIAL-LICENSE.md): Indie $500/year per
project (revenue under $100,000), Scale $10,000/year flat per
organisation (revenue $100,000 or more), or a 10%-of-revenue-above-$10,000
revenue-share alternative paid quarterly.
Copyright (c) 2026 Peter Archibong (ArchibongHQ).
