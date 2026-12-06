# G.O.A.T. Nightly Scorecard — Plan for Approval

**Date:** 5 Dec 2026
**Status:** Plan for Peter's approval — nothing built yet
**The ask:** approve the name, the board, and the 23:59 daily run

---

## 1. The name

**G.O.A.T. Nightly Scorecard.**

It is the third daily board. The morning board picks the day's bets. The fixtures file lists every fixture. The Nightly Scorecard grades the day — what won, what lost, and what the day teaches.

File name: `G.O.A.T. Nightly Scorecard - <Weekday> - D-M-YYYY.html`
Internal file: `scorecard.html`, next to `report.html` in the day's run folder.

---

## 2. What it is, in one paragraph

Every night at 23:59 WAT, G.O.A.T. fetches the day's final scores, grades every pick it made that morning, and publishes one HTML board. The board shows every slip with its won and lost legs, every fixture with its market and its hit or loss, and an analysis of the day: which markets won and lost, which leagues did well and badly, senior teams against youth and reserve teams, and whether the confidence numbers told the truth. Anything still playing at 23:59 is marked pending, never guessed.

---

## 3. Which day it covers

Fixtures that kicked off between 00:00 and 23:59 WAT on that date. That includes the overnight early-pass fixtures (00:00–06:00) — they settle during the day, so they belong to that day's scorecard. Fixtures kicking off after midnight belong to the next day.

## 4. The honest limit of 23:59

Some matches will not be finished at 23:59 — late evening kickoffs, mostly from the Americas. Those legs are listed as **PENDING**, with their kickoff time and the note "settles in the morning scoring". Hit rate and profit are counted on settled legs only. Pending legs count as neither a win nor a loss.

Why 23:59 and not later: the pipeline now starts at 02:00 and the prep runs at 22:00. A compile at 23:59 sits cleanly between them — no clash with either job. Waiting until every match finishes (around 02:00) would collide with the main run.

The morning scoring run is the final word. It settles the pending legs. The night board is the day's first score; the morning scoring finishes it. The rolling tables (section 9) use final morning numbers only, so they never wobble.

---

## 5. What the board shows, in order

### S1. The day at a glance (headline box)
- Fixtures settled, legs won / lost / push / pending.
- Day hit rate and day profit, in units.
- Best slip and worst slip of the day, one line each.

### S2. Slip scoreboard (the table Peter asked for)
One row per slip, all 11: Overnight, 3 odds, 100 odds, 1000 odds, Lottery ticket, Best legs combined, Defensible 10, Match result 10, Halves 10, Corners 10, Asian Handicaps, plus Feeling Lucky.
Each row: slip code, legs, legs won, legs lost, pushes, pending, slip status (**WON / LOST / PENDING**), slip odds, notional return.
- A slip is WON only when every settled leg won. One lost leg loses the slip — that is how an acca works.
- Feeling Lucky: its legs and status are listed, but its code is never printed in the main-chat or Telegram copies. The WhatsApp copy carries the code. Its code cell in the other copies reads "WhatsApp only".
- Profit is notional: 1 unit per slip, no money staked. A won slip returns its odds; a lost slip returns nothing. This matches how the morning scoring already reports profit.

### S3. Every fixture, with its market and its result
Every fixture from the day, in kickoff order, with: teams, league, kickoff time, selected market, odds taken, closing odds and closing-line value, final score, and grade.
- Grades: **WIN / LOSS / PUSH** (stake back, e.g. a drawn DNB or a pushed handicap) / **HALF-WIN / HALF-LOSS** (quarter-ball handicaps) / **PENDING** (not finished) / **VOID** (cancelled or abandoned).
- Fixtures with no bet are listed with their reason, same as the morning board.
- Fixtures that never got a verdict at all are listed in a separate short "no verdict" box, so gaps stay visible instead of vanishing.

### S4. Market families — which markets won and lost
One row per family that was picked: legs, won, lost, hit rate, profit, average closing-line value. Ranked best to worst. This is the direct answer to "which markets won and lost".

### S5. Leagues — which leagues did well and badly
One row per league: legs, won, lost, hit rate, profit. Ranked best to worst. A league needs at least 3 legs to be ranked; leagues with fewer sit in a "too few legs to judge" group, so one lucky leg cannot top the table.

### S6. Senior vs junior
Three rows: senior first teams, youth and reserve teams, women's teams. Legs, won, lost, hit rate, profit each. This uses the tags the pipeline already carries (the fixtures file already orders junior, youth and women last).

### S7. Confidence check — did the confidence numbers tell the truth?
One row per confidence band (the same bands the calibration uses): legs picked, claimed confidence, actual hit rate, and the gap. This is the honesty table the whole system is judged by. A band that claims 80% and hits 60% is named, plainly.

