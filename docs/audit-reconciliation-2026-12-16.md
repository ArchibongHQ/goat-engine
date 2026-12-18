# Audit reconciliation, 16 Dec 2026 (issue 459)

One dated pass so the written rules match the merged code. Where an
older document disagrees with this page, this page and the code win.
All times WAT (Africa/Lagos).

## Clean-slip floor (Peter, 15 Dec 2026; floor 16 Dec 09:15 WAT)

A leg may sit on a clean slip when its push-corrected lower-bound EV
is at least -0.218, exact boundary admitted, ranked cleanest-first.
Below -0.218 a leg is Lottery-only and labelled. The already-booked
Overnight record is the one other label-only exception; its legs ship
labelled, never as clean. A missing lb_ev is excluded. There is no
point-EV requirement in the clean test: point EV stays a ranking and
label input only, and the slip builder is a filler, not a second
engine. Code: `leg_parity.clean_lb_ok`, floor constant
`CLEAN_LB_FLOOR = -0.218`, merged in PR #445. Push-corrected puts
lb_ev on the ev_value basis, basis-aware so push is never counted
twice: a legacy stamp (push omitted) gains the push (refund)
probability, while a stamp carrying `lb_basis = push_included_v2`
(issue 454) already includes push and is judged as stamped.

This supersedes the unqualified 12 Dec C-plus reading that negative
EV never blocks slips. C-plus still governs analysis, assignment and
ranking: negative EV, value edge, confidence, data-thin and story
labels never prevent a fixture being analysed or assigned, and they
rank legs cleanest-first. The clean-slip floor is the one named
exception at slip membership.

## Calibration map (live)

The live map is the F7 interim fitted map in `goat_scoring.py`
(`F7_INTERIM_BANDS`, `F7_INTERIM_ENABLED = True` since 9 Dec 2026).
Applied discounts floor at 0, so most legs record no calibration
discount. The old interim band table with discounts of 9 to 33
points (`PLAN_BANDS`) is superseded for live picks and kept only for
diagnostics. Auditing live discounts against the old table overstates
the haircut by about 10 points.

## Kickoff buffer

The delivered-board booker uses a 30 minute kickoff buffer
(`KICKOFF_BUFFER_MIN = 30` in `book_slips_api.py` and
`book_main_slips.py`). Older text saying 10 minutes is superseded
for the main board. Early and feeling-lucky passes keep their own
10 minute buffers in their own modules.

## GG-No banned, GG-Yes whitelisted (Peter, 16 Dec 2026 13:24 WAT)

BTTS/GG-No is banned exactly like Under: never select, book or ship,
in every spelling and compound. Only GG-Yes is whitelisted and
competes, alongside goal bounds, first-half goals, second-half
goals, clean sheet and first-half Over 0.5. A story pick whose best
expression is GG-No or Under pivots to the best dominant-team
market the story supports, with the pivot and the original market
recorded. Asian Handicap is preferred when it is that market, not
by default (Peter, 18 Dec 2026 18:45 WAT: 60 of 62 pivots on the
shipped 18 Dec board landed non-handicap, 2 landed handicap). One
shared classifier: `market_register.is_gg_no`.

## Live rules file

Pipeline rules also live outside this repo in the daily-runs rules
file. That copy is synced from this reconciliation after merge, in
the same live-sync step as the code, so the two never drift apart
by hand. Until the sync, this page is the record of the resolved
rule.
