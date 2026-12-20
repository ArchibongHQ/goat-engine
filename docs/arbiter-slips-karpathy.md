# Arbiter slips, booking and Karpathy audit layer

Shadow build. Nothing here books a live slip, places a stake or
changes the daily board. Merge stays gated on Phase 0 live proof.
Live promotion stays gated on the shadow bars and owner approval.

## What was approved

The recommended full slip set with trials, Double Pick as the one
name, Short 5, Oracle lessons only with no Oracle slip names, and
an exposure cap with printed overlap. Feeling Lucky stays WhatsApp
only. NONSENIOR stays shadow and Overnight stays the early pass.
xG 10 stays shadow until coverage and scored proof. The user
builder is designed on the Arbiter pool. Trial kill lines apply.

## Slip set

Core: Single Pick, Double Pick, Banker Treble, Verified Three,
Short 5 and Singles Basket 10 separate one leg codes.
Odds bands: 3 odds, 3.0 Odds Enhanced, Steady 5, Bold 10, Bold 20,
Long 50 and Long 100+.
Strategy: Goal Rush, Corners 10, Halves 10, Clean Sheet,
Plus-Line Away Five, Value Picks and EV+ Six.
Step up: Top 3 by Slip Score, Top 8 by Slip Score and the labelled
Lottery ticket.
Special: Feeling Lucky, NONSENIOR, Overnight and xG 10.
Presentation only: No Bet List, Top 20 board list, dashboard pools.

One name, one definition, one pool. Retired keys are never revived.
The layout version is part of every slip key. Every slip prints
joint probability, 1 in N, implied probability, EV and overlap
count. Thin slips ship short. Nothing is padded. Codes split at
50 legs. Clean legs need lower bound EV at or above minus 21.8
percent. Below that floor a leg lives in Lottery only, labelled.
The same leg appears in at most 3 codes, smallest slips first.

Trial slips run 14 scored days. Kill lines: singles equivalent
profit below minus 7 units, one integrity fault, duplicate match
on 10 days, or full length on fewer than 8 of 14 days.

## Booking

Arbiter books final picks only. Engine picks print unbooked.
Each leg rebinds by exact market, specifier and outcome and
reprices at booking. Unfavourable drift over 25 percent drops the
leg. Exactly 25 percent passes and is flagged. Favourable drift
is kept and recomputed. A dropped leg is never replaced by the
loser leg. Kickoff must be more than 600 seconds after booking.
A withheld or stale board refuses with zero codes. The manifest
hash is a sha256 fingerprint for idempotency, not a signature.
The same manifest returns the same codes and mints nothing new.
Codes load slips only. Stakes are refused.

## Karpathy Loop

The Loop lives in the audit layer only. One change per cycle,
tested walk forward on scored history, so test days never train
themselves. Auto keep applies in shadow only, for config values
inside owner ranges, past the bars, with reviewer tests green and
rollback ready. The reviewer and the scorer are never the
proposer. The Loop never touches the verifier or scorer.

Owner first: gate changes, scorer weights outside range, proof
bar changes, spend, promotion to live, rollback of a promoted
change and standing rule changes.

Shadow proof: 14 scored days, 1,000 fixtures and 300
disagreements, calibration, Brier and log loss no worse than the
parents and fair price, closing line value no worse at 90 percent
coverage, chosen beats rejected paired, integrity drills clean.
Kill bars live in files/arbiter_config.json. A kill stops Arbiter
booking and returns it to shadow or ends it.

## Wiring owed

files/arbiter_shadow.py is the shadow seam. It verifies the frozen
bucket, validates GOAT and Oracle cards, runs the deterministic
core, renders presentation, builds final slips, writes the scored
row skeleton and fingerprints the manifest with zero codes. The
run folder stage chain carries every Arbiter module and config.
Missing core evidence fails closed and is named.

Still owed: real GOAT and Oracle card producers from one approved
pipeline bucket, the full live HP Oracle working tree crawl, a
board caller, checker route wiring with cost cap, and scored
shadow proof on real boards. Live booking stays gated on Phase 0
proof, the shadow bars and owner approval.