### S8. Closing-line value — did the picks beat the market?
Day mean closing-line value, share of legs that beat the closing price, best and worst single legs. Closing-line value is the skill measure: beating the close means the price was good even when the bet lost.

### S9. What the day teaches + rolling tables
- Two or three plain lines: what worked, what did not, and what to watch. Observations only — nothing changes the engine by itself. These lines feed the Sunday weekly review and the Loop's learning, they never auto-tune anything.
- Rolling 7-day and 30-day tables: hit rate, profit, closing-line value. The current day's row is marked "partial" until the morning scoring settles it.

### S10. Pending and what's next
The unfinished matches, when they settle, and the note that the morning scoring is the final word.

---

## 6. How it is built — reuse, don't rebuild

About 70% already exists. The build adds the board, three small new splits, and the nightly run. No second scorer, no second results fetcher.

| Piece | Status |
|---|---|
| Results fetch (`results_fetch.py`) — final scores from gismo, BetExplorer as second source | EXISTS — 4 Dec fetched 221 of 229 results |
| Scorer (`scoring.py` + `grading.py`) — grades every pick W/V/P/U/L, flat 1 unit, closing-line value, splits by market family, odds band, direction, thin-data, pivot, per-slip ROI | EXISTS — 4 Dec `scores.json` already holds summary, slips, picks, slip_legs |
| League split | NEW — small addition to the scorer |
| Senior vs junior split | NEW — small addition to the scorer |
| Confidence-band table | NEW — small addition to the scorer |
| Rolling 7-day / 30-day reader | NEW — reads past days' final `scores.json` files |
| Board builder (`build_scorecard.py`) | NEW — same design as the morning report, so the three boards look like one family |
| Nightly run, 23:59 WAT | NEW cron: `daily-oracle-nightly-scorecard` |
| Delivery | Same three channels as the morning board (below) |

One scorer, two reads: the 23:59 run scores the day partially, the morning run scores it finally. There is never a second version of the truth.

**Guard:** if no verdicts exist for the day (no morning board, no early pass), the run delivers an honest one-line note — "nothing to score today" — instead of failing silently or inventing a board. If only the early pass exists, it scores that and says so.

## 7. Delivery

Same three channels as the morning board:
- **Main chat:** the HTML file, same as the morning report.
- **Telegram:** the file as a document, with its own ledger (`telegram_nightly_ledger.json`). The document sender hardcodes the report ledger, so the scorecard needs its own — same pattern as the fixtures ledger.
- **WhatsApp:** via a runonce cron to the WhatsApp side chat, same as the morning board. The WhatsApp copy is the only one that prints the Feeling Lucky code.

Target: compiled 23:59, delivered by about 00:00–00:15 WAT.

## 8. What it does NOT do

- No new picks, no re-booking, no changing the morning board.
- No money staked — profit is notional, 1 unit per slip, for measuring only.
- No automatic engine changes. The "what the day teaches" lines are observations for the weekly review and the Loop. Any change still goes through the normal approval path.
- It never guesses a pending result, and it never hides a losing family, league, or band to make the day look better.

## 9. Build steps and checks (for the builder)

1. Add the three scorer splits (league, senior vs junior, confidence bands) to `scoring.py`, with tests.
2. Add the rolling reader (7-day / 30-day, final morning numbers only).
3. Build `build_scorecard.py` in the morning report's design; render from a day's `scores.json`.
4. Proof: re-render 4 Dec from its existing `scores.json` and check every number on the board against the file, leg for leg. The 4 Dec known numbers: 200 graded legs, 161 won, 38 lost, 1 push, hit rate 80.9%, profit −8.48 units, ROI −4.24%.
5. Add the 23:59 cron and the delivery (Telegram ledger + WhatsApp runonce).
6. First live run: tonight's board, checked against the morning scoring the next day. Any mismatch between the night board's settled legs and the morning scoring is a defect, not a rounding difference.

## 10. Decisions for Peter

1. **Name:** G.O.A.T. Nightly Scorecard. (Alternatives if he dislikes it: G.O.A.T. Results Board, G.O.A.T. Settled Board.)
2. **23:59 compile with pending legs** — instead of waiting until all matches finish. Recommended: yes, for the timing reason in section 4.
3. **Delivery on the same three channels** as the morning board. Recommended: yes.
4. **Feeling Lucky code stays WhatsApp-only** in the scoreboard. Recommended: yes.

Approval of this plan authorises the build in section 9. Nothing lands until the 4 Dec re-render proof (step 4) passes.
