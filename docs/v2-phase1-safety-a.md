# GOAT v2 Phase 1 safety A: slices 1 to 4

Date: 19 Dec 2026, WAT. Branch feat/v2-phase1-safety-a off
main ab5c8f19. Built only. Not merged, not live, not
delivered, not proven at the live head. Merges stay gated
on Phase 0 live proof. Owner decisions D1A to D34A with
D13B, locked 19 Dec 2026 21:13 WAT.

## What each slice does

Slice 1, files/scoring_caller.py. Scores one named date
through the existing morning scoring entrypoint. A wrong
date, a corrupt board manifest or a failed run writes no
artifact. The artifact names the date, the sample dates
and closing coverage. Coverage below 0.90 sets the alarm
flag (D27A). No picks means coverage unknown and the
alarm fires, never a silent full score. Pick identity is
exact market name plus specifier plus outcome. A fetched
source row with no consumer and no diagnostics tag fails
the data ledger check and names the source.

Slice 2, files/fair_price_arm.py. Shadow scored arm only
(D15A). It logs live, model, blend and fair price
probabilities, fair price taken from fair odds, and
prints nightly Brier and log loss per arm with sample
dates and the pending count. Input rows are never
mutated, so no live pick can move. The report makes no
claim about the numbers. Promotion stays a later phase.

Slice 3, files/coverage_manifest.py. Source rows with
rows fetched, fixtures covered, fetched time in WAT and
status ok, stale or dead. Percent is covered fixtures
divided by total fixtures, exact, and validation
recomputes it. The header line names dead and stale
sources. This manifest is a different file from the gate
module manifest and stays different.

Slice 4, files/heartbeat_arrival.py and
files/alert_dedupe.py. Sent means received and hash
matched. Verdicts are delivered, withheld or missing. A
hash mismatch is withheld. A missing board reruns once
under a duplicate lock (D34A), then alerts once for the
day with a healed note when it clears (D17A). An alert
counts as sent only on a recorded receipt. Stores are
append only with a hash chain (D30A). A corrupt store is
a named fault, never a fresh start.

## Wiring owed after Phase 0, named plainly

- Cron bodies point at the scoring caller and the
  heartbeat check. The pipeline cron bodies belong to
  Phase 0 slice A, so this branch does not edit them.
- The heartbeat rerun callable is the worker sequencer
  entrypoint from slice 8. Until that lands, callers
  inject the rerun and the CLI refuses to rerun alone.
- The coverage header line joins the board header after
  Phase 0 slice B merges. This branch only renders it.
- Gate module manifest and qa.toml entries are
  coordinator owned. This branch edits neither.
- Config keys for D15A, D17A, D27A, D30A and D34A join
  the versioned gate config with the coordinator. The
  values live as named constants here until then:
  closing alarm below 0.90, rerun once, one alert per
  problem per day, append hash, fair price scored arm
  published nightly.
- Alert delivery rides the same board channels (D17A).
  This branch decides send or suppress and records the
  receipt. It sends nothing itself and holds no secret.
  Secret values stay in the Secure Vault and registered
  connectors. Names only, never values.

## Held items stay held

No spend, no paid data, no stakes, no public board, no
claim about the numbers, no Under selection, no odds
floors, no consensus pick input, no AI Mode record.
Nothing here fetches a new source, so no licence letter
is needed for these slices. Sources arrive through the
existing lawful routes or not at all.

## Proof on this branch

Seeded drill tests in files/tests/test_v2_phase1_safety_a.py
cover the Phase 1 bars for these slices: wrong date
refused, closing alarm below the bar, unread ledger row
named, dead source named with percent matching fixtures,
stale header shown, missing board rerun once with no
duplicate, one alert per day, healed note once, corrupt
store named, hash mismatch withheld. Full suite and live
drills are owed at merge time under the load cap, with a
separate reviewer writing new tests.
