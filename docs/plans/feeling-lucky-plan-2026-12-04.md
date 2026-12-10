# Feeling Lucky — daily acca slip plan (for Peter's approval)

**Date:** 4 Dec 2026
**Owner:** the main agent
**Status:** Plan — awaiting Peter's approval. Nothing is built or scheduled yet.

## 1. What it is

Every day, after the two boards are delivered (the daily report and the
all-fixtures file), a coding agent builds one extra acca slip — **"Feeling Lucky"** —
from only the fixtures with a clear, impressive edge, and books it. The code
goes to Peter **separately on WhatsApp**, with a data-backed rationale for
each selection on the slip. It is not part of the 10-slip board and it is not
sent to the main chat or Telegram.

## 2. When it runs

A new daily cron, **06:30 WAT** (after the 06:00 board delivery), goal-owned
under the daily pipeline goal. It runs only if both boards for the day are
delivered — the guard checks that the run folder holds the day's `report.html`,
the day's `all_fixtures_YYYY-MM-DD.html`, and `codes.json`, and that
`verdicts.json` is the final merged board (date = today, run = main). If the
boards were not delivered (as on 4 Dec, when the 06:00 delivery failed), the
job skips, logs the skip, and books nothing. It never builds from a
provisional or early-pass board.

## 3. Selection — the parameters (designed by the main agent)

A fixture qualifies only if **all** of these hold:

1. **Supported only.** Goal Verifier SUPPORTED (strongly), with no strong
   disagreement — the same supported-only rule as the board's slips.
2. **Clear impressive edge.** Calibrated edge **≥ +8**. (Raw edge is not
   used — the calibrated edge is the honest one after the band discount.)
3. **High confidence.** Band-discounted confidence **≥ 70**.
4. **Strong overall.** Combined score **≥ 60**.
5. **No Under markets.** Rule 17 already forbids them in the engine; the
   slip takes the board's selection for the fixture, which is never an Under.
6. **Not kicked off.** Kickoff must be more than 10 minutes after booking
   time, re-checked at build time (the board is built at ~04:15; by 06:30
   the early fixtures have gone).
7. **Not SRL.** SRL fixtures are never acquired or analysed, so they can
   never appear.

One pick per fixture — the board's selection for that fixture. Legs are
ranked by calibrated edge (descending), then confidence, then combined
score. **Up to 50 legs (the site maximum), never a quota:** however many
qualify is how many are booked. If more than 50 qualify, the top 50 by edge
are taken. If **zero** qualify, no slip is booked and Peter still hears —
the WhatsApp message says "No Feeling Lucky slip today — no fixture met the
thresholds" (so silence never means a missed slip).

**Why these thresholds:** edge ≥ +8 is the "impressive" bar (the board's
ordinary picks cluster well below it); confidence ≥ 70 and combined ≥ 60
keep the slip to picks the analysis is genuinely sure about, not just
long-priced ones. The expected yield is unknown until the first run — a coding agent
reports how many qualified on day one, and the thresholds are tunable:
Peter can move them, and the Loop can tune them later as a slip-compilation
experiment (they are compilation parameters, not structure).

**Deliberate exception:** the pipeline's ceiling is 40 legs per slip. Feeling
Lucky is explicitly **50 max** (Peter's instruction) — the only slip allowed
to the site cap. 50 is a maximum, never a target.

## 4. Booking

Same route and rules as the main slips, in its own files:

- A dedicated builder reads the delivered `verdicts.json` and writes
  `feeling_lucky.json` (the slip: legs, odds, code) in the run folder.
- Booking uses the same E3 share-code route as the main slips (`book_slips_api.py`), with
  its own journal `feeling_lucky_journal.json` (so a re-run never mints a
  duplicate code) and its own code file `feeling_lucky_code.json`.
- At booking time each leg is re-verified: if its market no longer exists
  on Bookie, or its kickoff is inside 10 minutes, the leg is dropped
  and the slip books short — the WhatsApp message notes the drop.
- Booked at whatever odds the market shows. **Codes only — never a bet,
  never stake money, never a login unless a code absolutely requires it**
  (same as every other slip).
- Booking failure (e.g. the 19411 rate limit): one paced retry after the
  limit lifts. If it still fails, Peter is told on WhatsApp — no silent
  failure, no silent skip.

## 5. Delivery — WhatsApp only, with the rationale

The code and the rationale go **separately on WhatsApp** (the side chat,
via a scheduled job, the same route as the midday refresh). Nothing goes to
the main chat or Telegram.

The message carries, for **each** leg: the fixture, the market, the odds,
the calibrated edge, the confidence, and a one-line data-backed reason (from
the verdict's rationale — the trend, pattern, or expected event the pick
rests on). At ~150 characters per leg, even a 50-leg slip is ~7,500
characters, well within a WhatsApp message. The full rationale per leg (the
verdict's complete rationale plus the supporting stats) is saved in the run
folder in `feeling_lucky.json`, and the message notes that.

If zero legs qualify, the WhatsApp message says so (see §3). If a leg was
dropped at booking, the message says which and why.

## 6. Files (per day, in the run folder)

- `feeling_lucky.json` — the slip (legs, odds, code, per-leg rationale).
- `feeling_lucky_code.json` — the booking code.
- `feeling_lucky_journal.json` — the booking journal (duplicate guard).
- `feeling_lucky_message.txt` — the exact WhatsApp message text, for the
  record.

## 7. What it does NOT change

- The 10-slip board, its structure, its caps, and its delivery are
  untouched. Feeling Lucky is an 11th, separate slip.
- The pipeline cron, the verifier, the calibration, and the Loop are
  untouched. The thresholds are compilation parameters the Loop may tune
  later; the slip structure is not.
- No new credential, no new data source, no new account. Booking is on
  Nigeria Bookie, as always.

## 8. Report file rename (Peter's instruction, 4 Dec)

The daily report file is delivered as **"G.O.A.T. Punter Report - Weekday - D-M-YYYY"** — for
example, today's file is delivered as `G.O.A.T. Punter Report - Friday - 4-12-2026.html` with the
display title "G.O.A.T. Punter Report - Friday - 4/12/2026". (Slashes cannot appear in a filename,
so the file uses dashes; the title as Peter sees it uses slashes.) The
internal working file stays `report.html`, so the pipeline cron's guard,
the checklist, the validator, and the delivery ledger keep working
unchanged — only the name on delivery changes. This applies from today's
board onward.

## 9. Approval needed

1. The Feeling Lucky slip as designed above (selection thresholds, 50 max,
   WhatsApp-only delivery with per-leg rationale).
2. The 06:30 WAT daily cron (goal-owned, guarded on both boards delivered).
3. The report rename in §8 (already applied to today's delivery by
   instruction to the build agent; the ongoing rule is recorded here).

After approval: a coding agent builds the builder + booking + WhatsApp delivery,
tests it on today's delivered board (dry-run first, then a live booking
only if legs qualify), and creates the cron. First Feeling Lucky slip lands
the morning after approval (or the same morning if the boards are already
delivered and legs qualify).
