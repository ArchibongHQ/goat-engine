# Servy safety A: slices 1 to 4, live

Date: 20 Dec 2026, WAT. This is live wiring on top of the
Servy safety B sequencer. Nothing here runs as a trial copy
beside the real path. Owner decisions D1A to D34A with D13B,
locked 19 Dec 2026 21:13 WAT.

## What each slice does

Slice 1, files/scoring_caller.py. Scores one named WAT date
through the existing morning scoring entrypoint. A wrong
date, a corrupt board manifest or a failed run writes no
artifact. The artifact names the date, the sample dates
and closing coverage. Coverage below 0.90 sets the alarm
flag and exits 2. No picks means coverage unknown and the
alarm fires, never a silent full score. Pick identity is
exact market name plus specifier plus outcome. A fetched
source row with no consumer and no diagnostics tag fails
the data ledger check and names the source.

Slice 2, files/fair_price_arm.py. Live scored arm, published
nightly. It logs live, model, blend and fair price
probabilities, fair price taken from fair odds, and
prints Brier and log loss per arm with sample dates and
the pending count. Input rows are never mutated, so no
live pick can move. The report makes no claim about the
numbers.

Slice 3, files/coverage_manifest.py. Source rows with
rows fetched, fixtures covered, fetched time in WAT and
status ok, stale or dead. Percent is covered fixtures
divided by total fixtures, exact, and validation
recomputes it. The header line names dead and stale
sources. A dead source exits 2. This manifest is a
different file from the gate module manifest and stays
different.

Slice 4, files/heartbeat_arrival.py and
files/alert_dedupe.py. Sent means received and hash
matched. Verdicts are delivered, withheld or missing. A
hash mismatch is withheld. A missing board claims the one
rerun through the worker sequencer rerun guard and exits
3, so the caller reruns the pipeline once under the run
lock, then checks arrival again. A second missing verdict
alerts once for the day, with a healed note when it
clears. An alert counts as sent only on a recorded
receipt. Stores are append only with a hash chain. A
corrupt store is a named fault, never a fresh start.

## Live wiring

- The morning scoring cron runs the scoring caller with
  yesterday's WAT date and run folder. The date guard is
  the live path, not an extra check beside it.
- The nightly scorecard cron publishes the fair price arm
  report to fair_price_arm_nightly.json in the run folder.
- The daily pipeline cron builds coverage_manifest.json
  before delivery and puts the header line in the delivery
  message and the board header area.
- The daily pipeline cron checks heartbeat arrival after
  delivery with the worker sequencer state dir, so the
  rerun once claim and the run lock are one mechanism.
- Alert delivery rides the same board channels. This code
  decides send or suppress and records the receipt. It
  holds no secret. Secret values stay in the Secure Vault
  and registered connectors. Names only, never values.
- Cron bodies reach the live jobs through the saved cron
  sync, body only, with the enabled state preserved.

## Held items stay held

No spend, no paid data, no stakes, no public board, no
claim about the numbers, no Under selection, no odds
floors, no consensus pick input, no AI Mode record.
Nothing here fetches a new source, so no licence letter
is needed for these slices. Sources arrive through the
existing lawful routes or not at all. On a sign-in page
that asks for a one time code, pause and ask the owner
to provide it.

## Proof

Seeded drill tests in files/tests/test_v2_phase1_safety_a.py
and files/tests/test_servy_safety_a_live.py cover the bars:
wrong date refused, closing alarm below the bar, unread
ledger row named, dead source named with percent matching
fixtures, stale header shown, missing board rerun claimed
once with no duplicate, one alert per day, healed note
once, corrupt store named, hash mismatch withheld, live
arm rows marked live and published nightly. The exact
head gate on the merged head is the merge proof. Affected
tests only are a named limit, never the whole proof.
